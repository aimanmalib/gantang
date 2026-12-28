"""Wave 3, part 2: checksums and ranges, SLA arithmetic and periods, ENS names, SPF counting, hashprice input and the return-policy table. No network."""
import asyncio
import datetime as dt
import json
import re
from decimal import Decimal

import pytest

from app import run
from servis import return_window, sla_math, wallet_balance
from teras import bayaran, ens, gangguan, surel
from teras.katalog import Ask, live
from teras.silang import checksum
from teras.tetapan import services
from ukur.rakaman import FOLDER, Replay

TODAY = dt.date(2026, 12, 26)


def options(name):
    return next(entry for entry in services() if entry["name"] == name).get("options", {})


def ask(name, params, client=None):
    return asyncio.run(run(live()[name], params, client or Replay(name)))


# --- payment-id ---

@pytest.mark.parametrize(("digits", "passes"), [("4111111111111111", True), ("4111111111111112", False), ("79927398713", True), ("79927398710", False),
                                                ("0", True), ("378282246310005", True)])
def test_luhn_known_answers(digits, passes):
    assert bayaran.luhn(digits) is passes


@pytest.mark.parametrize(("prefix", "network"), [("622126", "Discover"), ("622925", "Discover"), ("622927", "UnionPay"), ("6011", "Discover"),
                                                 ("2720", "Mastercard"), ("2721", None), ("3095", "Diners Club International"), ("5018", "Maestro"),
                                                 ("2204", "Mir"), ("2205", None)])
def test_the_longest_published_prefix_decides(prefix, network):
    found = bayaran.network(prefix)
    assert (found.name if found else None) == network


def test_iban_needs_both_length_and_check_digits():
    assert bayaran.iban("GB82 WEST 1234 5698 7654 32").checksum_ok and bayaran.iban("GB82WEST12345698765432").length_ok
    assert not bayaran.iban("GB82WEST1234569876543").length_ok   # one character short
    assert bayaran.iban("XX00").length_ok is None                # a country the registry table does not hold


def test_routing_number_prefix_is_checked_as_well():
    assert bayaran.aba("021000021") == (True, True)
    assert bayaran.aba("990000009")[1] is False


def test_a_card_number_is_never_echoed_whole():
    for params in ({"question": "Is 4111 1111 1111 1111 valid?"}, {"bin": "4111111111111111"}):
        body = json.dumps(ask("payment-id", params))
        assert "4111111111111111" not in body and "4111 1111 1111 1111" not in body


@pytest.mark.parametrize(("question", "verdict", "network"), [
    ("Is 622126 a valid BIN?", "valid", "Discover"), ("Which card network is 457173?", "valid", "Visa"), ("Is 990000 a real card prefix?", "invalid", None),
    ("Are 457173 and 510510 on the same network?", "insufficient_input", None), ("Is 622126 a prime?", "insufficient_input", None)])
def test_a_bin_written_before_its_word_is_read(question, verdict, network):
    body = ask("payment-id", {"question": question})
    assert (body["verdict"], body.get("network")) == (verdict, network)


@pytest.mark.parametrize(("digits", "checksum", "assigned"), [("021000021", True, True), ("021000022", False, True), ("990000000", True, False),
                                                            ("990000009", False, False)])
def test_a_routing_number_needs_both_its_checksum_and_an_assigned_prefix(digits, checksum, assigned):
    body = ask("payment-id", {"question": f"Is routing number {digits} valid?"})
    valid = checksum and assigned
    assert body["checks"] == {"checksum": checksum, "prefix_assigned": assigned}
    assert (body["valid"], body["verdict"]) == (valid, "valid" if valid else "invalid")
    reason = ("passes the ABA 3-7-1 checksum" if valid else "no Federal Reserve routing symbol starts with 99" if checksum else "fails the ABA 3-7-1 checksum")
    assert body["answer"].startswith("Yes, " if valid else "No, ") and reason in body["answer"]


# --- sla-math ---

@pytest.mark.parametrize(("text", "days", "assumed"), [("a 30-day month", 30, False), ("in November", 30, False), ("in February 2024", 29, False),
                                                       ("last 7 days", 7, False), ("last week", 7, False), ("over 2 weeks", 14, False), ("per quarter", 91, False),
                                                       ("between 2026-01-01 and 2026-01-31", 31, False), ("this year", 360, False), ("", 30, True)])
def test_periods_are_read_narrowly(text, days, assumed):
    _, _, got, _, guessed = sla_math.window(text, TODAY, options("sla-math"))
    assert (got, guessed) == (days, assumed)


