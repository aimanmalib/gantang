"""Shapes of question the node asks in its epochs, in our own words: maintenance that needs notice, several receipts against one order, what a stablecoin's reserve is made of,
mail headers in the question, a detour against the stock at hand, a quotation told in words, headers on top of a Bitcoin block, both ends of a delivery window. No network."""
import asyncio
import datetime as dt
import re

import pytest

from app import run
from servis import filing_watch, gas_fee, ip_location, token_supply
from teras import (
    cuacalalu,
    dompetsaring,
    failan,
    janjihantar,
    kepalasurat,
    kolam,
    laporanais,
    notisselenggara,
    pakejvendor,
    petikan,
    sahkepala,
    stokpenampan,
    susunrizab,
    terimabertahap,
)
from ujian.pantas import filled, within
from ujian.test_soalan_nod_7 import LIVE, Silent, said

MAINTENANCE = "Maintenance is excluded only if customers are told at least 48 hours ahead. In June 2026 "


# --- sla-math: maintenance and its notice ---

@pytest.mark.parametrize("told, down, kept", [
    ("we did 60 minutes of maintenance with 72 hours of notice. Outage: 5 minutes.", 5, True),
    ("we did 60 minutes of maintenance with 48 hours of notice. Outage: 5 minutes.", 5, True),
    ("we did 60 minutes of maintenance with 47 hours of notice. Outage: 5 minutes.", 65, False),
    ("we did 60 minutes of maintenance announced 3 days before. Outage: 5 minutes.", 5, True),
    ("we did 60 minutes of maintenance, nobody was told. Outage: 5 minutes.", 65, False),
    ("we did 60 minutes of maintenance without notice. Outage: 5 minutes.", 65, False),
    ("we did 20 minutes of maintenance announced 3 days before and 40 minutes of maintenance announced 1 day before. Outage: 5 minutes.", 45, False)])
def test_maintenance_is_left_out_only_with_enough_notice(told, down, kept):
    body = said("sla-math", f"{MAINTENANCE}{told} Target 99.9%. Met?")
    assert (body["downtime_minutes"], body["compliant"]) == (down, kept)
    assert "maintenance" in body["maintenance"]


@pytest.mark.parametrize("question", [
    MAINTENANCE + "we did 60 minutes of maintenance. Outage: 5 minutes. Target 99.9%. Met?",                     # how early is not said
    "In June 2026 we did 60 minutes of maintenance with 72 hours of notice. Outage: 5 minutes. Target 99.9%.",   # no rule
    MAINTENANCE + "there was an outage of 5 minutes. Target 99.9%. Met?",                                         # no maintenance took place
    "Uptime 99.9% target, 5 minutes of outage in June 2026. Met?"])
def test_without_a_rule_or_the_notice_nothing_is_decided(question):
    assert notisselenggara.read(question) is None


# --- invoice-match: several receipts ---

ORDER = "PO-31: 80 lamps at $25.00. GRN-1: 50 received. GRN-2: 30 received. "


@pytest.mark.parametrize("bills, gap, wrong", [
    ("INV-1: 50 lamps, $1,250.00. INV-2: 30 lamps, $750.00.", 0, None),
    ("INV-1: 50 lamps, $1,250.00. INV-2: 35 lamps, $875.00.", 125, "INV-2"),
    ("INV-1: 50 lamps, $1,300.00. INV-2: 30 lamps, $750.00.", 50, "INV-1"),
    ("INV-1: 30 lamps, $750.00. INV-2: 50 lamps, $1,250.00.", 0, None)])   # paired by quantity, not by order
def test_each_invoice_is_held_against_its_receipt(bills, gap, wrong):
    body = said("invoice-match", f"{ORDER}{bills} Which one does not tie out?")
    assert (body["discrepancy"], body["reconciled"]) == (gap, wrong is None)
    assert body["explanation"].startswith(f"{wrong} does not tie out" if wrong else "Every invoice ties out")


def test_receipts_and_orders_in_other_words():
    told = terimabertahap.read("PO 881 was for 200 filters at EUR 12.50. Receipt R-1: 120 filters. Receipt R-2: 70 filters. "
                               "Invoice 9001: 120 filters, EUR 1,500.00. Invoice 9002: 80 filters, EUR 1,000.00. All good?")
    assert (told.good, told.gap, told.code) == (False, 125, "EUR")


