"""Shapes of question the node asks in its epochs, in words of our own: several limits at once, downtime over some days, results written as changes, several sources, deadlines
in hours, two currencies, reported delays, a reply held against a timeout, vendor packets, winter figures and a forecast day by day. No network."""
import asyncio
import datetime as dt
import types
from decimal import Decimal

import pytest

from app import run
from servis import endpoint_health
from teras import (
    anakpanah,
    cuaca,
    duamatawang,
    duasyarat,
    hadmasa,
    harian,
    laporanlapangan,
    pakejvendor,
    polisijam,
    ribut,
    ributsalji,
    sumberteks,
    turunatas,
)
from ujian.pantas import filled, within
from ujian.test_soalan_nod_7 import LIVE, said
from ujian.test_soalan_nod_8 import asked
from ukur.rakaman import Replay

TODAY = dt.date(2026, 12, 31)


# --- sla-math: two limits, and downtime over some days ---

CALLS = "The desk promises an answer rate of at least 95% and an abandon rate {most}. June had 12,400 calls, 11,900 answered and {lost} abandoned. Kept?"


@pytest.mark.parametrize("question, answer", [
    (CALLS.format(most="below 3%", lost="410"), "No, the SLA was not met: the abandon rate is 3.3065% (410 of 12,400), over the limit of 3%; "
     "the answer rate is 95.9677% (11,900 of 12,400), at or above the minimum of 95%."),
    (CALLS.format(most="of at most 2.5%", lost="310"), "Yes, the SLA was met: the answer rate is 95.9677% (11,900 of 12,400), at or above the minimum of 95%; "
     "the abandon rate is 2.5% (310 of 12,400), within the limit of 2.5%."),
    ("The gateway needs a success rate of at least 99.9% and a timeout rate of no more than 0.05%. Of 200,000 requests 199,850 succeeded and 90 timed out. Met?",
     "Yes, the SLA was met: the success rate is 99.925% (199,850 of 200,000), at or above the minimum of 99.9%; "
     "the timeout rate is 0.045% (90 of 200,000), within the limit of 0.05%."),
    ("Contract with BOTH (a) hit ratio >= 90% AND (b) error rate <= 1%. 2 million requests total, 1.7 million hits, 30 thousand errors.",
     "The SLA was not met: the hit ratio is 85% (1,700,000 of 2,000,000), below the minimum of 90%; the error rate is 1.5% (30,000 of 2,000,000), over the limit of 1%.")])
def test_two_limits_and_their_counts(question, answer):
    body = said("sla-math", question)
    assert (body["answer"], body["confidence"]) == (answer, 0.99)


def test_names_of_limits_as_a_sentence_uses_them():
    told = duasyarat.read("Uptime was above 99% and errors below 1%. 5,000 requests, 20 errors, 4,990 uptime checks passed.")
    assert told.text.startswith("The SLA was met: the uptime is 99.8% (4,990 of 5,000)") and "the error rate is 0.4% (20 of 5,000)" in told.text


def test_a_limit_that_must_not_be_reached():
    assert not duasyarat.read(CALLS.format(most="below 2.5%", lost="310")).kept
    assert duasyarat.read(CALLS.format(most="of at most 2.5%", lost="310")).kept
    assert duasyarat.read("Hit rate at least 90%, error rate at most 1%. 1,000 requests, 900 hits, 5 errors.").kept
    assert not duasyarat.read("Hit rate above 90%, error rate at most 1%. 1,000 requests, 900 hits, 5 errors.").kept


@pytest.mark.parametrize("question", [
    "Either a cache hit rate >= 90% or an error rate <= 1% is enough. 1,000 requests, 850 cache hits, 5 errors.",
    CALLS.format(most="below 3%", lost="13,000"),                                       # more lost than there were calls
    CALLS.format(most="below 3%", lost="410") + " Last year 9,000 calls came.",         # a figure without a part
    CALLS.format(most="below 3%", lost="410") + " We were told 97%.",
    CALLS.format(most="below 3%", lost="13,000").replace("had", "handled"),
    "Limits: a speed rate below 1% and an error rate below 2%. 6 dogs, 5 errors, 1,000 requests in total.", "Error rate at most 1%. 1,000 requests, 5 errors.",
    "Limits: an error rate below 1% and an error share of all traffic below 2%. 1,000 requests, 5 errors, 6 dogs.",
    "Limits: an error rate below 1% and an error rate below 2%. 1,000 requests, 5 errors, 6 errors.",
    "Uptime at least 99.9%. 1,000 requests, 5 errors."])
