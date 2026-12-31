"""Shapes of question the node asks in its epochs, reworded: two versions of a small function, a tariff excerpt, a Tether allowance, records and scans that the question
brings along, fixed compensation for a flight, two exchange rates, a tax ID and a citation. The sources are small stand-ins; no network."""
import asyncio
import datetime as dt
import json

import pytest

from app import run
from servis import bin_stock, dns_records, tx_receipt, validator_duty
from teras import (
    cukaias,
    dnstampal,
    hakterbang,
    imbasport,
    kelulusanusdt,
    kodkecil,
    pasarzon,
    petikdoi,
    petunjuk,
    petunjukcuci,
    profil,
    rekodnama,
    rekodtampal,
    tariftampal,
    telemetriip,
    tukarmata,
)
from teras.katalog import live
from ujian.pantas import filled, within
from ujian.test_soalan_nod_7 import Silent, said


class Source(Silent):
    """Answers the addresses that hold a part of the text given; any other is not found."""

    def __init__(self, **held):
        super().__init__()
        self.held = held

    async def _http(self, method, url, headers, body):
        found = next((value for part, value in self.held.items() if part in url), None)
        return (200, json.dumps(found).encode()) if found is not None else (404, b"")


def told(service, question, client, **params):
    return asyncio.run(run(live()[service], {"question": question, **params}, client))


# --- test-regression: two versions of a function ---

def versions(old, new, tests):
    return f"Which of the tests regress? OLD: {old} NEW: {new} Tests: {tests}"


def test_two_versions_are_worked_out_for_each_test():
    body = said("test-regression", versions(
        "def cut(s, n=2): head = s[:n] return head, len(s) - n if len(s) > n else 0", "def cut(s, n=2): head = s[:n] return head, len(s) - n",
        "T1: cut('abcd') == ('ab', 2) T2: cut('a') == ('a', 0) T3: cut('abc', 1) == ('a', 2)"))
    assert body["answer"].startswith("Yes, 1 regression: T2 passed with the old code and fails with the new one. T2 now gives ('a', -1) instead of ('a', 0). Unchanged: "
        r"T1, T3.")
    assert (body["verdict"], body["failing_tests"], body["regression_found"], body["tests_run"]) == ("fail", ["T2"], True, 3)


@pytest.mark.parametrize("old, new, tests, start, failing", [
    ("def top(x): return max(x)", "def top(x): return sorted(x)[-1]", "T1: top([3, 9, 4]) == 9 T2: top([1]) == 1",
     "No regression: every test passes with the old code and still passes with the new one.", []),
    ("def mean(x): return sum(x) if not x else sum(x) / len(x)", "def mean(x): return sum(x) / len(x)", "mean([]) == 0",
     "Yes, 1 regression: the test passed with the old code and fails with the new one. The test now raises ZeroDivisionError instead of 0.", ["the test"]),
    ("def off(p): return p * 0.8", "def off(p): return p - p // 5", "T1: off(50) == 40 T2: off(50) == 40.0",
     "Yes, 1 regression: T2 passed with the old code and fails with the new one. T2 now gives 40 instead of 40.0. Fixed: T1.", ["T2"]),
    ("def big(n): return n > 5", "def big(n): return n >= 5", "T1: big(5) == False T2: big(4) == False T3: big(5) == False",
     "Yes, 2 regressions: T1 and T3 passed with the old code and fail with the new one.", ["T1", "T3"]),
    ("def low(s): return s.upper()", "def low(s): return s.title()", "T1: low('ab') == 'ab'", "No regression: no test passed with the old code. Failing before and after: "
        r"T1.", []),
    ("def tag(k): if k > 2: return 'many' return 'few'", "def tag(k): return 'many' if k > 3 else 'few'", "T1: tag(3) == 'many' T2: tag(1) == 'few'",
     "Yes, 1 regression: T1 passed", ["T1"]),
    ("def end(s): if not s: return '' return s[-1]", "def end(s): return s[-1]", "test_one: end('ab') == 'b' test_none: end('') == ''",
     "Yes, 1 regression: test_none passed with the old code and fails with the new one. test_none now raises IndexError instead of ''. Unchanged: test_one.", ["test_none"])])
