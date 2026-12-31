"""Shapes of question the node asks in its epochs, in words of our own: a forecast written out as a table, trades of a stated size, value locked over some days, a total
that is not written, one check on its own, an order by a product. Each shape stands beside questions that only look like it. No network."""
import asyncio
import datetime as dt
import json
import pathlib
import types
from decimal import Decimal

import pytest

from app import run
from servis import po_check, vuln_triage
from teras import ci, cuaca, cuacalalu, jadualcuaca, llama, pelepasan, pesanan, semakantunggal, susunan, tasik, tukaran, ubahtvl
from teras.klien import SourceDown
from ujian.pantas import filled, within
from ujian.test_soalan_nod_7 import LIVE, said
from ujian.test_soalan_nod_8 import asked
from ukur.rakaman import Replay

ROOT = pathlib.Path(__file__).resolve().parents[1]
NIGHT = "time,wind_kmh,temp_c,precip_mm 22:00,12,1.5,0 23:00,15,0.9,0.2 00:00,18,-0.3,0.4 01:00,9,-1.1,0"
DAY = "time temp_c pop_pct 08:00 2 10 09:00 3 40 10:00 5 60 11:00 6 20 12:00 8 5"


# --- weather: a forecast in the question ---

@pytest.mark.parametrize("question, answer", [
    ("What does the table say for Oslo? " + NIGHT, "Oslo, 22:00 to 01:00: temperature -1.1 to 1.5 °C, total precipitation 0.6 mm, strongest wind 18 km/h at 00:00."),
    ("Rain chance and temperatures 09:00 to 11:00? " + DAY, "Oslo, 09:00 to 11:00: temperature 3 to 6 °C, peak chance of precipitation 60 %."),
    ("Range, rain and gusts? hour_utc temp_f precip_in wind_mph gust_mph 11-03 01:00 41 0.00 12 20 11-03 02:00 39 0.10 14 25 11-03 03:00 38 0.05 15 28",
     "Oslo, 01:00 on 3 November to 03:00 on 3 November UTC: temperature 38 to 41 °F, total precipitation 0.15 in, strongest gust 28 mph at 03:00 on 3 November UTC."),
    ("Low and rain? hour_utc,temp_c,humidity_pct,precip_mm 2026-12-31T22:00,1,80,0 2026-12-31T23:00,0,85,1.2 2027-01-01T00:00,-1,90,0.3",
     "Oslo, 22:00 on 31 December to 00:00 on 1 January UTC: temperature -1 to 1 °C, total precipitation 1.5 mm."),
    ("The first 3 hours? " + NIGHT, "Oslo, 22:00 to 00:00: temperature -0.3 to 1.5 °C, total precipitation 0.6 mm, strongest wind 18 km/h at 00:00."),
    ("The first 2 hours? " + DAY, "Oslo, 08:00 to 09:00: temperature 2 to 3 °C, peak chance of precipitation 40 %."),
    ("From 12-31 22:00 to 12-31 23:00? hour_utc temp_c 2026-12-31T22:00 1 2026-12-31T23:00 0 2027-01-01T00:00 -1",
     "Oslo, 22:00 on 31 December to 23:00 on 31 December UTC: temperature 0 to 1 °C."),
    ("Dry night? time temp_c precip_mm 01:00 4 0 02:00 5 0 03:00 6 0", "Oslo, 01:00 to 03:00: temperature 4 to 6 °C, total precipitation 0 mm (dry).")])
def test_a_forecast_written_as_a_table(question, answer):
    body = said("weather", question, location="Oslo")
    assert (body["answer"], body["confidence"], body["verdict"]) == (answer, 0.99, "read_from_question")


