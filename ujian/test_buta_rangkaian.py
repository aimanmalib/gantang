"""Faults a blind check found in the services about networks, storms and prices: the first sentence has to give the fact that was asked. No network."""
import asyncio
import base64
import datetime as dt
import json
import time

import pytest
from test_jawapan_3c import Typed as Lists
from test_jawapan_3c import good
from test_rizab import NOW, PLACE, Typed, alert, hours
from ulangan import CI, TELEMETRY

from app import run
from servis import endpoint_health, fx_midrate, grid_price, hashprice, tls_cert
from teras import amaran, halaman, katalog, namadomain, surel
from teras.klien import Reading, SourceDown
from ukur.rakaman import Replay

LIVE = katalog.live() | katalog.spare()


def said(service, question, client=None, **params):
    return asyncio.run(run(LIVE[service], {"question": question, **params}, client or Replay(service)))


# --- endpoint-health ---

def page(*rows):
    return json.dumps({"incidents": [dict(zip(("name", "impact", "created_at", "started_at", "resolved_at"), (name, impact, begins, begins, ends), strict=True))
                                     for name, impact, begins, ends in rows]})


GITHUB = {"status-github": page(("Search is slow", "minor", "2026-12-20T10:00:00Z", "2026-12-20T11:30:00Z"),
                                ("Pushes fail", "critical", "2026-12-20T14:05:00Z", "2026-12-20T15:00:00Z"),
                                ("Old trouble", "minor", "2026-11-02T10:00:00Z", "2026-11-02T11:00:00Z"))}


@pytest.mark.parametrize(("question", "start", "verdict"), [
    ("Did GitHub record any incidents on 20 December 2026 (UTC)?",
     "Yes, GitHub's status page lists 2 incidents on 20 December 2026 (UTC): Pushes fail (14:05 to 15:00 UTC, impact critical); Search is slow (10:00", "incidents_found"),
    ("Did GitHub have a critical incident on 20 December 2026?",
     "Yes, GitHub's status page lists 1 critical incident on 20 December 2026 (UTC): Pushes fail", "incidents_found"),
    ("Were there incidents at GitHub on 19 December 2026?", "No, GitHub's status page lists no incident on 19 December 2026", "no_incident"),
    ("Did GitHub have any incidents on 5 March 2025?", "Cannot tell: the incident list on GitHub's status page goes back to 2 November 2026 only", "not_covered"),
    ("Was GitHub down yesterday?", "GitHub's status page lists no incident on 25 December 2026", "no_incident"),
    ("Is GitHub having an incident right now?", "No, GitHub's status page lists no incident that is still open", "no_incident")])
def test_past_trouble_comes_from_the_status_page(question, start, verdict):
    client = Lists(GITHUB, tries=[good()])
    body = said("endpoint-health", question, client)
    assert body["answer"].startswith(start) and body["verdict"] == verdict and client.asked == ["status-github"]
    assert (body["confidence"] == 0) is (verdict == "not_covered")


def test_an_incident_that_is_open_and_a_page_that_is_down():
    open_now = {"status-github": page(("Webhooks late", "minor", "2026-12-24T10:00:00Z", None))}
    assert "24 Dec 10:00 to now" in said("endpoint-health", "Is GitHub having an incident right now?", Lists(open_now))["answer"]
    assert said("endpoint-health", "Were there incidents at GitHub yesterday?", Lists())["answer"].startswith("Cannot tell")


@pytest.mark.parametrize(("question", "ms", "answer"), [
    ("Does https://api.firm.example/ currently answer in under two seconds?", 1999, "Yes, https://api.firm.example/ is up and returned HTTP 200 in 1,999 ms with valid JSON."),
    ("Does https://api.firm.example/ currently answer in under two seconds?", 2001, "No, https://api.firm.example/ answered HTTP 200 in 2,001 ms, not under two seconds."),
    ("Does https://api.firm.example/ load in less than half a second?", 600, "No, https://api.firm.example/ answered HTTP 200 in 600 ms, not under half a second."),
    ("Does https://api.firm.example/ respond in no more than 2 seconds?", 100, "Yes, https://api.firm.example/ is up and returned HTTP 200 in 100 ms with valid JSON."),
    ("Is https://api.firm.example/ up?", 100, "Yes, https://api.firm.example/ is up and returned HTTP 200 with valid JSON.")])
def test_a_time_limit_in_words(question, ms, answer):
    assert said("endpoint-health", question, Lists(tries=[good(ms=ms)]))["answer"] == answer