def test_what_changed_is_named(old, new, tests, start, failing):
    body = said("test-regression", versions(old, new, tests))
    assert body["answer"].startswith(start) and body["failing_tests"] == failing, body["answer"]


@pytest.mark.parametrize("old, new, tests", [
    ("def f(x): return open(x)", "def f(x): return x", "f('a') == 'a'"),                                    # not a listed function
    ("def f(x): return x.__class__", "def f(x): return x", "f(1) == 1"),
    ("def f(x): return [x] * 9999", "def f(x): return x", "f(1) == 1"),
    ("def f(x): return 9 ** x", "def f(x): return x", "f(1) == 1"),                                          # powers are not followed
    ("def f(x): return x * x * x * x", "def f(x): return x", "f(99999) == 1"),                               # beyond the limit on size
    ("def f(*x): return x", "def f(x): return x", "f(1) == 1"),
    ("def f(x): return '%d' % x", "def f(x): return x", "f(1) == 1"),
    ("def f(x): return x", "def f(x): return x", "g(1) == 1"),                                               # another function is called
    ("def f(x): return x", "def f(x): return x", "f(1) == y"),
    ("def f(x): while x: x = x - 1 return x", "def f(x): return x", "f(1) == 1")])
def test_code_that_the_reader_does_not_follow_is_left_alone(old, new, tests):
    assert kodkecil.read(versions(old, new, tests)) is None


def test_a_regression_is_told_in_one_sentence_with_the_tests_beside_it():
    body = said("test-regression", "Before: test_a passed, test_b passed, test_c failed. After: test_a passed, test_b failed, test_c failed. Regression?")
    assert body["answer"] == "Yes, regression in test_b (pass to fail); test_a passes on both; test_c already failed before."


def test_endless_work_stops():
    def asked(count):
        return versions("def f(x): return sum([sum([j for j in x]) for i in x])", "def f(x): return 1", f"f([{', '.join('1' * count)}]) == 1")
    assert kodkecil.read(asked(3)) and kodkecil.read(asked(60)) is None


def test_an_error_is_not_the_value_none():
    assert kodkecil.read(versions("def f(x): return x[0]", "def f(x): return None", "f([]) == None"))[0][1:3] == (False, True)


# --- fare-rules: a tariff excerpt ---

HEADS = "Excerpt: 'BAGGAGE: {}. CHANGES: {}. CANCELLATIONS/REFUNDS: {}.' What applies?"


@pytest.mark.parametrize("changes, refund, start, back, fees", [
    ("Permitted for NZD 95 plus fare difference", "Refundable before departure less a NZD 210 penalty; after departure non-refundable",
     "Yes, it is refundable before departure, less a cancellation penalty of NZD 210.00, and not after it.", True, (95, 210)),
    ("Free of charge", "Refunds are permitted without a fee", "Yes, it is refundable before departure, without a penalty.", True, (0, 0)),
    ("Not permitted", "Non-refundable", "No, the fare is non-refundable.", False, (None, None))])
def test_a_tariff_excerpt_is_told_by_its_headings(changes, refund, start, back, fees):
    body = said("fare-rules", HEADS.format("one bag of 20 kg", changes, refund), fare="Q7")
    assert start.split(", ", 1)[1].split(".")[0] in body["answer"].replace("It is", "it is").replace("The fare", "the fare") and f"Changes: {changes}." in body["answer"]
    assert (body["refundable"], (body["change_fee"], body["cancellation_fee"])) == (back, fees) and body["fare"] == "Q7"


