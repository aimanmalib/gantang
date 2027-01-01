"""The reserves asked in plain words: dates, limits, figures stated in the question, weaknesses told in words, and a source over its quota. No network."""
import asyncio
import datetime as dt

import pytest
from test_ribut import events, held
from test_rizab import NOW, PORTS, WHO, ask, daily, hours, node

from teras import kapal, lemah, ribut
from teras.klien import Client, SourceDown
from teras.tetapan import services, sources

STORM = next(entry["options"] for entry in services() if entry["name"] == "storm-alert")


# --- a source over its quota ---

def test_a_quota_reported_with_status_200_is_no_empty_list_and_is_not_kept():
    bodies = [b'{"error":{"code":429,"message":"Too many requests."}}', b'{"features":[]}']

    async def twice():
        client = Client()

        async def reply(*_):
            return 200, bodies.pop(0)
        client._http = reply
        with pytest.raises(SourceDown):
            await client.fetch("portwatch-ports", params={"where": "x"})
        return (await client.fetch("portwatch-ports", params={"where": "x"})).json()
    assert asyncio.run(twice()) == {"features": []}
    assert all(sources()[name].get("error_body") for name in ("portwatch-ports", "portwatch-daily", "portwatch-disruptions"))


# --- storm-alert: a warning issued before the day and still in force (LS13) ---

def test_a_warning_issued_before_the_day_asked_is_read():
    day, table = NOW.date() - dt.timedelta(days=1), hours(100)
    start = dt.datetime.combine(day - dt.timedelta(days=1), dt.time())
    table["hourly"]["time"] = [(start + dt.timedelta(hours=at)).strftime("%Y-%m-%dT%H:%M") for at in range(len(table["hourly"]["time"]))]
    issued = day - dt.timedelta(days=2)

    def archive(params, path, payload):   # like the real archive: listed by the day of issue
        rows = [("Hurricane Warning", f"{issued}T09:00:00Z", f"{day + dt.timedelta(days=1)}T09:00:00Z"),
                ("Gale Warning", f"{issued}T09:00:00Z", f"{issued}T19:00:00Z")]
        return events(*(row for row in rows if params["sdate"] <= row[1][:10] <= params["edate"]))
    body = ask("storm-alert", "What was the storm risk in Miami yesterday?", held(**{"open-meteo": table, "iem-warnings": archive}))
    assert [row["event"] for row in body["alerts"]] == ["Hurricane Warning"] and "In force then: Hurricane Warning" in body["answer"]
    assert STORM["issued_back_days"] >= 7


# --- port-congestion ---

def port(question, last=7, **more):
    return ask("port-congestion", {"question": question, **more}, {"portwatch-ports": PORTS, "portwatch-daily": daily(last)})


@pytest.mark.parametrize(("question", "wait"), [
    ("Kotka has an average wait of 36 hours. How congested is it?", 36), ("Ships face a 2 day delay at Kotka. How bad is it?", 48),
    ("Is the average wait at Kotka above 24 hours?", None), ("Is the port of Kotka congested?", None)])
def test_a_wait_that_is_stated_counts_and_a_limit_does_not(question, wait):
    body = port(question, port="Kotka")
    assert body["wait_hours"] == wait
    if wait:
        assert body["congestion_level"] in ("high", "severe") and f"a wait of {wait} hours" in body["answer"]


def test_a_queue_and_a_rate_that_are_stated_need_no_source():
    body = ask("port-congestion", "18 container ships are waiting at Savannah and the berths handle 9 ships a day. How long is the wait?", {})
    assert body["wait_hours"] == 48 and body["congestion_level"] == "high" and "the average wait at Savannah is about 48 hours" in body["answer"]


def test_a_past_day_is_read_up_to_that_day():
    asked = []
    past = NOW.date() - dt.timedelta(days=20)

    def table(params, path, payload):
        asked.append(params["where"])
        return daily(7)
    body = ask("port-congestion", f"How congested was the port of Kotka on {past.day} {past:%B %Y}?", {"portwatch-ports": PORTS, "portwatch-daily": table})
    assert f"date<=DATE'{past.isoformat()}'" in asked[0] and " was " in body["answer"]


def test_a_port_code_is_looked_up_as_a_code():
    asked = []

    def ports(params, path, payload):
        asked.append(params["where"])
        return PORTS
    ask("port-congestion", {"port": "FIKTK"}, {"portwatch-ports": ports, "portwatch-daily": daily(7)})
    assert len(asked) == 1 and asked[0].endswith("LOCODE IN ('FIKTK','FI KTK')")