@pytest.mark.parametrize("question", [
    ORDER + "INV-1: 50 lamps, $1,250.00. Match?",                                                    # one invoice, two receipts
    ORDER + "INV-1: 50 lamps, $1,250.00. INV-2: 30 lamps, $750.00. Prices are before tax. Match?",
    ORDER + "INV-1: 50 lamps, $1,250.00. INV-2: 30 chairs, $750.00. Match?",
    ORDER + "INV-1: 50 lamps, $1,250.00. INV-2: 30 lamps, $750.00. We paid 400 already. Match?",     # a figure without a part
    ORDER + "INV-1: 50 lamps, $1,250.00. INV-2: 30 lamps, $700.00. Match?"])                         # billed below the order price
def test_an_order_with_other_parts_is_left_to_the_other_readers(question):
    assert terimabertahap.read(question) is None


# --- reserve-ratio: the parts of a reserve ---

EURO = "Does this euro stablecoin follow MiCA? 20,000,000 tokens in circulation. Reserve: "


@pytest.mark.parametrize("parts, ratio, met, words", [
    ("EUR 6,000,000 bank deposits and EUR 14,000,000 Dutch bills.", 1.0, True, "Yes on the MiCA rules"),
    ("EUR 5,900,000 bank deposits and EUR 14,200,000 Dutch bills.", 1.005, False, "below the minimum of 30 %"),
    ("EUR 9,000,000 bank deposits and USD 12,000,000 short bills.", 1.05, False, "in another currency"),
    ("EUR 9,000,000 bank deposits and EUR 10,000,000 Dutch bills.", 0.95, False, "smaller than the claims")])
def test_what_a_reserve_is_made_of(parts, ratio, met, words):
    body = said("reserve-ratio", EURO + parts)
    assert (body["reserve_ratio"], body["rules_met"]) == (ratio, met)
    assert words in body["answer"]


def test_the_name_of_the_token_gives_its_currency():
    made = susunrizab.read("MiCA check for EURK: supply 50m, reserve EUR 16m in cash at two banks, EUR 20m in French bills, USD 15m in US T-bills. Covered?")
    assert (made.complies, made.matched, made.reserve) == (False, 36_000_000, 51_000_000)
    assert made.text.startswith("Yes on coverage: reserves of 51 million are 102 % of the 50 million in circulation, if USD is counted one to one. No on MiCA: USD 15 million")


@pytest.mark.parametrize("question", [
    "Dollar stablecoin, 20,000,000 tokens in circulation, reserve: USD 6,000,000 cash and USD 14,000,000 T-bills. Backed?",   # MiCA is not asked
    EURO + "EUR 6,000,000 bank deposits and 14,000,000 in bills.",                                                           # a part without a currency
    EURO + "EUR 6,000,000 bank deposits and EUR 14,000,000 bills, reserves total EUR 25,000,000 altogether."])
def test_a_reserve_with_an_unclear_part_is_not_judged(question):
    assert susunrizab.read(question) is None


# --- mail-auth: headers in the question ---

HEADERS = "From: Accounts <pay@alder.example>; Return-Path: <x@{sent}>; spf={spf}; dkim={dkim}{more}. Spoofed?"


@pytest.mark.parametrize("sent, spf, dkim, more, passed", [
    ("mail.alder.example", "pass", "none", "", True),
    ("mail.alder.example", "pass", "none", "; v=DMARC1; p=reject; aspf=s", False),
    ("bulk.other.example.net", "pass", "none", "; v=DMARC1; p=quarantine", False),
    ("bulk.other.example.net", "pass", "pass", " header.d=alder.example", True),
    ("bulk.other.example.net", "pass", "pass", " header.d=other.example.net", False),
    ("alder.example", "fail", "fail", "; v=DMARC1; p=none", False)])
def test_a_message_passes_only_when_a_result_is_for_the_sender(sent, spf, dkim, more, passed):
    body = said("mail-auth", HEADERS.format(sent=sent, spf=spf, dkim=dkim, more=more))
    assert (body["dmarc_pass"], body["verdict"], body["lookup_ok"]) == (passed, "dmarc_pass" if passed else "dmarc_fail", None)