def test_a_table_that_ends_too_soon_says_so():
    body = said("weather", "The first 12 hours? " + DAY, location="Oslo")
    assert body["confidence"] <= 0.5 and body["answer"].endswith("The table given covers only 08:00 to 12:00, not all the hours asked.")
    body = said("weather", "What about 10:00 to 18:00? " + DAY, location="Oslo")
    assert body["confidence"] <= 0.5 and "Oslo, 10:00 to 12:00" in body["answer"] and "covers only 08:00 to 12:00" in body["answer"]
    body = said("weather", "What about 18:00 to 20:00? " + DAY, location="Oslo")
    assert body["verdict"] == "insufficient_input" and "runs from 08:00 to 12:00" in body["answer"]


def test_fahrenheit_columns_fill_celsius_fields():
    body = said("weather", "time temp_f 01:00 50 02:00 41 03:00 32", location="Oslo")
    assert (body["temp_max_c"], body["temp_min_c"]) == (10.0, 0.0)


@pytest.mark.parametrize("question", [
    "Weather in Oslo tomorrow at 10:00 or 12:00?", "time temp_c 01:00 4 02:00 5", "time temp_c precip_mm 01:00 4 0 02:00 5 0 03:00 6",
    "time wind_kmh 01:00 4 02:00 5 03:00 6",
    "time temp_c precip_mm 01:00 4 0 02:00 5 0 03:00 6 0 04:00 7", "time temp_c wind_speed 01:00 4 1 02:00 5 2 03:00 6 3", "Bus 12:00 5 12:30 6 13:00 7"])
def test_what_is_no_whole_table(question):
    assert jadualcuaca.read(types.SimpleNamespace(question=question, get=lambda name: ""), "Oslo") is None


# --- weather: wind ---

class Blowing:
    """Open-Meteo with 48 hours of wind."""
    def __init__(self, holes=0):
        first = dt.datetime(2026, 12, 5)
        times = [(first + dt.timedelta(hours=hour)).isoformat(timespec="minutes") for hour in range(48)]
        speeds = [None if hour < holes else float(hour) for hour in range(48)]
        self.body = {"hourly": {"time": times, "wind_speed_10m": speeds, "wind_gusts_10m": [hour * 2.0 for hour in range(48)], "precipitation": [0.1] * 48}}

    async def fetch(self, source, params):
        self.asked = source, params
        return types.SimpleNamespace(json=lambda: self.body)


def test_wind_counts_only_the_hours_asked():
    client, place = Blowing(), types.SimpleNamespace(lat=1.23456, lon=2.0)
    speeds, gusts, rain, _ = asyncio.run(jadualcuaca.wind(client, place, dt.datetime(2026, 12, 5), dt.datetime(2026, 12, 6)))
    assert (max(speeds), max(gusts), rain) == (23.0, 46.0, 2.4) and client.asked[1]["forecast_days"] == 16
    assert asyncio.run(jadualcuaca.wind(Blowing(5), place, dt.datetime(2026, 12, 5), dt.datetime(2026, 12, 6)))[0] == []   # five hours of the day are missing


@pytest.mark.parametrize("question, start", [
    ("How strong was the wind in Galway on 5 December 2026?", "Galway, Ireland on Saturday 5 December 2026: wind reached 24 km/h, gusts reached 40 km/h. High 10.1 °C"),
    ("What were the temperature and the wind in Galway on 5 December 2026?", "Galway, Ireland on Saturday 5 December 2026: high 10.1 °C")])
def test_wind_leads_only_when_it_is_the_question(question, start):
    body = asked("weather", question, location="Galway")
    assert body["answer"].startswith(start) and "gusts reached 40 km/h" in body["answer"] and body["gust_kmh"] == 40


def test_wind_that_cannot_be_read_is_named(monkeypatch):
    async def down(*_, **__):
        raise SourceDown("no")
    monkeypatch.setattr(jadualcuaca, "wind", down)
    body = asked("weather", "How strong was the wind in Galway on 5 December 2026?", location="Galway")
    assert "The wind could not be read just now." in body["answer"] and "wind_kmh" not in body


def test_no_words_for_wind_are_left_among_the_missing_ones():
    assert not set(cuaca.settings()["wind_words"]) & set(cuaca.settings()["not_given_words"]) and cuacalalu.HOURLY.count("wind") == 0


