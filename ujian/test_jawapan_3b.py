"""The whole sentence a caller reads, with its confidence and figures, for the services of wave 3, part 2. Written out by hand so that a yes that
turns into a no, a "met" into a "not met" or a wrong side of a limit is a failure, not only a wrong field. No network."""
import asyncio
import datetime as dt
from types import SimpleNamespace

import pytest

from app import run
from servis import sla_math
from teras import bayaran, ens, evm, gangguan, namadomain, surel
from teras.katalog import live
from teras.tetapan import services
from ukur.rakaman import Replay


def ask(name, params, client=None):
    params = {"question": params} if isinstance(params, str) else params
    return asyncio.run(run(live()[name], params, client or Replay(name)))


def options(name):
    return next(entry for entry in services() if entry["name"] == name).get("options", {})


# --- mail-auth ---

SPF = "v=spf1 mx -all"
DMARC = "v=DMARC1; p=reject"
D, MISSING = "firm.example.com", ("NXDOMAIN", [])


@pytest.fixture
def zone(monkeypatch):
    """A function that asks mail-auth about records given as {(name, type): [records] or (status, records)}; a name not given does not exist."""
    def asked(params, table, second=None):
        async def view(client, source, name, kind, unchecked=False):
            held = (second if second is not None and source != "doh-cloudflare" else table).get((name, kind), MISSING)
            status, records = held if isinstance(held, tuple) else ("NOERROR", held)
            return namadomain.View(source, status, list(records)), {}
        monkeypatch.setattr(namadomain, "resolver_view", view)
        return ask("mail-auth", params)
    return asked


def txt(*records, at=D):
    return {(at, "TXT"): list(records)}


