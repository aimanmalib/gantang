"""coin-price and air-temp: which coin or place is meant, which reading leads, and what is said when a source is missing. No network."""
import asyncio
import datetime as dt
import json

import pytest
from ujian_emas import cases

from app import run
from teras import balasan, harga, katalog
from teras.klien import Client, SourceDown
from teras.tetapan import ROOT, coins
from ukur.rakaman import Replay

NOW = dt.datetime(2026, 12, 29, 18, 0, tzinfo=dt.UTC)
LONDON = {"name": "London", "latitude": 51.5, "longitude": -0.12, "country_code": "GB", "country": "United Kingdom", "population": 9000000, "feature_code": "PPLC"}


class Reading:
    def __init__(self, source, body):
        self.source, self.held, self.label = source, body, source

    @property
    def body(self):
        return self.held.encode()

    def json(self):
        return json.loads(self.held)

    def evidence(self, **more):
        return {"source": self.source, "url": "https://example.org", "retrieved_at": "2026-12-29T18:00:00Z"} | more


class Told(Client):
    """Answers from `pages` ({source: body, or a function of (path, params)}); a feed gives (price, age in minutes). Anything else is down."""

    def __init__(self, pages=None, feeds=None):
        super().__init__()
        self.pages, self.feeds, self.asked = pages or {}, feeds or {}, []

    def now(self):
        return NOW

    async def fetch(self, source, params=None, path="", **more):
        self.asked.append((source, path, params))
        if source not in self.pages:
            raise SourceDown(f"{source} is down")
        page = self.pages[source]
        return Reading(source, json.dumps(page(path, params) if callable(page) else page) if not isinstance(page, str) else page)

    async def eth_call(self, chain, address, data):
        symbol = next((symbol for symbol, row in coins()["known"].items() if row.get("feed") == address), None)
        if symbol not in self.feeds:
            raise SourceDown("the node is down")
        price, age = self.feeds[symbol]
        moment = int(NOW.timestamp()) - age * 60
        return ([8] if data == "0x313ce567" else [1, round(price * 10**8), moment, moment, 1]), Reading("arbitrum", "{}")


def listed(age=1, **prices):
    moment, known = int(NOW.timestamp()) - age * 60, coins()["known"]
    return {"price-now": {"coins": {f"coingecko:{known[symbol]['id']}": {"price": price, "symbol": symbol, "timestamp": moment} for symbol, price in prices.items()}}}


def ask(name, question, client, **params):
    body = asyncio.run(run(katalog.live()[name], {"question": question, **params}, client))
    assert balasan.problems(body) == []
    return body


# --- which coin ---

@pytest.mark.parametrize(("text", "symbols"), [
    ("price of BTC", ["BTC"]), ("bitcoin cash and bitcoin", ["BCH", "BTC"]), ("wrapped bitcoin", ["WBTC"]), ("ethereum classic", ["ETC"]), ("BTCUSDT", ["BTC"]),
    ("ETH/USD", ["ETH"]), ("two ethers", ["ETH"]), ("the link is near the dot", []), ("LINK and DOT", ["LINK", "DOT"]), ("$SOL", ["SOL"]), ("a solution", []),
    ("btc btc bitcoin", ["BTC"]), ("USDT", ["USDT"]), ("pre-BTC", []), ("the graph", ["GRT"]), ("What will you do, sir?", [])])
def test_coins_are_read_by_name_and_symbol(text, symbols):
    assert [symbol for symbol, _, _ in harga.named(text, coins)] == symbols


@pytest.mark.parametrize(("word", "symbol"), [("btc", "BTC"), ("link", "LINK"), ("Near", "NEAR"), ("$op", "OP"), ("eth-usd", "ETH"), ("SOLUSDT", "SOL"), ("Shiba Inu", "SHIB"),
                                              ("usdt", "USDT"), ("QQZZ", None), ("", None)])
def test_the_parameter_takes_a_symbol_in_any_case(word, symbol):
    assert harga.given(word, coins) == symbol