# --- mail-auth ---

SPF_TEN = "v=spf1 " + " ".join(f"a:h{at}.example" for at in range(10)) + " ~all"


@pytest.fixture
def zone(monkeypatch):
    def asked(question, table, **params):
        async def view(client, source, name, kind, unchecked=False):
            held = table.get((name, kind), ("NXDOMAIN", []))
            status, records = held if isinstance(held, tuple) else ("NOERROR", held)
            return namadomain.View(source, status, list(records)), {}
        monkeypatch.setattr(namadomain, "resolver_view", view)
        return said("mail-auth", question, **params)
    return asked


MAIL = {("shop.example", "TXT"): [SPF_TEN], ("_dmarc.shop.example", "TXT"): ["v=DMARC1; p=quarantine; rua=mailto:d@shop.example"],
        ("shop.example", "MX"): ["5 in.shop.example", "20 spare.shop.example"], ("k7._domainkey.shop.example", "TXT"): ["v=DKIM1; p=MIGf"], ("news.shop.example", "TXT"): []}


@pytest.mark.parametrize(("question", "start"), [
    ("How many DNS lookups does the SPF record of shop.example need, and is it within the limit?",
     "The SPF record of shop.example needs 10 DNS lookups, within the limit of 10."),
    ("Is the SPF record of shop.example over the lookup limit?", "No, the SPF record of shop.example needs 10 DNS lookups, within"),
    ("Does the SPF record of shop.example end in a hard fail?", "No, the SPF record of shop.example ends ~all (a soft fail)."),
    ("Does the DMARC policy of shop.example tell servers to reject failing mail?", "No, the DMARC policy of shop.example is p=quarantine."),
    ("Does shop.example enforce DMARC?", "Yes, the DMARC policy of shop.example is p=quarantine."),
    ("Where do DMARC reports for shop.example go?", "shop.example asks for DMARC aggregate reports at mailto:d@shop.example."),
    ("Does news.shop.example quarantine mail that fails DMARC?", "Yes, the DMARC policy of news.shop.example is p=quarantine, taken from shop.example"),
    ("Which host is the first-choice mail exchanger for shop.example?", "The first-choice mail server of shop.example is in.shop.example, preference 5."),
    ("Does shop.example publish a DKIM key for selector k7?", "Yes, shop.example publishes a DKIM key at selector k7."),
    ("Which mail servers does shop.example use?", "The MX lookup for shop.example succeeded")])
def test_a_mail_question_gets_its_fact_first(zone, question, start):
    body = zone(question, MAIL)
    assert body["answer"].startswith(start) and "lookup for" in body["answer"]


def test_a_record_that_could_not_be_read_is_not_denied(zone):
    body = zone("Does shop.example enforce DMARC?", MAIL | {("_dmarc.shop.example", "TXT"): ("SERVFAIL", [])})
    assert "could not be read (SERVFAIL)" in body["answer"] and "No, " not in body["answer"] and "No DMARC" not in body["answer"]


def test_equal_first_choices_are_all_named():
    assert "shared by a.example and b.example" in surel.mx_first("the preferred server?", "x.example", ["1 a.example", "1 b.example", "5 c.example"])


# --- storm-alert ---

LATER = ("2026-12-26T20:00:00+00:00", "2026-12-27T06:00:00+00:00")
WINDY = alert("High Wind Warning", "Severe")


def storm(question, notice=None, **more):
    held = {"open-meteo-places": PLACE, "open-meteo": hours(30), "nws": notice or {"features": []}} | more
    return said("storm-alert", question, Typed(held))


@pytest.mark.parametrize(("question", "notice", "start"), [
    ("Is a National Weather Service High Wind Warning in force right now for Miami?", WINDY, "Yes, a High Wind Warning applies: the storm risk"),
    ("Is any storm, wind, flood or tornado warning from the National Weather Service in force for Miami?", None,
     "No storm, wind, flood or tornado warning was found in force: the"),
    ("Is any wind or flood warning in force for Miami?", WINDY, "Yes, a High Wind Warning applies"),
    ("Is Miami under a tornado warning?", WINDY, "No tornado warning was found in force"),
    ("Has a flood warning been issued for Miami?", None, "No flood warning was found in force"),
    ("Is a heat advisory in force for Miami?", alert("Heat Advisory", "Moderate"), "Yes, a Heat Advisory applies"),
    ("Which weather warnings are active in Miami?", WINDY, "A High Wind Warning applies"),
    ("When does the High Wind Warning for Miami end?", WINDY, "The High Wind Warning in Miami, United States runs until 2026-12-27 10:00 local time"),
    ("Is a wind warning in force for Miami right now?", alert("High Wind Warning", "Severe", *LATER),
     "No wind warning is in force yet, but a High Wind Warning starts at 2026-12-26 20:00"),
    ("Is a wind warning in force for Miami over the next 24 hours?", alert("High Wind Warning", "Severe", *LATER), "Yes, a High Wind Warning applies"),
    ("Is there a storm risk in Miami?", None, "No, the storm risk in Miami"),
    ("Is the storm risk in Miami high despite the wind warning?", WINDY, "Yes, the storm risk in Miami")])