@pytest.mark.parametrize(("params", "table", "answer"), [
    (f"Does {D} have a DMARC record?", txt(DMARC, at=f"_dmarc.{D}"), f"The TXT lookup for _dmarc.{D} succeeded (NOERROR) with 1 record: DMARC policy is p=reject."),
    (f"Does {D} have a DMARC record?", {}, f"The TXT lookup for _dmarc.{D} failed (NXDOMAIN): no DMARC record is published."),
    (f"DMARC of {D}?", txt("v=DMARC1; p=none; pct=50", at=f"_dmarc.{D}"),
     f"The TXT lookup for _dmarc.{D} succeeded (NOERROR) with 1 record: DMARC policy is p=none at pct=50."),
    (f"DMARC of {D}?", txt("v=DMARC1; rua=mailto:a@b.example", at=f"_dmarc.{D}"),
     f"The TXT lookup for _dmarc.{D} succeeded (NOERROR) with 1 record: the DMARC record has no p= tag, so it is not valid."),
    (f"DMARC of {D}?", txt(DMARC, "v=DMARC1; p=none", at=f"_dmarc.{D}"),
     f"The TXT lookup for _dmarc.{D} succeeded (NOERROR) with 2 records: 2 DMARC records are published, so receivers apply none (RFC 7489)."),
    (f"Is DKIM set up for {D} with selector k9?", txt("v=DKIM1; p=MIGf", at=f"k9._domainkey.{D}"),
     f"The TXT lookup for k9._domainkey.{D} succeeded (NOERROR) with 1 record: DKIM keys are published for selector k9."),
    (f"Is DKIM set up for {D}?", txt() | txt("k=rsa; p=MIGf", at=f"google._domainkey.{D}"),
     f"The TXT lookup for {D} succeeded (NOERROR) with 0 records: DKIM keys are published for selector google."),
    (f"Is DKIM set up for {D}?", txt() | txt("v=DKIM1; p=", at=f"google._domainkey.{D}"),
     f"The TXT lookup for {D} succeeded (NOERROR) with 0 records: no DKIM key was found at the selectors tried; a domain can use a selector not listed here."),
    (f"Which mail servers does {D} use?", {(D, "MX"): ["10 a.example", "20 b.example"]},
     f"The MX lookup for {D} succeeded (NOERROR) with 2 records: mail goes to a.example, b.example."),
    (f"Does {D} have an MX record?", {(D, "MX"): []}, f"The MX lookup for {D} succeeded (NOERROR) with 0 records: no MX record is published."),
    (f"Does {D} have an MX record?", {}, f"The MX lookup for {D} failed (NXDOMAIN)."),
    ({"domain": D, "record_type": "TXT", "question": "Which mail servers?"}, txt() | {(D, "MX"): ["0 ."]},
     f"The TXT lookup for {D} succeeded (NOERROR) with 0 records: a null MX record says the domain takes no mail (RFC 7505)."),
    ({"domain": D, "record_type": "A", "question": "Which mail servers?"}, {(D, "A"): ["192.0.2.1"], (D, "MX"): ["10 a.example"]},
     f"The A lookup for {D} succeeded (NOERROR) with 1 record: mail goes to a.example."),
    (f"SPF of {D} for selector k9?", txt(SPF), f"The TXT lookup for {D} succeeded (NOERROR) with 1 record: SPF ends -all and needs 1 of the 10 DNS lookups allowed."),
    (f"What is selector k9 at {D}?", txt(), f"The TXT lookup for {D} succeeded (NOERROR) with 0 records. No SPF record is published. No DMARC record is "
     "published. No MX record is published."),
    ({"domain": D, "record_type": "A"}, {(D, "A"): ["192.0.2.1"]}, f"The A lookup for {D} succeeded (NOERROR) with 1 record."),
    ({"domain": f"_dmarc.{D}", "record_type": "TXT"}, txt(DMARC, at=f"_dmarc.{D}"),
     f"The TXT lookup for _dmarc.{D} succeeded (NOERROR) with 1 record: {DMARC}. DMARC policy is p=reject."),
    ({"domain": f"k9._domainkey.{D}", "record_type": "TXT"}, txt("v=DKIM1; p=" + "M" * 300, at=f"k9._domainkey.{D}") | txt("v=DKIM1; p=MIGf", at=f"google._domainkey.{D}"),
     f"The TXT lookup for k9._domainkey.{D} succeeded (NOERROR) with 1 record: DKIM keys are published for selector k9."),
    ({"domain": D, "record_type": "MX"}, {(D, "MX"): ["10 a.example"]}, f"The MX lookup for {D} succeeded (NOERROR) with 1 record: mail goes to a.example."),
    ({"domain": D, "record_type": "ALL"}, txt(SPF), f"The TXT lookup for {D} succeeded (NOERROR) with 1 record. SPF ends -all and needs 1 of the 10 DNS lookups "
     "allowed. No DMARC record is published. No MX record is published."),
    (f"Check the mail setup of {D}", txt(SPF) | txt(DMARC, at=f"_dmarc.{D}") | {(D, "MX"): ["10 a.example"]},
     f"The TXT lookup for {D} succeeded (NOERROR) with 1 record. SPF ends -all and needs 1 of the 10 DNS lookups allowed. DMARC policy is p=reject. "
     "Mail goes to a.example.")])
def test_mail_auth_sentence(zone, params, table, answer):
    body = zone(params, table)
    good = "succeeded" in answer
    assert body["answer"] == answer
    assert (body["lookup_ok"], body["verdict"], body["confidence"]) == (good, "lookup_ok" if good else "lookup_failed", 0.97)


def test_mail_auth_says_what_it_tried_and_found(zone):
    named = zone(f"Is DKIM set up for {D} with selector k9?", txt("v=DKIM1; p=MIGf", at=f"k9._domainkey.{D}"))
    assert named["dkim"] == {"selectors_found": ["k9"], "selectors_tried": ["k9"]}
    assert zone(f"Is DKIM set up for {D}?", txt())["dkim"] == {"selectors_found": [], "selectors_tried": options("mail-auth")["dkim_selectors"]}
    found = zone(f"DMARC of {D}?", txt("v=DMARC1; p=none; sp=reject; pct=50", at=f"_dmarc.{D}"))["dmarc"]
    assert (found["record"], found["policy"], found["subdomain_policy"], found["pct"]) == ("v=DMARC1; p=none; sp=reject; pct=50", "none", "reject", "50")
    assert zone(f"DMARC of {D}?", {})["dmarc"]["record"] is None


@pytest.mark.parametrize("status", ["SERVFAIL", "NXDOMAIN", "REFUSED", "FORMERR"])
def test_resolvers_that_differ_are_named(zone, status):
    body = zone({"domain": D, "record_type": "TXT"}, {(D, "TXT"): (status, [])}, second=txt())
    assert (body["lookup_ok"], body["confidence"]) == (False, 0.7)
    assert body["limits"][0] == f"The resolvers differ: doh-cloudflare {status}, doh-google NOERROR."