def test_the_coin_list_is_sound():
    rows = coins()["known"]
    names = [name.lower() for row in rows.values() for name in row["names"]]
    assert len(names) == len(set(names)) and len({row["id"] for row in rows.values()}) == len(rows) and set(coins()["capitals_only"]) <= set(rows)
    assert not {symbol.lower() for symbol in rows} & {name for symbol, row in rows.items() for name in row["names"] if name != symbol.lower()}


# --- which reading ---

def test_the_newer_reading_is_the_price_and_the_other_one_is_shown():
    old_feed = ask("coin-price", "price of BTC?", Told(listed(BTC=50100), {"BTC": (50000, 30)}))
    assert old_feed["price_usd"] == 50100 and "Chainlink BTC/USD on Arbitrum reads $50,000.00, 0.20 % less (17:30 UTC)" in old_feed["answer"]
    new_feed = ask("coin-price", "price of BTC?", Told(listed(age=40, BTC=50100), {"BTC": (50000, 3)}))
    assert new_feed["price_usd"] == 50000 and new_feed["price_as_of"] == "2026-12-29T17:57:00Z" and new_feed["confidence_rule"] == "agreed"
    assert new_feed["unit"] == "US dollars" and new_feed["value"] == 50000 and len(new_feed["evidence"]) == 2


def test_a_gap_a_lost_source_and_a_stale_feed_lower_the_confidence():
    assert ask("coin-price", "price of BTC?", Told(listed(BTC=50000), {"BTC": (48000, 9)}))["confidence_rule"] == "differs"
    assert ask("coin-price", "price of BTC?", Told(listed(BTC=50000)))["confidence_rule"] == "single"
    assert ask("coin-price", "price of BTC?", Told(feeds={"BTC": (50000, 9)}))["price_usd"] == 50000
    stale = ask("coin-price", "price of BTC?", Told(feeds={"BTC": (50000, 27 * 60)}))
    assert stale["verdict"] == "source_unavailable" and "price_usd" not in stale
    assert ask("coin-price", "price of BTC?", Told(listed(age=200, BTC=50000)))["verdict"] == "source_unavailable"


@pytest.mark.parametrize(("question", "start"), [
    ("How much is 0.5 BTC worth?", "0.5 BTC is worth $25,000.00 at the current price of $50,000.00 per BTC"),
    ("What are 1,200 BTC worth?", "1,200 BTC is worth $60,000,000.00"),
    ("How many BTC can I buy with $1,000?", "$1,000.00 buys 0.02 BTC"), ("How much bitcoin is 25k dollars?", "$25,000.00 buys 0.5 BTC"),
    ("Is BTC above $45,000?", "Yes, the current price of BTC is $50,000.00"), ("Is bitcoin below 45k?", "No, the current price of BTC"),
    ("What is 1 BTC worth?", "The current price of BTC is $50,000.00"), ("On 29 December 2026 BTC trades at what price?", "The current price of BTC is $50,000.00"),
    ("I bought at $30,000. What is BTC now?", "The current price of BTC is $50,000.00"),
    ("How much BTC do I get for 100 USDT?", "$100.00 buys 0.002 BTC"),
    ("BTC price in USDT", "The current price of BTC is $50,000.00")])
def test_the_first_sentence_answers_the_question(question, start):
    body = ask("coin-price", question, Told(listed(BTC=50000)))
    assert body["answer"].startswith(start) and body["price_usd"] == 50000


def test_several_coins_and_words_that_are_not_a_price():
    body = ask("coin-price", "Prices of ETH, BTC and Dogecoin, and the market cap?", Told(listed(ETH=1500, BTC=50000)))
    assert body["price_usd"] == 1500 and "Also: BTC $50,000.00." in body["answer"] and "No figure for market cap is given" in body["answer"]
    assert body["limits"][0] == "No price is given for DOGE." and body["confidence_rule"] == "partial" and body["prices_usd"] == {"ETH": 1500, "BTC": 50000}