# --- depth-slippage: a trade of a stated size ---

@pytest.mark.parametrize("question, size", [
    ("How much slippage for selling 250,000 USDC?", (Decimal(250000), 0, False)), ("Slippage on 1.5 million USDC?", (Decimal(1500000), 0, False)),
    ("What does buying 10 ETH cost?", (Decimal(10), 1, True)), ("Swap 20 WETH to USDC", (Decimal(20), 1, False)),
    ("How deep is it at block 24000000?", None), ("Swap 20 WETH, then 30 WETH", None), ("The pool holds 20 WETH", None), ("Swap 0 WETH", None),
    ("What would 25 WETH fetch in the V3 pool?", (Decimal(25), 1, False)), ("How many USDC for 12 ETH?", (Decimal(12), 1, False)),
    ("What do I pay for 3 WETH?", (Decimal(3), 1, True)), ("What would 40 ETH give in USDC?", (Decimal(40), 1, False)),
    ("Exchange 2 WETH for USDC", (Decimal(2), 1, False)), ("Convert 5,000 USDC to WETH", (Decimal(5000), 0, False)), ("Quote 7 WETH", (Decimal(7), 1, False)),
    ("Can I get its depth? Is it above 10 million USDC?", None), ("Does it hold 20 WETH, and can I swap there?", None), ("Swap 5 WBTC", None)])
def test_the_trade_a_question_names(question, size):
    assert tukaran.size_in(question, ["USDC", "WETH"]) == size


class Pair:
    """A v2 pair of 1,000 WETH and 2,000,000 USDC: no slot0, no fee()."""
    async def rpc(self, source, method, params):
        return "0x", None


def test_a_pair_by_hand():
    found = {"addresses": ["0x" + "1" * 40, "0x" + "2" * 40], "tokens": [("USDC", 6, Decimal(2000000)), ("WETH", 18, Decimal(1000))]}
    rule = LIVE["depth-slippage"].entry["options"]
    sold = asyncio.run(tukaran.quoted(Pair(), "ethereum", "0x" + "3" * 40, found, (Decimal(10), 1, False), 1, rule))
    assert round(sold["out"], 2) == Decimal("19743.16") and round(sold["off_pct"], 2) == Decimal("1.28")   # 9.97 x 2,000,000 / 1,009.97
    bought = asyncio.run(tukaran.quoted(Pair(), "ethereum", "0x" + "3" * 40, found, (Decimal(10), 1, True), 1, rule))
    assert (bought["sold"], round(bought["amount"], 2)) == ("USDC", Decimal("20262.81"))   # 2,000,000 x 10 / 990 / 0.997
    assert asyncio.run(tukaran.quoted(Pair(), "ethereum", "0x" + "3" * 40, found, (Decimal(1000), 1, True), 1, rule)) is None   # all there is
    assert tukaran.told(bought, False).startswith("10 WETH costs 20,262.81 USDC, with 1.31% slippage against the pool's price: 0.30% is the fee and 1.01% the price impact.")


@pytest.mark.parametrize("words, v2, v3", [("Uniswap V2 WETH/USDC", 1, 0), ("Uniswap v3 WETH/USDC", 0, 4), ("WETH/USDC", 1, 4), ("WETH/USDC 0.05%", 0, 1),
                                           ("v2 or v3 WETH/USDC", 1, 4), ("Uniswap V2 WETH/USDC 0.30%", 1, 0)])
def test_the_version_named_is_the_version_read(monkeypatch, words, v2, v3):
    seen = []

    async def first(client, chain, to, data, block):
        seen.append(data[:10])
        return 1
    monkeypatch.setattr(tasik, "first_word", first)
    asyncio.run(tasik.candidates(None, "ethereum", words, 1, LIVE["depth-slippage"].entry["options"]))
    assert (seen.count("0xe6a43905"), seen.count("0x1698ee82")) == (v2, v3)