@pytest.mark.parametrize(("domain", "verdict", "words"), [
    ("intranet", "refused", "not a public internet name"), ("printer.local", "refused", "not a public internet name"),
    ("10.0.0.1", "refused", "not a public address"), ("8.8.8.8", "insufficient_input", "8.8.8.8 is an address")])
def test_mail_auth_reads_public_domain_names_only(zone, domain, verdict, words):
    body = zone({"domain": domain, "record_type": "TXT"}, {})
    assert body["verdict"] == verdict and words in body["answer"]


@pytest.mark.parametrize(("record", "table", "count"), [
    ("v=spf1 a a a a a a a a a include:x.example -all", txt("v=spf1 a -all", at="x.example"), 11),   # the tenth term's own look-up is the eleventh
    ("v=spf1 redirect=x.example", txt("v=spf1 a mx ptr -all", at="x.example"), 4), ("v=spf1 include:x.example -all", {}, 1),
    ("v=spf1 ip4:192.0.2.1 -all", {}, 0)])
def test_spf_lookups_behind_an_include_count(zone, record, table, count):
    body = zone(f"SPF of {D}?", txt(record) | table)
    assert (body["spf"]["dns_lookups"], body["spf"]["within_limit"]) == (count, count <= 10)


@pytest.mark.parametrize(("record", "is_key"), [("v=DKIM1; p=MIGf", True), ("k=rsa; p=MIGf", True), ("p=MIGf", True), ("v=DKIM1; k=rsa", False),
                                                ("v=DKIM1; p=", False), ("v=DKIM1; p=; t=s", False), ("note; p=1", False), ("anything", False)])
def test_what_counts_as_a_dkim_key(monkeypatch, record, is_key):
    async def one(client, name):
        return "NOERROR", [record]
    monkeypatch.setattr(surel, "txt", one)
    assert asyncio.run(surel.dkim(None, D, ["s"])) == ({"s": record} if is_key else {})


# --- sla-math ---

ALLOWS = "A 99.9% SLA allows 43.2 minutes of downtime over 30 days."
NO_PERIOD, NO_TARGET = "No period length was given, so 30 days is used.", "No SLA target was given, so compliance is not judged."


@pytest.mark.parametrize(("question", "confidence", "answer", "limit"), [
    ("We were down for 50 minutes over a 30-day month. SLA 99.9%.", 0.99, "Uptime was 99.8843% over 30 days (50 minutes down out of 43,200); the 99.9% SLA "
     "was not met: it allows 43.2 minutes, exceeded by 6.8 minutes.", None),
    ("50 minutes of downtime, SLA 99.9%", 0.5, "Uptime was 99.8843% over 30 days (50 minutes down out of 43,200); the 99.9% SLA was not met: it allows 43.2 "
     "minutes, exceeded by 6.8 minutes.", NO_PERIOD),
    ("20 minutes of downtime in November.", 0.99, "Uptime was 99.9537% over November 2026 (30 days) (20 minutes down out of 43,200).", NO_TARGET),
    ("100 failed requests out of 100. SLA 99.9%?", 0.99, "Uptime was 0% (100 failed of 100 requests); the 99.9% SLA was not met.", None),
    ("1 failed request out of 1,000. SLA 99.9%?", 0.99, "Uptime was 99.9% (1 failed of 1,000 requests); the 99.9% SLA was met.", None),
    ("0 failed requests out of 0. SLA 99.9%?", 0.4, ALLOWS, 'Not sure of the reading: "0" was not read.'),
    ("Downtime of 24 hours over a 1-day period, SLA 99%", 0.99, "Uptime was 0% over 1 days (1,440 minutes down out of 1,440); the 99% SLA was not met: it "
     "allows 14.4 minutes, exceeded by 1,425.6 minutes.", None),
    ("Uptime was 99.95% against an SLA of 99.9%.", 0.99, "Uptime was 99.95%; the 99.9% SLA was met (it allows 43.2 minutes of downtime over 30 days).", None),
    ("Uptime was 99.95%.", 0.99, "Uptime was 99.95%.", NO_TARGET),
    ("How much downtime does a 99.9% SLA allow?", 0.5, ALLOWS, NO_PERIOD), ("How much downtime does a 99.9% SLA allow per month?", 0.99, ALLOWS, None)])