@pytest.mark.parametrize(("text", "minutes", "count"), [
    ("outages of 1h 30m, 45 minutes and 90 seconds", 136.5, 4), ("outages of 12, 9 and 20 minutes in November", 41, 3), ("Downtime: 5 + 7 min", 12, 2),
    ("Three outages (5, 7, 11 min) in October", 23, 3), ("12, 9 and 20 minutes of downtime", 41, 3), ("In November 2026, 20 minutes of downtime", 20, 1),
    ("On Dec 12, 20 minutes of downtime", 20, 1), ("10,200 seconds of downtime", 170, 1), ("a 12-minute outage and a 9-minute outage", 21, 2),
    ("3 outages of 20 minutes each", 60, 1), ("3 outages totalling 50 minutes", 50, 1)])
def test_every_stated_duration_counts_as_downtime(text, minutes, count):
    got = gangguan.downtime(text, options("sla-math")["reading"])
    assert (float(got.minutes), len(got.seen), got.doubts) == (minutes, count, [])


def test_a_list_that_shares_one_unit_is_added_up_in_the_answer():
    body = ask("sla-math", {"question": "We had outages of 12, 9 and 20 minutes in November. Is that within a 99.9% monthly SLA?"})
    assert (body["downtime_minutes"], body["uptime_pct"], body["compliant"], body["confidence"]) == (41, 99.905093, True, 0.99)


@pytest.mark.parametrize("text", [
    "Downtime was between 10 and 20 minutes", "Downtime was 10-20 minutes", "Over 24 hours we had 20 minutes of downtime", "down 1 day and 3 hours",
    "down 5 minutes a day", "50 minutes of downtime, 20 of them planned", "It allows 43 minutes and we used 20 minutes",
    "three outages of 20 minutes", "In region 3, 20 minutes of downtime", "2 outages of 5 minutes and 9 minutes each"])
def test_a_wording_that_is_not_understood_lowers_the_confidence(text):
    body = ask("sla-math", {"question": f"{text} in November. SLA 99.9%?"})
    assert body["confidence"] < 0.9 and body["limits"][0].startswith("Not sure of the reading: ")


@pytest.mark.parametrize(("question", "over", "met", "words"), [
    ("SLA 99.9% for a 30-day month, 50 minutes of downtime.", 6.8, False, "was not met: it allows 43.2 minutes, exceeded by 6.8 minutes."),
    ("41 minutes of downtime in November, SLA 99.9%.", 0, True, "was met: it allows 43.2 minutes, 2.2 of them left."),
    ("SLA 99% for a 10-day period, 144 minutes of downtime.", 0, True, "was met: it allows 144 minutes, 0 of them left."),
    ("SLA 99% for a 10-day period, 145 minutes of downtime.", 1, False, "was not met: it allows 144 minutes, exceeded by 1 minutes.")])
def test_the_minutes_over_or_left_are_the_distance_to_the_allowance(question, over, met, words):
    body = ask("sla-math", {"question": question})
    assert (body["minutes_over"], body["compliant"], body["confidence"]) == (over, met, 0.99)
    assert body["answer"].endswith(words), body["answer"]


@pytest.mark.parametrize("question", [
    "Out of 500,000 requests last month, 750 failed. Did we hit 99.9% availability?", "750 of our 500,000 requests failed. SLA 99.9%?",
    "We served 500,000 requests and 750 failed. Did we meet 99.9%?", "750 requests failed out of 500,000. SLA 99.9%",
    "750 failed requests out of 500,000, SLA 99.9%", "500,000 requests, 750 errors, target 99.9%", "500,000 calls and 750 of them failed. SLA 99.9%"])
def test_failed_requests_are_read_in_either_order(question):
    body = ask("sla-math", {"question": question})
    assert (body["uptime_pct"], body["compliant"], body["confidence"]) == (99.85, False, 0.99)


@pytest.mark.parametrize("question", [
    "2,000 requests succeeded and 5 failed. SLA 99.9%?", "3 failed out of 5 million requests. SLA 99.9%?", "3 requests failed out of 5k. SLA 99.9%?",
    "500,000 requests, 750 failed and 100 timed out. SLA 99.9%?", "The error rate was 0.15% last month, SLA 99.9%"])
def test_a_request_count_that_is_not_understood_lowers_the_confidence(question):
    assert ask("sla-math", {"question": question})["confidence"] < 0.9


def test_a_percentage_asked_about_is_a_target_not_a_measurement():
    rule = options("sla-math")
    assert sla_math.percents("Did we hit 99.9% availability?", rule) == (None, Decimal("99.9"))
    assert sla_math.percents("We hit 99.9% availability.", rule) == (Decimal("99.9"), None)
    assert sla_math.percents("Did uptime of 99.87% meet the SLA of 99.9%?", rule)[1] is not None