def test_a_domain_that_imitates_a_name_is_no_clean_bill():
    text = 'From: "{}" <a@{}>; Return-Path: <a@{}>; spf=pass; dkim=pass d={}. Phishing?'
    fake, real = "paypa1-pay.example", "paypal.example"
    assert kepalasurat.read(text.format("Paypal", fake, fake, fake)).text.startswith("Yes, treat it as phishing")
    assert kepalasurat.read(text.format("Paypal", real, real, real)).text.startswith("No sign of spoofing")
    assert kepalasurat.read(text.format("Jane Doe", real, real, real)).text.startswith("No sign of spoofing")


@pytest.mark.parametrize("question", [
    "Does alder.example publish SPF?", "spf=pass, dkim=none. Fine?", "From: a@alder.example; spf=pass. Fine?",   # passed for whom is not said
    HEADERS.format(sent="alder.example", spf="pass", dkim="none", more="; dmarc=fail")])                             # the parts and the result do not agree
def test_headers_that_say_too_little_are_not_judged(question):
    assert kepalasurat.read(question) is None


# --- shipment-delay, text-overlap, chain-proof, delivery-window ---

@pytest.mark.parametrize("slip, due, stock, level", [(10, 5, 14, "high"), (10, 5, 15, "moderate"), (10, 5, 18, "moderate"), (10, 5, 19, "low")])
def test_a_detour_against_the_stock(slip, due, stock, level):
    body = said("shipment-delay", f"Rerouting adds {slip} days, ETA was in {due} days, {stock} days of safety stock. Risk?")
    assert (body["risk_level"], body["days_to_arrival"], body["days_without_stock"]) == (level, 15, max(0, 15 - stock))


@pytest.mark.parametrize("question", [
    "11 extra days around the Cape. Original arrival in 8 days; stock lasts 16 days. Risk?", "+11 days. Due in 8 days and stock for 16 days. Risk?",
    "The way round is 11 days longer, arrival was due in 8 days and inventory covers for 16 days. Risk?"])
def test_the_three_figures_in_other_words(question):
    told = stokpenampan.read(question)
    assert (told.arrives, told.gap, told.level) == (19, -3, "high")


def test_another_number_of_days_stops_the_stock_reader():
    assert stokpenampan.read("Rerouting adds 10 days, ETA was in 5 days, 14 days of stock. Risk?")
    assert stokpenampan.read("Rerouting adds 10 days, ETA was in 5 days, 14 days of stock, customs take 3 days. Risk?") is None


@pytest.mark.parametrize("case, verdict", [
    ("The passage is copied word for word in quotation marks and cites the book.", "proper_quotation"),
    ("The passage is copied word for word, without quotation marks, but cites the book.", "missing_quotation_marks"),
    ("The passage is copied word for word in quotation marks and no source is given; no citation.", "missing_citation"),
    ("The passage is copied word for word without quotation marks and without a citation.", "plagiarism_likely"),
    ("A sentence is pasted verbatim without quotes but the source is in the reference list.", "missing_quotation_marks"),
    ("The passage is paraphrased and the author is credited.", "cited_paraphrase"),
    ("The passage is paraphrased without any citation.", "plagiarism_likely")])
def test_a_quotation_told_in_words(case, verdict):
    assert said("text-overlap", f"{case} Is it plagiarism?")["verdict"] == verdict


def test_a_case_that_leaves_out_the_source_is_not_judged():
    assert petikan.read("The passage is copied word for word. Is it plagiarism?") is None
    assert petikan.read("The passage is copied word for word in quotation marks and cites the book.") is None   # nothing is asked


@pytest.mark.parametrize("count, safe", [("0", False), ("zero", False), ("5", False), ("6", True), ("30", True)])
def test_headers_on_top_of_a_bitcoin_block(count, safe):
    body = said("chain-proof", f"A bridge holds a merkle proof for a Bitcoin transfer with {count} confirmations. Safe to release?")
    assert body["verdict"] == ("final" if safe else "not_final")


@pytest.mark.parametrize("question", ["A merkle proof for an Ethereum transfer with 3 confirmations. Safe?", "A merkle proof for a Bitcoin transfer. Safe?",
                                      "What is a merkle proof in Bitcoin with 3 confirmations"])
