"""The whole sentence a caller reads, with its verdict, confidence and figures, for the services of wave 3, part 3. Written out by hand, on small
readings typed in here: a yes that turns into a no, or a list counted on the wrong side, is a failure. No network."""
import asyncio
import base64
import datetime as dt
import json

import dns.edns
import dns.message
import dns.rcode
import httpx
import pytest

from app import run
from teras import arah, llama, pagar, perjalanan, rdap, senarai
from teras.katalog import live
from teras.klien import Client, Reading, SourceDown, shape
from teras.tetapan import sources
from ukur.rakaman import Replay

NOW = dt.datetime(2026, 12, 26, 12, 0, tzinfo=dt.UTC)
STAMP = "2026-12-26T12:00:00Z"


class Typed(Client):
    """Sources typed into the test: {source: text}. A source that is missing is down."""

    def __init__(self, held=None, filters=(), registry=None, tries=None, addresses=("93.184.215.14",)):
        super().__init__()
        self.held, self.filters, self.registry, self.tries, self.addresses, self.asked = held or {}, filters, registry or {}, tries, addresses, []

    def now(self):
        return NOW

    async def fetch(self, source, params=None, **more):
        self.asked.append(source)
        body = self.held.get(source)
        if callable(body):
            body = body(params)
        if body is None:
            raise SourceDown(f"{sources()[source]['label']} did not answer")
        return Reading(source, sources()[source]["label"], sources()[source]["url"], body.encode(), STAMP)

    async def ask_resolver(self, source, name, record_type):
        if self.filters is None:
            raise SourceDown("Quad9 threat filter (9.9.9.9) did not answer")
        message = dns.message.make_response(dns.message.make_query(name, record_type, use_edns=0))
        for code in self.filters:
            message.set_rcode(dns.rcode.NXDOMAIN)
            message.use_edns(options=[dns.edns.EDEOption(code)] if code else [])
        return message, {"source": "Quad9", "url": "dns://9.9.9.9", "retrieved_at": STAMP}

    async def named(self, url):
        status, body = self.registry.get(url, (404, {}))
        return {"url": url, "status": status, "body": base64.b64encode(json.dumps(body).encode()).decode(), "read_at": STAMP}

    async def _resolve(self, host, port):
        if not self.addresses:
            raise OSError("no such name")
        return list(self.addresses)

    async def _probe(self, url):
        self.asked.append(url)
        return self.tries[(len(self.asked) - 1) % len(self.tries)]


def ask(name, params, client):
    params = {"question": params} if isinstance(params, str) else params
    return asyncio.run(run(live()[name], params, client))


# --- threat-ip and url-lists: the lists themselves ---

IP = "198.41.0.4"
DROP = '{"cidr":"198.41.0.0/24","sblid":"SBL9","rir":"arin"}\n{"type":"metadata"}\n'
CLEAN = {"spamhaus-drop": '{"cidr":"198.42.0.0/24","sblid":"SBL8","rir":"arin"}\n{"type":"metadata"}\n', "feodo": "# DstIP\n10.1.1.1\n", "tor-exits": "10.1.1.2\n",
         "blocklist-de": '{"attacks":0,"reports":0}', "ipsum": "# IPsum\n198.41.0.40\t5\n1198.41.0.4\t7\n"}
ATTACKED = '{"attacks":"1200","reports":"4"}'
NONE_OF_4 = f"{IP} is not reported as malicious: none of the 4 threat lists read holds it."


@pytest.mark.parametrize(("question", "change", "verdict", "confidence", "flagging", "answer"), [
    (f"Is {IP} malicious?", {}, "not_listed", 0.97, 0, f"No, {NONE_OF_4}"),
    (f"Is {IP} safe?", {}, "not_listed", 0.97, 0, NONE_OF_4),
    (f"What is the reputation of {IP}?", {}, "not_listed", 0.97, 0, NONE_OF_4),
    (f"Is {IP} malicious?", {"spamhaus-drop": DROP}, "listed", 0.85, 1, f"Yes, {IP} is reported as malicious: it is listed by Spamhaus DROP (inside 198.41.0.0/24, SBL9)."),
    (f"Is {IP} malicious?", {"feodo": f"{IP}\r\n"}, "listed", 0.85, 1, f"Yes, {IP} is reported as malicious: it is listed by Feodo Tracker (a botnet control server)."),
    (f"Is {IP} malicious?", {"blocklist-de": '{"attacks":"1","reports":"1"}'}, "listed", 0.85, 1,
     f"Yes, {IP} is reported as malicious: it is listed by blocklist.de (1 attack reported in the last 24 hours)."),
    (f"Is {IP} malicious?", {"blocklist-de": ATTACKED, "ipsum": f"#\n{IP}\t3\n", "tor-exits": IP}, "listed", 0.97, 2,
     f"Yes, {IP} is reported as malicious: it is listed by blocklist.de (1,200 attacks reported in the last 24 hours) and IPsum (on 3 of the public blocklists it "
     "merges). It is also a Tor exit node."),
    (f"Is {IP} malicious?", {"tor-exits": f"1.1.1.1\n{IP}"}, "tor_exit", 0.97, 0, f"No, {NONE_OF_4} It is a Tor exit node, an address that many anonymous users share."),
    (f"Is {IP} malicious?", {"feodo": None}, "not_listed", 0.5, 0, f"No, {IP} is not reported as malicious: none of the 3 threat lists read holds it."),
    (f"Is {IP} malicious?", {"feodo": None, "spamhaus-drop": DROP}, "listed", 0.85, 1,
     f"Yes, {IP} is reported as malicious: it is listed by Spamhaus DROP (inside 198.41.0.0/24, SBL9).")])
def test_threat_ip_sentence(question, change, verdict, confidence, flagging, answer):
    body = ask("threat-ip", question, Typed(CLEAN | change))
    assert (body["answer"], body["verdict"], body["confidence"], body["lists_flagging"]) == (answer, verdict, confidence, flagging)
    assert body["malicious"] is (flagging > 0) and body["tor_exit"] is ("Tor exit" in answer)
    assert ("Not read: abuse.ch Feodo Tracker botnet servers did not answer." in body["limits"]) is ("feodo" in change and change["feodo"] is None)


def test_threat_ip_gives_no_verdict_when_no_threat_list_answers():
    body = ask("threat-ip", f"Is {IP} malicious?", Typed({"tor-exits": IP}))
    assert body["verdict"] == "source_unavailable" and "malicious" not in body