def test_limits_that_are_not_read_as_a_pair(question):
    assert duasyarat.read(question) is None


def test_a_choice_of_limits_gets_no_verdict():
    body = said("sla-math", "Either a cache hit rate >= 90% or an error rate <= 1% is enough. 1,000 requests, 850 cache hits, 5 errors.")
    assert body["compliant"] is None and body["confidence"] <= 0.5


@pytest.mark.parametrize("question, uptime, kept", [
    ("Cluster 9-b: 12.5 minutes unavailable over a 30-day span (43,200 min) against 99.95%.", 99.971065, True),
    ("3.0 minutes down in a four-nines window of 28 days.", 99.99256, True), ("45 minutes of downtime in 30 days against 99.9%.", 99.895833, False),
    ("43.2 minutes of downtime in 30 days against 99.9%.", 99.9, True), ("Router was 2 hours down over the last 90 days. Contract 99.9%. Breach?", 99.907407, True)])
def test_downtime_over_some_days(question, uptime, kept):
    for service in ("sla-math", "endpoint-health"):
        body = said(service, question)
        assert (body["uptime_pct"], body["compliant"]) == (uptime, kept), body["answer"]
    assert "allows" in body["answer"]
    assert turunatas.read("3 minutes down in a four-nines window of 28 days.").target == Decimal("99.99")


@pytest.mark.parametrize("question", [
    "12 minutes down over 30 days (40,000 min) against 99.9%.", "12 minutes down over 30 days against 99.9% and 99.5%.", "12 minutes down over 30 days.",
    "12 minutes down over 30 days, all of it planned, against 99.9%.", "12 minutes down over 30 days against 99.9%, and 7 probes failed.",
    "40 hours down over 1 day against 99%.", "0 minutes down over 0 days against 99%."])
def test_downtime_that_is_not_read(question):
    assert turunatas.read(question) is None


# --- endpoint-health: a described check ---

@pytest.mark.parametrize("question, verdict, start", [
    ("TCP and TLS both work. The HTTP reply needs 14 s and is a 200. Our checker gives up after 5 s. Up or down?", "timeout",
     "Down for this monitor: the reply takes 14 s, longer than the 5 s timeout, so the check fails as a timeout. The 200 that comes afterwards does not count."),
    ("Our health check allows 3 seconds. The page took 2.1 seconds with HTTP 200. Healthy?", "up", "Up: HTTP 200 comes in 2.1 s, inside the 3 s timeout. It is slow"),
    ("The timeout is 10 seconds and the page took 800 ms with a 204. Is it up?", "up", "Up: HTTP 204 comes in 0.8 s, inside the 10 s timeout."),
    ("The check times out after 2 s; the page needed 1.9 s and gave 200. Is it healthy?", "up", "Up: HTTP 200 comes in 1.9 s, inside the 2 s timeout. It is slow"),
    ("Monitor has a 10 second limit. Service responds 503 after 1 second. Up or down?", "down", "Down: the reply comes in 1 s, inside the 10 s timeout, but HTTP 503"),
    ("Our timeout is 10 s. The API answered in 2 s with 404. Is it up?", "up", "Up but refusing: HTTP 404 comes in 2 s")])
def test_a_described_check(question, verdict, start):
    body = said("endpoint-health", question)
    assert body["verdict"] == verdict and body["answer"].startswith(start) and body["up"] is (verdict == "up"), body["answer"]


def test_an_address_that_is_asked_now_is_asked():
    text = "Is https://example.com up right now? Our timeout is 5 s and it took 3 s with 200."
    assert hadmasa.read(text) and endpoint_health.described(text) is None


def test_what_a_described_check_reaches():
    text, up, code, took = hadmasa.read("TCP connects and TLS works; the reply took 9 s with 200, timeout 4 s. Available?")
    assert (up, code, took) == (False, 200, 9000) and text.endswith("TCP and TLS work, so the server is reachable; it is too slow, not offline.")
    assert hadmasa.read("TLS works; the reply took 9 s, timeout 4 s. Is it up?")[0].endswith("TLS works, so the server is reachable; it is too slow, not offline.")