def test_a_question_about_a_warning_is_answered_from_the_warnings(question, notice, start):
    assert storm(question, notice)["answer"].startswith(start)


def test_a_warning_that_has_ended_is_not_in_force():
    body = storm("Is a wind warning in force for Miami right now?", alert("High Wind Warning", "Severe", "2026-12-24T10:00:00+00:00", "2026-12-25T10:00:00+00:00"))
    assert body["answer"].startswith("No") and body["alerts"] == []


def test_a_warning_that_was_not_read_is_neither_confirmed_nor_denied():
    abroad = {"results": [PLACE["results"][0] | {"name": "Leeds", "country_code": "GB", "country": "United Kingdom"}]}
    body = storm("Is there a storm warning for Leeds right now?", **{"open-meteo-places": abroad})
    assert body["answer"].startswith("Cannot tell whether a storm warning is in force in Leeds") and body["confidence"] == 0.5
    assert storm("Is there a storm warning for Miami?", nws=None)["answer"].startswith("Cannot tell whether a storm warning is in force in Miami")


def coast(params, path, payload):
    if path.startswith("/points"):
        return {"properties": {"type": "marine", "relativeLocation": {"geometry": {"coordinates": [-80.2, 25.78]}, "properties": {"distance": {"value": 0}}}}}
    return alert("Storm Warning", "Severe") if "25.77," in path else WINDY


def test_a_town_on_the_coast_gets_the_warnings_of_land_and_sea():
    body = storm("Is a High Wind Warning in force for Miami?", nws=coast)
    assert body["answer"].startswith("Yes, a High Wind Warning applies") and {row["event"] for row in body["alerts"]} == {"High Wind Warning", "Storm Warning"}
    assert body["confidence"] == 0.97


def test_the_archive_is_asked_for_the_land_as_well():
    asked, day = [], NOW.date() - dt.timedelta(days=1)
    table, start = hours(20), dt.datetime.combine(day - dt.timedelta(days=1), dt.time())
    table["hourly"]["time"] = [(start + dt.timedelta(hours=at)).strftime("%Y-%m-%dT%H:%M") for at in range(len(table["hourly"]["time"]))]

    def archive(params, path, payload):
        asked.append((params["lat"], params["lon"]))
        name = "Gale Warning" if len(asked) == 1 else "Wind Advisory"
        return {"events": [{"name": name, "issue": f"{day}T10:00:00Z", "expire": f"{day}T20:00:00Z"}]}
    body = storm("Was a wind advisory in effect in Miami yesterday?", **{"open-meteo": table, "nws": coast, "iem-warnings": archive})
    assert body["answer"].startswith("Yes, a Wind Advisory applied: the") and len(asked) == 2
    assert abs(asked[0][0] - asked[1][0]) + abs(asked[0][1] - asked[1][1]) > 0.019   # nearer points share one reply of the archive


# --- dns-records ---

def signed(monkeypatch, records):
    asked = []

    async def resolver(client, source, name, kind, unchecked=False):
        held = ["ns.parent.example"] if kind == "NS" and name == "example" else records if kind == "DS" else []
        return namadomain.View(namadomain.RESOLVERS[source], "NOERROR", list(held), evidence={"source": source, "url": "u", "retrieved_at": "t"}), {"AD": True}

    async def server(client, host, name, kind):
        asked.append((host, name, kind))
        return namadomain.View(host, "NOERROR", [record.lower().replace("abcd", "ab cd") for record in records], evidence={"source": host, "url": "u", "retrieved_at": "t"})
    monkeypatch.setattr(namadomain, "resolver_view", resolver)
    monkeypatch.setattr(namadomain, "nameserver_view", server)
    return asked


@pytest.mark.parametrize(("question", "params"), [
    ("Is there a DS record for shop.example in its parent zone?", {"name": "shop.example", "record_type": "DS"}), ("Is shop.example signed with DNSSEC?", {})])