def test_the_missing_hours_are_named_when_they_are_asked_for():
    assert "No source read here gives the number" in port("How many hours do ships wait at the port of Kotka?")["answer"]
    assert "No source read here" not in port("How congested is the port of Kotka?")["answer"]


# --- onchain-metric ---

def balances(question, *wei, **more):
    table = {"ethereum": node(None), "archive-ethereum": node(hex(wei[0]))}
    return ask("onchain-metric", {"question": question, **more}, table)


@pytest.mark.parametrize(("limit", "start"), [("more than 1 ETH", "Yes, "), ("more than 2 ETH", "No, "), ("less than 2 ETH", "Yes, "), ("less than 1 ETH", "No, "),
                                               ("at least 1 thousand ETH", "No, "), ("above 1,000,000,000 Gwei", "Yes, ")])
def test_a_limit_is_compared_not_taken_for_a_claim(limit, start):
    assert balances(f"Did {WHO} hold {limit} on Ethereum at block 18000000?", 15 * 10**17)["answer"].startswith(start)


def test_a_token_is_not_answered_with_the_native_coin():
    body = balances(f"What was the USDC balance of {WHO} at block 18000000?", 15 * 10**17)
    assert body["verdict"] == "insufficient_input" and "USDC" in body["answer"]


@pytest.mark.parametrize(("unit", "first"), [("ETH", " was 1.5 ETH ("), ("Gwei", " was 1,500,000,000 Gwei (")])
def test_the_unit_asked_for_comes_first(unit, first):
    assert first in balances(f"What was the balance in {unit} of {WHO} at block 18000000?", 15 * 10**17)["answer"]


@pytest.mark.parametrize(("wei", "said"), [(1234567891234567891234, "1,234.567891 ETH"), (1234567891234567891, "1.234568 ETH"), (12345678912, "0.000000012345678912 ETH"),
                                          (0, "0 ETH")])
def test_figures_are_short_and_a_small_balance_is_not_rounded_to_nothing(wei, said):
    body = balances(f"What was the balance in ETH of {WHO} at block 18000000?", wei)
    assert f" was {said} (" in body["answer"] and body["balance_wei"] == str(wei)


@pytest.mark.parametrize(("question", "metric", "unit"), [
    ("How many transactions had {who} sent at block 18000000?", "balance", "transactions"),      # the parameter holds its default
    ("What was the nonce at block 18000000?", "", "transactions"), ("What was it for {who}?", "transaction_count", "transactions"),
    ("What was it for {who}?", "tx_count", "transactions"), ("What was it for {who}?", "native balance", "Gwei"),
    ("What was the balance after the number of transactions sent by then?", "balance", "Gwei")])
def test_the_question_says_whether_transactions_or_a_balance_are_asked(question, metric, unit):
    body = balances(question.format(who=WHO), 15 * 10**17, address=WHO, block="18000000", metric=metric)
    start = "The transaction count (nonce) at block 18000000 was 7." if unit == "transactions" else "The balance at block 18000000 was 1,500,000,000 Gwei (1.5 ETH)."
    assert body["unit"] == unit and body["answer"] == start and body["address"] == WHO and body["chain"] == "ethereum"


def test_two_blocks_give_the_change():
    def archive(params, path, payload):
        late = payload["params"][1] == hex(18000100)
        return {"result": hex(25 * 10**17 if late else 15 * 10**17) if payload["method"] == "eth_getBalance" else "0x5"}
    body = ask("onchain-metric", f"How did the ETH balance of {WHO} change between block 18000000 and block 18000100?",
               {"ethereum": node(None), "archive-ethereum": archive})
    assert " rose by 1 ETH " in body["answer"] and body["balance_before_gwei"] == 1.5e9 and body["balance_gwei"] == 2.5e9 and body["block"] == "18000100"


# --- tx-risk ---

@pytest.mark.parametrize(("text", "flags"), [
    ("$90 order, billing address in Ohio, shipping address in Romania", {"two_places"}), ("$90 order, billing address in Ohio, shipping address in Ohio", set()),
    ("$90 order, billing address in Texas and shipping address in Texas", set()), ("$700 to an account opened yesterday", {"new_account"}),
    ("$700 paid to new bank details", {"changed_details"}), ("$700 to a caller claiming to be the police", {"impersonation"}),
    ("$700 to a wallet that is not on the OFAC list", set()), ("$700 to a wallet on the OFAC list", {"known_bad"}),
    ("A $40 lunch at a known cafe. Is this a scam?", set()), ("$40 sent after a phishing mail. Is this risky?", {"known_bad"})])