@pytest.mark.parametrize("question", [
    "TCP failed; the reply took 9 s, timeout 4 s. Is it up?", "The page took 2 s. Is it up?", "Timeout 4 s, the reply took 9 s, then 3 s. Is it up?",
    "Timeout 4 s, the reply took 9 s after two retries. Is it up?", "Timeout 4 s and the reply took 2 s. Is it up?", "Timeout 4 s, it took 2 s with 200, then 500. Is it up?",
    "Timeout 4 s, the reply took 9 s.", "Timeout 4 s, yesterday it took 2 s with 200. Is it up?"])
def test_a_check_that_is_not_read(question):
    assert hadmasa.read(question) is None


# --- test-regression: rows of changes ---

def test_rows_of_changes():
    body = said("test-regression", "Suite nightly: a_one: ok -> ok, a_two: red -> green, a_three: P>F, "
                "a_four: fail -> fail, a_five: pass -> skip, a_six: skip -> fail, a_seven: skip -> skip. Any regression?")
    assert body["answer"] == ("Yes, 1 test regressed: a_three. Fixed: a_two. Pass rate: 2 of 5 (40%), against 3 of 5 (60%) before. Failing before and after: a_four. "
                              "Failing now, not run before: a_six. No longer run: a_five.")
    assert (body["failing_tests"], body["fixed_tests"], body["still_failing"], body["missing_after"]) == (["a_three", "a_six"], ["a_two"], ["a_four"], ["a_five"])
    assert (body["failures_before"], body["failures_after"], body["tests_passing"], body["tests_run"]) == (2, 3, 2, 5)


def test_rows_in_the_field_for_the_change():
    body = said("test-regression", "What broke?", change="t_sum: P>F, t_div: P>P")
    assert body["verdict"] == "fail" and body["failing_tests"] == ["t_sum"]
    body = said("test-regression", "t_sum: P>F, t_div: P>P", change="t_sum: P>F, t_div: P>P")   # the same rows in both
    assert body["failing_tests"] == ["t_sum"]


def test_rows_from_the_newer_run_to_the_older_one():
    body = said("test-regression", "Listed as current -> baseline: t_sum F>P, t_div P>P. Did anything break?")
    assert body["verdict"] == "fail" and body["failing_tests"] == ["t_sum"]
    body = said("test-regression", "Listed as baseline -> current: t_sum F>P, t_div P>P. Did anything break?")
    assert body["verdict"] == "pass" and body["fixed_tests"] == ["t_sum"]


@pytest.mark.parametrize("question", [
    "a_one: P>F", "a_one: P>F, a_one: P>P", "a_one: P>F, a_two: P>maybe", "a_one: P>F, a_two: P>P, main -> release", "We moved test_a -> suite b and test_c -> suite d.",
    "a_one: p>f, a_two: p>p",
    "current -> head: a_one: P>F, a_two: P>P"])
def test_rows_that_are_not_read(question):
    assert anakpanah.read(question) is None


# --- text-overlap: several sources ---

HONEY = 'Source A: "Honey never spoils when it is kept sealed in a jar." Source B: "Bees visit two million flowers for a pound of it." '


@pytest.mark.parametrize("question, start, verdict", [
    (HONEY + 'Draft: "Honey never spoils when it is kept sealed in a jar and bees visit two million flowers for a pound of it."',
     "Yes, mosaic plagiarism is likely: 95.5 % of the checked text (21 of 22 words) stands word for word in the 2 sources (Source A 50 %, Source B 45.5 %).",
      "plagiarism_likely"),
    (HONEY + 'Draft: "Honey never spoils when it is kept sealed in a jar, says my aunt."', "Yes, plagiarism is likely:", "plagiarism_likely"),
    (HONEY + 'Draft: "Sugar keeps for years in a dry cupboard, and insects matter for orchards."', "No, no significant word-for-word copying was found: 0 %",
     "no_significant_overlap")])
def test_one_text_against_several_sources(question, start, verdict):
    body = said("text-overlap", question)
    assert body["answer"].startswith(start) and body["verdict"] == verdict, body["answer"]


def test_a_passage_with_its_source_is_no_plagiarism():
    body = said("text-overlap", HONEY + 'Draft: "Honey never spoils when it is kept sealed in a jar." The passage is properly cited.')
    assert body["verdict"] == "cited_overlap" and "properly cited" in body["answer"] and body["confidence"] <= 0.5


def test_words_found_in_both_sources_count_once():
    told = sumberteks.read('Source 1: "one two three four five" Source 2: "two three four five six" Copy: "one two three four five six"')
    assert sumberteks.measured(told, 4)[:4] == (100.0, 6, 6, [("Source 1", 83.3), ("Source 2", 83.3)])


