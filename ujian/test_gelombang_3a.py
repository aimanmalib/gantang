"""Wave 3, part 1: periods, market time, delivery dates, company names, pool choice and the default chain, on recordings or pure functions."""
import asyncio
import datetime as dt
from zoneinfo import ZoneInfo

import pytest

from app import run
from servis import delivery_window, filing_watch, grid_price
from teras import tempoh
from teras.katalog import Ask, live
from teras.tetapan import services
from ukur.rakaman import Replay

TODAY = dt.date(2026, 12, 26)


def options(name):
    return next(entry for entry in services() if entry["name"] == name)["options"]


def ask(name, params):
    return asyncio.run(run(live()[name], params, Replay(name)))


@pytest.mark.parametrize(
    ("text", "start", "end"),
    [
        ("in the last 12 months", "2025-12-26", "2026-12-26"),
        ("past 90 days", "2026-09-27", "2026-12-26"),
        ("Q3 2026", "2026-07-01", "2026-09-30"),
        ("2026 Q4", "2026-10-01", "2026-12-26"),  # a quarter not yet over ends today
        ("filings in 2025", "2025-01-01", "2025-12-31"),
        ("since 2026-10-01", "2026-10-01", "2026-12-26"),
        ("between 1 March 2026 and 30 June 2026", "2026-03-01", "2026-06-30"),
        ("this year", "2026-01-01", "2026-12-26"),
        ("last week", "2026-12-19", "2026-12-26"),
        ("8-Ks in December 2026", "2026-12-01", "2026-12-26"),  # regression: read as the whole of 2026
        ("in Nov. 2025", "2025-11-01", "2025-11-30"),
        ("from January to March 2026", "2026-01-01", "2026-03-31"),
        ("March 2025 to June 2026", "2025-03-01", "2026-06-30"),
        ("since May 2025", "2025-05-01", "2026-12-26"),
        ("after May 2025", "2025-06-01", "2026-12-26"),
        ("since 2020", "2020-01-01", "2026-12-26"),  # regression: read as the year 2020 only
        ("after 2020", "2021-01-01", "2026-12-26"),
        ("from 2020 to 2023", "2020-01-01", "2023-12-31"),
        ("filed in November", "2026-11-01", "2026-11-30"),
        ("since August", "2026-08-01", "2026-12-26"),
    ],
)
def test_periods_that_are_read(text, start, end):
    found = tempoh.period(text, TODAY)
    assert (found.start.isoformat(), found.end.isoformat()) == (start, end)


@pytest.mark.parametrize("text", ["recently", "8-K filings", "CIK 1318605", "2031", "last 0 days", "", "before 2020", "until June 2025", "in January 2027", "on May 5, 2026"])
def test_no_period_is_invented(text):
    assert tempoh.period(text, TODAY) is None


@pytest.mark.parametrize(
    ("question", "name"),
    [
        ("How many 8-K filings did Microsoft file in Q3 2026?", "Microsoft"),  # regression: "-K Microsoft" was searched; the capitalised run now drops "-K"
        ("insider trades at Meta Platforms in the past 6 months", "Meta Platforms"),
        ("How many filings did Berkshire Hathaway submit between 1 March 2026 and 30 June 2026?", "Berkshire Hathaway"),
        ("Did NVIDIA file a 10-K this year?", "NVIDIA"),
        ("Coca-Cola 8-K filings in 2025", "Coca-Cola"),
        ("List recent SEC filings of Palantir", "Palantir"),  # regression: "recent" took the next word with it
        ("Did Nvidia file any 8-Ks in December 2026?", "Nvidia"),
        ("How many Form 4s did Oracle report from January to March 2026?", "Oracle"),
        ("How many filings did Ford make on May 5, 2026?", "Ford"),
        ("filings of 3M in 2025", "3M"),
    ],
)
def test_the_company_in_a_question(question, name):
    rule = options("filing-watch")
    assert filing_watch.entity_text(Ask(question, {}, rule), rule) == name


def test_a_single_date_is_one_day_only_for_a_caller_that_asks():
    found = tempoh.period("filed on May 5, 2026", TODAY, one_day=True)
    assert found.start == found.end == dt.date(2026, 5, 5)


def test_proxy_statements_narrow_to_one_form():
    rule = options("filing-watch")
    assert filing_watch.forms_in("proxy statements of Exxon Mobil", rule) == ["DEF 14A"]
    assert filing_watch.forms_in("Did Nvidia file any 8-Ks in December?", rule) == ["8-K"]  # regression: the plural was every form
    assert filing_watch.forms_in("Form 4s of Oracle on 4 May", rule) == ["4"] and filing_watch.forms_in("filings on 4 May 2026", rule) == []
    assert filing_watch.forms_in("Form 4 filings", rule) == ["4"] and filing_watch.forms_in("all filings", rule) == []


@pytest.mark.parametrize(
    ("text", "local"),
    [
        ("2026-12-25T14:00:00Z", "2026-12-25 09:00"),
        ("2026-12-24T20:00:00+01:00", "2026-12-24 14:00"),
        ("2026-12-25 at 3 pm", "2026-12-25 15:00"),
        ("2026-12-25 18:00", "2026-12-25 18:00"),
        ("2026-07-04T16:00Z", "2026-07-04 12:00"),  # summer time: four hours behind UTC
    ],
)
def test_interval_start_in_market_time(text, local):
    assert grid_price.moment(text, ZoneInfo("America/New_York"), dt.datetime(2026, 12, 26, tzinfo=dt.UTC)).strftime("%Y-%m-%d %H:%M") == local