@pytest.mark.parametrize("question", [
    "BAGGAGE: one bag. CHANGES: EUR 40. Can I get a refund?",                                                   # no heading for refunds
    "REFUNDS: Refundable. Can I change it?",                                                                    # one heading only
    HEADS.format("one bag", "EUR 40", "Refundable before departure, but promo fares are non-refundable"),        # it says both
    HEADS.format("one bag", "EUR 40", "See the airline's page"), HEADS.format("one bag", "EUR 40", "Refundable " + "x" * 400)])
def test_an_unclear_excerpt_is_left_to_the_other_readers(question):
    assert tariftampal.read(question) is None


# --- tx-risk: a second approval of USDT ---

def test_why_a_second_approval_of_tether_fails():
    body = said("tx-risk", "Why does USDT.approve(vault, 75_500_000) revert on mainnet while the current allowance is 20,000,000?")
    assert "and here 20,000,000 is still active" in body["answer"] and "send approve(vault, 0) first" in body["answer"]
    assert "approve(vault, 75500000) (75.5 USDT)." in body["answer"] and (body["verdict"], body["risk_level"]) == ("reverts", "LOW")


@pytest.mark.parametrize("question", [
    "Why does USDT.approve(vault, 0) fail while the current allowance is 20000000?", "Why does USDT.approve(vault, 5000000) fail when the current allowance is 0?",
    "Why does USDC.approve(vault, 5000000) fail while the current allowance is 20000000?", "Why does USDT.approve(vault, 5000000) fail on Polygon while the current "
        r"allowance is 2?",
    "Is USDT.approve(vault, 5000000) with an existing allowance of 2 usual?", "Why does USDT.approve(vault, 5000000) fail?"])
def test_other_approvals_are_not_explained_that_way(question):
    assert kelulusanusdt.read(question) is None


# --- wash-trading: figures as name=value ---

@pytest.mark.parametrize("figures, verdict, share", [
    ("round_trip_volume_pct=0.66, buyers=12", "wash_trading", 66), ("circular_ratio: 31, shared_funder_ratio: 0.7", "wash_trading", 31),
    ("circular_ratio: 31, shared_funder_ratio: 0.1", "likely_wash_trading", 31), ("self_trade_share=4%, weibull_arrival_k=0.6", "organic", 4)])
def test_named_ratios_are_graded_by_the_round_trips(figures, verdict, share):
    body = said("wash-trading", f"Judge this pair: {figures}.")
    assert (body["verdict"], body["wash_volume_pct"]) == (verdict, share) and f"{share} % of the volume is round trips" in body["answer"]


@pytest.mark.parametrize("figures", ["buyers=12, sellers=9", "round_trip_volume_pct=0.66", "round_trip_volume_pct=0.6, circular_ratio=0.2, buyers=3",
                                     "round_trip_volume_pct=140, buyers=3", "round_trip_volume_pct=0.6, shared_funder_ratio=300"])
def test_ratios_that_do_not_decide(figures):
    assert petunjukcuci.read(figures) is None


def test_the_rhythm_of_the_orders_is_told_in_words():
    assert [petunjukcuci.read(f"loop_share=0.3, weibull_arrival_k={k}").signs[-1].split(" (")[0] for k in ("2.2", "1.0", "0.5")] == [
        "the orders arrive at even, machine-like steps", "the orders arrive at random, as independent traders do", "the orders arrive in bursts"]


# --- vendor-check: a US tax ID ---

HOLDINGS = {"name": "Tern Harbor Foods Inc.", "ein": "470011223"}


@pytest.mark.parametrize("ein, held, start, valid", [
    ("47-0011223", HOLDINGS, "The tax ID is right: 47-0011223 is the employer number of Tern Harbor Foods Inc.", True),
    ("98-7654321", HOLDINGS, "No, do not pay this invoice: the tax ID 98-7654321 is not that of Tern Harbor Foods Inc. The SEC's record (CIK 55501) gives 47-0011223.", False),
    ("47-0011223", HOLDINGS | {"ein": None}, "Cannot tell: the SEC's record of Tern Harbor Foods Inc.", None),
    ("47-0011223", HOLDINGS | {"ein": "000000000"}, "Cannot tell: the SEC's record", None)])