def test_sla_sentence(question, confidence, answer, limit):
    body = ask("sla-math", question)
    assert (body["answer"], body["confidence"]) == (answer, confidence)
    said = [line for line in body["limits"] if line.startswith(("Not sure", "No period", "No SLA"))]
    assert limit in said if limit else said == []


def test_sla_figures_left_out_are_null():
    body = ask("sla-math", "20 minutes of downtime in November.")
    assert all(body[key] is None for key in ("sla_target_pct", "compliant", "error_budget_minutes", "minutes_over"))
    body = ask("sla-math", {"period": "last 7 days", "question": "The API was down for 2 hours. SLA 99.5%"})
    assert (body["period"], body["sla_target_pct"], body["error_budget_minutes"], body["minutes_over"]) == ("last 7 days", 99.5, 50.4, 69.6)
    assert ask("sla-math", {"period": "last 7 days", "question": "What downtime does SLA 99.5% allow?"})["period"] == "last 7 days"
    assert ask("sla-math", "What downtime does SLA 99.5% allow per month?")["period"] == "30 days"


@pytest.mark.parametrize(("text", "first", "after"), [
    ("in November", "2025-11-01", "2025-12-01"), ("in June", "2026-06-01", "2026-07-01"), ("in March", "2026-03-01", "2026-04-01"),
    ("in March 2024", "2024-03-01", "2024-04-01"), ("last 7 days", "2026-06-08", "2026-06-16"), ("per month", "2026-05-16", "2026-06-16"),
    ("", "2026-05-16", "2026-06-16"), ("between 2026-01-01 and 2026-01-31", "2026-01-01", "2026-02-01")])
def test_the_first_day_and_the_day_after_the_last(text, first, after):
    got = sla_math.window(text, dt.date(2026, 6, 15), options("sla-math"))
    assert (got[0].isoformat(), got[1].isoformat()) == (first, after)


def test_a_target_word_after_an_uptime_word_makes_it_a_target():
    assert [str(value) for value in sla_math.percents("Our uptime SLA is 99.9%", options("sla-math"))] == ["None", "99.9"]


class Page(Replay):
    """A status page with the given incidents, read at noon on 26 December 2026."""

    def __init__(self, incidents):
        super().__init__()
        self.incidents = incidents

    def now(self):
        return dt.datetime(2026, 12, 26, 12, tzinfo=dt.UTC)

    async def fetch(self, source, **more):
        proof = {"source": source, "url": "https://status.example", "retrieved_at": "2026-12-26T12:00:00Z"}
        return SimpleNamespace(json=lambda: {"incidents": self.incidents}, evidence=lambda: proof)


def incident(start, end, impact="major", started=True):
    return {"impact": impact, "created_at": start, "started_at": start if started else None, "resolved_at": end}


def page_answer(question, incidents):
    return ask("sla-math", question, Page(incidents))


START, NOW = "2026-11-26T00:00:00Z", "2026-12-26T12:00:00Z"      # 30 days back from today, and the moment of reading: 43,920 minutes
LONG = incident("2026-12-10T00:00:00Z", "2026-12-10T07:19:12Z", "critical", started=False)   # 439.2 minutes = exactly 1 %
OUTSIDE = [incident("2026-11-20T00:00:00Z", "2026-11-21T00:00:00Z"), incident("2026-11-25T23:00:00Z", START), incident(NOW, None),
           incident("2026-12-12T00:00:00Z", "2026-12-13T00:00:00Z", "minor")]


@pytest.mark.parametrize(("target", "met"), [("98.9%", True), ("99%", True), ("99.1%", False)])
def test_status_page_sentence(target, met):
    body = page_answer(f"Did GitHub meet {target} over the last 30 days?", [LONG, *OUTSIDE])
    assert body["answer"] == ("GitHub uptime was 99% over 30 days, counting 1 major or critical incident on its status page (439.2 minutes). "
                              f"The {target} target was {'met' if met else 'not met'}.")
    assert (body["compliant"], body["confidence"]) == (met, 0.85)
    assert body["incidents_counted"] == [{"impact": "critical", "started_at": LONG["created_at"], "resolved_at": LONG["resolved_at"]}]