def test_flags_told_in_words(text, flags):
    assert set(ask("tx-risk", text, {})["weights"]) == flags


# --- contract-audit ---

@pytest.mark.parametrize(("text", "first"), [
    ("Which weakness lets a receiver call withdraw again before the balance is updated?", "reentrancy"), ("Is tx.origin fine for the owner check?", "tx_origin"),
    ("How severe is an initialize() that anyone can call?", "initializer"), ("Can a flash loan move the price that a lending pool reads?", "oracle"),
    ("Is block.timestamp good enough to draw a lottery winner?", "randomness"), ("Is it safe to delegatecall a library that the user names?", "delegatecall"),
    ("Can a signed permit without a nonce be used twice?", "replay"), ("What happens when a loop pays every holder?", "loop"),
    ("Can the owner mint an unlimited supply?", "uncapped_mint"), ("Can anyone read a private variable that stores a password?", "private_data")])
def test_a_weakness_told_in_words(text, first):
    assert lemah.described(text)[0]["id"] == first
    body = ask("contract-audit", text, {})
    assert body["rules"][0] == first and body["findings"][0]["severity"] in body["answer"]


@pytest.mark.parametrize("text", ["Can you audit my contract?", "What does an audit cost?", "Which chain is the cheapest for a token?"])
def test_a_question_without_a_weakness_gets_none(text):
    assert lemah.described(text) == []


@pytest.mark.parametrize(("text", "start"), [
    ("Is it upgradeable?", "Yes, its code can be replaced"), ("Is the source verified?", "Yes, its source is published"),
    ("Does it have a mint function?", "Yes, it has mint()"),
    ("Does it have a pause function?", "No function called pause"), ("Who controls it?", "Its owner is 0xAb"), ("Audit it", "")])
def test_the_plain_question_about_a_contract_is_answered_first(text, start):
    said = lemah.direct(text, {"mint", "transfer"}, True, True, "0xAb")
    assert said.startswith(start) if start else said == ""


# --- vessel-position ---

@pytest.mark.parametrize(("text", "knots"), [
    ("A ship sailed 180 nautical miles in 12 hours", 15), ("She covered 37.04 km in 60 minutes", 20), ("It made 480 nautical miles in 2 days", 10),
    ("At 10:00 it was at 54.0N 10.0E and at 12:00 at 54.5N 10.0E", 15.01), ("At 23:00 it was at 54.0N 10.0E and at 01:00 at 54.5N 10.0E", 15.01)])
def test_speed_from_stated_figures(text, knots):
    assert round(kapal.worked_out(text)[0], 2) == knots


@pytest.mark.parametrize(("text", "start"), [
    ("The ship reports 14.2 knots. Does it exceed a 12 knot limit?", "Yes, "), ("The ship reports 11 knots. Does it exceed a 12 knot limit?", "No, "),
    ("The ship reports 11 knots. Is it under the limit of 12 knots?", "Yes, ")])
def test_a_stated_speed_against_a_limit(text, start):
    assert ask("vessel-position", text, {})["answer"].startswith(start)


def ship(question):
    row = {"mmsi": 230000001, "geometry": {"coordinates": [24.9, 60.1]}, "properties": {"sog": 10.0, "cog": 90, "navStat": 0, "timestampExternal": NOW.timestamp() * 1000}}
    return ask("vessel-position", question, {"ais-vessels": [{"mmsi": 230000001, "name": "MARIA", "imo": 0}], "ais-locations": {"features": [row]}})


def test_an_old_position_is_not_answered_with_the_newest():
    past = NOW - dt.timedelta(days=2)
    body = ship(f"How fast was the ship MARIA on {past.day} {past:%B %Y} at 12:00 UTC?")
    assert body["verdict"] == "not_covered" and body["speed_knots"] is None
    assert ship("How fast is the ship MARIA?")["speed_knots"] == 10


@pytest.mark.parametrize(("limit", "start"), [("above 15 knots", "No, "), ("above 8 knots", "Yes, "), ("below 15 knots", "Yes, ")])
def test_a_limit_against_the_report(limit, start):
    assert ship(f"Is the ship MARIA {limit}?")["answer"].startswith(start)


def test_a_limit_word_in_a_statement_is_a_fact():
    assert kapal.speeds("The ship makes over 14 knots.") == (14.0, None) and ribut.LIMIT.search("over")