def test_other_proofs_are_not_judged_by_confirmations(question):
    assert sahkepala.read(question) is None


@pytest.mark.parametrize("clock, first, last", [("15:59", "2026-11-17", "2026-11-19"), ("16:00", "2026-11-17", "2026-11-19"), ("16:01", "2026-11-18", "2026-11-20")])
def test_the_cut_off_moves_both_days(clock, first, last):
    question = f"Collected 2026-11-13 at {clock}, cut-off 16:00, 2 to 4 business days. Earliest day and latest day?"
    window = said("delivery-window", question)["delivery_window"]
    assert (window["earliest"], window["latest"]) == (first, last)


def test_a_cut_off_may_stand_behind_its_hour():
    question = "Collected 2026-12-11 at 18:05 with a 17:00 cut-off; 1 to 3 business days. First and last day of delivery?"
    window = said("delivery-window", question)["delivery_window"]
    assert (window["counted_from"], window["earliest"], window["latest"]) == ("2026-12-14", "2026-12-15", "2026-12-17")


def test_a_cut_off_without_a_collection_time_is_not_judged():
    day = [dt.date(2026, 11, 13)]
    assert janjihantar.read("Collected 2026-11-13, cut-off 16:00. Earliest day and latest day?", (2, 4, True), day) is None
    assert janjihantar.read("Collected 2026-11-13 at 9:00. How long?", (2, 4, True), day) is None


# --- filing-watch ---

def test_a_report_that_is_older_than_the_newest_file_is_looked_up_in_the_older_one():
    files = [{"name": "b.json", "filingFrom": "2012-01-02", "filingTo": "2018-03-01"}, {"name": "a.json", "filingFrom": "1995-01-02", "filingTo": "2012-01-01"}]
    assert failan.older_files(files, dt.date(2016, 6, 30)) == ["/b.json"]
    assert failan.older_files(files, dt.date(2011, 6, 30)) == ["/b.json", "/a.json"]
    assert failan.older_files(files, dt.date(2020, 6, 30)) == failan.older_files(None, dt.date(2016, 6, 30)) == []


@pytest.mark.parametrize("question, about", [
    ("Has the 10-Q for the quarter ended 26 September 2025 been filed, and how many days after the quarter closed?", True),
    ("Is the annual report for the year ended 31 May 2026 on EDGAR yet?", True), ("Has the 10-K reached EDGAR?", True),
    ("How many 8-K filings did it make? Has it filed any?", False)])
def test_a_question_about_one_report(question, about):
    assert failan.wants(question) is about


def test_the_name_in_brackets_after_a_ticker_is_the_company():
    ask = type("Ask", (), {"question": "", "get": lambda self, key: "CB (Chubb Ltd)"})()
    assert filing_watch.entity_text(ask, LIVE["filing-watch"].entry["options"]) == "Chubb Ltd"
    assert filing_watch.LAG.search("How long did it take after year end?") and not filing_watch.LAG.search("How long is the report?")


# --- one or two words that decide ---

def test_the_words_that_choose_the_figure():
    rule = LIVE["gas-fee"].entry["options"]
    assert gas_fee.wanted_use("What does a swap cost?", rule) == ("token swap", 134000)
    assert gas_fee.wanted_use("What does a transfer cost?", rule) == (None, rule["transfer_gas"])
    assert token_supply.RAW_ASKED.search("in base units") and not token_supply.RAW_ASKED.search("How many units exist?")
    assert ip_location.WHY_ANYCAST.search("Why do tools disagree about an anycast address?") and not ip_location.WHY_ANYCAST.search("Is it anycast?")


def test_the_pair_of_a_pool_is_read_beside_one_coin():
    assert kolam.pair_named("APR of the USDC/AERO LP", "USDC") == "USDC-AERO"
    assert kolam.pair_named("APR of USDC and/or DAI pool", "USDC") == "USDC"
    assert kolam.pair_named("USDC/AERO price", "USDC") == "USDC"          # no pool is asked
    assert kolam.pair_named("the WETH/DAI pool", "USDC") == "USDC"
    assert kolam.pair_named("the USDC/AERO pool", "USDC-DAI") == "USDC-DAI"