# --- tvl: over some days ---

@pytest.mark.parametrize("question, days", [
    ("What 1d and 7d swings?", [1, 7]), ("24h change?", [1]), ("Weekly change?", [7]), ("Up or down since last month?", [30]), ("Is the daily figure public?", []),
    ("How did it move over one week?", [7]), ("What is the TVL?", [])])
def test_the_days_a_change_is_asked_over(question, days):
    assert ubahtvl.spans(question) == days


def test_a_family_moves_by_the_dollars_of_its_members():
    big = llama.Item("A", "a", "protocol", 110.0, change={1: 10.0, 7: None})
    whole = llama.Item("F", "f", "family", 160.0, moves=((110.0, {1: 10.0}), (50.0, {1: -50.0}), (0, {})))
    assert ubahtvl.listed(big, 1) == pytest.approx(10) and ubahtvl.listed(big, 7) is None
    assert ubahtvl.listed(whole, 1) == pytest.approx(-20)   # 100 + 100 before, 160 now
    assert ubahtvl.listed(llama.Item("A", "a", "protocol", 110.0, change={1: -100.0}), 1) is None   # nothing can be left after a fall of 100 %
    assert ubahtvl.words({1: -1.2, 7: 3.4}) == "down 1.20% over 1 day and up 3.40% over 7 days" and ubahtvl.words({30: None}) == "no figure for the change over 30 days"


def test_the_largest_chains_with_their_share():
    chains = {"X": 10.0, "Y": 70.0, "Z": 20.0, "W": 0}
    assert ubahtvl.largest(chains, "top 2 chains", 100.0, lambda value: f"${value:g}") == "Largest chains: Y $70 (70.0%), Z $20 (20.0%)."
    assert ubahtvl.largest({}, "top chains", 100.0, str) == ""


def test_changes_and_chains_from_the_list(monkeypatch):
    names = {"rock pond": llama.Item("Rock Pond", "rock-pond", "protocol", 200.0e6, {"Ethereum": 150.0e6, "Base": 50.0e6}, category="Liquid Staking",
                                   change={1: 1.5, 7: -2.0}),
             "liquid": llama.Item("Liquid", "liquid", "protocol", 1e9)}
    reading = types.SimpleNamespace(retrieved_at="2026-12-31T00:00:00Z", evidence=lambda **_: {"source": "s", "url": "https://x.y/", "retrieved_at": "2026-12-31T00:00:00Z"})

    async def listed(client):
        return names, reading

    async def none(client):
        return {}, reading
    monkeypatch.setattr(llama, "protocols", listed)
    monkeypatch.setattr(llama, "chains", none)
    body = asyncio.run(run(LIVE["tvl"], {"protocol": "Rock Pond (Liquid Staking)", "question": "Rock Pond (Liquid Staking): 1d and 7d change, top chains?"}, Replay("tvl")))
    assert body["answer"] == ("The current total value locked in Rock Pond is $200.00 million, up 1.50% over 1 day and down 2.00% over 7 days. "
                              "Largest chains: Ethereum $150.00 million (75.0%), Base $50.00 million (25.0%).")
    assert body["changes_pct"] == {"1": 1.5, "7": -2.0}


# --- po-check: a total that is not written ---

@pytest.mark.parametrize("question, amount, end", [
    ("What was the total of PO-77? System entry: PO-77, vendor Moss & Co, 300 bolts at USD 0.45 each, rejected.", 135, "USD 135.00 (300 x 0.45). The record says: rejected."),
    ("PO-31, vendor Ume, 1,200 units at $85 each, limit $200,000. Give the PO total.", 102000, "$102,000.00 (1,200 x 85.00). That is within the limit of 200,000.00.")])
def test_a_total_that_is_asked_and_not_written(question, amount, end):
    body = said("po-check", question)
    assert body["amount"] == amount and body["answer"].endswith(end) and body["confidence"] == 0.99 and body["verified"] is False