def test_a_tax_id_is_set_beside_the_record_of_the_sec(ein, held, start, valid):
    body = told("vendor-check", f"Payee Tern Harbor Foods (CIK 55501) sends EIN {ein}. Pay?", Source(CIK0000055501=held), vendor="Tern Harbor Foods")
    assert body["answer"].startswith(start) and body["valid"] is valid and body["evidence"][0]["source"].startswith("US SEC EDGAR")


def test_a_cik_the_sec_does_not_know_and_questions_without_both_numbers():
    body = told("vendor-check", "Payee (CIK 55502) sends EIN 47-0011223. Pay?", Source(), vendor="Tern")
    assert "a CIK number that the SEC knows (55502 is not one)" in body["answer"]
    assert cukaias.read("EIN 47-0011223, valid?") is None and cukaias.read("CIK 55501, EIN 47-0011223 or EIN 47-0011224?") is None


# --- travel-disruption: fixed compensation ---

@pytest.mark.parametrize("question, owed, words", [
    ("EU261: cancelled 5 days before departure after a bird strike. Is EUR 400 owed?", False, "No, the fixed compensation of EUR 400 is not owed: the cancellation comes "
        r"from a bird strike"),
    ("UK261: cancelled 24 hours before departure for low bookings. Am I owed £350?", True, "Yes, the fixed compensation of GBP 350 is owed: the cancellation comes from "
        r"low bookings"),
    ("EC 261: cancelled with 15 days' notice, crew shortage. Compensation?", False, "were told 15 days before departure"),
    ("EU261: my flight was delayed by 4 hours, crew shortage. Compensation?", True, "the delay comes from a lack of crew"),
    ("EC261: I landed 5 hours late after an air traffic control strike. Do I get EUR 250?", False, "the delay comes from a decision of air traffic control"),
    ("UK261: cancelled one week before departure due to pilot sickness. Owed?", True, "and the notice of 7 days is less than 14"),
    ("EU261: delayed 2 hours by a technical fault. Compensation?", False, "the delay is 2 hours, and it starts at 3 hours late")])
def test_the_facts_decide_the_fixed_compensation(question, owed, words):
    body = said("travel-disruption", question)
    assert words in body["answer"] and body["compensation_owed"] is owed and body["verdict"] == ("compensation_owed" if owed else "no_compensation")


@pytest.mark.parametrize("question", [
    "Cancelled 5 days before departure after a storm. Compensation?", "EU261: cancelled 5 days before departure. Compensation?",
    "EU261: cancelled 5 days before departure after a storm and an engine fault. Compensation?", "EU261: technical fault, compensation?"])
def test_a_claim_without_the_deciding_facts_is_not_decided(question):
    assert hakterbang.read(question) is None


# --- threat-ip: a scan, a private address, a named list ---

def test_a_scan_is_told_worst_first():
    body = said("threat-ip", "Review: 2222/tcp open ssh OpenSSH 8.9p1 8080/tcp open http nginx 1.19.2 21/tcp open ftp ProFTPD 1.3.5 3306/tcp open mysql")
    assert body["answer"].startswith("Critical: ProFTPD 1.3.5 on 21/tcp") and [row["port"] for row in body["services"]] == ["21/tcp", "2222/tcp", "8080/tcp", "3306/tcp"]
    assert body["verdict"] == "critical" and "Nothing well known is listed here for mysql on 3306/tcp." in body["answer"]