def test_a_ds_record_is_read_at_the_parent_zone(monkeypatch, question, params):
    asked = signed(monkeypatch, ["4711 13 2 ABCD12"])
    body = said("dns-records", question, **params)
    assert body["answer"].startswith("Yes. shop.example has 1 DS record: 4711 13 2 ABCD12. The parent zone lists a key") and body["confidence"] == 0.97
    assert asked == [("ns.parent.example", "shop.example", "DS")]
    signed(monkeypatch, [])
    assert said("dns-records", question, **params)["answer"].startswith("No. shop.example has no DS record")


def test_a_type_that_is_not_read_is_still_named():
    assert said("dns-records", "", name="shop.example", record_type="TLSA")["verdict"] == "insufficient_input"


# --- tls-cert ---

class Shown(Replay):
    """A host whose certificate has the dates typed in here."""

    def __init__(self, monkeypatch, first=(2026, 12, 9, 4), last=(2027, 6, 25, 5)):
        super().__init__("tls-cert")
        cert = {"not_before": dt.datetime(*first, tzinfo=dt.UTC), "not_after": dt.datetime(*last, tzinfo=dt.UTC), "serial": 7, "crl": [], "names": [], "issuer": "Root"}
        monkeypatch.setattr(tls_cert.sijil, "read", lambda der: cert if last != first else {})

    async def tls(self, host, port=443):
        return {"verified": True, "code": 0, "message": "ok", "protocol": "TLSv1.3", "der": base64.b64encode(b"x").decode(), "read_at": "2026-12-28T12:00:00Z"}

    def now(self):
        return dt.datetime(2026, 12, 28, 12, tzinfo=dt.UTC)


@pytest.mark.parametrize(("question", "start"), [
    ("Was the certificate that shop.example presents today already within its validity period on 2 December 2026?",
     "No. The certificate that shop.example presents now was not yet valid on 2"),
    ("Was the certificate of shop.example valid on 1 June 2024?", "Cannot tell: the certificate that shop.example presents now did not exist yet on 1 June 2024"),
    ("Will the certificate of shop.example still be valid on 1 March 2027?",
     "Yes. The certificate that shop.example presents now is inside its validity period on 1 March 2027"),
    ("Will the certificate of shop.example still be valid on 1 July 2027?", "No. The certificate that shop.example presents now is past its end on 1 July 2027"),
    ("Does the certificate of shop.example expire before 1 March 2027?", "The certificate that shop.example presents now does not expire until after 1 March 2027"),
    ("Does the certificate of shop.example expire within 30 days?", "The TLS certificate of shop.example does not expire within 30 days"),
    ("How many days until the certificate of shop.example expires?", "The certificate that shop.example presents now expires on 2027-06-25, 178 days from now."),
    ("Is the certificate of shop.example valid and trusted?", "Yes. The TLS certificate of shop.example is valid and trusted: issued by Root")])
def test_a_day_in_a_certificate_question_counts(monkeypatch, question, start):
    body = said("tls-cert", question, Shown(monkeypatch))
    assert body["answer"].startswith(start)
    assert body["certificate_valid"] is True and body["verdict"] == "valid"   # the scored field keeps its meaning: valid at this moment


def test_dates_that_could_not_be_read_give_no_yes_or_no(monkeypatch):
    body = said("tls-cert", "Was the certificate of shop.example valid on 2 December 2026?", Shown(monkeypatch, last=(2026, 12, 9, 4)))
    assert body["answer"].startswith("Cannot tell for 2 December 2026") and body["confidence"] == 0


# --- fx-midrate ---

class Bank(Replay):
    """The recording of now, with the central bank's dated series typed in."""

    def __init__(self, *rows):
        super().__init__("fx-midrate")
        self.rows, self.paths = rows, []

    async def fetch(self, source, path="", **more):
        if source != "bank-of-canada" or not path:
            return await super().fetch(source, path=path, **more)
        self.paths.append(path)
        body = {"observations": [{"d": day, "FXUSDCAD": {"v": usd}, "FXEURCAD": {"v": eur}} for day, usd, eur in self.rows]}
        return Reading(source, "Bank of Canada", "u", json.dumps(body).encode(), "2026-12-28T12:00:00Z")


SERIES = [("2026-04-09", "1.4000", "1.6100"), ("2026-04-10", "1.4000", "1.6000")]