@pytest.mark.parametrize("question", [
    "PO-51: 12 desks at $310 each plus 8% tax. What is the total?", "PO-51: 12 desks at $310 each, one lamp for $40. What is the total?",
    "PO-51: 12 desks at $310 each. Is it approved?",
    "PO-51: 12 desks at $310 each, order total $3,700. What is the right total?",
    "PO-51: 12 desks at $310 each, total: 3,700. What is the right total?", "PO-51: 12 desks at $310 each, 3 mats at EUR 9 each. What is the total?"])
def test_a_sum_with_a_part_left_over_is_not_given(question):
    assert pesanan.unstated(question, po_check.CEILING) is None


@pytest.mark.parametrize("question", [
    "PO-51 and PO-52: 12 desks at $310 each. What is the total value?", "PO-51 ordered 12 desks at $310 each. Receipt: 10 desks. Invoice: 12 desks. What is the total value?"])
def test_the_total_of_two_orders_or_of_a_delivery_is_not_worked_out(question):
    assert said("po-check", question)["verdict"] != "total_computed"


@pytest.mark.parametrize("budget, verified", [("$4,000", True), ("$3,000", False)])
def test_an_approved_order_over_its_budget_is_not_verified(budget, verified):
    body = said("po-check", f"PO-51: 12 desks at $310 each, approved. Budget left: {budget}. What is the total value?")
    assert (body["verdict"], body["verified"], body["amount"]) == ("total_computed", verified, 3720.0)


RELEASE = "PO-AL3, Fern Signs. Signed total EUR 820. {} Can it be released?"


@pytest.mark.parametrize("facts, verdict, says", [
    ("The board approved 900. Status: Closed. Only orders in state Open get released. Nothing was reopened.", "hold",
     "its state is closed, and only open orders may be released."),
    ("Status: Closed. Only orders in state Open get released. It was reopened on Monday.", "release", "Yes, purchase order PO-AL3 can be released: its state is open."),
    ("Status: Open. Only orders in state Open get released. Approved: EUR 900.", "release", "the total of 820.00 is within the 900.00 approved."),
    ("The order totals EUR 820. Limit EUR 850.", "release", "the total of 820.00 is within the 850.00 approved."),
    ("Approved up to EUR 800.", "hold", "the total of 820.00 is over the 800.00 approved."),
    ("It requires cost centre K7. EUR 819 to K7 and EUR 1 to K9. Others need an exception, but we have no record.", "hold", "1.00 is charged to K9 instead of K7"),
    ("It requires cost centre K7. EUR 819 to K7 and EUR 1 to K9. The exception for K9 was logged on Friday.", "release", "the exception for K9 is recorded."),
    ("It requires cost centre K7. EUR 820 to K7.", "release", "it is charged to K7."),
    ("It requires cost centre K7. EUR 800 to K7.", "cannot_tell", "this rule was not read: It requires cost centre K7."),
    ("Two managers must sign and one did.", "cannot_tell", "this rule was not read: Two managers must sign and one did."),
    ("Approved: EUR 900. Two managers must sign and one did.", "cannot_tell", "Cannot tell whether purchase order PO-AL3"),
    ("It is a nice sign.", "cannot_tell", "the question gives no rule that decides it.")])
def test_whether_an_order_may_be_released(facts, verdict, says):
    body = said("po-check", RELEASE.format(facts))
    assert body["verdict"] == verdict and says in body["answer"] and body["verified"] is (verdict == "release"), body["answer"]
    assert body["confidence"] == (0.4 if verdict == "cannot_tell" else 0.99) and body["amount"] == 820


@pytest.mark.parametrize("ask, ends", [(" Name the total too.", "approved. The total of the order is 820.00."), ("", "the 900.00 approved.")])
def test_the_total_of_a_released_order_is_said_when_asked(ask, ends):
    assert said("po-check", RELEASE.format("Approved: EUR 900.") + ask)["answer"].endswith(ends)