def test_threat_ip_asks_only_lists_that_hold_the_kind_of_address():
    client = Typed({"spamhaus-drop-v6": '{"cidr":"2a14:c380:12::/48","sblid":"SBL1","rir":"ripencc"}', "blocklist-de": '{"attacks":0,"reports":0}'})
    body = ask("threat-ip", {"indicator": "2A14:C380:12::5"}, client)
    assert sorted(client.asked) == ["blocklist-de", "spamhaus-drop-v6"] and body["lists_flagging"] == 1 and body["indicator"] == "2a14:c380:12::5"
    assert body["limits"][0] == "Feodo Tracker, IPsum and the Tor exit list hold IPv4 addresses only and were not asked."


@pytest.mark.parametrize(("text", "verdict"), [("Is 10.0.0.7 malicious?", "not_public"), ("Is 999.1.1.1 malicious?", "insufficient_input"),
                                               ("CVE-2021-44228", "insufficient_input"), ("anything?", "insufficient_input")])
def test_threat_ip_without_a_public_address(text, verdict):
    client = Typed(CLEAN)
    body = ask("threat-ip", text, client)
    assert body["verdict"] == verdict and client.asked == []
    assert body.get("malicious") is (False if verdict == "not_public" else None)   # asked about a threat, a private address is told as no internet host


@pytest.mark.parametrize(("body", "line", "held"), [(b"a.example\nb.example\n", b"b.example", True), (b"xa.example\n", b"a.example", False),
                                                    (b"a.example.org\n", b"a.example", False),
                                                    (b"xa.example\na.example", b"a.example", True), (b"a.example\r\n", b"a.example", True), (b"", b"a.example", False)])
def test_a_list_holds_whole_lines_only(body, line, held):
    assert senarai.has_line(body, line) is held


HOST = "shop.firm.example"
IANA = json.dumps({"services": [[["example"], ["http://plain.test/", "https://rdap.test/"]], [["uk"], ["https://uk.test/"]]]})


def names(**change):
    return CLEAN | {"phishing-domains-1": "x.example\n", "phishing-domains-2": "y.example\n", "phishing-links": "http://z.example/p\n",
                    "cloudflare-filter": '{"Status":0,"Answer":[{"data":"93.184.215.14"}]}',
                    "doh-cloudflare": '{"Status":0,"Answer":[{"name":"x","type":1,"TTL":60,"data":"93.184.215.14"}]}', "rdap-bootstrap": IANA} | change


def born(day):
    return {"https://rdap.test/domain/firm.example": (200, {"events": [{"eventAction": "last changed", "eventDate": "2026-12-01T00:00:00Z"},
                                                                       {"eventAction": "registration", "eventDate": f"{day}T00:00:00Z"}]})}


OLD = born("2015-03-04")
BLOCK = {"cloudflare-filter": '{"Status":0,"Answer":[{"data":"0.0.0.0"}]}'}
SEEN = {"feodo": "93.184.215.14\n"}
LOOKS = f"https://{HOST}/a looks safe. Verdict: Safe, 0 detections; none of the 6 phishing and malware lists read flags it."
FLAGGED = f"No, https://{HOST}/a is not safe. Verdict: Suspicious, 1 detection on 6 lists"
CENSORED = {"cloudflare-filter": '{"Status":3,"Comment":["EDE(16): Censored"]}'}
LISTED = {"phishing-domains-2": f"a.example\n{HOST}\n"}


@pytest.mark.parametrize(("question", "change", "filters", "registry", "verdict", "confidence", "count", "answer"), [
    (f"Is https://{HOST}/a safe?", {}, (), OLD, "Safe", 0.97, 0, f"Yes, {LOOKS}"),
    (f"Is https://{HOST}/a dangerous?", {}, (), {}, "Safe", 0.97, 0, LOOKS),
    (f"Is https://{HOST}/a safe?", BLOCK, (), OLD, "Suspicious", 0.85, 1, f"{FLAGGED} (Cloudflare 1.1.1.2 (blocked as malware))."),
    (f"Is https://{HOST}/a safe?", CENSORED, (), OLD, "Suspicious", 0.85, 1, f"{FLAGGED} (Cloudflare 1.1.1.2 (blocked as malware))."),
    (f"Is https://{HOST}/a safe?", {}, (17,), OLD, "Suspicious", 0.85, 1, f"{FLAGGED} (Quad9 (blocked as a threat))."),
    (f"Is https://{HOST}/a safe?", {}, (0,), OLD, "Safe", 0.97, 0, f"Yes, {LOOKS}"),
    (f"Is https://{HOST}/a safe?", LISTED, (), OLD, "Malicious", 0.85, 1, f"{FLAGGED} (Phishing.Database (an active phishing domain)).".replace("Suspicious", "Malicious")),
    (f"Is https://{HOST}/a safe?", BLOCK, (17,), OLD, "Malicious", 0.97, 2,
     f"No, https://{HOST}/a is not safe. Verdict: Malicious, 2 detections on 6 lists (Cloudflare 1.1.1.2 (blocked as malware) and Quad9 (blocked as a threat))."),
    (f"Is https://{HOST}/a safe?", SEEN, (), OLD, "Suspicious", 0.85, 1,
     f"{FLAGGED} (Feodo Tracker (a botnet control server))."),
    (f"Is https://{HOST}/a safe?", {}, (), born("2026-11-27"), "Suspicious", 0.7, 0,
     f"Be careful with {HOST}: 0 of 6 lists flag it, but firm.example was registered on 27 November 2026, 29 days ago, and new domains are often used for phishing."),
    (f"Is https://{HOST}/a safe?", {}, (), born("2026-11-26"), "Safe", 0.97, 0,
     f"Yes, {LOOKS}"),
    (f"Is https://{HOST}/a safe?", {"doh-cloudflare": '{"Status":3}'}, (), {}, "Unknown", 0.97, 0, f"Unknown: {HOST} does not exist in DNS, and 0 of 4 lists flag it."),
    (f"Is https://{HOST}/a safe?", {}, None, OLD, "Safe", 0.5, 0, f"Yes, {LOOKS}".replace("6 phishing", "5 phishing"))])
def test_url_lists_sentence(question, change, filters, registry, verdict, confidence, count, answer):
    body = ask("url-lists", question, Typed(names(**change), filters, registry))
    assert (body["answer"], body["verdict"], body["confidence"], body["detections"]) == (answer, verdict, confidence, count)
    assert body["safe"] is {"Safe": True, "Unknown": None}.get(verdict, False)
    assert ("The registry gave no registration date, so the age of the domain is not known." in body["limits"]) is (not registry)


def test_the_link_is_never_opened():
    client = Typed(names(), registry=OLD)
    ask("url-lists", f"Is https://{HOST}/a safe?", client)
    assert not [entry for entry in client.asked if HOST in entry]


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://10.0.0.5/x", "http://router.local/", "http://localhost/", "192.168.1.1", "http://[::1]/"])
def test_url_lists_refuses_inside_addresses(url):
    client = Typed(names())
    assert ask("url-lists", {"url": url}, client)["verdict"] == "refused" and client.asked == []