@pytest.mark.parametrize("banner, cve", [
    ("Apache httpd 2.4.50", "CVE-2021-41773 and CVE-2021-42013"), ("Apache httpd 2.4.51", None), ("OpenSSH 9.7p1", "CVE-2024-6387"), ("OpenSSH 9.8p1", None),
    ("OpenSSH 8.4p1", None), ("ProFTPD 1.3.5a", None), ("nginx 1.20.1", None), ("vsftpd 3.0.5", None), ("Exim smtpd 4.90", "CVE-2019-10149"),
    ("Samba smbd 4.5.9", "CVE-2017-7494"), ("Samba smbd 4.5.12", None), ("Samba smbd 4.4.16", None), ("Samba smbd 4.6.3", "CVE-2017-7494"), ("Samba smbd 4.6.4", None)])
def test_only_the_versions_concerned_are_named(banner, cve):
    (_, _, known), = imbasport.read(f"8/tcp open some {banner}")
    assert (known and known["cve"]) == cve


def test_a_banner_ends_where_the_sentence_goes_on():
    assert [row[1] for row in imbasport.read("25/tcp open smtp Exim smtpd 4.89, 80/tcp open http Apache httpd 2.4.62. Which one first?")] == ["Exim smtpd 4.89", "Apache "
        r"httpd 2.4.62"]


def test_a_private_address_is_no_botnet_and_a_named_list_counts():
    body = said("threat-ip", "Is 192.168.4.9 a malware host? true or false")
    assert body["malicious"] is False and body["answer"].startswith("No (malicious: false): 192.168.4.9 is a private address")
    assert said("threat-ip", "What is 192.168.4.9?")["malicious"] is None
    body = said("threat-ip", "Rate 198.41.0.9 from telemetry: [Tor exit relay, listed on Feodo Tracker]. Verdict (HIGH_RISK, BENIGN, RESERVED_BOGON or INTERNAL_PRIVATE).")
    assert body["answer"].startswith("HIGH_RISK") and "listed on Feodo Tracker" in body["answer"]
    assert telemetriip.LISTED.findall("not listed on Spamhaus, never listed on Feodo") == []


# --- invoice-match: booked at one rate, paid at another ---

RATES = "PO in GBP for GBP 9,000.00 (booked at corporate rate GBP/EUR {} = €{}). Spot settlement rate is GBP/EUR {} = €{}. Realized FX gain or loss?"


@pytest.mark.parametrize("figures, loss, words", [
    (("1.1500", "10,350.00", "1.1700", "10,530.00"), 180, "The realized FX loss is EUR 180.00"), (("1.1700", "10,530.00", "1.1500", "10,350.00"), -180, "credit FX gain "
        r"EUR 180.00."),
    (("1.1500", "10,350.00", "1.1500", "10,350.00"), 0, "There is no realized FX gain or loss")])
def test_two_rates_make_a_gain_or_a_loss(figures, loss, words):
    body = said("invoice-match", RATES.format(*figures))
    assert words in body["answer"] and float(body["fx_loss"]) == loss


def test_a_rate_that_names_the_foreign_coin_last():
    body = said("invoice-match", "PO-19 for SEK 80,000.00 was booked at EUR/SEK 11.2000 = €7,142.86. The bank settled at EUR/SEK 11.4000 = €7,017.54. FX gain or loss?")
    assert "The realized FX gain is EUR 125.32" in body["answer"]


@pytest.mark.parametrize("figures", [("1.1500", "10,350.00", "1.1700", "10,531.00"), ("1.1500", "11,350.00", "1.1700", "10,530.00")])
def test_an_amount_that_does_not_fit_its_rate_is_left_alone(figures):
    assert tukarmata.read(RATES.format(*figures)) is None


# --- document-seal: a citation ---

WORK = {"message": {"DOI": "10.5555/tide.77", "title": ["Tidal rhythms in small "
    r"harbours"], "author": [{"family": "Okafor", "given": "Ada"}, {"family": "Lind", "given": "Per"}],
                    "container-title": ["Journal of Harbours"], "issued": {"date-parts": [[2019, 3, 1]]}, "type": "journal-article"}}