def test_two_different_totals_decide_nothing():
    body = said("po-check", RELEASE.format("The revised total is EUR 830. Approved: EUR 900."))
    assert body["verdict"] == "cannot_tell" and body["amount"] is None


@pytest.mark.parametrize("price, verified", [("4,010.00", True), ("4,100.00", False)])
def test_order_and_record_under_their_own_labels(price, verified):
    body = said("po-check", f"Compare the order with the record. Order: Q11-7, Orrin & Sons Corp, USD 4,010.00. Record: Q11-7, Orrin & Sons Corp, USD {price}.",
                po_number="Q11-7", vendor="Orrin & Sons Corp")
    assert body["verified"] is verified and body["compared"] == ["PO number", "vendor", "total"] and body["confidence"] == 0.99


def test_a_price_for_one_unit_is_no_total():
    body = said("po-check", "Is PO-6 fine? Request: PO-6, Dell, 10 laptops at $900 each. Record: PO-6, Dell, 10 laptops at $950 each, approved.")
    assert "total 9,000.00 presented, 9,500.00 on record" in body["answer"]
    body = said("po-check", "PO 88123 at $8,200 from Acme. ERP: PO 88123, Acme, $8,450, open. Does it match?")
    assert "total 8,200.00 presented, 8,450.00 on record" in body["answer"]


# --- patch-check: one check on its own ---

@pytest.mark.parametrize("question, one", [
    ("Judge only this: check Docs build ended with conclusion: success.", ("Docs build", "success")),
    ("Evidence of the day. The Lint (3.10) job finished with the conclusion `timed_out`.", ("Lint (3.10) job", "timed_out")),
    ("build completed with conclusion success and lint completed with conclusion failure.", None), ("The nightly job never finished with a conclusion.", None),
    ("Lint completed with conclusion success. Which other conclusions count?", None),
    ("Tests: success, lint: failure. deploy completed with conclusion skipped.", None)])
def test_the_one_check_a_question_reports(question, one):
    assert semakantunggal.stated(question) == one


@pytest.mark.parametrize("end, start", [("success", "e2e passed: its recorded conclusion is success."), ("failure", "No, e2e did not pass:")])
def test_one_check_is_no_yes_for_the_whole_change(end, start):
    body = said("patch-check", f"The check e2e completed with conclusion {end}. Is the whole pull request ready to merge?")
    assert body["answer"].startswith(start) and body["answer"].endswith("This is the result of that one check only, not of the whole change.")


@pytest.mark.parametrize("held, said_end, start, sure", [
    ("success", "success", "Yes, Lint passed for a/b at commit 0123456", 0.97), ("failure", "success", "No, Lint did not pass for a/b at commit 0123456", 0.97),
    (None, "success", "Yes, Lint passed for a/b at commit 0123456", 0.5)])
def test_the_record_decides_over_the_question(monkeypatch, held, said_end, start, sure):
    async def look_up(client, ref):
        if held is None:
            raise SourceDown("busy")
        return ci.Record("commit", checks=[("Lint", held), ("Other", "failure")], conclusion="failure", commit="0123456", url="https://x.y/", evidence=[], notes=[])
    monkeypatch.setattr(ci, "look_up", look_up)
    body = asyncio.run(semakantunggal.answer(None, f"Lint completed with conclusion {said_end}.", ci.Ref("github", "commit", "a/b", "0123456789"), "m"))
    assert body["answer"].startswith(start) and body["confidence"] == sure and body["answer"].endswith("This is the result of that one check only.")
    assert ("The question says success; the record does not." in body["answer"]) is (held == "failure")


@pytest.mark.parametrize("question", [
    "Student work: here is a broken roman_numerals implementation and a fix. Apply it: green suite or failures? "
    "Broken module (roman.py): ```python def roman(n): return '' ```",
    "Here is a faulty function (sum.py, line 4) and its patch. Do the tests pass now?"])