@pytest.mark.parametrize("question", [HONEY, 'Source A: "one two three four" Draft: "one two three four"', HONEY + "Draft: one. Essay: two.",
                                      'Source A: "one two" Source A: "three four" Draft: "five six"'])
def test_sources_that_are_not_read(question):
    assert sumberteks.read(question) is None


# --- return-window: a deadline in hours ---

@pytest.mark.parametrize("question, answer, allowed", [
    ("Complaints within 36 hours of delivery. It came on 3 December 2026 at 09:00, I wrote on 4 December 2026 at 18:30. In time?",
     "Yes, you are still in time: 33.5 hours have passed, inside the 36 hours, which end at 21:00 on 4 December.", True),
    ("Claims within 72 hours of delivery. Delivered 10 December 2026 at 9 am, claimed 13 December 2026 at 10:30 am. Accepted?",
     "No, it is too late: 73.5 hours have passed and the limit is 72 hours, which ended at 09:00 on 13 December.", False),
    ("Claims within 24 hours of delivery. Delivered 10 December 2026 at 9 pm, claimed 11 December 2026 at 8 pm. Accepted?",
     "Yes, you are still in time: 23 hours have passed, inside the 24 hours, which end at 21:00 on 11 December.", True),
    ("Report defects within 36 hours of arrival. It arrived Monday 08:00 and I reported Tuesday 18:00. OK?",
     "Yes, you are still in time: 34 hours have passed, inside the 36 hours.", True),
    ("Refund requests within 24 hours of purchase. Bought Friday 9 pm, asked Sunday 9 am. Refund?", "No, it is too late: 36 hours have passed and the limit is 24 hours.",
     False),
    ("A 12-hour claim window. The box came at 7 am and I wrote at 6 pm the same day. Valid claim?",
     "Yes, you are still in time: 11 hours have passed, inside the 12 hours.", True),
    ("Spoiled meat must be reported within 6 hours of pickup. Picked up at 10:15, I called at 15:40 the same day. OK?",
     "Yes, you are still in time: 5.42 hours have passed, inside the 6 hours.", True),
    ("Complaints within 48 hours after delivery. It came 7 December, I complain on 8 December. Covered?",
     "Yes, you are still in time: no more than 48 hours have passed", True),
    ("Complaints within 24 hours of delivery. It came 3 December, I complain on 8 December. Covered?", "No, it is too late: at least 96 hours have passed", False),
    ("Complaints within 24 hours of delivery, with photos. It came 5 December at 14:00, I write 6 December at 9:00 but have no photos. Accepted?",
     "No: 19 hours have passed, inside the 24 hours, but the terms ask for photos, and you do not have that.", False),
    ("Complaints within 24 hours of delivery, with photos. It came 5 hours ago and I have photos. Accepted?",
     "Yes, you are still in time: 5 hours have passed, inside the 24 hours. You have photos, as the terms ask.", True),
    ("Complaints within 24 hours of delivery. It came 7 December, I complain on 8 December. Covered?", "Cannot tell: between 0 and 48 hours have passed", None)])
def test_a_deadline_in_hours(question, answer, allowed):
    body = said("return-window", question, retailer="Oakline")
    assert body["answer"].startswith(answer) and body["verdict"] == {True: "allowed", False: "not_allowed", None: "unknown"}[allowed], body["answer"]


def test_proof_that_is_not_mentioned_is_noted():
    body = said("return-window", "Complaints within 24 hours of delivery, with photos. It came 5 hours ago. Accepted?", retailer="Oakline")
    assert body["verdict"] == "allowed" and body["confidence"] <= 0.5 and "photos" in body["limits"][0]


@pytest.mark.parametrize("question", [
    "Refunds within 48 hours or 14 days of delivery. It came 5 hours ago.", "Refunds within 48 hours, counted in business hours. It came 5 hours ago.",
     "Delivery within 48 hours. It came 5 hours ago.",
    "Refunds within 48 hours, claims within 24 hours. It came 5 hours ago.", "Refunds within 48 hours. It came Monday 08:00 and again Monday 09:00.",
    "Refunds within 48 hours. It came at 9 pm and I wrote at 7 am the same day.", "Refunds within 48 hours. It came 8 December, I wrote 3 December.",
    "The refund should arrive within 48 hours. I sent it back 5 hours ago. Too late?"])
def test_a_deadline_that_is_not_read(question):
    assert polisijam.read(question, TODAY) is None


# --- invoice-match: two currencies ---

