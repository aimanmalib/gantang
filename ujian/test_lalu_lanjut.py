"""Questions about the past in depth-slippage, defi-yield and weather, and the title that a question about authors names."""

import asyncio
import datetime as dt
import json
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from app import run
from servis import grid_price, paper_search
from teras import arkib, cuacalalu, katalog, kolam, lalu, pindahan, tandacuci
from teras.klien import SourceDown
from ukur.rakaman import FOLDER, Replay

CASES = json.loads((FOLDER.parent / "emas" / "chain-proof.json").read_text(encoding="utf-8"))

NOW = dt.datetime(2026, 12, 26, 12, tzinfo=dt.UTC)


def said(service, question, client=None):
    return asyncio.run(run(katalog.live()[service], {"question": question}, client or Replay(service)))


class Nodes:
    """Archive nodes that answer from a list: a result, None (state not held), "revert" or "down"."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    async def rpc(self, source, method, params):
        self.asked.append(source)
        answer = self.answers[len(self.asked) - 1]
        if answer == "down":
            raise SourceDown("down")
        body = {"error": {"message": "execution reverted"}} if answer == "revert" else {"result": answer}
        return None if answer == "revert" else answer, SimpleNamespace(json=lambda: body)


@pytest.mark.parametrize(("answers", "result", "asked"), [(["0x1"], "0x1", 1), (["down", "0x2"], "0x2", 2), ([None, "0x3"], "0x3", 2), (["revert", "0x4"], None, 1)])
def test_an_empty_reply_asks_the_next_archive_and_a_revert_does_not(answers, result, asked):
    nodes = Nodes(*answers)
    assert asyncio.run(arkib.ask_archive(nodes, "ethereum", "eth_call", []))[0] == result
    assert len(nodes.asked) == asked


def test_no_archive_with_the_state_is_no_answer():
    with pytest.raises(SourceDown):
        asyncio.run(arkib.ask_archive(Nodes(None, "down"), "ethereum", "eth_call", []))


def test_a_price_feed_is_read_at_the_ethereum_block_of_the_moment():
    seen = []

    async def rpc(_, method, params):
        seen.append(params)
        return "0x" + f"{7:064x}", None

    words, _ = asyncio.run(arkib.Then(SimpleNamespace(rpc=rpc), "base", 256).eth_call("ethereum", "0xfeed", "0xfeaf968c"))
    assert words == [7] and seen[0][1] == "0x100"


def test_the_liquidity_of_a_past_block_is_not_that_of_today():
    body = said("depth-slippage", "How much liquidity was in the WETH/USDC 0.05% pool on Uniswap V3 at block 21000000?")
    assert body["block"] == 21000000 and "held" in body["answer"] and "at block 21,000,000" in body["answer"]


def day(text, base=1.0):
    return kolam.Day(dt.datetime.fromisoformat(text), base, None, base, 1.0)


def test_a_missing_day_of_a_yield_gets_no_neighbour():
    rows = [day("2026-11-29T23:00:00+00:00"), day("2026-12-02T23:00:00+00:00")]
    past = SimpleNamespace(moment=dt.datetime(2026, 12, 1, tzinfo=dt.UTC), until=dt.datetime(2026, 12, 2, tzinfo=dt.UTC))
    assert kolam.on_day(rows, past) is None
    assert kolam.on_day([*rows, day("2026-12-01T01:00:00+00:00", 2.0), day("2026-12-01T23:00:00+00:00", 3.0)], past).base == 3.0


@pytest.mark.parametrize(
    ("text", "first", "last", "hour"),
    [
        ("High in London on 1 December 2026?", "2026-12-01", "2026-12-01", None),
        ("Weather in Oslo yesterday", "2026-12-25", "2026-12-25", None),
        ("Temperature in Tokyo at 15:00 on 5 July 2025", "2025-07-05", "2025-07-05", 15),
        ("Average temperature in Paris in February 2024", "2024-02-01", "2024-02-29", None),
        ("Rain in Rome at the end of 2024", "2024-12-31", "2024-12-31", None),
    ],
)
def test_the_past_days_a_weather_question_names(text, first, last, hour):
    found = cuacalalu.days_in(text, NOW)
    assert (found[0].isoformat(), found[1].isoformat(), found[3]) == (first, last, hour)


@pytest.mark.parametrize("text", ["Oslo tomorrow", "Weather in Oslo on 20 June 2027", "Weather in Oslo", "Will it rain in Rome on 28 December 2026?", "Weather in Oslo today"])
def test_a_forecast_question_stays_a_forecast(text):
    assert cuacalalu.days_in(text, NOW) is None


class Sky:
    """Twenty-four equal hours, but for one."""

    def __init__(self, rain=0.0, code=3, hours=24):
        self.rain, self.code, self.hours, self.source = rain, code, hours, None

    def now(self):
        return NOW

    async def fetch(self, source, params):
        self.source, day = source, params["start_date"]
        table = {"time": [f"{day}T{hour:02d}:00" for hour in range(self.hours)], "temperature_2m": [5.0] * 15 + [9.0] + [5.0] * 8, "precipitation": [self.rain] + [0.0] * 23,
                 "weather_code": [self.code] * 24}
        return SimpleNamespace(json=lambda: {"hourly": table}, evidence=lambda **more: {"source": source} | more)


def weather(client, question):
    from servis.weather import asks

    place = SimpleNamespace(name="Oslo", lat=59.9, lon=10.7, country="NO")
    return asyncio.run(cuacalalu.reply_for(client, place, cuacalalu.days_in(question, NOW), question, None, asks, "m"))


@pytest.mark.parametrize(
    ("client", "question", "start"),
    [
        (Sky(), "Did it rain in Oslo on 1 June 2026?", "No, it stayed dry in Oslo on Monday 1 June 2026: high 9 °C, low 5 °C"),
        (Sky(rain=0.2), "Did it rain in Oslo on 1 June 2026?", "Yes, it rained in Oslo"),
        (Sky(rain=0.2), "Did it snow in Oslo on 1 June 2026?", "No, it did not snow in Oslo"),
        (Sky(rain=0.2, code=73), "Did it snow in Oslo on 1 June 2026?", "Yes, it snowed in Oslo"),
        (Sky(), "Temperature in Oslo at 15:00 on 1 June 2026?", "Oslo on Monday 1 June 2026, 15:00 local time: 9 °C. The whole day: high 9 °C"),
    ],
)
def test_the_first_words_about_a_past_day(client, question, start):
    assert weather(client, question)["answer"].startswith(start)


def test_a_recent_day_comes_from_the_models_own_past():
    old, recent = Sky(), Sky()
    weather(old, "High in Oslo on 1 June 2026?")
    weather(recent, "High in Oslo yesterday?")
    assert (old.source, recent.source) == ("open-meteo-archive", "open-meteo")


def test_a_day_with_missing_hours_gives_no_high():
    with pytest.raises(SourceDown):
        weather(Sky(hours=12), "High in Oslo on 1 June 2026?")


@pytest.mark.parametrize(
    ("question", "query", "title"),
    [
        ("Who wrote Attention Is All You Need and in what year?", "Attention Is All You Need", True),
        ("Who are the authors of Deep Residual Learning for Image Recognition?", "Deep Residual Learning for Image Recognition", True),
        ("papers on what makes teams work", "what makes teams work", False),
    ],
)
def test_the_title_in_a_question_about_authors(question, query, title):
    ask = SimpleNamespace(question=question, get=lambda name: "")
    assert paper_search.query_of(ask, katalog.live()["paper-search"].entry["options"]) == query
    assert bool(paper_search.AUTHORS.search(question)) is title


@pytest.mark.parametrize(
    ("text", "strong", "weak", "denied"),
    [
        ("Both accounts have the same beneficial owner.", 1, 0, 0),
        ("The wallets were funded by the same address and trade back and forth.", 1, 1, 0),
        ("They are not controlled by the same person.", 0, 0, 1),
        ("0 of 1,200 trades were self-trades.", 0, 0, 1),
        ("Is it traded back and forth by the same owner?", 0, 0, 0),
        ("The top 3 wallets carry 40% of the volume.", 0, 0, 0),
        ("The top 3 wallets carry 60% of the volume.", 0, 1, 0),
    ],
)
def test_the_signs_of_wash_trading_that_a_question_states(text, strong, weak, denied):
    assert tuple(map(len, tandacuci.stated(text, 50))) == (strong, weak, denied)


@pytest.mark.parametrize(
    ("question", "verdict"),
    [
        ("Account 1 buys 500 shares at 10:00 from Account 2; both accounts have the same beneficial owner.", "wash_trading"),
        ("Alice and Bob are not controlled by the same person. Is this wash trading?", "organic"),
        ("The trades run in a circle between related accounts.", "wash_trading"),
        ("Orders were placed at regular intervals.", "inconclusive"),
    ],
)
def test_wash_trading_from_facts(question, verdict):
    assert said("wash-trading", question)["verdict"] == verdict


def test_times_and_prices_do_not_hide_a_trade():
    edges, unread = pindahan.parse("On 1 June 2025 at 10:00 UTC wallet A sold 100 ETH to wallet B at $2,500. 2025-06-01T10:01:00Z B -> A 100.", ("On",))
    assert (len(edges), unread) == (2, [])


@pytest.mark.parametrize(
    ("question", "refund"),
    [
        ("Can I get a refund on a basic economy ticket if the airline cancels the flight?", True),
        ("Is a basic economy ticket refundable within 24 hours of booking, 10 days before departure?", True),
        ("The fare is refundable only if the airline cancels. Can I cancel for a refund?", False),
        ("Non-refundable, except if the airline cancels. I want to cancel. Do I get a refund?", False),
        ("If I cancel my flight, do I get a refund on a non-refundable fare?", False),
    ],
)
def test_a_refund_when_the_airline_would_cancel(question, refund):
    assert said("fare-rules", question)["refundable"] is refund


def test_a_state_proof_of_the_past_is_not_claimed():
    asked = [case["params"].get("question", "") for case in CASES if "expected" in case]
    question = next(text for text in asked if "0x" in text and "transaction" not in text)
    now, then = said("chain-proof", question), said("chain-proof", f"{question} At block 21000000.")
    assert then["answer"] == f"Only the present state can be proven here, not the past one asked for. {now['answer']}"
    assert then["confidence"] == 0.5


def test_hours_ago_are_counted_from_now():
    assert lalu.asked("What was the gas price 3 hours ago?", NOW).moment == NOW - dt.timedelta(hours=3)
    assert lalu.asked("What was the gas price an hour ago?", NOW).moment == NOW - dt.timedelta(hours=1)


def test_hours_ago_in_the_time_of_the_market():
    found = grid_price.moment("NYC zone price 5 hours ago", ZoneInfo("America/New_York"), NOW.replace(minute=20))
    assert found.isoformat() == "2026-12-26T02:00:00-05:00"


@pytest.mark.parametrize(
    ("service", "question", "start"),
    [
        ("return-window", "Bought 11/20/2026, 30-day policy, returning 12/22/2026. Allowed?", "No, 32 days"),
        ("return-window", "Bought 11/25/2026, 30-day policy, returning 12/22/2026. Allowed?", "Yes, 27 days"),
        ("delivery-window", "Shipped 12/01/2026, delivered 12/04/2026, promised 2-3 business days. On time?", "Yes, it took 3 business days"),
    ],
)
def test_dates_in_figures(service, question, start):
    assert said(service, question)["answer"].startswith(start)


def test_a_fee_named_after_a_colon_is_not_the_fare():
    body = said("fare-rules", "Fare $500: change fee $75. New flight costs $600. What do I pay in total to change?")
    assert body["change_fee"] == 75
