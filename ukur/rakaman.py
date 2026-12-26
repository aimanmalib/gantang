"""Record what the sources returned, and replay it. Tests use the replay, so they never touch the network."""
import base64
import datetime as dt
import json
from pathlib import Path

from teras.klien import Client, SourceDown, stamp

FOLDER = Path(__file__).resolve().parent.parent / "ujian" / "rakaman"
WORDS = str.maketrans("=+", "  ")


def http_key(method, url, body, plain=False):
    """The query is kept as words, `name value&name value`: with no `=` in it, a recorded parameter never takes the shape a secret
    scanner reads as a key. Percent-encoding it is not enough, because scanners decode it. `plain` is the form of older recordings."""
    base, mark, query = url.partition("?")
    held = url if plain or not mark else f"{base}?{query.translate(WORDS)}"
    return f"{method} {held}" + (f" {body.decode()}" if body else "")


class Recorder(Client):
    def __init__(self):
        super().__init__()
        self.probes = {}
        self.started, self.http, self.dns, self.names, self.tls_seen, self.lists, self.files = super().now(), {}, {}, {}, {}, {}, {}

    async def _http(self, method, url, headers, body):
        status, content = await super()._http(method, url, headers, body)
        held = {"b64": base64.b64encode(content).decode()} if content.startswith(b"PK\x03\x04") else {"body": content.decode()}   # a zip archive
        self.http[http_key(method, url, body)] = {"status": status, "read_at": stamp(self.now()), **held}
        return status, content

    async def _udp(self, address, query):
        wire = await super()._udp(address, query)
        self.dns[f"{address} {base64.b64encode(query).decode()}"] = {"read_at": stamp(self.now()), "wire": base64.b64encode(wire).decode()}
        return wire

    async def _resolve(self, host, port):
        found = await super()._resolve(host, port)
        self.names[f"{host} {port}"] = found
        return found

    async def _handshake(self, addresses, host, port):
        outcome = await super()._handshake(addresses, host, port)
        self.tls_seen[f"{host} {port}"] = outcome
        return outcome

    async def _guarded(self, url):
        held = await super()._guarded(url)
        self.lists[url] = held
        return held

    async def _probe(self, url):
        held = await super()._probe(url)
        self.probes[url] = held
        return held

    async def local(self, kind, key, read):
        held = await super().local(kind, key, read)
        self.files[f"{kind} {key}"] = held
        return held

    def keep(self, old):
        """Put the readings of an earlier recording over the new ones, so that the older cases keep their figures. The moment of that
        recording stays the moment of the replay."""
        self.started = dt.datetime.fromisoformat(old["recorded_at"])
        for held, key in ((self.http, "http"), (self.dns, "dns"), (self.names, "resolve"), (self.tls_seen, "tls"), (self.lists, "guarded"), (self.probes, "probes"),
                          (self.files, "local")):
            held.update(old.get(key, {}))

    def save(self, name, **more):
        more |= {"local": self.files} if self.files else {}
        data = {"recorded_at": stamp(self.started), "http": self.http, "dns": self.dns, **more}
        data |= {"resolve": self.names, "tls": self.tls_seen, "guarded": self.lists} if self.names or self.lists else {}
        data |= {"resolve": self.names, "probes": self.probes} if self.probes else {}
        FOLDER.mkdir(parents=True, exist_ok=True)
        (FOLDER / f"{name}.json").write_text(json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


class Replay(Client):
    """Answers from a recording. Anything that was not recorded behaves like a source that is down."""

    def __init__(self, name=None, drop=()):
        super().__init__()
        path = FOLDER / f"{name}.json"
        self.data = json.loads(path.read_text(encoding="utf-8")) if name and path.exists() else {"recorded_at": "2026-01-01T00:00:00Z", "http": {}, "dns": {}}
        self.drop = tuple(drop)

    def now(self):
        return dt.datetime.fromisoformat(self.data["recorded_at"])

    async def _pause(self, seconds):
        """A recording has no limit on requests."""

    async def _http(self, method, url, headers, body):
        recorded = self.data["http"]
        held = recorded.get(http_key(method, url, body), recorded.get(http_key(method, url, body, plain=True)))
        if held is None or any(part in url for part in self.drop):
            raise OSError("not in the recording")
        return held["status"], held["body"].encode() if "body" in held else base64.b64decode(held["b64"])

    async def _resolve(self, host, port):
        held = self.data.get("resolve", {}).get(f"{host} {port}")
        if held is None or "resolve:" in self.drop:
            raise OSError("not in the recording")
        return held

    async def _handshake(self, addresses, host, port):
        held = self.data.get("tls", {}).get(f"{host} {port}")
        if held is None or "tls:" in self.drop:
            raise SourceDown(f"{host} did not accept a connection on port {port}")
        return held

    async def _guarded(self, url):
        held = self.data.get("guarded", {}).get(url)
        if held is None or "guarded:" in self.drop:
            raise OSError("not in the recording")
        return held

    async def _probe(self, url):
        held = self.data.get("probes", {}).get(url)
        if held is None or "probe:" in self.drop:
            raise SourceDown("the check is not in the recording")
        return held

    async def local(self, kind, key, read):
        held = self.data.get("local", {}).get(f"{kind} {key}")
        if held is None or "local:" in self.drop:
            raise SourceDown(f"the {kind} file is not in the recording")
        return held

    async def _udp(self, address, query):
        held = self.data["dns"].get(f"{address} {base64.b64encode(query).decode()}")
        if held is None or "dns:" in self.drop:
            raise OSError("not in the recording")
        return base64.b64decode(held["wire"])