@pytest.mark.parametrize("question, answer", [
    ("Order EUR 5,000.00, invoice USD 5,450.00, exchange rate 1.08 USD per EUR. Match?",
     "No, the invoice does not match the order: USD 5,450.00 is EUR 5,046.30 at the stated rate of 1.08 USD for 1 EUR, EUR 46.30 more than the EUR 5,000.00 ordered."),
    ("Purchase order GBP 1,200. Invoice EUR 1,404. 1 GBP = 1.17 EUR. Match?",
     "Yes, the invoice matches the order: EUR 1,404.00 is GBP 1,200.00 at the stated rate of 1.17 EUR for 1 GBP, the amount of the order."),
    ("PO 31 is EUR 900.00. The invoice says GBP 900.00. Rate 1 GBP = 1.2 EUR. Match?",
     "No, the invoice does not match the order: GBP 900.00 is EUR 1,080.00 at the stated rate of 1.2 EUR for 1 GBP, EUR 180.00 more than the EUR 900.00 ordered. "
     "The figure is the same on both, but the currency is not."),
    ("Order $1,000.00, invoice €900.00, EUR/USD 1.10. Match?",
     "No, the invoice does not match the order: EUR 900.00 is USD 990.00 at the stated rate of 1.10 USD for 1 EUR, USD 10.00 less than the USD 1,000.00 ordered.")])
def test_an_invoice_in_another_currency(question, answer):
    body = said("invoice-match", question)
    assert (body["answer"], body["confidence"]) == (answer, 0.99)


@pytest.mark.parametrize("question", [
    "Order EUR 5,000.00, invoice USD 5,450.00 plus 20% VAT, 1.08 USD per EUR.", "Order EUR 5,000.00, invoice USD 5,450.00.",
    "Order EUR 5,000.00, invoice USD 5,450.00 with tax, 1.08 USD per EUR.",
    "Order EUR 5,000.00, invoice USD 5,450.00, second invoice USD 100.00, 1.08 USD per EUR.", "Order EUR 5,000.00, invoice EUR 5,450.00, 1.08 USD per EUR.",
    "Order EUR 5,000.00, invoice USD 5,450.00, 1.08 GBP per EUR.", "Order EUR 5,000.00, order USD 5,450.00, 1.08 USD per EUR.",
    "Order EUR 5,000.00, invoice USD 5,450.00, 1.08 USD per EUR, 1 EUR = 1.09 USD.", "Order EUR 5,000.00, invoice USD 5,450.00, fee 30, 1.08 USD per EUR.",
    "Order 5 pumps at EUR 100.00, invoice USD 540.00, 1.08 USD per EUR."])
def test_two_currencies_that_are_not_read(question):
    assert duamatawang.read(question) is None


def test_a_rate_that_could_not_be_used_is_not_called_missing():
    body = said("invoice-match", "PO 88: GBP 400.00. Bill 88-A: EUR 460.00 plus 20% VAT. 1 GBP = 1.15 EUR. Match?")
    assert body["verdict"] == "insufficient_input" and "in one currency (a rate was given" in body["answer"]


# --- travel-disruption: what the question reports ---

@pytest.mark.parametrize("question, answer, disrupted", [
    ("Denver (DEN) is showing arrival delays of 45 to 60 minutes, easing, due to low visibility. How badly are arrivals hit?",
     "Arrivals at DEN are moderately disrupted: arrival delays of 45 to 60 minutes, easing, because of low visibility.", True),
    ("Seattle (SEA) arrivals are delayed 20 minutes on average because of fog. How bad is it?",
     "Arrivals at SEA are slightly disrupted: arrival delays of 20 minutes, because of fog.", True),
    ("Flights are running 90 minutes late at MIA. How disrupted is it?", "Flights at MIA are heavily disrupted: flight delays of 90 minutes.", True),
    ("Boston (BOS) reports arrival delays averaging 35 minutes and falling, caused by wind. How bad are arrivals?",
     "Arrivals at BOS are moderately disrupted: arrival delays of 35 minutes, falling, because of wind.", True),
    ("BOS departures are 130 minutes late. How bad is it?", "Departures from BOS are severely disrupted: departure delays of 130 minutes.", True),
    ("Record for ATL: condition=ground stop, detail=thunderstorms. Is travel disrupted?",
     "Yes, there is an active disruption at ATL: the record gives condition “ground stop” and detail “thunderstorms”.", True),
    ("Gate sheet for SIN: status=on time, advisory=none. Anything disrupted?",
     "No, there is no active disruption at SIN: the record gives status “on time” and advisory “none”.", False),
    ("The airline says a systems outage has hit it and it is suspending its flights. Phoenix (PHX) reports no delays. Is my flight disrupted?",
     "Yes, its flights are disrupted: the airline is holding its own departures because of a systems outage. "
     "The airport itself reports no delay, but that says nothing about one airline.", True),
    ("Our carrier has grounded all departures after a software failure though the airport runs normally. Is there a disruption?",
     "Yes, its flights are disrupted: the airline is holding its own departures.", True)])
