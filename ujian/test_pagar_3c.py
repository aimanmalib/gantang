"""SSRF guard for the two services of wave 3, part 3 that take an address from the caller. No socket is opened here."""
import asyncio
import json

import dns.message
import httpx
import pytest

from app import run
from teras import katalog, pagar
from teras.klien import Client, Reading, SourceDown

GOOD, GOOD6, BAD = "93.184.215.14", "2606:2800:21f:cb07:6820:80da:af6b:8b2c", "10.0.0.8"
KINDS = {"A": 1, "AAAA": 28}


def names(table):
    async def resolver(host, port):
        return table[host]
    return resolver


def web(replies, seen):
    def handle(request):
        seen.append(request.url.host)
        return replies[request.url.host, request.url.path]
    return httpx.MockTransport(handle)


class Sockets(Client):
    """Names resolve from a table; the guard is the real one, on a transport that opens no socket."""

    def __init__(self, table, replies, monkeypatch):
        super().__init__()
        self.table, self.seen = table, []
        transport, real = web(replies, self.seen), pagar.guarded_get
        monkeypatch.setattr(pagar, "guarded_get", lambda url, resolver, cut: real(url, resolver=resolver, transport=transport, cut=cut))

    async def _resolve(self, host, port):
        return self.table[host]


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://169.254.169.254/latest/meta-data", "http://[::1]/", "http://[::ffff:10.0.0.1]/", "https://inside.example/",
                                 "http://localhost/", "http://printer.local/", "https://good.example:8080/", "https://good.example:22/", "http://user:pw@good.example/"])
def test_health_service_never_connects_inside(url, monkeypatch):
    client = Sockets({"inside.example": [GOOD, BAD], "good.example": [GOOD]}, {}, monkeypatch)
    for params in ({"question": url}, {"question": f"Is {url} up right now?"}):
        body = asyncio.run(run(katalog.live()["endpoint-health"], params, client))
        assert body["verdict"] == "refused" and client.seen == [] and "up" not in body


@pytest.mark.parametrize("target", [f"http://{BAD}/admin", "http://inside.example/", "http://good.example:6379/", "file:///etc/passwd"])
def test_health_service_does_not_follow_a_redirect_inside(target, monkeypatch):
    client = Sockets({"good.example": [GOOD], "inside.example": [BAD]}, {(GOOD, "/"): httpx.Response(302, headers={"location": target})}, monkeypatch)
    body = asyncio.run(run(katalog.live()["endpoint-health"], {"question": "http://good.example/"}, client))
    assert body["verdict"] == "refused" and "up" not in body and set(client.seen) == {GOOD}


@pytest.mark.parametrize("url", ["http://127.0.0.1/a", "http://169.254.169.254/latest/meta-data", "http://[::1]/", "http://localhost/", "http://printer.local/x",
                                 "http://10.0.0.1:8080/", "http://127.1/", "http://0x7f.0.0.1/", "http://0177.0.0.1/", "http://127.0.0.1./",
                                 "http://2130706433/"])
def test_link_service_asks_nothing_about_an_inside_address(url, monkeypatch):
    sent = []
    monkeypatch.setattr("httpx.AsyncClient.send", lambda *args, **kwargs: sent.append(args))
    for params in ({"url": url}, {"question": f"Is {url} safe to open?"}):
        body = asyncio.run(run(katalog.live()["url-lists"], params, Client()))
        assert body["verdict"] == "refused" and sent == [] and body.get("safe") is None


class Lists(Client):
    """A resolver typed into the test, {record type: addresses}; every list answers and holds nothing."""

    def __init__(self, table):
        super().__init__()
        self.table, self.asked = table, []

    async def fetch(self, source, params=None, **more):
        self.asked.append(source)
        if source == "rdap-bootstrap":
            raise SourceDown("the registry list did not answer")
        rows = [{"type": KINDS[params["type"]], "TTL": 60, "data": address} for address in self.table.get(params["type"], [])] if source == "doh-cloudflare" else []
        return Reading(source, source, f"https://{source}.test", json.dumps({"Status": 0, "Answer": rows}).encode(), "2026-12-26T12:00:00Z")

    async def ask_resolver(self, source, name, record_type):
        return dns.message.make_response(dns.message.make_query(name, record_type, use_edns=0)), {"source": source}


@pytest.mark.parametrize("table", [{"A": [BAD]}, {"A": [GOOD, BAD]}, {"A": [BAD, GOOD]}, {"A": ["127.0.0.1"]}, {"A": ["169.254.169.254"]}, {"AAAA": ["::1"]},
                                   {"A": [GOOD], "AAAA": ["fd00::8"]}, {"AAAA": [GOOD6, "::ffff:10.0.0.8"]}])
def test_link_service_refuses_a_name_that_points_inside(table):
    client = Lists(table)
    for params in ({"url": "https://inside.example/login"}, {"question": "Is https://inside.example/login safe to open?"}):
        body = asyncio.run(run(katalog.live()["url-lists"], params, client))
        assert body["verdict"] == "refused" and body.get("safe") is None and "detections" not in body
        assert "inside.example points to an address that is not public" in body["answer"]
    assert set(client.asked) == {"doh-cloudflare"}   # nothing else is asked about it


@pytest.mark.parametrize(("table", "verdict", "safe", "lists"), [({"A": [GOOD]}, "Safe", True, 5), ({"A": [GOOD], "AAAA": [GOOD6]}, "Safe", True, 5),
                                                                ({"AAAA": [GOOD6]}, "Safe", True, 5), ({}, "Unknown", None, 3)])
def test_link_service_still_answers_for_a_public_name(table, verdict, safe, lists):
    client = Lists(table)
    body = asyncio.run(run(katalog.live()["url-lists"], {"question": "Is https://good.example/ safe?"}, client))
    assert (body["verdict"], body["safe"], body["lists_read"]) == (verdict, safe, lists)
    assert ("has no address in DNS" in body["answer"]) is (not table)
    assert ("spamhaus-drop-v6" in client.asked) is ("A" not in table and bool(table))


def test_cut_keeps_the_first_megabyte():
    replies = {(GOOD, "/"): httpx.Response(200, stream=httpx.ByteStream(b"x" * 1048577))}
    result = asyncio.run(pagar.guarded_get("http://a.example/", names({"a.example": [GOOD]}), web(replies, []), cut=True))
    assert result[1] == 200 and len(result[3]) == 1048577


def test_a_name_without_an_address_is_told_apart_from_a_refusal():
    async def nothing(host, port):
        raise OSError("no such name")
    for found in (nothing, names({"a.example": []})):
        with pytest.raises(pagar.Unresolved):
            asyncio.run(pagar.guarded_get("http://a.example/", found))
    with pytest.raises(pagar.Blocked) as refusal:
        asyncio.run(pagar.guarded_get("http://a.example/", names({"a.example": [BAD]})))
    assert not isinstance(refusal.value, pagar.Unresolved)