def test_code_called_broken_is_no_failed_check(question):
    body = said("patch-check", question)
    assert body["confidence"] <= 0.5 and "cannot be verified" in body["answer"], body["answer"]
    assert said("patch-check", "The build is broken: 3 tests failed. Did the patch pass?")["passed"] is False


# --- vuln-triage: an order by a product ---

@pytest.mark.parametrize("question, says", [
    ("CVE-2024-3400: CVSS and known exploitation status?", " It is known to be exploited"),
    ("CVSS plus KEV status for CVE-2024-3400", " It is known to be exploited"),
    ("What is the CVSS score of CVE-2024-3400?", None)])
def test_known_exploitation_beside_the_score(question, says):
    answer = asked("vuln-triage", question, cve_id="CVE-2024-3400")["answer"]
    assert answer.startswith("The CVSS v3.1 base score of CVE-2024-3400 is 10.0 (critical).") and (says or "zz") in answer + ("" if says else "zz")
    assert says or "exploited" not in answer


def test_the_line_on_known_exploitation():
    kev = {"dateAdded": "2024-04-12", "knownRansomwareCampaignUse": "Known"}
    row = types.SimpleNamespace(kev=kev, kev_read=True)
    assert vuln_triage.known_line(row) == "It is known to be exploited and used in ransomware campaigns: in the CISA catalogue since 2024-04-12."
    assert "is not in the CISA" in vuln_triage.known_line(types.SimpleNamespace(kev=None, kev_read=True))
    assert "did not answer" in vuln_triage.known_line(types.SimpleNamespace(kev=None, kev_read=False))


@pytest.mark.parametrize("question, rule", [
    ("Rank by CVSS × EPSS", [("product", False)]), ("by the product of the CVSS score and EPSS, lowest first", [("product", True)]),
    ("Order by EPSS multiplied by CVSS.", [("product", False)]), ("Rank by CVSS, not CVSS times EPSS", [("cvss", False)])])
def test_an_order_by_a_product(question, rule):
    assert susunan.wanted(question) == rule


def finding(cve, score, chance):
    return types.SimpleNamespace(cve=cve, score=score, epss=chance, kev=None, version="3.1", percentile=0.5, scorer="NVD", said_exploited=False)


def test_figures_of_the_question_count_when_it_sets_the_order_and_gives_them_all():
    text = "Risk = CVSS × EPSS. CVE-2021-3156: CVSS 7.8, EPSS 0.5; CVE-2019-11510: CVSS 9.1, EPSS 0.2."
    cves = ["CVE-2021-3156", "CVE-2019-11510"]
    words, _ = susunan.beside(text, cves)
    rows = [finding(cve, 1.0, 1.0) for cve in cves]
    assert susunan.filled(rows, words, True) == cves and [(row.score, row.epss) for row in rows] == [(7.8, 0.5), (9.1, 0.2)]
    rows = [finding(cve, 1.0, 1.0) for cve in cves]
    assert susunan.filled(rows, words) == [] and rows[0].score == 1.0                              # no order set: the registers count
    assert susunan.filled(rows, words | {cves[1]: "CVSS 9.1"}, True) == [] and rows[0].score == 1.0   # one figure is missing


# --- the golden cases of these shapes, word for word where the figures come from a recording ---

@pytest.mark.parametrize("service, ident, says", [
    ("depth-slippage", "tokens-to-be-bought", "10 WETH cost 30,968.07 USDC, with 0.10% slippage"), ("depth-slippage", "trade-in-a-v2-pair", "50 WETH gave 151,766.43 USDC"),
    ("tvl", "chain-over-seven-days", "on 15 March 2024, up 1.03% over 7 days."), ("tvl", "protocol-over-one-day", "down 1.75% over 1 day."),
    ("vuln-triage", "order-by-a-product", "Fix in this order: 1. CVE-2024-3400 (CVSS 5.5, EPSS 94.38%, product 5.191"),
    ("patch-check", "one-named-check-failed", "No, Unit tests (3.12) did not pass")])