def test_another_currency_is_converted_or_said_to_be_missing():
    bank = json.dumps({"observations": [{"d": "2026-12-29", "FXUSDCAD": {"v": "1.5"}, "FXEURCAD": {"v": "1.8"}}]})
    body = ask("coin-price", "What is the price of bitcoin in euros?", Told(listed(BTC=60000) | {"bank-of-canada": bank}))
    assert body["price_usd"] == 60000 and body["answer"].startswith("The current price of BTC is $60,000.00 (50,000.00 EUR)")
    alone = ask("coin-price", "What is the price of bitcoin in euros?", Told(listed(BTC=60000)))
    assert alone["limits"][0].startswith("No rate for EUR") and alone["confidence_rule"] == "partial"


def test_a_past_day_is_its_end_and_a_past_hour_that_hour():
    def then(path, params):
        moment = int(path.split("/")[1])
        return {"coins": {"coingecko:bitcoin": {"price": 700 if moment == 1773532800 else 600, "timestamp": moment}}}
    body = ask("coin-price", "What was the price of BTC on 14 March 2026?", Told({"price-at": then}))
    assert body["price_usd"] == 700 and "at the end of 14 March 2026 (24:00 UTC) was $700.00" in body["answer"]
    assert "At the start of that day it was $600.00" in body["answer"]
    assert ask("coin-price", "Was BTC above $650 on 14 March 2026?", Told({"price-at": then}))["answer"].startswith("Yes, the price of BTC at the end of")
    hour = ask("coin-price", "What was the price of BTC on 14 March 2026 at 15:00 UTC?", Told({"price-at": then}))
    assert hour["price_as_of"] == "2026-03-14T15:00:00Z" and "at 15:00 UTC on 14 March 2026" in hour["answer"]
    far = {"coins": {"coingecko:bitcoin": {"price": 5, "timestamp": 1773532800 - 13 * 3600}}}
    assert ask("coin-price", "What was the price of BTC on 14 March 2026?", Told({"price-at": far}))["verdict"] == "not_covered"


def test_an_hour_of_today_is_no_longer_now():
    then = {"coins": {"coingecko:bitcoin": {"price": 900, "timestamp": int(NOW.timestamp()) - 12 * 3600}}}
    body = ask("coin-price", "What was the price of BTC at 6 am today?", Told({"price-at": then} | listed(BTC=50000)))
    assert body["price_usd"] == 900 and "at 06:00 UTC on 29 December 2026" in body["answer"]
    hours = {"utc_offset_seconds": 0, "hourly": {"time": [f"2026-12-29T{hour:02d}:00" for hour in range(24)], "temperature_2m": [float(hour) for hour in range(24)],
                                                 "precipitation": [0] * 24, "weather_code": [0] * 24}}
    client = Told({"open-meteo-places": {"results": [LONDON]}, "open-meteo": hours})
    assert ask("air-temp", "What was the temperature in London at 6 am today?", client)["temperature_c"] == 6
    assert ask("air-temp", "What was the temperature in London this evening at 21:30?", client)["verdict"] == "not_covered"


def test_prices_below_a_dollar_keep_their_digits():
    from teras.harga import show
    assert [show(x) for x in ("48072.05", "1", "0.7481173995", "0.00000374004376", "0")] == ["48,072.05", "1.00", "0.748117", "0.00000374004", "0.00"]


# --- air-temp ---

def sky(value=11.3, station="2026/12/29 17:50\nEGLC 291750Z 23008KT 9999 12/08 Q1013\n"):
    pages = {"open-meteo-places": {"results": [LONDON]}}
    if value is not None:
        pages["open-meteo-now"] = {"current": {"time": "2026-12-29T17:45", "temperature_2m": value}}
    return Told(pages | ({"metar-station": station} if station else {}))


def test_the_model_leads_and_the_station_stands_beside_it():
    body = ask("air-temp", "What is the current air temperature in London?", sky())
    assert body["temperature_c"] == 11.3 and body["observed_at"] == "2026-12-29T17:45:00Z" and body["confidence_rule"] == "agreed" and body["unit"] == "degrees Celsius"
    assert body["answer"].startswith("The current air temperature in London, United Kingdom is 11.3 °C (Open-Meteo, 17:45 UTC on 29 December 2026). The station London City")
    assert ask("air-temp", "temperature in London", sky(value=9.4))["confidence_rule"] == "differs"


