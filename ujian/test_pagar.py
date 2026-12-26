"""SSRF guard: no service may reach an address that is not public, by any route."""
import asyncio

import dns.message
import dns.rrset
import httpx
import pytest

from app import run
from teras import katalog
from teras.klien import Client
from teras.pagar import Blocked, guarded_get, is_public
from ukur.rakaman import Replay

INSIDE = ["127.0.0.1", "10.0.0.1", "172.16.5.4", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "224.0.0.1", "255.255.255.255", "::1", "::", "fe80::1", "fc00::1",
          "::ffff:127.0.0.1", "::ffff:10.0.0.1", "64:ff9b::7f00:1", "64:ff9b::a9fe:a9fe", "2002:7f00:1::", "2001:0:4136:e378:8000:63bf:3fff:fdd2"]


def names(table):
    async def resolver(host, port):
        return table[host]
    return resolver


def web(replies, seen):
    """Transport that never opens a socket. `replies` is keyed by (address connected to, path)."""
    def handle(request):
        seen.append((request.url.host, request.headers["host"], request.extensions.get("sni_hostname")))
        return replies[request.url.host, request.url.path]
    return httpx.MockTransport(handle)


def get(url, table=None, replies=None):
    seen = []
    try:
        return asyncio.run(guarded_get(url, names(table or {}), web(replies or {}, seen))), seen
    except Blocked as reason:
        return str(reason), seen


@pytest.mark.parametrize("address", INSIDE)
def test_inside_addresses_are_not_public(address):
    assert not is_public(address)
    host = f"[{address}]" if ":" in address else address
    reason, seen = get(f"http://{host}/")
    assert "not public" in reason and seen == []


def test_public_addresses_pass():
    assert all(map(is_public, ["1.1.1.1", "8.8.8.8", "2606:4700:4700::1111", "::ffff:8.8.8.8"]))


def test_public_name_that_points_inside_is_refused():
    for found in (["127.0.0.1"], ["93.184.215.14", "10.0.0.1"], ["::ffff:169.254.169.254"]):
        reason, seen = get("https://inside.example/", {"inside.example": found})
        assert "not public" in reason and seen == []


def test_connection_goes_to_the_checked_address():
    (url, status, _, body, _), seen = get("https://a.example/x", {"a.example": ["1.1.1.1"]}, {("1.1.1.1", "/x"): httpx.Response(200, stream=httpx.ByteStream(b"ok"))})
    assert (url, status, body) == ("https://a.example/x", 200, b"ok")
    assert seen == [("1.1.1.1", "a.example", "a.example")]  # address, Host header, TLS name


def test_every_redirect_is_checked_again():
    table = {"a.example": ["1.1.1.1"], "b.example": ["10.0.0.1"]}
    for target in ("http://127.0.0.1/", "http://b.example/", "http://169.254.169.254/latest/meta-data/", "file:///etc/passwd", "//10.0.0.1/", "https://a.example:22/"):
        reason, seen = get("https://a.example/", table, {("1.1.1.1", "/"): httpx.Response(302, headers={"location": target})})
        assert isinstance(reason, str) and len(seen) == 1, target


def test_three_redirects_pass_and_four_do_not():
    table = {"a.example": ["1.1.1.1"]}
    chain = {("1.1.1.1", f"/{n}"): httpx.Response(302, headers={"location": f"/{n + 1}"}) for n in range(4)}
    chain["1.1.1.1", "/4"] = httpx.Response(200, stream=httpx.ByteStream(b""))
    assert get("https://a.example/1", table, chain)[0][1] == 200
    assert "redirects" in get("https://a.example/0", table, chain)[0]


ODD_URLS = ["http://a.example:22/", "http://a.example:8080/", "ftp://a.example/", "http://user:pw@a.example/", "http://a.example:99999/", "gopher://a.example/", "http:///x"]


@pytest.mark.parametrize("url", ODD_URLS)
def test_other_ports_and_schemes_are_refused(url):
    reason, seen = get(url, {"a.example": ["1.1.1.1"]})
    assert isinstance(reason, str) and seen == []


def test_large_bodies_are_cut_off():
    for size, fits in ((1048576, True), (1048577, False)):
        result, _ = get("http://a.example/", {"a.example": ["1.1.1.1"]}, {("1.1.1.1", "/"): httpx.Response(200, stream=httpx.ByteStream(b"x" * size))})
        assert (result[1] == 200) if fits else ("larger" in result)


class Rebound(Client):
    """A zone whose owner publishes an inside address for its own name server."""

    def __init__(self, address):
        super().__init__()
        self.address, self.sent = address, []

    async def _http(self, method, url, headers, body):
        kind = httpx.URL(url).params["type"]
        name = httpx.URL(url).params["name"]
        rows = {"NS": [{"name": name, "type": 2, "TTL": 60, "data": "ns.evil.example."}],
                "A": [{"name": name, "type": 1, "TTL": 60, "data": address} for address in self.address.split()]}
        return 200, httpx.Response(200, json={"Status": 0, "AD": False, "Answer": rows.get(kind, [])}).content

    async def _udp(self, address, query):
        self.sent.append(address)
        message = dns.message.make_response(dns.message.from_wire(query))
        message.flags |= dns.flags.AA
        message.answer.append(dns.rrset.from_text("evil.example.", 60, "IN", "TXT", '"x"'))
        return message.to_wire()


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.1", "169.254.169.254"])
def test_name_server_inside_the_network_is_never_asked(address):
    client = Rebound(address)
    body = asyncio.run(run(katalog.live()["dns-records"], {"name": "evil.example", "record_type": "TXT"}, client))
    assert client.sent == [] and "not public" in body["answer"]
    with pytest.raises(Blocked):
        asyncio.run(client.ask_nameserver(address, "evil.example", "TXT"))
    assert client.sent == []


