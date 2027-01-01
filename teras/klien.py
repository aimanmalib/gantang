"""Read the sources: one client, one time limit, one cache per source.

Everything that leaves the machine passes through `_http`, `_udp`, `_resolve`, `_handshake` and `_guarded`, so tests replace those methods with recorded readings.
"""
import asyncio
import base64
import datetime as dt
import json
import socket
import ssl
import time
from collections import OrderedDict
from dataclasses import dataclass
from functools import cache
from urllib.parse import urlencode, urlsplit

import certifi
import dns.asyncquery
import dns.exception
import dns.message
import httpx

from teras import pagar
from teras.tetapan import limits, resolvers, sources


class SourceDown(Exception):
    """The source did not give a usable reply. The message names the source and is safe to show."""


@dataclass(frozen=True)
class Reading:
    source: str
    label: str
    url: str
    body: bytes
    retrieved_at: str

    def json(self):
        try:
            return json.loads(self.body)
        except ValueError:
            raise SourceDown(f"{self.label} returned something that is not JSON") from None

    def evidence(self, **extra):
        return {"source": self.label, "url": self.url, "retrieved_at": self.retrieved_at, **extra}


def slow_sources():
    """{host: seconds} for the sources that set their own `timeout_s` in config/sumber.yaml."""
    return {entry["url"].split("/")[2]: entry["timeout_s"] for entry in sources().values() if "timeout_s" in entry}


@cache
def patient_sources():
    """{host: longest wait in seconds, all waits of one request together} for sources that say with status 429 when to come back (`busy_wait_s`)."""
    return {entry["url"].split("/")[2]: entry["busy_wait_s"] for entry in sources().values() if entry.get("busy_wait_s")}


def stamp(moment):
    return moment.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def shape(body):
    """{"kind": "object", "keys": [...]} of a JSON body, or None when it is not JSON."""
    try:
        data = json.loads(body)
    except ValueError:
        return None
    if isinstance(data, dict):
        return {"kind": "object", "keys": [str(key)[:40] for key in list(data)[:8]]}
    return {"kind": "list", "items": len(data)} if isinstance(data, list) else {"kind": "value"}