def test_registration_is_read_at_the_registered_name():
    table = {"https://uk.test/domain/firm.co.uk": (200, {"events": [{"eventAction": "registration", "eventDate": "2001-02-03"}]})}
    found = asyncio.run(rdap.registered(Typed({"rdap-bootstrap": IANA}, registry=table), "www.firm.co.uk"))
    assert found[:2] == ("firm.co.uk", dt.date(2001, 2, 3)) and found[2]["url"].startswith("https://uk.test/")
    for host in ("www.firm.co.uk", "a.nosuchend"):
        with pytest.raises(SourceDown):
            asyncio.run(rdap.registered(Typed({"rdap-bootstrap": IANA}), host))


# --- endpoint-health ---

def good(status=200, ms=100, body=b'{"a":1,"b":2}', **more):
    return {"url": "https://api.firm.example/", "status": status, "ms": ms, "redirects": 0, "type": "application/json", "bytes": len(body), "json": shape(body), "whole": True,
            "read_at": STAMP} | more


Q, WEB = "Is https://api.firm.example/ up?", b"<html>"
LOST = {"error": "timeout", "read_at": STAMP}


@pytest.mark.parametrize(("question", "tries", "verdict", "up", "healthy", "answer"), [
    (Q, [good(ms=90), good(ms=100), good(ms=900)], "healthy", True, True, "Yes, https://api.firm.example/ is up and returned HTTP 200 with valid JSON."),
    ("Is https://api.firm.example/ down?", [good(body=WEB)], "healthy", True, True, "https://api.firm.example/ is up and returned HTTP 200."),
    ("What is the status of https://api.firm.example/", [good(body=b"[1]")], "healthy", True, True, "https://api.firm.example/ is up and returned HTTP 200 with valid JSON."),
    (Q, [good(399, body=WEB)], "healthy", True, True, "Yes, https://api.firm.example/ is up and returned HTTP 399."),
    (Q, [good(404, body=WEB)], "up", True, False, "No, https://api.firm.example/ returned HTTP 404 Not Found; the server itself is up."),
    (Q, [good(499, body=WEB)], "up", True, False, "No, https://api.firm.example/ returned HTTP 499; the server itself is up."),
    (Q, [good(500, body=WEB)], "unhealthy", False, False, "No, https://api.firm.example/ is not healthy: it returned HTTP 500 Internal Server Error."),
    (Q, [good(503), LOST], "unhealthy", False, False, "No, https://api.firm.example/ is not healthy: it returned HTTP 503 Service Unavailable."),
    (Q, [good(), LOST, good()], "up", True, False,
     "https://api.firm.example/ is unstable: 2 of 3 tries were answered (HTTP 200) and in the others it did not answer in time."),
    (Q, [LOST], "down", False, False, "No, https://api.firm.example/ is down: it did not answer in time in 3 of 3 tries."),
    (Q, [{"error": "tls"}], "down", False, False, "No, https://api.firm.example/ is down: its TLS certificate or handshake failed in 3 of 3 tries."),
    (Q, [{"error": "connection"}], "down", False, False, "No, https://api.firm.example/ is down: the connection failed in 3 of 3 tries."),
    ("Does https://api.firm.example/ return a 404?", [good()], "healthy", True, True, "No, https://api.firm.example/ returned HTTP 200, not 404."),
    ("Does https://api.firm.example/ return status 404?", [good(404, body=WEB)], "up", True, False, "Yes, https://api.firm.example/ returned HTTP 404 Not Found."),
    ("Does https://api.firm.example/ respond in under 100 ms?", [good(body=WEB)], "healthy", True, True,
     "Yes, https://api.firm.example/ is up and returned HTTP 200 in 100 ms."),
    ("Does https://api.firm.example/ respond in under 99 ms?", [good()], "healthy", True, True, "No, https://api.firm.example/ answered HTTP 200 in 100 ms, not under 99 ms."),
    ("How fast does https://api.firm.example/ respond?", [good(body=WEB)], "healthy", True, True, "https://api.firm.example/ is up and returned HTTP 200 in 100 ms."),
    ("Does https://api.firm.example/ return a 200?", [good()], "healthy", True, True, "Yes, https://api.firm.example/ returned HTTP 200 with valid JSON."),
    ("Does https://api.firm.example/ respond within 1 second?", [good(ms=1000, body=WEB)], "healthy", True, True,
     "Yes, https://api.firm.example/ is up and returned HTTP 200 in 1,000 ms."),
    ("Does https://api.firm.example/ return JSON?", [good(body=WEB)], "healthy", True, True,
     "No, https://api.firm.example/ returned HTTP 200, but the body is not JSON.")])
def test_endpoint_health_sentence(question, tries, verdict, up, healthy, answer):
    body = ask("endpoint-health", question, Typed(tries=tries))
    assert (body["answer"], body["verdict"], body["up"], body["healthy"], body["confidence"]) == (answer, verdict, up, healthy, 0.85)
    assert body["locations"] == 1 and any("one location" in line for line in body["limits"])


def test_a_long_address_is_named_by_its_host():
    long = "https://api.firm.example/" + "x" * 76
    named = {n: ask("endpoint-health", f"Is {long[:n]} up?", Typed(tries=[good(body=WEB)]))["answer"] for n in (100, 101)}
    assert named == {100: f"Yes, {long[:100]} is up and returned HTTP 200.", 101: "Yes, api.firm.example is up and returned HTTP 200."}


def test_endpoint_health_says_what_it_did_not_measure():
    past = ask("endpoint-health", "What was the uptime of https://api.firm.example/ over the last 30 days?", Typed(tries=[good()]))
    assert past["confidence"] == 0.5 and past["limits"][0] == "This is one measurement now, not a record of past uptime."
    moved = ask("endpoint-health", Q, Typed(tries=[good(redirects=2, url="https://www.firm.example/x", whole=False, json=None)]))
    assert moved["limits"][:2] == ["2 redirects led to www.firm.example.", "The body is larger than 1 MB; reading stopped there and its JSON was not checked."]
    assert moved["json_valid"] is None and moved["final_url"] == "https://www.firm.example/x"


def test_endpoint_health_name_without_an_address_is_down():
    body = ask("endpoint-health", Q, Typed(tries=[good()], addresses=()))
    assert (body["answer"], body["up"]) == ("No, https://api.firm.example/ is down: its name does not resolve in DNS.", False)