def test_a_time_without_an_hour_is_no_interval():
    assert grid_price.moment("2026-12-25", ZoneInfo("America/New_York"), dt.datetime(2026, 12, 26, tzinfo=dt.UTC)) is None


def test_real_time_takes_the_interval_that_contains_the_hour():
    rows = '"Time Stamp","Name","PTID","LBMP ($/MWHr)"\n"12/25/2026 14:55:00","WEST",1,9.00\n"12/25/2026 15:05:00","WEST",1,8.24\n"12/25/2026 15:10:00","WEST",1,7.00\n'
    start = dt.datetime(2026, 12, 25, 15, 0, tzinfo=ZoneInfo("America/New_York"))
    assert grid_price.price_at(rows, "WEST", start, real_time=True)[0] == 8.24


def test_days_skip_what_the_carrier_does_not_count():
    christmas, new_year = {dt.date(2026, 12, 25)}, {dt.date(2027, 1, 1)}
    assert delivery_window.add_days(dt.date(2026, 12, 31), 2, new_year, {5, 6}) == dt.date(2027, 1, 5)       # business days, holiday on Friday
    assert delivery_window.add_days(dt.date(2026, 12, 24), 1, christmas, {6}) == dt.date(2026, 12, 26)      # USPS counts Saturday
    assert delivery_window.add_days(dt.date(2026, 12, 24), 1, christmas, set()) == dt.date(2026, 12, 26)    # every day, but not the holiday


def test_a_dated_shipment_gets_its_dates_and_the_far_range():
    body = ask("delivery-window", {"question": "FedEx Ground to Honolulu, Hawaii shipped 2026-12-24"})
    assert (body["transit_days_min"], body["transit_days_max"]) == (3, 7) and body["is_estimate"] is False
    assert body["delivery_window"] == {"shipped": "2026-12-24", "earliest": "2026-12-30", "latest": "2027-01-06"}
    assert body["answer"].endswith("it arrives between 2026-12-30 and 2027-01-06.")


def test_a_place_outside_the_service_is_refused_not_guessed():
    body = ask("delivery-window", {"carrier": "USPS Ground Advantage", "route": "New York to Germany"})
    assert body["verdict"] == "not_covered" and body["transit_days_max"] is None


def test_without_a_fee_tier_the_deepest_pool_is_given_and_said():
    body = ask("depth-slippage", {"question": "USDC WETH pool on Base"})
    assert body["confidence_rule"] == "partial" and any("deepest" in note for note in body["limits"])


def test_a_token_symbol_alone_is_no_pool():
    """Regression: "WBTC/WETH" was read as the WBTC token contract, which has no token0()."""
    body = ask("depth-slippage", {"pool": "WBTC/WETH 0.05%", "chain": "ethereum"})
    assert body["pool"].lower() == "0x4585fe77225b41b697c938b018e2ac67ac5a20c0"


@pytest.mark.parametrize(("params", "verdict"), [({"question": "???"}, "insufficient_input"), ({"question": "current gas price"}, None)])
def test_a_chain_is_assumed_only_for_a_question_about_gas(params, verdict):
    body = ask("gas-fee", params)
    assert body.get("verdict") == verdict
    if verdict is None:
        assert body["chain"] == "ethereum" and body["confidence_rule"] == "partial"


def test_the_answers_hold_the_finding_only():
    """D55: one sentence with the scored value; doubts and details stand in the limits and the fields."""
    reserve = ask("reserve-ratio", {"asset": "TrueUSD"})
    assert reserve["answer"].startswith("The attested reserve of TUSD is ") and reserve["answer"].count(".") <= 3
    gas = ask("gas-fee", {"chain": "arbitrum"})
    assert gas["answer"].startswith("The current gas price on Arbitrum is ") and "tip" not in gas["answer"]


@pytest.mark.parametrize(("service", "params", "answer"), [
    ("gas-fee", {"question": "What is the gas price on Ethereum right now?"}, "The current gas price on Ethereum is 0.06943 gwei."),
    ("gas-fee", {"chain": "polygon"}, "The current gas price on Polygon is 324.6 gwei."),
    ("gas-fee", {"chain": "arbitrum"}, "The current gas price on Arbitrum is 0.02 gwei."),
    ("gas-fee", {"question": "What does an ETH transfer cost on Base in dollars?"}, "A plain ETH transfer on Base costs about $0.0002, at a gas price of 0.006075 gwei."),
    ("gas-fee", {"question": "How expensive is it to send ETH on Base today?"}, "A plain ETH transfer on Base costs about $0.0002, at a gas price of 0.006075 gwei."),
    ("filing-watch", {"entity": "Apple", "period": "2025"}, "80 filings by Apple Inc. in 2025 were found on SEC EDGAR."),
    ("filing-watch", {"question": "How many proxy statements did Exxon Mobil file in 2025?"}, "1 DEF 14A filing by EXXON MOBIL CORP in 2025 was found on SEC EDGAR."),
    ("depth-slippage", {"pool": "WBTC/WETH 0.05%", "chain": "ethereum"}, "The WBTC/WETH pool on Ethereum holds $30,726,322.20 USD of liquidity as of block 26,710,899."),
])
def test_the_whole_answer(service, params, answer):
    """D59: the wording the local judge passes, word for word, on the recorded readings."""
    assert ask(service, params)["answer"] == answer


def test_a_price_is_shown_to_four_digits_and_large_ones_whole():
    from decimal import Decimal

    from servis.gas_fee import digits
    assert [digits(Decimal(text)) for text in ("0", "0.000012344", "1.23456", "999.96", "12345.6")] == ["0", "0.00001234", "1.235", "1,000", "12,346"]