def test_a_state_that_the_question_reports(question, answer, disrupted):
    body = said("travel-disruption", question)
    assert (body["answer"], body["disrupted"], body["confidence"]) == (answer, disrupted, 0.99)


@pytest.mark.parametrize("question", [
    "Is SFO reporting departure delays of 30 minutes?", "SFO is reporting departure delays of 30 minutes?",
    "ORD no longer has departure delays of 40 minutes. How disrupted is it?",
    "ATL has departure delays of 40 minutes and a ground stop. How bad?", "ATL has departure delays of 60 to 40 minutes. How bad?",
    "ATL: status=on time, detail=ground stop. Disrupted?", "ATL: status=purple. Disrupted?", "The airline has resumed after suspending its flights. Is my flight disrupted?",
    "Is the airline suspending its flights? Is my flight disrupted?", "The airline is suspending its flights. Is PHX disrupted?"])
def test_a_report_that_is_not_read(question):
    assert laporanlapangan.read(question) is None


# --- vendor-check: a packet ---

ROWS = {"Legal name": "Brack Metals GmbH", "Country": "Germany", "Review date": "2026-11-20", "VAT ID": "DE136695976", "Account holder": "Brack Metals GmbH",
        "IBAN": "DE89370400440532013000", "Registered name": "Brack Metals GmbH", "Expires": "2027-05-01", "Sanctions check": "no match"}


def packet(**other):
    held = ROWS | {name.replace("_", " "): value for name, value in other.items()}
    return "Supplier file. " + "; ".join(f"{name}: {value}" for name, value in held.items() if value) + ". Pass or fail?"


def test_a_packet_in_order():
    body = said("vendor-check", packet())
    assert (body["verdict"], body["confidence"]) == ("pass", 0.99) and body["valid"] is None
    assert body["answer"] == ("Pass: all 5 checks of Brack Metals GmbH pass (tax identifier, bank account ownership, registration, certificate and sanctions clearance).")
    assert said("vendor-check", packet(Legal_name="Tamsin Ltd", Country="Ireland", VAT_ID="IE6388047V", Account_holder="Tamsin Limited", IBAN="IE29AIBK93115212345678",
                                       Registered_name="TAMSIN LTD."))["verdict"] == "pass"


@pytest.mark.parametrize("other, start", [
    ({"VAT_ID": "DE136695967"}, "Fail: the tax identifier check fails for Brack Metals GmbH: DE136695967 fails its check digit. The other checks pass: bank"),
    ({"VAT_ID": "DE13669597"}, "Fail: the tax identifier check fails for Brack Metals GmbH: DE13669597 has 8 digits after DE, and a valid number has 9 digits."),
    ({"VAT_ID": "FR40303265045"}, "Fail: the tax identifier check fails for Brack Metals GmbH: FR40303265045 is a number of another country than Germany."),
    ({"Account_holder": "Jonas Brack"}, "Fail: the bank account ownership check fails for Brack Metals GmbH: the account holder is Jonas Brack, not Brack Metals GmbH."),
    ({"IBAN": "DE89370400440532013001"}, "Fail: the bank account ownership check fails for Brack Metals GmbH: the IBAN DE89…3001 fails its check digits."),
    ({"Registered_name": "Brack Steel GmbH"}, "Fail: the registration check fails for Brack Metals GmbH: the register names Brack Steel GmbH, not Brack Metals GmbH."),
    ({"Register_status": "dissolved"}, "Fail: the registration check fails for Brack Metals GmbH: the register gives the company as dissolved."),
    ({"Expires": "2026-11-19"}, "Fail: the certificate check fails for Brack Metals GmbH: the certificate expired on 2026-11-19, before 2026-11-20."),
    ({"Sanctions_check": "1 hit on the EU list", "Account_holder": "J. Brack"}, "Fail: the bank account ownership and sanctions clearance checks fail for Brack Metals GmbH: "
     "the account holder is J. Brack, not Brack Metals GmbH; the sanctions screening gives “1 hit on the EU list”.")])