def test_target_and_measured_percentages_are_told_apart():
    rule = options("sla-math")
    assert sla_math.percents("Uptime was 99.87% against an SLA of 99.9%", rule) == (Decimal("99.87"), Decimal("99.9"))
    assert sla_math.percents("We guarantee four nines", rule) == (None, Decimal("99.99"))


def test_status_page_window_is_the_union_of_overlapping_incidents():
    start = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)
    hours = [(start + dt.timedelta(hours=a), start + dt.timedelta(hours=b)) for a, b in [(1, 3), (2, 4), (10, 11), (-5, 0.5)]]
    assert float(sla_math.merged_minutes(hours, start, start + dt.timedelta(days=1))) == 30 + 180 + 60


def test_counted_incidents_hold_the_figures_of_the_sum():
    body = ask("sla-math", {"question": "What was GitHub's uptime over the last 30 days?"})
    end, windows = Replay("sla-math").now(), []
    for one in body["incidents_counted"]:
        assert set(one) == {"impact", "started_at", "resolved_at"} and one["impact"] in options("sla-math")["counted_impacts"]
        windows.append(tuple(dt.datetime.fromisoformat(one[key]) for key in ("started_at", "resolved_at")))
    start = dt.datetime.combine(end.date() - dt.timedelta(days=30), dt.time(), dt.UTC)
    assert windows and float(round(sla_math.merged_minutes(windows, start, end), 2)) == body["downtime_minutes"]


def test_a_product_name_finds_its_makers_status_page():
    assert sla_math.named_page("Was CHATGPT available last week?", options("sla-math")) == ("openai", "OpenAI")


# --- hashprice ---

def test_without_a_height_only_a_hashprice_question_is_given_the_newest_block():
    assert ask("hashprice", {"question": "What is the weather?"})["verdict"] == "insufficient_input"
    assert ask("hashprice", {})["verdict"] == "insufficient_input"


def test_the_subsidy_halves_at_the_halving_block():
    before, after = ask("hashprice", {"block_height": "839999"}), ask("hashprice", {"block_height": "840000"})
    assert (before["subsidy_sats"], after["subsidy_sats"]) == (625_000_000, 312_500_000)
    assert before["fees_sats"] == before["reward_sats"] - 625_000_000


# --- wallet-balance ---

def test_namehash_known_answers():
    assert ens.namehash("eth") == "93cdeb708b7545dc668eb9280176169d1c33cfd8ed6f04690a0bcc88a93fc4ae"
    assert ens.namehash("vitalik.eth") == "ee6c4522aab0003e8d14cd40a6af439055fd2577951148c14b6cea9a53475835"
    assert ens.namehash("Vitalik.ETH") == ens.namehash("vitalik.eth")
    with pytest.raises(ens.NotAscii):
        ens.namehash("vitalík.eth")


def test_registry_address_is_written_with_its_checksum():
    assert checksum(ens.REGISTRY.lower()[2:]) == ens.REGISTRY


def test_the_address_after_token_is_the_token():
    holder, token = wallet_balance.holder_and_token(Ask("balance of token 0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48 held by "
                                                        "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045", {}), "ethereum")
    assert (holder, token) == ("0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045", "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48")


# --- mail-auth ---

class Zone:
    """TXT records by name, read in place of the resolvers."""

    def __init__(self, table):
        self.table, self.asked = table, []

    async def __call__(self, client, name):
        self.asked.append(name)
        return ("NOERROR", self.table[name]) if name in self.table else ("NXDOMAIN", [])


def test_spf_lookups_are_counted_through_includes_and_stop_at_a_loop(monkeypatch):
    zone = Zone({"a.example": ["v=spf1 include:b.example mx -all"], "b.example": ["v=spf1 a ip4:192.0.2.1 include:a.example ~all"]})
    monkeypatch.setattr(surel, "txt", zone)
    count, problems = asyncio.run(surel.spf_count(None, "v=spf1 include:a.example redirect=b.example"))
    assert count == 6 and zone.asked == ["a.example", "b.example"] and problems


def test_spf_counting_stops_past_the_limit(monkeypatch):
    zone = Zone({f"n{i}.example": [f"v=spf1 include:n{i + 1}.example"] for i in range(40)})
    monkeypatch.setattr(surel, "txt", zone)
    count, _ = asyncio.run(surel.spf_count(None, "v=spf1 include:n0.example"))
    assert count > surel.SPF_LIMIT and len(zone.asked) <= surel.SPF_LIMIT + 1


@pytest.mark.parametrize(("record", "ending"), [("v=spf1 -all", "-all"), ("v=spf1 include:x ~all", "~all"), ("v=spf1 a", None), ("v=spf1 all", "+all")])
def test_spf_all_qualifier(record, ending):
    assert surel.spf_all(record) == ending