@pytest.mark.parametrize("address", ["10.0.0.1", "169.254.169.254", "127.0.0.1", "::1"])
def test_endpoint_health_never_connects_inside(address):
    for question, client in ((Q, Typed(tries=[good()], addresses=("93.184.215.14", address))),
                             (f"Is http://{f'[{address}]' if ':' in address else address}/ up?", Typed(tries=[good()]))):
        body = ask("endpoint-health", question, client)
        assert body["verdict"] == "refused" and client.asked == [] and "up" not in body


@pytest.mark.parametrize("url", ["http://firm.example:22/", "https://firm.example:8443/x", "http://localhost/", "http://db.internal/"])
def test_endpoint_health_refuses_other_ports_and_inside_names(url):
    client = Typed(tries=[good()])
    assert ask("endpoint-health", f"Is {url} up?", client)["verdict"] == "refused" and client.asked == []


class Web(Client):
    """The real `_probe`, on a transport that opens no socket."""

    def __init__(self, handle, monkeypatch):
        super().__init__()
        real, transport = pagar.guarded_get, httpx.MockTransport(handle)
        monkeypatch.setattr(pagar, "guarded_get", lambda url, resolver, cut: real(url, resolver=resolver, transport=transport, cut=cut))

    async def _resolve(self, host, port):
        return ["10.0.0.9"] if host == "inside.example" else ["93.184.215.14"]


def test_probe_reads_status_time_and_shape(monkeypatch):
    size, failures = 1048576, {"/slow": httpx.ReadTimeout("x"), "/cert": httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED]"), "/shut": httpx.ConnectError("refused")}
    moves, pages = {"/go": "/", "/in": "http://inside.example/"}, {"/": b'{"ok":true}', "/big": b"1" * (size + 1), "/full": b" " * (size - 1) + b"1"}

    def handle(request):
        path = request.url.path
        if path in failures:
            raise failures[path]
        return httpx.Response(302, headers={"location": moves[path]}) if path in moves else httpx.Response(200, stream=httpx.ByteStream(pages[path]))
    client = Web(handle, monkeypatch)

    def probe(path):
        return asyncio.run(client._probe(f"https://a.example{path}"))
    one = probe("/go")
    assert (one["status"], one["redirects"], one["json"], one["whole"], one["bytes"]) == (200, 1, {"kind": "object", "keys": ["ok"]}, True, 11)
    assert (probe("/big")["whole"], probe("/big")["json"], probe("/full")["whole"], probe("/full")["json"]) == (False, None, True, {"kind": "value"})
    assert [probe(path)["error"] for path in ("/slow", "/cert", "/shut")] == ["timeout", "tls", "connection"]
    with pytest.raises(pagar.Blocked):
        probe("/in")


def test_probe_stops_after_the_time_allowed():
    client = Typed(tries=[good()])
    assert len(asyncio.run(client.probe("https://a.example/", 3, 7, 0))) == 3
    assert len(asyncio.run(client.probe("https://b.example/", 3, 0, 0))) == 1


# --- travel-disruption ---

def faa(*parts):
    return "<AIRPORT_STATUS_INFORMATION><Update_Time>now</Update_Time>" + "".join(parts) + "</AIRPORT_STATUS_INFORMATION>"


# As the FAA published them on 24, 19 and 16 December 2026 (Internet Archive copies of the same address), notices shortened; SHUT is made up.
STOP = "<Program><ARPT>JFK</ARPT><Reason>wind</Reason><End_Time>4:00 pm EST</End_Time></Program>"
HELD = "<Ground_Delay><ARPT>JFK</ARPT><Reason>wind</Reason><Avg>1 hour and 33 minutes</Avg><Max>4 hours and 3 minutes</Max></Ground_Delay>"
LATE = ('<Delay><ARPT>FLL</ARPT><Reason>TM Initiatives:MIT:VOL</Reason><Arrival_Departure Type="Departure"><Min>16 minutes</Min><Max>30 minutes</Max>'
        "<Trend>Increasing</Trend></Arrival_Departure></Delay>")
JETS = "<Airport><ARPT>SAN</ARPT><Reason>!SAN 10/004 SAN AD AP CLSD TO NON SKED TRANSIENT GA ACFT</Reason><Start>Oct 01</Start><Reopen>Jan 01 at 08:00 UTC.</Reopen></Airport>"
SHUT = "<Airport><ARPT>SAN</ARPT><Reason>!SAN 12/001 SAN AD AP CLSD 2612260000-2612270800</Reason><Reopen>Dec 27 at 08:00 UTC.</Reopen></Airport>"


@pytest.mark.parametrize(("question", "parts", "disrupted", "minutes", "reason", "answer"), [
    ("Is JFK disrupted?", (STOP, HELD), True, 93, "wind", "Yes, New York JFK is disrupted: a ground stop until 4:00 pm EST (wind) and a ground delay program averaging "
     "1 hour and 33 minutes, at most 4 hours and 3 minutes (wind)."),
    ("Are flights at JFK on time?", (STOP,), True, None, "wind", "New York JFK is disrupted: a ground stop until 4:00 pm EST (wind)."),
    ("Are there delays at Fort Lauderdale?", (LATE,), True, 30, "spacing between aircraft, traffic volume", "Yes, Fort Lauderdale (FLL) is disrupted: departure delays of "
     "16 minutes to 30 minutes, increasing (spacing between aircraft, traffic volume)."),
    ("Are there delays from FLL to SEA?", (LATE,), True, 30, "spacing between aircraft, traffic volume", "Yes, Fort Lauderdale (FLL) is disrupted: departure delays of "
     "16 minutes to 30 minutes, increasing (spacing between aircraft, traffic volume). No disruption is reported for Seattle-Tacoma (SEA)."),
    ("Any delays at SEA?", (STOP, LATE), False, None, None, "No, the FAA reports no ground stop, delay or closure at Seattle-Tacoma (SEA)."),
    ("Is San Diego airport closed?", (JETS,), False, None, None, "No, the FAA reports no ground stop, delay or closure at San Diego (SAN)."),
    ("Is San Diego airport closed?", (SHUT,), True, None, None, "Yes, San Diego (SAN) is disrupted: closed until Dec 27 at 08:00 UTC."),
    ("Any delays at TEB?", (LATE.replace("FLL", "TEB"),), True, 30, "spacing between aircraft, traffic volume", "Yes, TEB is disrupted: departure delays of 16 minutes to "
     "30 minutes, increasing (spacing between aircraft, traffic volume).")])
def test_airports_sentence(question, parts, disrupted, minutes, reason, answer):
    body = ask("travel-disruption", question, Typed({"faa-status": faa(*parts)}))
    assert (body["answer"], body["disrupted"], body["delay_minutes"], body["reason"]) == (answer, disrupted, minutes, reason)
    assert body["verdict"] == ("disrupted" if disrupted else "normal") and body["confidence"] == 0.85
    assert any("some aircraft only" in line for line in body["limits"]) is (JETS in parts)