def test_a_packet_that_fails(other, start):
    body = said("vendor-check", packet(**other))
    assert body["verdict"] == "fail" and body["answer"].startswith(start), body["answer"]
    assert body["valid"] is (False if "VAT_ID" in other else None)


def test_a_packet_that_is_not_read():
    assert pakejvendor.read("Legal name: Orsini Valve S.r.l.; Country: Italy. Fine?", TODAY) is None
    assert pakejvendor.read(packet() + " The bank check is waived.", TODAY) is None
    assert pakejvendor.read(packet() + "; Legal name: Another GmbH", TODAY) is None
    assert pakejvendor.read(packet(Expires="2026-11-20"), TODAY)[1]            # the last day still counts


# --- storm-alert: winter ---

def test_winter_figures():
    body = said("storm-alert", "Blizzard warning, 45 cm of snow, visibility below 300 m, gusts 80 km/h. Risk?", location="Boston, MA")
    assert body["answer"].endswith("with the figures given: "
                                   "gusts of 80 km/h, 45 cm of snow and visibility of 300 m, with the Blizzard Warning in force. These are blizzard conditions.")
    assert (body["snow_cm"], body["visibility_m"], body["blizzard_conditions"]) == (45, 300, True) and "SEVERE" in body["answer"]
    body = said("storm-alert", "Is there a storm risk with 12 inches of snow, gusts to 45 mph and visibility below a quarter mile?", location="Halifax")
    assert (body["snow_cm"], body["visibility_m"], body["blizzard_conditions"]) == (30.5, 402, True) and "SEVERE" in body["answer"]
    body = said("storm-alert", "What is the risk with 5 cm of snow and gusts of 20 km/h?", location="Halifax")
    assert body["blizzard_conditions"] is None and body["risk_score"] == 0.2 and "LOW" in body["answer"]


@pytest.mark.parametrize("text, warning", [
    ("Blizzard warning, 45 cm of snow", "Blizzard Warning"), ("No blizzard warning, 45 cm of snow", ""), ("Blizzard warning lifted", ""), ("Is there a blizzard warning?",
    ""), ("Is that a blizzard warning, or only wind?", ""),
    ("A blizzard warning, if issued, would matter", ""), ("Flood watch in effect", "Flood Watch"), ("Once a gale warning is active we stop", "")])
def test_a_listed_warning(text, warning):
    assert ributsalji.warned(text) == warning


@pytest.mark.parametrize("gust, sight, answer", [(56, 403, True), (55, 403, False), (56, 404, False), (None, 100, None), (80, None, None)])
def test_a_blizzard_needs_wind_and_poor_sight(gust, sight, answer):
    assert ributsalji.blizzard(gust, sight, LIVE["storm-alert"].entry["options"]["blizzard"]) is answer


def test_two_days_of_snow_count_half_a_day_each():
    one, two = (said("storm-alert", f"Storm risk over the next {hours} hours with 30 cm of snow?", location="Halifax")["risk_score"] for hours in (24, 48))
    assert (one, two) == (0.75, 0.5)


@pytest.mark.parametrize("text, metres", [("visibility of 1.5 miles", 2414), ("visibility 800 ft", 244), ("visibility half a mile", 805), ("visibility 0.4 km", 400),
                                          ("visibility 900 m, later visibility 200 m", 200), ("fine sight", None), ("Is the visibility below 200 m?", None)])
def test_how_far_one_sees(text, metres):
    assert ributsalji.seen(text) == metres


# --- weather: numbers in words, one day some days ahead, day by day ---

@pytest.mark.parametrize("text, figures", [
    ("the next three days", "the next 3 days"), ("over forty-eight hours", "over 48 hours"), ("over twenty four hours", "over 24 hours"), ("the coming week", "next 7 days"),
    ("next two weeks", "next 14 days"), ("twelve hours", "12 hours"), ("thirty days", "30 days"), ("two dogs", "two dogs"), ("network days", "network days")])
def test_numbers_in_words(text, figures):
    assert cuaca.in_figures(text) == figures


@pytest.mark.parametrize("text, first, hours", [
    ("rain two days from now?", "2026-12-27T00:00", 24), ("in 3 days' time", "2026-12-28T00:00", 24), ("the next 3 days from now", "2026-12-25T14:00", 72),
    ("the next forty-eight hours", "2026-12-25T14:00", 48), ("over three days", "2026-12-25T14:00", 72), ("each day this week", "2026-12-25T14:00", 58)])