@pytest.mark.parametrize("text, asked", [("Was there precipitation in Bern?", True), ("Give the temperature and precipitation in Bern", False)])
def test_precipitation_is_a_question_or_a_figure(text, asked):
    def found(words, key):
        return "precipitation" if re.search("precipitation", words) else ""
    assert bool(cuacalalu.wet_asked(lambda words, key: found(words, key), text)) is asked


@pytest.mark.parametrize("number, fine, words", [("27AAPFU0939F1ZV", True, "correctly"), ("27AAPFU0939F1ZW", False, "check character"),
                                                 ("72AAPFU0939F1ZV", False, "no state code"), ("27AAPFU0939F1Y1", False, "form of a GSTIN")])
def test_the_check_character_of_an_indian_tax_number(number, fine, words):
    held = pakejvendor.indian(number)
    assert held[0] is fine and words in held[1]


def test_a_report_without_a_position_gives_what_it_holds():
    text = "AIS report: MMSI 219000123, destination Esbjerg, draught 6.2 m. What draught does it report?"
    assert said("vessel-position", text)["answer"].startswith("MMSI 219000123: draught 6.2 m.")
    assert laporanais.without_place("AIS report: MMSI 219000123, draught 6.2 m.") == []   # one fact is no report


@pytest.mark.parametrize("code, name", [
    ("SAXParserFactory f = SAXParserFactory.newInstance(); f.newSAXParser().parse(in, h);", "XML external entities"),
    ("Object o = new ObjectInputStream(in).readObject();", "Java deserialisation"), ("h = md5(password)", "weak password hash")])
def test_three_more_weaknesses(code, name):
    assert name in said("dependency-cve", f"Review: {code}")["answer"]


@pytest.mark.parametrize("code", [
    'f = SAXParserFactory.newInstance(); f.setFeature("http://apache.org/xml/features/disallow-doctype-decl", true); f.newSAXParser().parse(in, h);',
    "in.setObjectInputFilter(only); new ObjectInputStream(in).readObject();", "md5(file)"])
def test_safe_code_is_not_named(code):
    assert "weakness in the code" not in said("dependency-cve", f"Review: {code}")["answer"]


# --- tx-risk: an address alone ---

@pytest.mark.parametrize("listed", [True, False])
def test_an_address_alone_is_held_against_the_lists(listed, monkeypatch):
    lists = [{"name": "OFAC list", "url": "https://example.org", "read_at": "2026-12-31T00:00:00Z", "dated": "2026-12-30"}]
    hits = [{"list": "OFAC list", "name": "Somebody"}] if listed else []

    async def looked_up(client, wallets):
        return [(one, {"hits": hits, "lists": lists}) for one in wallets]
    monkeypatch.setattr(dompetsaring, "looked_up", looked_up)
    question = {"question": "Would a sanctions rule stop a payout to 1BoatSLRHtKNngkdXEeobR76b53LETtpyT?"}
    body = asyncio.run(run(LIVE["tx-risk"], question, Silent()))
    assert body["answer"].startswith("Yes, block it: 1BoatSLRHtKNngkdXEeobR76b53LETtpyT is on the OFAC list" if listed else "No, a sanctions rule does not block 1Boat")
    assert (body["risk_score"] > 0.9) is listed


def test_a_cut_hash_is_no_wallet():
    assert said("tx-risk", "Risk of transaction 0x5c504ed432cb51138bcf09aa5e8a410dd4a1e204?")["verdict"] == "insufficient_input"


# --- time ---

@pytest.mark.parametrize("part", ["5 minutes of maintenance ", "maintenance 5 days ahead only if ", "PO 5 a at $5 ", "INV-1: 5 lamps, $5 ", "EUR 5 cash MiCA ",
                                  "From: a@b.c spf=pass ", "adds 5 days ", "a-b/", "quoted no ", "first last 5:00 "])
def test_long_rows_do_not_hold_the_new_readers(part):
    def work(text):
        for module in (notisselenggara, terimabertahap, susunrizab, kepalasurat, stokpenampan, petikan, sahkepala):
            module.read(text)
        janjihantar.read(text, (2, 4, True), [dt.date(2026, 11, 13)])
        kolam.pair_named(f"{text} pool", "USDC")
        laporanais.without_place(text)
    within(1.0, work, filled(part, 8000))