def test_status_page_without_a_target_and_with_other_counts():
    none = page_answer("What was GitHub's uptime over the last 30 days?", OUTSIDE)
    assert none["answer"] == "GitHub uptime was 100% over 30 days, counting 0 major or critical incidents on its status page (0 minutes)."
    assert none["compliant"] is None and none["sla_target_pct"] is None
    late = incident("2026-12-20T00:00:00Z", "2026-12-20T00:30:00Z") | {"created_at": "2026-12-20T01:00:00Z"}   # started before it was posted
    two = page_answer("What was GitHub's uptime over the last 30 days?", [LONG, late])
    assert "counting 2 major or critical incidents on its status page (469.2 minutes)" in two["answer"]
    assert two["incidents_counted"][1]["started_at"] == "2026-12-20T00:00:00Z"


@pytest.mark.parametrize(("count", "oldest", "cut"), [(0, "2026-12-01T00:00:00Z", True), (1, "2026-12-01T00:00:00Z", True), (-1, "2026-12-01T00:00:00Z", False),
                                                      (0, START, False), (0, "2026-11-01T00:00:00Z", False)])
def test_a_full_page_that_starts_inside_the_period_is_named(count, oldest, cut):
    size = options("sla-math")["feed_size"] + count
    body = page_answer("What was GitHub's uptime over the last 30 days?", [incident(oldest, oldest, "minor")] * size)
    assert body["confidence"] == (0.5 if cut else 0.85)
    assert body["limits"][0].startswith(f"The page lists its newest {size} incidents only, back to {oldest[:10]}") is cut


@pytest.mark.parametrize("text", ["20 minutes of downtime each", "3 outages and 2 incidents of 20 minutes each"])
def test_each_without_one_count_is_a_doubt(text):
    assert '"each" was not applied' in gangguan.downtime(text, options("sla-math")["reading"]).doubts


@pytest.mark.parametrize(("text", "rate"), [
    ("20 minutes a day", True), ("20 minutes of downtime a day", True), ("20 minutes daily", True), ("20 minutes per week", True),
    ("20 minutes of downtime every night", True),
    ("20 minutes in a 30-day month", False), ("20 minutes over a 30-day month", False), ("90 seconds in a 7-day week", False), ("20 minutes of downtime in a month", False)])
def test_a_rate_is_told_from_a_total_over_a_period(text, rate):
    assert any("is a rate" in doubt for doubt in gangguan.downtime(text, options("sla-math")["reading"]).doubts) is rate


# --- payment-id ---

@pytest.mark.parametrize(("params", "confidence", "answer", "limit"), [
    ("Is 4111 1111 1111 1111 valid?", 0.99, "Yes, the card number 411111••••••1111 is structurally valid: it passes the Luhn check and is a 16-digit Visa number.", None),
    ("Is the card 4111-1111-1111-1112 valid?", 0.99, "No, the card number 411111••••••1112 is not valid: it fails the Luhn check.", None),
    ("Check card number 411111111111116", 0.99, "No, the card number 411111•••••1116 is not valid: Visa numbers have 13, 16, 19 digits, this one has 15.", None),
    ("Is card 9999999999999999006 valid?", 0.5, "Yes, the card number 999999•••••••••9006 is structurally valid: it passes the Luhn check.",
     "Its prefix is in no network range listed here, so the network is not named."),
    ({"bin": "9999999999"}, 0.5, "No, the card number 9999999999 is not valid: card numbers have 12, 13, 14, 15, 16, 17, 18, 19 digits, this one has 10.",
     "Its prefix is in no network range listed here, so the network is not named."),
    ({"bin": "41111111"}, 0.85, "Yes, BIN 41111111 is a valid Visa prefix: it falls in a range Visa publishes.", "A BIN has no check digit, so only its range is checked."),
    ({"bin": "99999912"}, 0.85, "No, BIN 99999912 is not a valid card prefix: it falls in no published card network range.", None),
    ("Is DE89 3704 0044 0532 0130 00 ok to pay?", 0.99, "Yes, the IBAN DE89370400440532013000 is structurally valid: its check digits leave 1 under mod 97 and it "
     "has the 22 characters DE uses. Its bank code is 37040044.", None),
    ("Is DE89370400440532013001 a valid IBAN?", 0.99, "No, the IBAN DE89370400440532013001 is not valid: its check digits fail the mod 97 test (remainder 28, not 1). "
     "The check digits it needs are 62, not 89. Its length is right: 22 characters, DE uses 22. Its bank code is 37040044.", None),
    ("Is the IBAN GB08WEST12345698765 valid?", 0.99, "No, the IBAN GB08WEST12345698765 is not valid: GB IBANs have 22 characters, this one has 19.", None),
    ("Is NO93 8601 1117 947 a correct IBAN?", 0.99, "Yes, the IBAN NO9386011117947 is structurally valid: its check digits leave 1 under mod 97 and it "
     "has the 15 characters NO uses. Its bank code is 8601.", None)])