def tube(**statuses):
    return json.dumps([{"id": key.replace("_", "-"), "name": key, "modeName": "dlr" if key == "dlr" else "tube",
                        "lineStatuses": [dict(zip(("statusSeverity", "statusSeverityDescription", "reason"), item, strict=False)) for item in held]}
                       for key, held in statuses.items()])


GOOD, NIGHT = (10, "Good Service"), (20, "Service Closed")
SLOW = (9, "Minor Delays", "Victoria Line: Minor delays while we fix a signal at Brixton. GOOD SERVICE elsewhere.")


@pytest.mark.parametrize(("question", "held", "disrupted", "confidence", "status", "answer"), [
    ("Is the Victoria line disrupted?", {"victoria": [GOOD]}, False, 0.85, "good service", "No, the Victoria line has a good service."),
    ("Is the Victoria line running?", {"victoria": [GOOD]}, False, 0.85, "good service", "The Victoria line has a good service."),
    ("Is the Victoria line disrupted?", {"victoria": [NIGHT]}, False, 0.85, "closed outside its operating hours",
     "No, the Victoria line is closed outside its operating hours."),
    ("Is the Victoria line disrupted?", {"victoria": [SLOW]}, True, 0.85, "minor delays",
     "Yes, the Victoria line is disrupted (minor delays): Minor delays while we fix a signal at Brixton."),
    ("Is the Victoria line disrupted?", {"victoria": [SLOW, (6, "Severe Delays")]}, True, 0.85, "severe delays, minor delays",
     "Yes, the Victoria line is disrupted (severe delays, minor delays): Minor delays while we fix a signal at Brixton."),
    ("Will the DLR run tomorrow?", {"dlr": [GOOD]}, False, 0.5, "good service", "No, the DLR has a good service."),
    ("Is there disruption on the tube?", {"victoria": [GOOD], "central": [(5, "Part Closure")], "circle": [NIGHT]}, True, 0.85, "part closure",
     "Yes, the Central line is disrupted (part closure). No disruption is reported for the Victoria line and the Circle line."),
    ("Is there disruption on the tube?", {key: [GOOD] for key in ("victoria", "central", "circle", "district", "jubilee")}, False, 0.85, "good service",
     "No, all 5 lines have a good service or are closed for the night."),
    ("Is there disruption on the tube?", {key: [(6, "Severe Delays")] for key in ("victoria", "central", "circle", "district", "jubilee")} | {"northern": [GOOD]}, True, 0.85,
     "severe delays", "Yes, 5 of 6 lines are disrupted: Victoria (severe delays); Central (severe delays); Circle (severe delays); District (severe delays); "
     "Jubilee (severe delays).")])
def test_lines_sentence(question, held, disrupted, confidence, status, answer):
    body = ask("travel-disruption", question, Typed({"tfl-status": tube(**held)}))
    assert (body["answer"], body["disrupted"], body["confidence"], body["status"]) == (answer, disrupted, confidence, status)
    assert body["limits"][-1] == "Powered by TfL Open Data."


def test_a_flight_number_is_not_answered_as_if_it_were_checked():
    client = Typed({"faa-status": faa()})
    alone = ask("travel-disruption", {"route_or_flight": "BA 117"}, client)
    assert (alone["verdict"], alone["disrupted"], alone["confidence"], alone["route_or_flight"], client.asked) == ("not_available", None, 0, "BA117", [])
    route = ask("travel-disruption", "Is UA 123 from SFO to ORD delayed?", client)
    assert route["confidence"] == 0.5 and route["limits"][0] == "Flight UA123 itself was not checked: neither source publishes single flights."


@pytest.mark.parametrize(("text", "codes"), [("from JFK to LAX", ["JFK", "LAX"]), ("New York (JFK)", ["JFK"]), ("New York JFK", ["JFK"]),
                                             ("flights to New York", ["JFK", "LGA"]),
                                             ("Dallas Love Field", ["DAL"]), ("Chicago Midway", ["MDW"]), ("jfk", []), ("the Miami beach", ["MIA"])])
def test_airports_in_a_question(text, codes):
    assert sorted(perjalanan.airports_in(text)) == codes


@pytest.mark.parametrize(("text", "lines"), [("the Central and Victoria lines", ["central", "victoria"]), ("central station", []), ("Victoria coach station", []),
                                             ("Hammersmith & City", ["hammersmith-city"]), ("Bakerloo", ["bakerloo"]), ("the Elizabeth line", ["elizabeth"])])
def test_lines_in_a_question(text, lines):
    assert perjalanan.lines_in(text) == lines


@pytest.mark.parametrize(("text", "flight"), [("BA117", "BA117"), ("flight U2 8001", "U28001"), ("an A320 aircraft", None), ("a B747", None), ("Terminal 5", None)])
def test_flight_numbers(text, flight):
    assert perjalanan.flight_in(text) == flight


@pytest.mark.parametrize(("text", "minutes"), [("2 hours and 1 minute", 121), ("45 minutes", 45), ("1 hour", 60), ("", None), (None, None)])
def test_minutes(text, minutes):
    assert perjalanan.minutes_of(text) == minutes


# --- tvl ---

def row(name, tvl, parent=None, category="Lending", **chains):
    return {"name": name, "slug": name.lower().replace(" ", "-"), "tvl": tvl, "chainTvls": chains, "category": category, "parentProtocol": parent and f"parent#{parent}"}


LLAMA = {"defillama-protocols": json.dumps([
    row("Aave V3", 9e9, "aave", Ethereum=8e9, Arbitrum=1e9, **{"Arbitrum-borrowed": 5e8, "borrowed": 7e9, "staking": 1e8}),
    row("Aave V2", 1e9, "aave", Ethereum=9e8, Arbitrum=1e8),
    row("Lone Vault", 2_500_000, Ethereum=2_500_000), row("Tiny Pot", 99_999), row("Even Pot", 100_000), row("Bourse", 5e10, category="CEX"), row("Base", 3e6)]),
         "defillama-chains": json.dumps([{"name": "Ethereum", "tvl": 3e10}, {"name": "Arbitrum", "tvl": 1.5e12}, {"name": "Base", "tvl": 4e9}, {"name": "BSC", "tvl": 1e6}])}