@pytest.mark.parametrize("cited, start, genuine", [
    ("Okafor, 'Tidal rhythms in small harbours'", "Yes, the citation is genuine: Crossref registers the DOI 10.5555/tide.77", True),
    ("Marchetti, 'Tidal rhythms in small harbours'", "No, not as written: the title fits the DOI 10.5555/tide.77, but its author is Okafor and others", False),
    ("Okafor, 'Glaciers of the southern Andes'", "No, the citation is wrong: the DOI 10.5555/tide.77 belongs to another work", False),
    ("Okafor, 'Tidal rhythm of a small harbour'", "Partly: the DOI 10.5555/tide.77 exists and its title is close", None),
    ("Okafor", "The DOI 10.5555/tide.77 exists: it belongs to “Tidal rhythms in small harbours”", None)])
def test_a_citation_is_held_against_the_record(cited, start, genuine):
    body = told("document-seal", f"Is this citation genuine? {cited}, DOI 10.5555/tide.77.", Source(works=WORK))
    assert body["answer"].startswith(start) and body["authentic"] is genuine, body["answer"]


def test_a_doi_that_nobody_registered_and_questions_without_one():
    body = told("document-seal", "Is this reference real? Okafor, 'Tidal rhythms', DOI 10.5555/none.1.", Source())
    assert body["answer"].startswith("Not confirmed: Crossref holds no work with the DOI 10.5555/none.1.") and body["authentic"] is None
    assert petikdoi.read("Is this citation genuine? Okafor, 'Tidal rhythms'.") is None


# --- mail-auth: records in the question ---

@pytest.mark.parametrize("record, words", [
    ("v=DMARC1; p=none", "Subdomains inherit p=none, because there is no sp= tag. Alignment is relaxed for both DKIM (adkim=r) and SPF (aspf=r), the default without "
        r"those tags."),
    ("v=DMARC1; p=reject; sp=none; adkim=s; aspf=s; pct=30", "sp=none. Alignment is strict for both DKIM (adkim=s) and SPF (aspf=s). The policy covers 30 % of the mail "
        r"that fails.")])
def test_a_snapshot_is_read_and_nothing_is_looked_up(record, words):
    body = said("mail-auth", f"Recorded table: _dmarc.reef.example | `{record}`. State the policy.", domain="reef.example")
    assert words in body["answer"] and body["lookup_ok"] is True


@pytest.mark.parametrize("status, answer, ok, words", [
    (0, '"Answer": [{"data": "10 mx.reef.example."}]', True, "Yes, the captured lookup succeeded: Status 0 is NOERROR."), (0, '"Question": []', True, "shows no Answer part"),
    (3, '"Question": []', False, "No, the captured lookup failed: Status 3 is NXDOMAIN. The name does not exist."), (2, '"Question": []', False, "Status 2 is SERVFAIL.")])
def test_the_status_of_a_captured_reply(status, answer, ok, words):
    body = said("mail-auth", f'Captured reply for reef.example: {{"Status": {status}, {answer}}}. Did the lookup work?', domain="reef.example")
    assert words in body["answer"] and body["lookup_ok"] is ok


def test_a_pass_for_the_senders_own_domain_does_not_clear_the_message():
    text = "Mail from 'Reef Bank' <desk@reef-alerts.example> where SPF and DKIM pass for reef-alerts.example. {} Weigh it."
    body = said("mail-auth", text.format("The button leads to 'pay-now.example'."), domain="reef-alerts.example")
    assert body["verdict"] == "phishing_likely" and "only holds the name Reef" in body["answer"]
    assert "the link goes to pay-now.example, not to reef-alerts.example" in body["answer"]
    assert "the Received path is forged" in dnstampal.weighed(text.format("There is a forged Received line.")).text
    assert dnstampal.weighed("Mail from 'Desk' <desk@reef.example> where SPF and DKIM pass for reef.example. The link goes to 'www.reef.example'.") is None
    assert dnstampal.weighed(text.replace("pass for reef-alerts.example", "pass for other.example")) is None


# --- ip-location, dns-records, grid-price, company-enrich ---