def test_one_source_is_enough_and_none_is_an_outage():
    assert ask("air-temp", "temperature in London", sky(station=None))["confidence_rule"] == "single"
    alone = ask("air-temp", "temperature in London", sky(value=None))
    assert alone["temperature_c"] == 12 and alone["confidence_rule"] == "partial" and "the weather model could not be read" in alone["answer"]
    down = ask("air-temp", "temperature in London", sky(value=None, station=None))
    assert down["verdict"] == "source_unavailable" and "temperature_c" not in down


@pytest.mark.parametrize(("question", "value", "start"), [
    ("Is it below freezing in London?", -0.5, "Yes, the current"), ("Is it freezing in London?", 3, "No, the current"),
    ("Is it above 50 F in London?", 11, "Yes, the current"),
    ("Is it above 50 degrees in London?", 11, "No, the current"),
    ("How cold is it in London in Fahrenheit?", 10, "The current air temperature in London, United Kingdom is 50 °F (10 °C)")])
def test_yes_or_no_faces_the_question_and_its_unit(question, value, start):
    assert ask("air-temp", question, sky(value=value))["answer"].startswith(start)


def test_what_is_not_given_is_named():
    body = ask("air-temp", "How humid is it in London, and what does it feel like?", sky())
    assert body["confidence_rule"] == "partial" and "No figure for the felt temperature is given" in body["answer"]
    ahead = ask("air-temp", "What will the temperature be in London tomorrow?", sky())
    assert ahead["verdict"] == "not_covered" and ahead["temperature_c"] is None


def test_a_past_hour_is_local_time_and_a_past_day_its_mean():
    hours = {"hourly": {"time": [f"2026-03-14T{hour:02d}:00" for hour in range(24)], "temperature_2m": [float(hour) for hour in range(24)],
                        "precipitation": [0] * 24, "weather_code": [0] * 24}}
    client = Told({"open-meteo-places": {"results": [LONDON]}, "open-meteo-archive": hours})
    assert ask("air-temp", "What was the temperature in London on 14 March 2026 at 15:00?", client)["temperature_c"] == 15
    day = ask("air-temp", "What was the temperature in London on 14 March 2026?", client)
    assert day["temperature_c"] == 11.5 and (day["temp_min_c"], day["temp_max_c"]) == (0, 23) and "mean air temperature" in day["answer"]
    assert ask("air-temp", "What was the temperature in London on 14 March 1900?", client)["verdict"] == "insufficient_input"


# --- the reference of the gate ---

def test_a_pool_price_is_read_from_either_side(monkeypatch):
    from ukur import rujukan
    low, high, usdt = "0x" + "1" * 40, "0x" + "9" * 40, "0x" + "5" * 40
    root = {low: 2 * 2**96, high: 2**95}   # square roots of 4 and of 1/4: both coins cost four dollars

    class Page:
        def __init__(self, result):
            self.result = result

        def raise_for_status(self):
            return self

        def json(self):
            return {"result": self.result}

    def post(self, url, json):
        call = json["params"][0]
        if call["data"].startswith("0x1698ee82"):
            return Page("0x" + call["data"][10:74])
        return Page("0x" + rujukan.word(root[call["to"]]) + "0" * 64)
    monkeypatch.setattr("httpx.Client.post", post)
    urls = {"pancakeswap": {"rpc": "x", "factory": "0x" + "f" * 40, "usdt": usdt, "coins": {"A": [low, 100], "B": [high, 100]}}}
    assert rujukan.pool_prices(urls) == {"A": 4.0, "B": 4.0}


@pytest.mark.parametrize("name, intent", [("coin-price", "CRYPTO_PRICE_USD"), ("us-share", "STOCK_PRICE_US_EQUITY"), ("air-temp", "WEATHER_CHECK_TEMPERATURE")])
def test_the_unit_is_the_one_the_node_names(name, intent):
    known = json.loads((ROOT / "teras" / "spek-intent.json").read_text(encoding="utf-8"))
    field = known.get("intents", known)[intent]["medan"][0]
    replies = [asyncio.run(run(katalog.live()[name], case["params"], Replay(name))) for case in cases(name)]
    assert {reply["unit"] for reply in replies if reply.get(field["name"]) is not None} == {field["unit"]}