class Client:
    def __init__(self):
        self._pool = None
        self._cache = OrderedDict()
        self._locks = {}
        self._last = {}
        self._refused = {}
        self._used = {}

    def now(self):
        return dt.datetime.now(dt.UTC)

    async def close(self):
        if self._pool:
            await self._pool.aclose()
            self._pool = None

    async def _http(self, method, url, headers, body):
        if self._pool is None:
            self._pool = httpx.AsyncClient(trust_env=False, headers={"User-Agent": limits()["user_agent"]})
        host = url.split("?")[0].split("/")[2]
        seconds = slow_sources().get(host, limits()["upstream_timeout_s"])
        reply = await self._pool.request(method, url, headers=headers, content=body, timeout=seconds)
        left = patient_sources().get(host, -1)
        while reply.status_code == 429 and (later := reply.headers.get("retry-after", "")).isdigit() and max(int(later), 1) <= left:
            left -= max(int(later), 1)   # asked again at the moment the source names, as long as the waits fit in the time set for it
            await self._pause(int(later) + 0.5)
            reply = await self._pool.request(method, url, headers=headers, content=body, timeout=seconds)
        return reply.status_code, reply.content

    async def _udp(self, address, query):
        reply, _ = await dns.asyncquery.udp_with_fallback(dns.message.from_wire(query), address, timeout=limits()["upstream_timeout_s"] / 2)
        return reply.to_wire()

    async def _pause(self, seconds):
        """Wait between two requests to a source that takes only one in `gap_s` seconds."""
        if seconds > 0:
            await asyncio.sleep(seconds)

    def _count(self, source, entry):
        """A source with `per_day` is not asked more often than that between two midnights UTC."""
        if "per_day" in entry:
            day, used = self._used.get(source, (None, 0))
            used = used + 1 if day == self.now().date() else 1
            if used > entry["per_day"]:
                raise SourceDown(f"{entry['label']} did not answer")
            self._used[source] = (self.now().date(), used)

    async def _once(self, key, seconds, read):
        """One reading per key while it is fresh; callers that arrive together share it."""
        lock = self._locks.setdefault(key, asyncio.Lock())
        try:
            async with lock:
                held = self._cache.get(key)
                if held and time.monotonic() - held[0] < seconds:
                    self._cache.move_to_end(key)
                    return held[1]
                reading = await read()
                self._cache[key] = (time.monotonic(), reading)
                while len(self._cache) > limits()["cache_entries"]:
                    self._cache.popitem(last=False)
                return reading
        finally:
            if not lock.locked():
                self._locks.pop(key, None)

    async def fetch(self, source, params=None, payload=None, headers=None, errors_ok=False, path="", fresh=False, empty=None, shrink=None, part=""):
        """Read a configured source. Tries its fallback addresses in order. `errors_ok` keeps a JSON reply that carries an "error" member; `path` is
        added to the configured address. `fresh` reads the source again whatever the cache holds. `empty` is the HTTP status (or a tuple of them) by which this source says
        that nothing matches; its reply is then a reading like any other. A source with `error_body`
        reports a refusal with status 200 and an "error" member. `shrink` turns the bytes into fewer bytes before they are kept: a long history is
        up to 32 MB, and the cache holds many readings; `part` names what is kept when the same address
        is shrunk in several ways. `must_hold` is the word a source puts at the head of every reply that tells something; one without it
        is no reading, and the source is then left alone for `rest_s`."""
        entry = sources()[source]
        usable = (200, *empty) if isinstance(empty, tuple) else (200, empty)
        body = None if payload is None else json.dumps(payload, sort_keys=True).encode()
        sent = dict(headers or {})
        if body is not None:
            sent["Content-Type"] = "application/json"
        query = path + (("?" + urlencode(params)) if params else "")

        async def read():
            if gap := entry.get("gap_s"):
                async with self._locks.setdefault(("gap", source), asyncio.Lock()):
                    await self._pause(self._last.get(source, -gap) + gap - time.monotonic())
                    try:
                        return await ask()
                    finally:
                        self._last[source] = time.monotonic()
            return await ask()

        async def ask():
            if time.monotonic() < self._refused.get(source, 0):
                raise SourceDown(f"{entry['label']} did not answer")
            self._count(source, entry)
            for base in [entry["url"], *entry.get("fallback", [])]:
                try:
                    status, content = await self._http("GET" if body is None else "POST", base + query, sent, body)
                except (httpx.HTTPError, OSError):
                    continue
                if entry.get("error_body") and content[:40].lstrip().startswith(b'{"error"'):   # over the quota: nothing was looked up
                    continue
                if status == 200 and "must_hold" in entry and entry["must_hold"].encode() not in content[:300]:
                    self._refused[source] = time.monotonic() + entry.get("rest_s", 0)
                    continue
                if status in usable and not (body and not errors_ok and b'"error"' in content[:2000]):
                    held = await asyncio.to_thread(shrink, content) if shrink else content
                    return Reading(source, entry["label"], base + query, held, stamp(self.now()))
            raise SourceDown(f"{entry['label']} did not answer")

        return await self._once((source, query, body, part), 0 if fresh else entry["cache_s"], read)

    async def eth_call(self, chain, address, data):
        payload = {"jsonrpc": "2.0", "id": 1, "method": "eth_call", "params": [{"to": address, "data": data}, "latest"]}
        reading = await self.fetch(chain, payload=payload)
        result = reading.json().get("result") or "0x"
        words = [int(result[i:i + 64], 16) for i in range(2, len(result), 64)]
        return words, reading

    async def rpc(self, chain, method, params, mark=None):
        """One JSON-RPC call to a configured chain. Returns (result, reading); a call the contract reverts gives result None. Calls that must belong to the
        same moment carry the same `mark` as their id and are never taken from the cache."""
        payload = {"jsonrpc": "2.0", "id": 1 if mark is None else mark, "method": method, "params": params}
        reading = await self.fetch(chain, payload=payload, errors_ok=True, fresh=mark is not None)
        body = reading.json()
        error = body.get("error") if isinstance(body, dict) else {"message": "not a JSON-RPC reply"}
        if error:
            if "revert" in str(error.get("message", "")).lower() or error.get("code") == 3:
                return None, reading
            raise SourceDown(f"{sources()[chain]['label']} refused the call: {str(error.get('message', ''))[:120]}")
        return body.get("result"), reading

    async def local(self, kind, key, read):
        """Look something up in a file mounted beside the service. `read` runs in a thread and returns plain JSON data."""
        return await asyncio.to_thread(read)

    async def _resolve(self, host, port):
        return await pagar.system_resolver(host, port)

    async def _handshake(self, addresses, host, port):
        return await asyncio.to_thread(self._handshake_now, addresses, host, port)

    @staticmethod
    def _connect(addresses, port, seconds):
        late = False
        for address in addresses:  # the guard checked every one of them
            try:
                return socket.create_connection((address, port), timeout=seconds)
            except TimeoutError:
                late = True
            except OSError:
                continue
        raise TimeoutError if late else OSError("no address accepted the connection")

    def _handshake_now(self, addresses, host, port):
        """Two TLS handshakes at most: one that verifies the chain and the name, and, when that fails, one that only reads the certificate.
        Blocking sockets in a thread: asyncio reports a failed verification as a reset connection, which hides the reason."""
        guard, deadline = limits()["guard"], time.monotonic() + limits()["guard"]["tls_total_s"]
        verified = ssl.create_default_context(cafile=certifi.where())
        loose = ssl.create_default_context()
        loose.check_hostname, loose.verify_mode = False, ssl.CERT_NONE
        outcome = {"verified": True, "code": 0, "message": "ok", "read_at": stamp(self.now())}
        for context in (verified, loose):
            for attempt in range(guard["tls_attempts"]):
                seconds = min(guard["tls_try_s"], deadline - time.monotonic())
                if seconds <= 0:
                    continue
                try:
                    with self._connect(addresses, port, seconds) as raw, context.wrap_socket(raw, server_hostname=host) as tls:
                        return outcome | {"der": base64.b64encode(tls.getpeercert(binary_form=True) or b"").decode(), "protocol": tls.version()}
                except ssl.SSLCertVerificationError as error:
                    outcome |= {"verified": False, "code": error.verify_code, "message": error.verify_message}
                    deadline = min(deadline, time.monotonic() + guard["tls_details_s"])
                    break
                except ssl.SSLError as error:
                    return outcome | {"verified": False, "code": -1, "message": f"TLS handshake failed ({error.reason or 'no reason given'})", "der": ""}
                except (ConnectionResetError, TimeoutError):  # some servers drop a handshake or leave it hanging now and then; another try usually completes
                    time.sleep(0.2 * (attempt + 1))
                except OSError:
                    break
            else:
                if not outcome["verified"]:
                    return outcome | {"der": ""}  # the verdict is known; only the certificate's details are missing
                raise SourceDown(f"{host} completed no TLS handshake in {guard['tls_attempts']} tries or {guard['tls_total_s']} s")
            if outcome["verified"]:
                raise SourceDown(f"{host} did not accept a connection on port {port}")
        return outcome | {"der": ""}

    async def tls(self, host, port=443):
        """The TLS outcome for a host the caller names. The guard checks every address first, in recordings too."""
        addresses = await pagar.public_addresses(host, port, self._resolve)
        return await self._once(("tls", host, port), limits()["guard"]["tls_cache_s"], lambda: self._handshake(addresses, host, port))

    async def _guarded(self, url):
        """GET an address taken from a certificate, through the same guard as an address in a question."""
        final, status, _, body, _ = await pagar.guarded_get(url, resolver=self._resolve)
        return {"url": final, "status": status, "body": base64.b64encode(body).decode(), "read_at": stamp(self.now())}

    async def named(self, url):
        """GET a link the caller names, through the guard: {url, status, body (base64), read_at}. Kept as long as a TLS outcome."""
        return await self._once(("named", url), limits()["guard"]["tls_cache_s"], lambda: self._guarded(url))

    async def _probe(self, url):
        """One timed GET through the guard: what a health check needs, without the body. A connection that fails is an outcome, not an exception."""
        started = time.monotonic()
        try:
            final, status, headers, body, hops = await pagar.guarded_get(url, resolver=self._resolve, cut=True)
        except httpx.TimeoutException:
            return {"error": "timeout", "read_at": stamp(self.now())}
        except (httpx.HTTPError, OSError) as reason:
            return {"error": "tls" if "SSL" in str(reason) or "CERTIFICATE" in str(reason) else "connection", "read_at": stamp(self.now())}
        whole = len(body) <= limits()["guard"]["max_body_bytes"]
        return {"url": final, "status": status, "ms": round((time.monotonic() - started) * 1000), "redirects": len(hops) - 1, "type": headers.get("content-type", ""),
                "bytes": len(body), "json": shape(body) if whole else None, "whole": whole, "read_at": stamp(self.now())}

    async def probe(self, url, times, seconds, fresh_s):
        """Up to `times` timed GETs of an address the caller names, one after another; no new one starts after `seconds`. The guard checks the first
        address here, in recordings too, and every hop again on the way."""
        parts = urlsplit(url)
        try:
            port = parts.port or (443 if parts.scheme == "https" else 80)
        except ValueError:
            raise pagar.Blocked("the port is not valid") from None
        await pagar.public_addresses(parts.hostname or "", port, self._resolve)

        async def read():
            started, done = time.monotonic(), []
            while len(done) < times and (not done or time.monotonic() - started < seconds):
                done.append(await self._probe(url))
            return done
        return await self._once(("probe", url), fresh_s, read)

    async def crl(self, url):
        """The revocation list a certificate names: {url, status, body (base64), read_at}. Kept for `crl_cache_s`."""
        return await self._once(("crl", url), limits()["guard"]["crl_cache_s"], lambda: self._guarded(url))

    async def ask_nameserver(self, address, name, record_type):
        """Ask one authoritative server directly. The zone owner picks the address, so it has to be public."""
        if not pagar.is_public(address):
            raise pagar.Blocked("the name server has an address that is not public")
        message = dns.message.make_query(name, record_type, use_edns=0, payload=1232)
        message.flags &= ~dns.flags.RD
        message.id = 0

        async def read():
            try:
                wire = await self._udp(address, message.to_wire())
                return dns.message.from_wire(wire), stamp(self.now())
            except (dns.exception.DNSException, OSError):
                raise SourceDown(f"name server {address} did not answer") from None

        return await self._once(("ns", address, str(name), record_type), sources()["doh-cloudflare"]["cache_s"], read)

    async def ask_resolver(self, source, name, record_type):
        """Ask a public resolver from the configuration over UDP: (message, evidence). Used for a filtering resolver that has no JSON address."""
        entry = resolvers()[source]
        message = dns.message.make_query(name, record_type, use_edns=0, payload=1232)
        message.id = 0

        async def read():
            try:
                wire = await self._udp(entry["address"], message.to_wire())
            except (dns.exception.DNSException, OSError):
                raise SourceDown(f"{entry['label']} did not answer") from None
            return dns.message.from_wire(wire), {"source": entry["label"], "url": f"{entry['url']}/{name}?type={record_type}", "retrieved_at": stamp(self.now())}

        return await self._once((source, name, record_type), entry["cache_s"], read)