@pytest.mark.parametrize(("question", "rate", "start", "confidence"), [
    ("What was the USD/EUR mid-market exchange rate on 10 April 2026?", 0.875, "On 10 April 2026, 1 USD = 0.875000 EUR (daily average", 0.85),
    ("What was the USD/EUR rate on 12 April 2026?", 0.875, "On 10 April 2026, 1 USD = 0.875000 EUR", 0.5),
    ("How many euros per US dollar on 10 April 2026?", 0.875, "On 10 April 2026, 1 USD = 0.875000 EUR", 0.85),
    ("Convert $200 to euros at the rate of 10 April 2026", 0.875, "On 10 April 2026, 200 USD = 175.00 EUR", 0.85),
    ("Was the dollar worth more than 0.90 euros on 10 April 2026?", 0.875, "No, on 10 April 2026, 1 USD = 0.875000 EUR", 0.85)])
def test_a_past_rate_is_the_rate_of_that_day(question, rate, start, confidence):
    client = Bank(*SERIES)
    body = said("fx-midrate", question, client)
    assert body["answer"].startswith(start) and (body["rate"], body["confidence"], body["rate_date"]) == (rate, confidence, "2026-04-10")
    assert len(client.paths) == 1 and "end_date=2026-04-1" in client.paths[0]


@pytest.mark.parametrize("question", ["What was the USD/EUR rate on 14 May 2009?", "What will USD/EUR be on 5 January 2027?"])
def test_a_day_without_a_rate_gets_none(question):
    body = said("fx-midrate", question, Bank())
    assert body["answer"].startswith("Cannot tell: the USD/EUR rate of ") and (body["rate"], body["converted_amount"], body["confidence"]) == (None, None, 0)


def test_the_present_rate_stays_as_it_was():
    now = said("fx-midrate", "What is the current USD/EUR mid-market exchange rate?")
    assert now["answer"].startswith("1 USD = 0.936764 EUR at the mid-market rate")
    dated = said("fx-midrate", "The invoice is of 3 March 2026. How much is 100 US dollars in EUR today?")
    assert dated["rate"] == now["rate"] and dated["converted_amount"] == pytest.approx(now["rate"] * 100, rel=1e-6)


@pytest.mark.parametrize(("question", "start"), [
    ("Is the euro above $1.05?", "Yes, 1 EUR = "), ("Is the euro above $1.20?", "No, 1 EUR = "),
    ("Is 100 dollars more than 50 euros?", "100 USD = ")])
def test_a_limit_is_no_amount(question, start):
    assert said("fx-midrate", question)["answer"].startswith(start)


# --- grid-price ---

ROWS = '"Time Stamp","Name","PTID","LBMP ($/MWHr)"\n' + "".join(
    f'"11/20/2026 {at}:00","LONGIL",1,{price}\n' for at, price in (("09:10", 31.5), ("09:15", 42.25), ("09:20", 53.0)))


@pytest.mark.parametrize(("question", "price", "words"), [
    ("What was the NYISO real-time LBMP for Long Island in the interval time-stamped 09:15 on 20 November 2026?", 42.25, "in the interval that ends at 2026-11-20 09:15"),
    ("NYISO real-time price for Long Island, 5 minutes ending 09:20 on 20 November 2026?", 53.0, "in the interval that ends at 2026-11-20 09:20"),
    ("What was the NYISO real-time price for Long Island at 09:15 on 20 November 2026?", 53.0, "at 2026-11-20 09:15 New York time")])
def test_a_stamp_names_the_end_of_the_interval(question, price, words):
    body = said("grid-price", question, Typed({"nyiso-rt": ROWS}))
    assert body["value"] == price and words in body["answer"]
    assert body["interval_start"][11:16] == {42.25: "09:10", 53.0: "09:15"}[price]


def test_the_stamp_of_midnight_stands_in_the_file_of_the_day_before():
    paths = []
    held = Typed({"nyiso-rt": lambda params, path, payload: paths.append(path) or ROWS})
    said("grid-price", "NYISO real-time price for Long Island in the interval stamped 00:00 on 20 November 2026?", held)
    assert paths[0] == "/20261119realtime_zone.csv"


@pytest.mark.parametrize(("price", "start"), [(-3.5, "Yes, the real-time price"), (3.5, "No, the real-time price")])
def test_a_negative_price(price, start):
    held = Typed({"nyiso-rt": ROWS.replace("53.0", str(price))})
    assert said("grid-price", "Was the NYISO real-time price for Long Island negative at 09:15 on 20 November 2026?", held)["answer"].startswith(start)