def test_what_a_recorded_case_says(service, ident, says):
    case = next(case for case in json.loads((ROOT / f"ujian/emas/{service}.json").read_text()) if case["id"] == ident)
    assert says in asyncio.run(run(LIVE[service], case["params"], Replay(service)))["answer"]


# --- long questions ---

@pytest.mark.parametrize("part", ["01:00 4 ", "time temp_c 01:00 4 5 ", "a ", "1 ", "CVSS times ", "12 desks at $3 each ", "x completed with ", "24h ", "top a ",
                                  "9 weth ", "(a ", "order: a ", "EUR 1 to K7 ", "only open ", "approved "])
def test_long_questions_stay_fast(part):
    text = filled(part)
    for work in (jadualcuaca.rows_in, lambda text: tukaran.size_in(text, ["USDC", "WETH"]), ubahtvl.spans, ubahtvl.TOP.search, semakantunggal.stated, susunan.wanted,
                 lambda text: pesanan.unstated(text, po_check.CEILING), lambda text: pelepasan.read(text + " Can it be released?"),
                 po_check.LABELLED.search):
        within(1.0, work, text)


@pytest.mark.parametrize("text, spoken", [
    ("rain tomorrow?", "tomorrow"), ("the day after tomorrow", "the day after tomorrow"), ("on Monday", "on Monday"), ("this weekend", "this weekend"),
    ("today", "for the rest of today"), ("next 7 days", "over the next 7 days"), ("next 1 day", "over the next 1 day"), ("next 48 hours", "over the next 48 hours"),
    ("on 27 December", "on Sunday 27 December"), ("tomorrow, 26 December", "on Saturday 26 December"), ("", "over the next 24 hours")])
def test_a_date_the_question_does_not_give_stays_out_of_the_sentence(text, spoken):
    assert cuaca.spoken(text, cuaca.window(text, None, dt.datetime(2026, 12, 25, 14, 20))) == spoken


def test_the_dates_stay_in_the_fields():
    body = asyncio.run(run(LIVE["weather"], {"question": "Will it rain in Kuala Lumpur tomorrow?"}, Replay("weather")))
    assert body["answer"].startswith("Yes, rain is likely in Kuala Lumpur, Malaysia tomorrow (peak chance 93 %).")
    assert body["when"].startswith("on Saturday 26 December (2026-12-26 00:00") and body["station"]["distance_km"] == 15


# --- weather: only the half that was asked is said, the other half stays in the fields ---

@pytest.mark.parametrize("params, station, period, agencies", [
    ({"question": "What is the current air temperature in Tokyo, in degrees Celsius?"}, True, False, False),
    ({"location": "Tokyo", "question": "How warm is it now, and what is the high over the next 24 hours?"}, True, True, True),
    ({"question": "Will it rain in Kuala Lumpur tomorrow?"}, False, True, False),
    ({"location": "New York", "window_hours": "48"}, False, True, True),
    ({"question": "current weather in Karachi"}, True, True, True), ({"question": "Is it raining in Tokyo now?"}, True, True, True),
    ({"location": "London"}, True, True, True)])
def test_the_half_that_was_not_asked_is_left_out(params, station, period, agencies):
    body = asyncio.run(run(LIVE["weather"], params, Replay("weather")))
    assert ("measured at" in body["answer"], "igh " in body["answer"], "High by agency" in body["answer"]) == (station, period, agencies), body["answer"]
    assert None not in (body["temperature_c"], body["temp_max_c"]) and body["agencies"]


def test_raining_is_a_question_about_rain():
    assert asyncio.run(run(LIVE["weather"], {"question": "Is it raining in Tokyo now?"}, Replay("weather")))["answer"].startswith("Yes, rain or snow is likely in Tokyo")


def test_an_order_that_totals_a_sum_has_a_total():
    body = said("po-check", "Order PO-31 totals USD 700. Limit USD 1,000. Can we release it?")
    assert (body["verdict"], body["amount"]) == ("release", 700)