def spf_reply(monkeypatch, records):
    """The whole reply about the SPF record of example.com, which publishes the given TXT records."""
    monkeypatch.setattr(surel, "txt", Zone({"example.com": records}))
    return ask("mail-auth", {"domain": "example.com", "record_type": "TXT", "question": "Is the SPF record of example.com within the lookup limit?"})


@pytest.mark.parametrize(("lookups", "within"), [(9, True), (10, True), (11, False)])
def test_the_spf_answer_says_which_side_of_the_limit_it_is_on(monkeypatch, lookups, within):
    body = spf_reply(monkeypatch, [" ".join(["v=spf1", *(f"a:h{i}.example" for i in range(lookups)), "-all"])])
    assert (body["spf"]["dns_lookups"], body["spf"]["within_limit"]) == (lookups, within)
    ending = "." if within else ", over the limit, so receivers return permerror."
    assert body["answer"].endswith(f"SPF ends -all and needs {lookups} of the 10 DNS lookups allowed{ending}"), body["answer"]


@pytest.mark.parametrize(("records", "words"), [([], ": no SPF record is published."), (["v=spf1 -all", "v=spf1 mx ~all"],
                                                "2 SPF records are published; RFC 7208 allows one (permerror).")])
def test_only_a_single_spf_record_is_counted(monkeypatch, records, words):
    body = spf_reply(monkeypatch, records)
    assert body["spf"] == {"records": records} and body["answer"].endswith(words)


# --- return-window ---

TABLE = return_window.table()


def test_every_retailer_is_quoted_with_address_and_date():
    assert len(TABLE) == 75
    for key, entry in TABLE.items():
        assert entry["url"].startswith("https://") and dt.date.fromisoformat(entry["read"]), key
        if entry["days"] is not None:
            assert re.search(rf"(?<!\d){entry['days']}(?!\d)", entry["quote"]), key


def test_every_quote_is_on_the_recorded_page():
    pages = json.loads((FOLDER / "return-window.json").read_text(encoding="utf-8"))["pages"]
    assert set(pages) == set(TABLE)
    for key, entry in TABLE.items():
        quotes = [entry["quote"], *(item["quote"] for item in entry["exceptions"]), *([entry["fee_quote"]] if entry["fee_quote"] else []),
                  *(rule["quote"] for rule in entry.get("holiday", [])), *([entry["also"]["quote"]] if entry.get("also") else [])]
        for quote in quotes:
            assert any(quote in excerpt for excerpt in pages[key]["excerpts"]), (key, quote)


def test_the_longest_name_decides_the_retailer():
    assert return_window.found_retailer("Apple AirPods bought on Amazon.com") == "amazon"
    assert return_window.found_retailer("returns at Marks and Spencer") == "marks-spencer"
    assert return_window.found_retailer("Targeted ads") is None


def test_a_category_window_needs_its_words_in_the_question():
    tv = ask("return-window", {"question": "How long do I have to return a TV to Walmart?"})
    plain = ask("return-window", {"question": "How long do I have to return a sweater to Walmart?"})
    assert (tv["return_window_days"], plain["return_window_days"]) == (30, 90)


def test_last_day_is_counted_from_the_purchase_date():
    body = ask("return-window", {"question": "I bought shoes from Nike on 2026-11-20. Can I still return them?"})
    assert body["window"]["last_day"] == "2027-01-19" and body["answer"].startswith("Yes, ")


@pytest.mark.parametrize(("question", "days", "start", "end"), [
    ("Can I return a sweater to Target after 60 days?", 90, "Yes, ", " 60 days is within it."),
    ("Can I return a TV to Walmart after 30 days?", 30, "Yes, ", " 30 days is within it."),
    ("Can I return a TV to Walmart after 31 days?", 30, "No, ", " 31 days is past it."),
    ("Can I return a TV to Walmart after 45 days?", 30, "No, ", " 45 days is past it."),
    ("I got it 91 days ago, does Target still take it back?", 90, "No, ", " 91 days is past it.")])
def test_a_number_of_days_is_judged_against_the_window(question, days, start, end):
    body = ask("return-window", {"question": question})
    assert body["return_window_days"] == days and body["answer"].startswith(start) and body["answer"].endswith(end)


@pytest.mark.parametrize(("bought", "start"), [("2026-11-26", "Yes, "), ("2026-11-25", "No, ")])
def test_the_last_day_itself_is_still_inside_the_window(bought, start):
    body = ask("return-window", {"question": f"I bought a TV at Walmart on {bought}. Can I still return it?"})
    assert body["answer"].startswith(start), body["answer"]