# --- hashprice ---

@pytest.mark.parametrize(("question", "sats"), [
    ("The network runs at 800 EH/s and the average block pays 3.2 BTC including fees. With 144 blocks a day, what is the hashprice?", 57600),
    ("A block pays 3.2 BTC with fees included at 800 EH/s. Hashprice?", 57600),
    ("Reward including fees is 3.2 BTC, hashrate 800 EH/s. Hashprice?", 57600),
    ("Total block reward 3.2 BTC, of which 0.075 BTC are fees, at 800 EH/s: hashprice?", 57600),
    ("Subsidy 3.125 BTC plus fees of 0.075 BTC at 800 EH/s. Hashprice?", 57600),
    ("Miners get 3.125 BTC excluding fees per block at 800 EH/s. Hashprice?", 56250),
    ("Block reward 3.125 BTC plus 0.075 BTC in fees, hashrate 800 EH/s, 150 blocks a day. Hashprice?", 60000),
    ("Hashprice at a network hashrate of 800 EH/s?", 56250)])
def test_fees_are_counted_once(question, sats):
    body = said("hashprice", question)
    assert body["value"] == sats
    assert ("fees included" in body["answer"]) is any(word in question for word in ("including", "included", "of which"))


# --- defi-yield ---

def pool(symbol, chain, base):
    return {"pool": f"{symbol}-{chain}", "project": "aave-v3", "symbol": symbol, "chain": chain, "poolMeta": None, "tvlUsd": 5e7, "apyBase": base,
            "apyReward": None, "apy": base, "apyMean30d": None, "exposure": "single", "ilRisk": "no"}


POOLS = {"defillama-yields": json.dumps({"data": [pool("USDC", "Ethereum", 3.4), pool("USD₮0", "Arbitrum", 2.7)]})}


@pytest.mark.parametrize(("question", "start"), [
    ("What is the current supply rate for USDC on Aave v3 on Ethereum?",
     "The current supply APY of the aave-v3 USDC pool on Ethereum is 340.00 basis points (3.40 % APY), in the DefiLlama list read on 2026-12-26 at 12:00 UTC."),
    ("Is the USDC supply rate on Aave v3 on Ethereum above 3 %?", "Yes, the current supply APY"),
    ("Is the USDC supply rate on Aave v3 on Ethereum above 4 %?", "No, the current supply APY"),
    ("What does Aave v3 pay on USDT on Arbitrum?", "The current supply APY of the aave-v3 USDT0 pool on Arbitrum is 270.00")])
def test_a_yield_names_the_time_of_its_reading(question, start):
    assert said("defi-yield", question, Typed(POOLS))["answer"].startswith(start)


# --- long questions ---

@pytest.mark.parametrize("part", [*TELEMETRY, *CI, "is any wind, ", "is there a wind flood ",
                                  "fees ", "3.2 BTC ", "including ", "under a ", "expire ", "1 May 2026 ", "incident ", "above 1 "])
def test_a_long_question_is_read_quickly(part):
    text, now = "Is " + (part * 8000)[:8000], dt.datetime(2026, 12, 28, 12, tzinfo=dt.UTC)
    begun = time.process_time()
    amaran.asked(text)
    amaran.asked("Which " + text)
    halaman.stretch(text, now)
    hashprice.from_figures(text + " 800 EH/s", {"subsidy_now_btc": "3.125"})
    fx_midrate.limit_in(text)
    held = {"spf": {"all": "-all", "within_limit": True, "dns_lookups": 1}, "mx": ["1 a.example"]}
    surel.first(text, "a.example", held, ["spf", "mx"])
    for form in (endpoint_health.OVER, endpoint_health.WITHIN, grid_price.STAMPED, grid_price.CLOSING, tls_cert.ENDS, tls_cert.BEGINS, halaman.GRADED):
        form.search(text)
    assert time.process_time() - begun < 1.0


def test_a_status_page_named_by_its_address():
    pages = LIVE["sla-math"].entry["options"]["status_pages"]
    assert halaman.page_of("any incidents on www.githubstatus.com yesterday?", pages)[0] == "github" and halaman.page_of("incidents at firm.example?", pages) == (None, None)


def test_a_source_that_is_down_is_no_answer_about_a_day():
    class Down(Bank):
        async def fetch(self, source, path="", **more):
            raise SourceDown("no")
    assert said("fx-midrate", "What was USD/EUR on 10 April 2026?", Down())["answer"].startswith("Cannot tell")