@pytest.mark.parametrize(("params", "value", "total", "part", "answer"), [
    ("What is the TVL of Aave?", 1e10, 1e10, None, "The current total value locked in Aave is $10.00 billion."),
    ({"protocol": "aave v2"}, 1e9, 1e9, None, "The current total value locked in Aave V2 is $1.00 billion."),
    ("What is the TVL of Aave on Arbitrum?", 1.1e9, 1e10, 1.1e9, "The current total value locked in Aave on Arbitrum is $1.10 billion."),
    ({"protocol": "Aave", "question": "How much is locked on Arbitrum?"}, 1.1e9, 1e10, 1.1e9,
     "The current total value locked in Aave on Arbitrum is $1.10 billion."),
    ("TVL of Lone Vault?", 2.5e6, 2.5e6, None, "The current total value locked in Lone Vault is $2.50 million."),
    ("TVL of Lone Vault and Aave V2?", 2.5e6, 2.5e6, None, "The current total value locked in Lone Vault is $2.50 million; in Aave V2 it is $1.00 billion."),
    ("TVL of Even Pot?", 1e5, 1e5, None, "The current total value locked in Even Pot is $100,000."),
    ({"protocol": "Tiny Pot"}, 99_999, 99_999, None, "The current total value locked in Tiny Pot is $99,999."),
    ("TVL of Arbitrum?", 1.5e12, 1.5e12, None, "The current total value locked in Arbitrum is $1.50 trillion."),
    ("TVL of Base?", 4e9, 4e9, None, "The current total value locked in Base is $4.00 billion."),
    ("TVL of BNB Chain?", 1e6, 1e6, None, "The current total value locked in BSC is $1.00 million."),
    ("Total DeFi TVL?", 1.534001e12, 1.534001e12, None, "The current total value locked in DeFi across all chains is $1.53 trillion.")])
def test_tvl_sentence(params, value, total, part, answer):
    body = ask("tvl", params, Typed(LLAMA))
    assert (body["answer"], body["value"], body["tvl_usd"], body["chain_tvl_usd"], body["confidence"]) == (answer, value, total, part, 0.85)


def test_tvl_says_when_it_has_no_figure():
    absent = ask("tvl", "What is the TVL of Lone Vault on Arbitrum?", Typed(LLAMA))
    assert absent["answer"] == ("DefiLlama lists no value of Lone Vault on Arbitrum. On all its chains Lone Vault has $2.50 million in total value locked.")
    assert (absent["chain_tvl_usd"], absent["confidence"]) == (None, 0.5)
    assert ask("tvl", "What is the TVL of Tiny Pot?", Typed(LLAMA))["verdict"] == "insufficient_input"   # in a question, a name this small may be a word
    assert ask("tvl", {"protocol": "Nothing Here"}, Typed(LLAMA))["verdict"] == "not_found"
    assert "keeps its customers' coins" in " ".join(ask("tvl", {"protocol": "Bourse"}, Typed(LLAMA))["limits"])


def test_value_beside_the_tvl_is_not_added():
    assert llama.locked(row("x", 1, Ethereum=2, borrowed=3, **{"Ethereum-staking": 4, "Ethereum-pool2": 5, "treasury": 6})) == {"Ethereum": 2}


# --- tx-receipt ---

TX, HEAD = "0x" + "a1" * 32, 1000
GIVER, TAKER, OTHER, COIN = ("0x" + pair * 20 for pair in ("11", "22", "33", "44"))


class Chain(Client):
    """One chain that knows one transaction. `chains` = where it exists."""

    def __init__(self, status="0x1", value=0, transfers=(), chains=("ethereum",), pending=False, created=None, down=(), l1=None):
        super().__init__()
        self.sent = {"from": GIVER, "to": None if created else TAKER, "value": hex(value), "gasPrice": "0x1", "blockNumber": None if pending else hex(HEAD - 9)}
        self.receipt = {"gasUsed": hex(21000), "effectiveGasPrice": hex(10**9), "contractAddress": created,
                        "logs": [{"address": COIN, "data": f"0x{amount:064x}", "topics": ["0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef",
                                                                                      *("0x" + side[2:].rjust(64, "0") for side in sides)]} for *sides, amount in transfers]}
        self.receipt |= ({"status": status} if status else {}) | ({"l1Fee": hex(l1)} if l1 else {})
        self.chains, self.down = chains, down

    async def rpc(self, chain, method, params, mark=None):
        if chain in self.down:
            raise SourceDown(f"{chain} did not answer")
        reading = Reading(chain, chain, f"https://{chain}.test", b"", STAMP)
        if method == "eth_blockNumber":
            return hex(HEAD), reading
        if method == "eth_call":
            text = f"{32:064x}{4:064x}" + b"COIN".hex().ljust(64, "0")
            return "0x" + {"0x313ce567": f"{2:064x}", "0x95d89b41": text}.get(params[0]["data"], f"{10**6:064x}"), reading
        if chain not in self.chains:
            return None, reading
        return {"eth_getTransactionByHash": self.sent, "eth_getTransactionReceipt": self.receipt, "eth_getBlockByNumber": {"timestamp": hex(1798243200)}}[method], reading


PLACE = "Ethereum block 991 on 26 December 2026"
SHORT = {name: f"{address[:6]}…{address[-4:]}" for name, address in (("giver", GIVER), ("taker", TAKER))}
PAID = f"5 COIN from {SHORT['giver']} to {SHORT['taker']}"
MOVE = [(GIVER, TAKER, 500)]
DONE = f"onfirmed: transaction 0xa1a1…a1a1 is in {PLACE} at 00:00 UTC, with 10 confirmations; "


@pytest.mark.parametrize(("question", "client", "status", "matches", "answer"), [
    (f"Status of {TX} on Ethereum", Chain(value=10**18), "confirmed", None, f"C{DONE}it moved 1 ETH from {SHORT['giver']} to {SHORT['taker']}."),
    (f"Was {TX} successful?", Chain(transfers=MOVE), "confirmed", None, f"Yes, c{DONE}it moved {PAID}."),
    (f"Did {TX} fail?", Chain(transfers=MOVE), "confirmed", None, f"C{DONE}it moved {PAID}."),
    (f"Status of {TX}", Chain(), "confirmed", None, f"C{DONE}{SHORT['giver']} called {SHORT['taker']} and no coin or token moved."),
    (f"Status of {TX}", Chain(created=OTHER), "confirmed", None, f"C{DONE}it created contract 0x3333…3333."),
    (f"Status of {TX}", Chain(transfers=MOVE * 3), "confirmed", None, f"C{DONE}it moved {PAID} and {PAID} and 1 more."),
    (f"Was {TX} successful?", Chain("0x0", value=10**18), "reverted", None,
     f"No, it reverted: transaction 0xa1a1…a1a1 failed in {PLACE} at 00:00 UTC, so nothing was transferred; only the fee was paid."),
    (f"Status of {TX}", Chain("0x0"), "reverted", None,
     f"Reverted: transaction 0xa1a1…a1a1 failed in {PLACE} at 00:00 UTC, so nothing was transferred; only the fee was paid."),
    (f"Status of {TX}", Chain(pending=True), "pending", None, "Pending: transaction 0xa1a1…a1a1 is known on Ethereum but not in a block yet."),
    (f"Was {TX} successful?", Chain(pending=True), "pending", None, "No, it is pending: transaction 0xa1a1…a1a1 is known on Ethereum but not in a block yet."),
    (f"Did {GIVER} send 5 COIN to {TAKER} in {TX}?", Chain(transfers=MOVE), "confirmed", True, f"Yes, the transfer is confirmed: {PAID}, in {PLACE}, with 10 confirmations."),
    (f"Did 5 COIN go from {GIVER} in {TX}?", Chain(transfers=MOVE), "confirmed", True, f"Yes, the transfer is confirmed: {PAID}, in {PLACE}, with 10 confirmations."),
    *((claim.format(tx=TX), Chain(transfers=MOVE), "confirmed", False,
       f"No, the {part} is wrong: transaction 0xa1a1…a1a1 moved 5 COIN from {GIVER} to {TAKER}, in {PLACE}.")
      for claim, part in (("Did 6 COIN move in {tx}?", "amount"), ("Did 5 ETH move in {tx}?", "amount"), (f"Did {OTHER} send it in {{tx}}?", "sender"),
                          (f"Was {{tx}} paid to {OTHER}?", "receiver"), (f"Is {OTHER} part of {{tx}}?", "address"), (f"Was {{tx}} sent to {GIVER}?", "receiver")))])