PLACE = {"query": "198.41.0.9", "city": "Turku", "regionName": "Southwest Finland", "country": "Finland", "lat": 60.45, "lon": 22.27}


def test_the_place_record_of_the_question_is_told():
    text = f"Which city? Cached geo.example.com record of 2026-05-04: {json.dumps(PLACE)}"
    assert rekodtampal.told(rekodtampal.read(text, "198.41.0.9"), "198.41.0.9") == (
        "198.41.0.9 is located in Turku, Southwest Finland, Finland (latitude 60.45, longitude 22.27), by the geo.example.com record of 2026-05-04 in the question.")
    assert rekodtampal.read(text, "198.41.0.8") is None and rekodtampal.read(f"{text} {json.dumps(PLACE)}", "198.41.0.9") is None
    assert rekodtampal.read('{"query": "198.41.0.9", "city": "Turku"}', "198.41.0.9") is None


def test_the_types_the_question_names_come_before_the_usual_one():
    assert rekodnama.types("A", "Which name servers or mail records does it return?") == ["NS", "MX"]
    assert rekodnama.types("A", "Which A records and name servers?")[0] == "A" and rekodnama.types("A", "What does it return?") == ["A"]
    assert rekodnama.types("A", "Look up the A and AAAA records.") == ["A", "AAAA"]
    assert dns_records.WORDS["MX"].endswith("record)s?")


def test_the_lowest_and_highest_price_of_a_day():
    zone, start = dt.UTC, dt.datetime(2026, 5, 4, tzinfo=dt.UTC)
    table = {start + dt.timedelta(minutes=15 * at): float(40 + at % 7 + (30 if at == 50 else -25 if at in (9, 10) else 0) - (at == 10)) for at in range(96)}
    hours = {start + dt.timedelta(hours=at): sum(table[start + dt.timedelta(hours=at, minutes=15 * part)] for part in range(4)) / 4 for at in range(24)}
    for word, pick, clock in (("lowest", min, "02:15 to 02:30"), ("maximum", max, "12:30 to 12:45")):
        found = pasarzon.extreme(pasarzon.EXTREME.search(f"the {word} day-ahead price"), table, hours, start, ("Norway", "Oslo"), zone, None, [], 43.0)
        assert found.price == pick(table.values()) and f"from {clock} Oslo time" in found.text and "whole hour was" in found.text
    assert not pasarzon.EXTREME.search("the average price") and not pasarzon.EXTREME.search("the highest demand")


def test_a_country_behind_the_name_and_the_name_in_a_host():
    assert profil.BRANCH.fullmatch("Reef Foods (Norway)").groups() == ("Reef Foods", "Norway") and not profil.BRANCH.fullmatch("Reef Foods")
    assert [profil.label_of(host) for host in ("www.reef.co.jp", "reef.com", "shop.reef.com")] == ["reef", "reef", "reef"]


# --- small readers inside the services ---

def test_free_units_and_the_shortage():
    question = "We need 90 units. There are {} units on hand and 20 units are reserved. Report free units and shortage."
    assert said("bin-stock", question.format(80), sku="L1")["answer"].startswith("60 units are free, shortage 30 for the 90 needed.")
    assert said("bin-stock", question.format(200), sku="L1")["answer"].startswith("180 units are free, shortage 0 for the 90 needed.")
    assert not bin_stock.SHORTAGE.search("Is there a shortage?")


@pytest.mark.parametrize("held", ["Two of the closed bags are reserved for a client.", "Two closed bags are reserved.", "We reserved 2 bags."])
def test_reserved_bags_are_taken_off_however_they_are_told(held):
    assert said("bin-stock", f"On hand: 4 boxes, 5 bags per box and 6 pins per bag. {held} How many pins are free?", sku="P3")["available"] == 108