def test_payment_id_sentence(params, confidence, answer, limit):
    body = ask("payment-id", params)
    valid = answer.startswith("Yes")
    assert (body["answer"], body["confidence"]) == (answer, confidence)
    assert (body["valid"], body["verdict"]) == (valid, "valid" if valid else "invalid")
    assert limit in body["limits"] if limit else not any("listed here" in line or "table here" in line for line in body["limits"])


@pytest.mark.parametrize("question", ["Is 021000021 a card?", "Is this routing number ok?", "Are these cards good?", "Order AB12 CDEF GHIJ KLMN arrived"])
def test_payment_id_does_not_guess_the_kind(question):
    assert ask("payment-id", question)["verdict"] == "insufficient_input"


@pytest.mark.parametrize("digits", ["122105155", "111000025", "322271627", "121000248", "031201360"])   # routing numbers banks publish as their own
def test_published_routing_numbers_pass(digits):
    assert bayaran.aba(digits) == (True, True)


@pytest.mark.parametrize(("head", "assigned"), [("00", True), ("12", True), ("13", False), ("20", False), ("21", True), ("32", True), ("33", False), ("60", False),
                                                ("61", True), ("72", True), ("73", False), ("79", False), ("80", True), ("81", False)])
def test_routing_symbols_at_the_edges_of_each_range(head, assigned):
    assert bayaran.aba(f"{head}0000000")[1] is assigned


def test_iban_remainder_and_length_must_be_exact():
    assert not bayaran.iban("GB81WEST12345698765432").checksum_ok                # remainder 0, not 1
    longer = bayaran.iban("GB37WEST1234569876543210")                            # remainder 1, two characters too many
    assert longer.checksum_ok and longer.length_ok is False


# --- hashprice ---

def test_hashprice_sentence_and_figures():
    body = ask("hashprice", {"block_height": "600000"})
    paid = "The block paid 12.53764047 BTC (12.5 subsidy + fees) at difficulty 13,008,091,666,972, an implied network hashrate of 93.12 EH/s."
    assert body["answer"] == f"The Bitcoin hashprice at block 600000 was 1,938,903.1 sats per PH/s per day ($155.11 at $8,000 per BTC on 17 October 2019). {paid}"
    assert (body["confidence"], body["btc_usd"], body["hashprice_usd_per_ph_day"]) == (0.85, 8000.1, 155.114187)
    without = ask("hashprice", {"block_height": "600000"}, Replay("hashprice", drop=("historical-price",)))
    assert without["answer"] == f"The Bitcoin hashprice at block 600000 was 1,938,903.1 sats per PH/s per day. {paid}"
    assert (without["confidence"], without["btc_usd"], without["hashprice_usd_per_ph_day"]) == (0.5, None, None)


@pytest.mark.parametrize("reply", [{"prices": []}, {"prices": [{"USD": 0}]}, {}])
def test_hashprice_without_a_price_in_the_reply_gives_no_dollars(reply):
    class NoPrice(Replay):
        async def fetch(self, source, **more):
            return SimpleNamespace(json=lambda: reply) if source == "btc-price" else await super().fetch(source, **more)
    body = ask("hashprice", {"block_height": "600000"}, NoPrice("hashprice"))
    assert body["btc_usd"] is None and "$" not in body["answer"]


# --- wallet-balance ---

HOLDER = "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"
SIX, NO_CHAIN = "Shown to 6 decimals; raw_balance holds every unit.", "No chain was named, so Ethereum is used."