def test_tx_receipt_sentence(question, client, status, matches, answer):
    body = ask("tx-receipt", question, client)
    assert (body["answer"], body["status"], body["verdict"], body["matches_claim"]) == (answer, status, status, matches)
    assert body["confidence"] == 0.85 and body["block_number"] == (None if status == "pending" else 991)


def test_tx_receipt_fee_and_old_receipts():
    assert ask("tx-receipt", f"Fee of {TX}", Chain())["fee_native"] == 0.000021
    assert ask("tx-receipt", f"Fee of {TX}", Chain(chains=("base",), l1=10**12))["fee_native"] == 0.000022
    old = ask("tx-receipt", f"Status of {TX}", Chain(status=None))
    assert old["status"] == "confirmed" and old["limits"][0].startswith("Receipts from before October 2017 carry no status bit")
    assert not any("2017" in line for line in ask("tx-receipt", f"Status of {TX}", Chain())["limits"])


@pytest.mark.parametrize(("question", "client", "confidence", "answer"), [
    (f"Status of {TX} on Base", Chain(), 0.85, "Not found: transaction 0xa1a1…a1a1 does not exist on Base."),
    (f"Did {TX} confirm?", Chain(chains=()), 0.85, "No, transaction 0xa1a1…a1a1 does not exist on Ethereum, Polygon, Base, Arbitrum."),
    (f"Status of {TX}", Chain(chains=(), down=("base",)), 0.5, "Not found: transaction 0xa1a1…a1a1 does not exist on Ethereum, Polygon, Arbitrum.")])
def test_a_hash_no_chain_knows(question, client, confidence, answer):
    body = ask("tx-receipt", question, client)
    assert (body["answer"], body["verdict"], body["confidence"], body["block_number"]) == (answer, "not_found", confidence, None)


def test_chains_that_are_down_are_named():
    found = ask("tx-receipt", f"Status of {TX}", Chain(chains=("polygon",), down=("base",)))
    assert (found["chain"], found["confidence"], found["limits"][0]) == ("polygon", 0.5, "Not read: Base.")
    assert ask("tx-receipt", f"Status of {TX} on Base", Chain(down=("base",)))["verdict"] == "source_unavailable"
    assert ask("tx-receipt", f"Status of {TX} on Solana", Chain())["verdict"] == "insufficient_input"


def test_an_open_question_gets_no_yes_or_no():
    assert arah.led("What is it?", "Yes, it is up.") == "It is up." and arah.led("Is it up?", "Yes, it is up.") == "Yes, it is up."
    assert arah.led("Is it up? Tell me what you see.", "No, it is down.") == "No, it is down."


def test_every_source_down_gives_no_figure():
    for name, question in (("tvl", "TVL of Aave?"), ("travel-disruption", "Any delays at JFK?"), ("url-lists", "Is https://a.example/ safe?"), ("threat-ip", f"Is {IP} bad?"),
                           ("tx-receipt", f"Status of {TX}"), ("endpoint-health", Q)):
        body = ask(name, question, Replay())
        assert body["confidence"] == 0 or body.get("up") is False, name


# --- questions as people type them (a set written by someone who had not seen the code) ---

@pytest.mark.parametrize(("question", "verdict", "confidence", "start", "note"), [
    ("Is https://bit.ly/3x safe?", "Unknown", 0.5,
     "Unknown: bit.ly shortens links and this one was not opened, so where it leads is not known. 0 of 6 lists flag bit.ly itself.", None),
    ("Is http://www.bit.ly/3x safe?", "Unknown", 0.5, "Unknown: www.bit.ly shortens links", None),
    ("scan these two: firm.example and other.example", "Safe", 0.5, "Yes, firm.example looks safe", "Only firm.example was checked. Ask separately about other.example."),
    ("Is https://firm.example/a safe, or http://198.41.0.4/b?", "Safe", 0.5, "Yes, https://firm.example/a looks safe",
     "Only firm.example was checked. Ask separately about 198.41.0.4."),
    ("Is https://firm.example/?next=http://other.example/ safe? I mean firm.example.", "Safe", 0.97, "Yes, https://firm.example/?next=http://other.example/ looks safe", None),
    ("does firm.example appear on any phishing list", "Safe", 0.97, "firm.example looks safe", None),
    ("isn't firm.example on a blocklist", "Safe", 0.97, "firm.example looks safe", None),
    ("is firm.example safe", "Safe", 0.97, "Yes, firm.example looks safe", None)])
def test_link_questions_as_typed(question, verdict, confidence, start, note):
    body = ask("url-lists", question, Typed(names(), registry=OLD))
    assert body["answer"].startswith(start) and (body["verdict"], body["confidence"]) == (verdict, confidence)
    assert body["safe"] is (None if verdict == "Unknown" else True)
    assert [line for line in body["limits"] if line.startswith("Only")] == ([note] if note else [])


def test_a_shortener_that_a_list_flags_is_still_flagged():
    body = ask("url-lists", "Is https://bit.ly/3x safe?", Typed(names(**BLOCK), registry=OLD))
    assert (body["verdict"], body["safe"], body["confidence"]) == ("Suspicious", False, 0.85)