def test_the_hours_that_are_meant(text, first, hours):
    held = cuaca.window(text, None, dt.datetime(2026, 12, 25, 14, 20))
    assert held.start.isoformat(timespec="minutes") == first and (held.end - held.start) == dt.timedelta(hours=hours)


def test_storm_hours_in_words():
    assert ribut.hours_in("the next thirty-six hours") == 36 and ribut.days_ahead("the next three days") == 3


def test_a_forecast_day_by_day():
    body = asked("weather", "What will Madrid be like over the next three days, day by day?")
    assert body["answer"].startswith("Madrid, Spain, day by day. ") and body["answer"].count(": high ") == len(body["days"]) >= 3
    assert [row["date"] for row in body["days"]] == sorted({row["date"] for row in body["days"]})
    assert max(row["temp_max_c"] for row in body["days"]) == body["temp_max_c"]
    plain = asked("weather", "Forecast for Madrid over the next 3 days")
    assert "day by day" not in plain["answer"] and "days" not in plain


def test_days_put_into_the_field_for_hours():
    body = asked("weather", "Forecast for Madrid over the next 7 days", window_hours="7")
    assert "over the next 7 days" in body["answer"] and body["temp_max_c"] == 14.0


def test_now_as_a_starting_point_is_no_question_about_now():
    body = asked("weather", "What will Madrid be like over the next 3 days from now?")
    assert "measured at" not in body["answer"] and "over the next 3 days" in body["answer"]


def test_half_a_night_is_no_day():
    first = dt.datetime(2026, 12, 25, 6, tzinfo=dt.UTC)
    series = types.SimpleNamespace(inside=lambda start, end: ((end - start).total_seconds() / 3600, 1.0, 50))
    rows = harian.rows([series], first, first + dt.timedelta(hours=48), lambda start, end, chance: "clear sky")
    assert [(row["date"], row["temp_max_c"]) for row in rows] == [("2026-12-25", 18.0), ("2026-12-26", 24.0)]
    other = types.SimpleNamespace(inside=lambda start, end: (10.0, 3.0, None))
    assert harian.rows([series, other], first, first + dt.timedelta(hours=18), lambda *part: "")[0] == {
        "date": "2026-12-25", "temp_max_c": 14.0, "temp_min_c": 2.0, "precipitation_probability_pct": 50, "condition": ""}
    assert harian.told(rows, "{} °C".format) == ("Friday 25 December: high 18.0 °C, low 1.0 °C, clear sky, chance of rain 50 %; "
                                                 "Saturday 26 December: high 24.0 °C, low 1.0 °C, clear sky, chance of rain 50 %.")


# --- a long question must not hold the service ---

READERS = {"limits": duasyarat.read, "down": turunatas.read, "rows": anakpanah.read, "sources": sumberteks.read, "hours": lambda text: polisijam.read(text, TODAY),
           "currencies": duamatawang.read, "reports": laporanlapangan.read, "check": hadmasa.read, "packet": lambda text: pakejvendor.read(text, TODAY),
           "winter": ributsalji.stated, "figures": cuaca.in_figures, "each": harian.EACH.search}
PARTS = ["error rate of at least 95% ", "12 minutes down over a long window of 30 days ", "a_one: P>F ",
 "name.name/", 'Source A: "one two ', "within 48 hours after delivery at 9:00 ",
         "Monday 08:00 ", "EUR 5,000.00 invoice ", "1 EUR = 1.08 USD ", "is showing arrival delays of 45 to 60 minutes ", "the airline is ", "condition=ground stop, ",
         "timeout after 5 s took 9 s ", "Legal name: Brack; ", "visibility below ", "Blizzard warning ", "45 cm of ", "twenty", "1,", "a ", " ", "9", "A-", "not "]


@pytest.mark.parametrize("name", READERS)
def test_long_questions_are_read_fast(name):
    for part in PARTS:
        within(1.0, READERS[name], filled(part))


def test_every_reader_belongs_to_a_live_service():
    assert {"sla-math", "endpoint-health", "test-regression", "text-overlap", "return-window",
            "invoice-match", "travel-disruption", "vendor-check", "storm-alert",
     "weather"} <= set(LIVE)
    assert asyncio.run(run(LIVE["weather"], {"question": "Forecast for Madrid over the next 7 days"}, Replay("weather")))["confidence"] > 0.5
