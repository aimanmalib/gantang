"""Read the sources: one client, one time limit, one cache per source.

Everything that leaves the machine passes through `_http` and `_udp`, so tests replace those two methods with recorded readings.
"""
import asyncio
import datetime as dt
import json
import time
from collections import OrderedDict
from dataclasses import dataclass
from urllib.parse import urlencode

import dns.asyncquery
import dns.exception
import dns.message
import httpx

from teras import pagar
from teras.tetapan import limits, sources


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


def stamp(moment):
    return moment.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Client:
    def __init__(self):
        self._pool = None
        self._cache = OrderedDict()
        self._locks = {}

    def now(self):
        return dt.datetime.now(dt.UTC)

    async def close(self):
        if self._pool:
            await self._pool.aclose()
            self._pool = None

    async def _http(self, method, url, headers, body):
        if self._pool is None:
            self._pool = httpx.AsyncClient(trust_env=False, headers={"User-Agent": limits()["user_agent"]})
        reply = await self._pool.request(method, url, headers=headers, content=body, timeout=limits()["upstream_timeout_s"])
        return reply.status_code, reply.content

    async def _udp(self, address, query):
        reply, _ = await dns.asyncquery.udp_with_fallback(dns.message.from_wire(query), address, timeout=limits()["upstream_timeout_s"] / 2)
        return reply.to_wire()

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

    async def fetch(self, source, params=None, payload=None, headers=None):
        """Read a configured source. Tries its fallback addresses in order."""
        entry = sources()[source]
        body = None if payload is None else json.dumps(payload, sort_keys=True).encode()
        sent = dict(headers or {})
        if body is not None:
            sent["Content-Type"] = "application/json"
        query = ("?" + urlencode(params)) if params else ""

        async def read():
            for base in [entry["url"], *entry.get("fallback", [])]:
                try:
                    status, content = await self._http("GET" if body is None else "POST", base + query, sent, body)
                except (httpx.HTTPError, OSError):
                    continue
                if status == 200 and not (body and b'"error"' in content[:2000]):
                    return Reading(source, entry["label"], base + query, content, stamp(self.now()))
            raise SourceDown(f"{entry['label']} did not answer")

        return await self._once((source, query, body), entry["cache_s"], read)

    async def eth_call(self, chain, address, data):
        payload = {"jsonrpc": "2.0", "id": 1, "method": "eth_call", "params": [{"to": address, "data": data}, "latest"]}
        reading = await self.fetch(chain, payload=payload)
        result = reading.json().get("result") or "0x"
        words = [int(result[i:i + 64], 16) for i in range(2, len(result), 64)]
        return words, reading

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