def test_two_addresses_one_checked():
    body = ask("threat-ip", f"is {IP} clean? and 198.41.0.9 too, {IP}", Typed(CLEAN))
    assert (body["confidence"], body["limits"][0]) == (0.5, f"Only {IP} was checked. Ask separately about 198.41.0.9.")
    assert body["answer"].startswith(IP)
    assert ask("threat-ip", f"is this IP safe to allow {IP}", Typed(CLEAN))["answer"].startswith(IP)   # typed without a question mark
    two = ask("endpoint-health", "Are https://api.firm.example/ and https://b.example/x up?", Typed(tries=[good()]))
    assert (two["confidence"], two["limits"][0]) == (0.5, "Only api.firm.example was checked. Ask separately about https://b.example/x.")


@pytest.mark.parametrize(("question", "ms", "answer"), [
    ("Does https://api.firm.example/ take over 1 second?", 1001, "Yes, https://api.firm.example/ answered HTTP 200 in 1,001 ms, over 1 second."),
    ("Does https://api.firm.example/ take over 1 second?", 1000, "No, https://api.firm.example/ answered HTTP 200 in 1,000 ms, not over 1 second."),
    ("Does https://api.firm.example/ take more than 300 ms?", 301, "Yes, https://api.firm.example/ answered HTTP 200 in 301 ms, over 300 ms.")])
def test_slower_than(question, ms, answer):
    assert ask("endpoint-health", question, Typed(tries=[good(ms=ms)]))["answer"] == answer


def test_slower_than_on_a_failing_address_tells_the_failure():
    assert "is not healthy" in ask("endpoint-health", "Does https://api.firm.example/ take over 1 second?", Typed(tries=[good(500)]))["answer"]


@pytest.mark.parametrize(("question", "lead", "name"), [
    ("Is the TVL of Aave above $9 billion?", "Yes, ", "Aave"), ("Is the TVL of Aave above $10 billion?", "No, ", "Aave"), ("Is Aave's TVL over 9,999m?", "Yes, ", "Aave"),
    ("Is Aave V2 bigger than $900 million in TVL?", "Yes, ", "Aave V2"), ("Is Aave V2 bigger than $3 billion in TVL?", "No, ", "Aave V2"),
    ("Is Aave's TVL below 10B?", "No, ", "Aave"), ("does Aave V2 hold less than 1.1 billion", "Yes, ", "Aave V2"),
    ("Does Even Pot hold more than 99 thousand?", "Yes, ", "Even Pot"), ("Is Even Pot below $100,001?", "Yes, ", "Even Pot"),
    ("Is Arbitrum's TVL more than 1t?", "Yes, ", "Arbitrum"), ("Isn't Aave above $9 billion?", "", "Aave"), ("What is Aave's TVL, above 9 billion?", "", "Aave"),
    ("tvl of aave, ethereum chain excluded", "", "Aave"), ("tvl of hyper one", "", "Hyper One"), ("not Ethereum, the TVL of Base", "", "Base"),
    ("TVL of Aave (Aave), Aave V2 and Aave V2", "", "Aave")])
def test_tvl_questions_as_typed(question, lead, name):
    table = LLAMA | {"defillama-protocols": json.dumps([*json.loads(LLAMA["defillama-protocols"]), row("Hyper One", 5e7), row("Small One", 4.9e7)])}
    body = ask("tvl", question, Typed(table))
    assert body["answer"].startswith(f"{lead}{'the' if lead else 'The'} current total value locked in {name} is $")
    assert ("; in " in body["answer"]) is ("Aave V2 and" in question)
    assert "; in " not in body["answer"] or body["answer"].endswith("Aave is $10.00 billion; in Aave V2 it is $1.00 billion.")


def test_tvl_small_names_and_changes():
    table = LLAMA | {"defillama-protocols": json.dumps([row("Small One", 4.9e7)])}
    assert ask("tvl", "tvl of small one", Typed(table))["verdict"] == "insufficient_input"
    note = "This is the value now; its change over time is not given."
    assert note in ask("tvl", "Is the TVL of Aave dropping this week?", Typed(LLAMA))["limits"] and note not in ask("tvl", "TVL of Aave?", Typed(LLAMA))["limits"]


@pytest.mark.parametrize(("parts", "answer"), [
    ((JETS,), "No, the FAA reports no ground stop, delay or closure at any US airport."),
    ((STOP, JETS), "Yes, New York JFK is disrupted: a ground stop until 4:00 pm EST (wind)."),
    (tuple(STOP.replace("JFK", code) for code in ("JFK", "FLL", "SEA", "SAN", "TEB")), "Yes, 5 US airports are disrupted: JFK (ground stop); FLL (ground stop); "
     "SEA (ground stop); SAN (ground stop); TEB (ground stop).")])
def test_all_airports_at_once(parts, answer):
    body = ask("travel-disruption", "Are any US airports delayed now?", Typed({"faa-status": faa(*parts)}))
    assert body["answer"] == answer and body["disrupted"] is answer.startswith("Yes")
    assert ask("travel-disruption", "are there delays at airports in the US?", Typed({"faa-status": faa(*parts)}))["answer"] == answer


def test_a_line_that_is_shut_is_not_said_to_be_working():
    assert ask("travel-disruption", "Is the Victoria line working?", Typed({"tfl-status": tube(victoria=[SLOW])}))["answer"].startswith("The Victoria line is disrupted")


def test_every_chain_named_is_searched():
    question = f"Was {TX} on Base or Arbitrum?"
    assert ask("tx-receipt", question, Chain(chains=("base",)))["chain"] == "base" and ask("tx-receipt", question, Chain(chains=("arbitrum",)))["chain"] == "arbitrum"
    assert ask("tx-receipt", question, Chain())["answer"] == "No, transaction 0xa1a1…a1a1 does not exist on Base, Arbitrum."


def test_the_parts_of_a_total_stand_beside_the_answer():
    whole, part = ask("tvl", "What is the TVL of Aave?", Typed(LLAMA)), ask("tvl", "What is the TVL of Aave on Arbitrum?", Typed(LLAMA))
    assert whole["limits"][0] == "Aave is the sum of Aave V3 $9.00 billion, Aave V2 $1.00 billion."
    assert part["limits"][0] == "On all its chains Aave has $10.00 billion."
    assert ask("tvl", {"protocol": "aave v2"}, Typed(LLAMA))["limits"][0].startswith("DefiLlama renews")


@pytest.mark.parametrize("question", ["tvl of aave, ethereum chain excluded", "What is the TVL of Aave without Arbitrum?", "TVL of Aave excluding Ethereum"])
def test_a_part_to_leave_out_is_not_given_as_the_answer(question):
    body = ask("tvl", question, Typed(LLAMA))
    assert (body["value"], body["confidence"], body["limits"][0]) == (1e10, 0.5, "The part to leave out was not subtracted: this is the whole figure.")
    assert ask("tvl", "What is the TVL of Aave on Arbitrum?", Typed(LLAMA))["confidence"] == 0.85