@pytest.mark.parametrize(("params", "confidence", "answer", "limits"), [
    ({"address": "vitalik.eth", "chain": "ethereum"}, 0.85, "vitalik.eth (0xd8dA…6045) holds 5.992277 ETH on Ethereum at block 26,711,174.", [SIX]),
    ({"address": "vitalik.eth", "chain": "ethereum", "token": "eth"}, 0.85, "vitalik.eth (0xd8dA…6045) holds 5.992277 ETH on Ethereum at block 26,711,174.", [SIX]),
    ({"address": "vitalik.eth", "chain": "ethereum", "token": "native"}, 0.85, "vitalik.eth (0xd8dA…6045) holds 5.992277 ETH on Ethereum at block 26,711,174.", [SIX]),
    ({"address": "vitalik.eth", "chain": "polygon"}, 0.5, "vitalik.eth (0xd8dA…6045) holds 593.34949 POL on Polygon at block 99,694,745.",
     ["vitalik.eth was resolved on Ethereum; the same address is read on Polygon.", SIX]),
    ({"address": "vitalik.eth", "chain": "base", "token": "USDC"}, 0.5, "vitalik.eth (0xd8dA…6045) holds 91.977095 USDC on Base at block 75,286,374.",
     ["vitalik.eth was resolved on Ethereum; the same address is read on Base."]),
    ({"address": HOLDER, "chain": "base", "token": "USDC"}, 0.85, f"{HOLDER} holds 91.977095 USDC on Base at block 75,286,374.", []),
    ("How much ETH does 0x00000000219ab540356cBB839Cbe05303d7705Fa hold?", 0.5,
     "0x00000000219ab540356cBB839Cbe05303d7705Fa holds 95,066,665.454634 ETH on Ethereum at block 26,711,174.", [NO_CHAIN, SIX])])
def test_wallet_sentence(params, confidence, answer, limits):
    body = ask("wallet-balance", params)
    assert (body["answer"], body["confidence"]) == (answer, confidence)
    assert [line for line in body["limits"] if not line.startswith("A balance changes")] == limits


def test_a_chain_not_read_is_named_back():
    assert "not dogechain)" in ask("wallet-balance", {"address": HOLDER, "chain": "dogechain"})["answer"]


def test_a_token_without_a_symbol_is_still_counted(monkeypatch):
    monkeypatch.setattr(evm, "text_of", lambda _: "")
    assert "holds 91.977095 tokens on Base" in ask("wallet-balance", {"address": HOLDER, "chain": "base", "token": "USDC"})["answer"]


@pytest.mark.parametrize(("replies", "found", "reason"), [(["0x"], None, "no resolver"), (["0x" + "0" * 64], None, "no resolver"),
                                                          (["0x" + "1".zfill(64), "0x"], None, "no Ethereum address"),
                                                          (["0x" + "1".zfill(64), "0x" + "0" * 64], None, "no Ethereum address"),
                                                          (["0x" + "1".zfill(64), "0x" + "2".zfill(64)], "0x" + "2".zfill(40), "")])
def test_an_ens_name_needs_a_resolver_and_an_address(monkeypatch, replies, found, reason):
    left = list(replies)

    async def call(*args):
        return left.pop(0), None
    monkeypatch.setattr(evm, "call", call)
    address, why = asyncio.run(ens.resolve(None, "name.eth", 1))
    assert address == found and reason in why and bool(why) == (found is None)


# --- return-window ---

@pytest.mark.parametrize(("question", "tail"), [
    ("I bought a TV at Walmart on 2026-11-28. Can I still return it?", "From 2026-11-28, the last day is 2026-12-28 (2 days from today)."),
    ("I bought a TV at Walmart on 2026-11-26. Can I still return it?", "From 2026-11-26, the last day is 2026-12-26 (0 days from today)."),
    ("I bought a TV at Walmart on 2026-11-20. Can I still return it?", "From 2026-11-20, the last day is 2026-12-20, 6 days ago.")])
def test_the_last_day_is_told_from_today(question, tail):
    assert ask("return-window", question)["answer"].endswith(tail)


@pytest.mark.parametrize(("question", "verdict", "words"), [
    ("Can I return a sweater to Costco?", "no_time_limit", "Costco sets no time limit for returns of most items."),
    ("Can I return a gift card to Costco?", "no_window", "Costco does not take returns of gift cards and tickets, or gives no window for them."),
    ("Can I return a gift card to Apple?", "no_window", "does not take returns of gift cards, or gives no window for them.")])
def test_no_limit_and_no_returns_are_told_apart(question, verdict, words):
    body = ask("return-window", question)
    assert body["verdict"] == verdict and body["answer"].endswith(words)