def test_an_amount_without_its_token_and_the_token_of_the_transfer():
    held = tx_receipt.claims_in("Verify a USDT transfer: claimed amount 1,250.75, paid by the client.", {"USDT", "BNB"}, "BNB", set())
    assert (str(held["amount"]), held["symbol"]) == ("1250.75", "USDT")
    assert "amount" not in tx_receipt.claims_in("Was the amount 40% of it?", {"USDT", "BNB"}, "BNB", set())


def test_a_balance_asked_in_eth_and_what_a_wish_reports():
    assert validator_duty.IN_ETH.search("Give the balance in ETH") and validator_duty.IN_ETH.search("ETH, not gwei") and not validator_duty.IN_ETH.search("in ETH and gwei")
    assert petunjuk.WISH.match("Help me compare this pack with the official record") and not petunjuk.WISH.match("The label is crooked")


def test_cargo_left_behind_raises_the_risk():
    body = said("shipment-delay", "Air cargo from Oslo to Doha: a smaller aircraft flies and part of the freight is offloaded. Will it be late?", shipment="air cargo "
        r"(Oslo to Doha)")
    assert body["verdict"] == "high" and "capacity cut" in body["answer"]


def test_a_token_seeded_with_the_clock_over_several_lines():
    code = "import random, time\n\ndef reset_token():\n    random.seed(time.time())\n    return random.getrandbits(64)"
    assert "CWE-338" in said("dependency-cve", f"Which weakness?\n\n{code}", target="reset_token")["answer"]


# --- time on long rows ---

LONG = {
    kodkecil.read: ("OLD: def f(x): return x NEW: def f(x): return x Tests: ", "f((", "f(1) == ", "T1: f([[", "((((", "OLD: def f(x): "),
    tariftampal.read: ("REFUNDS: ", "CHANGES: Non-refundable; ", "BAGGAGE: a REFUNDS: refundable after ", "REFUNDS: a BAGGAGE: x'" + " "),
    kelulusanusdt.read: ("USDT approve(", "allowance of ", "USDT approve(a, 1) allowance why ", "existing "),
    petunjukcuci.read: ("round_trip_pct=", "a_b_c_d", "1.1.1", "aaaa="),
    cukaias.read: ("EIN ", "tax ID number ", "CIK CIK ", "12-3456789"),
    hakterbang.read: ("EU261 owed late ", "delay 1 ", "airport was closure of ", "EU261 owed 1 hour long long "),
    imbasport.read: ("1/tcp open a ", "1/tcp open x Apache httpd ", "OpenSSH 9.", "1/tcp open a 1.1.1.1.1"),
    tukarmata.read: ("FX gain USD/EUR 1.10 = ", "FX ", "$1,000.00 ", "EUR/"),
    petikdoi.read: ("cited '", "10.1234/abc 'a, ", "DOI 10.1234/a \"", "paper "),
    lambda q: dnstampal.read(q, "x.example"): (
        "v=DMARC1; p=none; ", "'a' <a@", "link to ", "SPF and DKIM pass checks ", '"Status": 0 ', "forged a ", "link " + "a." * 5),
    lambda q: rekodtampal.read(q, "1.1.1.1"): ("{", '{"city": "a", ', "a.", "{}"),
    profil.BRANCH.fullmatch: ("a (", "A ", "( A"),
    pasarzon.EXTREME.search: ("lowest spot ", "lowest "),
    lambda q: tx_receipt.claims_in(q, {"USDT"}, "BNB", set()): ("amount ", "USDT token ", "amount 1,000"),
    lambda q: rekodnama.types("A", q): ("name ", "A ", "mail "),
    bin_stock.SHORTAGE.search: ("free ", "available "),
    petunjuk.WISH.match: ("please ", "  "),
    telemetriip.LISTED.findall: ("listed on ", "listed by A A ", "Aa ")}


@pytest.mark.parametrize("work, part", [pytest.param(work, part, id=f"{at}-{part[:18]!r}") for at, (work, parts) in enumerate(LONG.items()) for part in parts])
def test_long_rows_stay_quick(work, part):
    within(1.0, work, filled(part))