def test_name_server_with_one_inside_address_is_never_asked():
    client = Rebound("1.1.1.1 10.0.0.1")
    body = asyncio.run(run(katalog.live()["dns-records"], {"name": "evil.example", "record_type": "TXT"}, client))
    assert client.sent == [] and "not public" in body["answer"]


def test_public_name_server_is_asked():
    client = Rebound("1.1.1.1")
    asyncio.run(run(katalog.live()["dns-records"], {"name": "evil.example", "record_type": "TXT"}, client))
    assert client.sent == ["1.1.1.1"]


@pytest.mark.parametrize("name", ["127.0.0.1", "169.254.169.254", "10.0.0.1", "::1"])
def test_dns_service_refuses_inside_addresses(name):
    for params in ({"name": name, "record_type": "A"}, {"question": f"What is the PTR record of {name}?"}):
        assert asyncio.run(run(katalog.live()["dns-records"], params, Replay()))["verdict"] == "refused"


@pytest.mark.parametrize("params", [{"domain": "127.0.0.1"}, {"domain": "10.0.0.1", "record_type": "TXT"}, {"domain": "[::1]"}, {"domain": "localhost"},
                                    {"domain": "mail.corp"}, {"question": "Does 169.254.169.254 publish a DMARC record?"}])
def test_mail_service_refuses_inside_names_and_addresses(params):
    assert asyncio.run(run(katalog.live()["mail-auth"], params, Replay()))["verdict"] == "refused"


class Handshakes(Client):
    """A client whose names resolve from a table and whose handshakes are only counted."""

    def __init__(self, table):
        super().__init__()
        self.table, self.reached = table, []

    async def _resolve(self, host, port):
        return self.table[host]

    async def _handshake(self, addresses, host, port):
        self.reached.append((tuple(addresses), host, port))
        return {"verified": True, "code": 0, "message": "ok", "read_at": "2026-12-25T00:00:00Z", "der": "", "protocol": "TLSv1.3"}


@pytest.mark.parametrize("host", ["127.0.0.1", "10.0.0.1", "169.254.169.254", "[::1]", "[::ffff:127.0.0.1]", "https://192.168.1.1/admin"])
def test_tls_service_never_connects_to_an_inside_address(host):
    client = Handshakes({})
    body = asyncio.run(run(katalog.live()["tls-cert"], {"host": host}, client))
    assert body["verdict"] == "refused" and client.reached == [] and "certificate_valid" not in body


@pytest.mark.parametrize("table", [{"evil.example": ["10.0.0.7"]}, {"evil.example": ["93.184.215.14", "127.0.0.1"]}, {"evil.example": ["::1"]}])
def test_tls_service_refuses_a_public_name_that_points_inside(table):
    client = Handshakes(table)
    body = asyncio.run(run(katalog.live()["tls-cert"], {"question": "Is the TLS certificate of evil.example valid?"}, client))
    assert body["verdict"] == "refused" and client.reached == []


def test_tls_service_refuses_other_ports_before_resolving():
    client = Handshakes({})  # any lookup would raise KeyError
    for host in ("example.com:8443", "example.com:22", "example.com:80"):
        assert asyncio.run(run(katalog.live()["tls-cert"], {"host": host}, client))["verdict"] == "refused"
    assert client.reached == []


def test_tls_service_connects_only_to_the_checked_addresses():
    client = Handshakes({"good.example": ["93.184.215.14", "2606:2800:21f:cb07:6820:80da:af6b:8b2c"]})
    body = asyncio.run(run(katalog.live()["tls-cert"], {"host": "good.example"}, client))
    assert body["certificate_valid"] is True
    assert client.reached == [(("93.184.215.14", "2606:2800:21f:cb07:6820:80da:af6b:8b2c"), "good.example", 443)]


@pytest.mark.parametrize("url", ["http://127.0.0.1/list.crl", "http://169.254.169.254/latest/meta-data", "http://inside.example/list.crl", "file:///etc/passwd"])
def test_a_revocation_list_inside_the_network_is_never_read(url, monkeypatch):
    """The CRL address comes from the certificate, so it passes the same guard; a refused one leaves the check undone, not the answer."""
    from teras import sijil
    client = Handshakes({"good.example": ["93.184.215.14"], "inside.example": ["10.0.0.8"]})
    monkeypatch.setattr(sijil, "read", lambda der: {"not_after": client.now(), "not_before": client.now(), "serial": 7, "crl": [url], "names": []})
    sent = []
    monkeypatch.setattr("httpx.AsyncClient.send", lambda *args, **kwargs: sent.append(args))
    body = asyncio.run(run(katalog.live()["tls-cert"], {"host": "good.example"}, client))
    assert body["certificate_valid"] is True and body["revocation"] == "its revocation list could not be read" and sent == []


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://10.0.0.1/deed.pdf", "http://169.254.169.254/latest/meta-data", "https://inside.example/deed.pdf", "http://[::1]/",
                                 "https://good.example:8443/deed.pdf"])
def test_document_service_never_reads_a_file_inside_the_network(url, monkeypatch):
    sent = []
    monkeypatch.setattr("httpx.AsyncClient.send", lambda *args, **kwargs: sent.append(args))
    client = Handshakes({"inside.example": ["93.184.215.14", "10.0.0.8"], "good.example": ["93.184.215.14"]})
    for params in ({"document": url}, {"question": f"Is the document at {url} authentic?"}):
        body = asyncio.run(run(katalog.live()["document-seal"], params, client))
        assert body["verdict"] == "refused" and sent == []
