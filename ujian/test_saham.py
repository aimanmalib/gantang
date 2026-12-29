"""us-share: which share is meant, which round leads, when a price is too old, and what is refused by name; and the names coin-price does not know. No network."""
import datetime as dt
import json

import pytest
from test_syiling import NOW, Reading, Told, ask, listed

from teras import harga, saham
from teras.klien import SourceDown
from teras.tetapan import coins, shares


class Exchange(Told):
    """Feeds as {(ticker, chain): (price, moment)}; `tokens` is {ticker: price} of the list, one minute old."""

    def __init__(self, feeds, tokens=None, now=NOW, pages=None):
        table = {f"coingecko:{shares()['known'][ticker]['token']}": {"price": price, "timestamp": int(now.timestamp()) - 60} for ticker, price in (tokens or {}).items()}
        super().__init__((pages or {}) | ({"price-now": {"coins": table}} if tokens else {}))
        self.rounds, self.moment = feeds, now

    def now(self):
        return self.moment

    async def eth_call(self, chain, address, data):
        held = next((found for (ticker, net), found in self.rounds.items() if net == chain and shares()["known"][ticker]["feeds"].get(net) == address), None)
        if not held:
            raise SourceDown("the node is down")
        moment = int(held[1].timestamp())
        return ([8] if data == "0x313ce567" else [1, round(held[0] * 10**8), moment, moment, 1]), Reading(chain, "{}")


def at(text):
    return dt.datetime.fromisoformat(text + "+00:00")


ROUND = at("2026-12-29T17:00")


@pytest.mark.parametrize(("text", "tickers"), [
    ("Apple's share price", ["AAPL"]), ("AAPL and msft", ["AAPL", "MSFT"]), ("JP Morgan or Morgan Stanley", ["JPM", "MS"]), ("NASDAQ:NVDA", ["NVDA"]), ("$TSLA", ["TSLA"]),
    ("a coin for ms Smith", []), ("Meta", ["META"]), ("GOOG", []), ("pineapple", []), ("SPDR S&P 500 ETF", ["SPY"])])
def test_shares_are_read_by_ticker_and_company(text, tickers):
    assert [ticker for ticker, _, _ in harga.named(text, shares)] == tickers


@pytest.mark.parametrize(("question", "name"), [
    ("What is the current share price of PLTR in US dollars?", "PLTR"), ("What is the share price of GOOG (Alphabet)?", "GOOG"),
    ("What is Palantir's stock price?", "Palantir"),
    ("price of BRK.B?", "BRK.B"), ("price of F?", "F"), ("What is the share price of Apple?", None), ("What is the current share price?", None),
    ("Current price of AAPL on the NYSE", None),
    ("What is the price of the share?", None), ("How much is the US market up?", None)])
def test_a_share_without_a_feed_is_named(question, name):
    assert harga.stranger(question, shares) == name


@pytest.mark.parametrize(("question", "name"), [
    ("What is the price of KNC in USDT?", "KNC"), ("What is the current price of KNC in US dollars?", "KNC"), ("KNC/USDT", "KNC"), ("KNCUSDT", "KNC"),
    ("price of knc?", "knc"),
    ("What is the price of KNC and BTC?", "KNC"), ("What is the price of BTC in USDT?", None), ("What is the price of USDT?", None), ("price of spot BTC", None),
    ("What is the price of Kraken BTC?", None), ("Is BTC up against the price of KNC?", None),
    ("What is the price of BTC in EUR?", None), ("What is the price of it in EUR?", None), ("WHAT IS THE PRICE TODAY PLEASE?", None), ("What is the price of a coin?", None),
    ("What is the price of Lido DAO?", None)])
def test_a_coin_that_is_not_listed_is_named(question, name):
    assert harga.stranger(question, coins, coins()["quote_suffixes"]) == name


@pytest.mark.parametrize(("question", "params"), [
    ("What is the price of KNC in USDT?", {}), ("What is the current price of KNC in US dollars?", {}), ("What is the price of KNC in USDT?", {"symbol": "KNC"}),
    ("What does it cost in USDT?", {"symbol": "KNC"})])
def test_the_price_of_the_quote_coin_never_stands_for_an_unknown_coin(question, params):
    body = ask("coin-price", question, Told(listed(USDT=1, BTC=50000)), **params)
    assert body["verdict"] == "not_covered" and body["price_usd"] is None and body["answer"].startswith("Cannot tell: KNC is not among the ")


def test_the_share_list_is_sound():
    rows = shares()["known"]
    names = [name.lower() for row in rows.values() for name in row["names"]]
    addresses = [address for row in rows.values() for address in row["feeds"].values()]
    assert len(names) == len(set(names)) and len(addresses) == len(set(addresses)) and set(shares()["capitals_only"]) <= set(rows)
    assert all(isinstance(day, dt.date) and day.weekday() < 5 for day in [*shares()["holidays"], *shares()["early"]])


def test_the_newest_round_leads_and_the_token_only_stands_beside_it():
    client = Exchange({("AAPL", "arbitrum"): (340, ROUND), ("AAPL", "polygon"): (342, ROUND + dt.timedelta(minutes=5)), ("AAPL", "bsc"): (341, ROUND)}, {"AAPL": 345.42})
    body = ask("us-share", "What is the current share price of AAPL in US dollars?", client)
    assert body["price_usd"] == body["value"] == 342 and body["unit"] == "US dollars" and body["price_as_of"] == "2026-12-29T17:05:00Z" and body["market_open"] is True
    assert body["answer"].startswith("The current share price of AAPL (Apple) is $342.00 (Chainlink AAPL/USD on Polygon, 17:05 UTC on 29 December 2026). "
                                     "The US market is open until 21:00 UTC.")
    assert "The tokenised share trades at $345.42, 1.00 % more (DefiLlama, 17:59 UTC)." in body["answer"] and body["confidence_rule"] == "agreed"


def test_a_wide_gap_a_lost_token_and_no_feed():
    feed = {("AAPL", "bsc"): (340, ROUND)}
    assert ask("us-share", "AAPL share price", Exchange(feed, {"AAPL": 350}))["confidence_rule"] == "differs"
    alone = ask("us-share", "AAPL share price", Exchange(feed))
    assert alone["confidence_rule"] == "single" and alone["price_usd"] == 340 and "on BNB Chain" in alone["answer"]
    down = ask("us-share", "AAPL share price", Exchange({}, {"AAPL": 350}))
    assert down["verdict"] == "source_unavailable" and "price_usd" not in down   # the token's price is never given as that of the share


@pytest.mark.parametrize(("now", "opening", "closing"), [
    ("2026-12-29T14:29", "2026-12-28T14:30", "2026-12-28T21:00"), ("2026-12-29T14:30", "2026-12-29T14:30", "2026-12-29T21:00"),
    ("2027-01-04T10:00", "2026-12-31T14:30", "2026-12-31T21:00"),    # a weekend after a holiday
    ("2026-12-26T12:00", "2026-12-24T14:30", "2026-12-24T18:00"),    # an early closing before a holiday
    ("2027-07-06T15:00", "2027-07-06T13:30", "2027-07-06T20:00")])   # summer time
def test_the_trading_session(now, opening, closing):
    assert saham.sessions(at(now), 1) == [(at(opening), at(closing))]


def test_a_price_of_the_last_session_holds_over_a_long_weekend_and_an_older_one_does_not():
    monday = at("2027-01-04T10:00")
    body = ask("us-share", "AAPL share price", Exchange({("AAPL", "bsc"): (340, at("2026-12-31T20:50"))}, now=monday))
    assert body["price_usd"] == 340 and body["market_open"] is False and "The US market is closed; its last session ended at 21:00 UTC on 31 December 2026." in body["answer"]
    old = Exchange({("AAPL", "bsc"): (340, at("2026-12-30T14:00"))}, now=monday)
    assert ask("us-share", "AAPL share price", old)["verdict"] == "source_unavailable"


@pytest.mark.parametrize(("question", "start"), [
    ("What are 10 Apple shares worth?", "10 AAPL shares are worth $3,400.00 at the current price of $340.00 per share"),
    ("How much are 1,000 shares of Apple worth?", "1,000 AAPL shares are worth $340,000.00"),
    ("How many shares of Apple can I buy with $1,000?", "$1,000.00 buys 2.94 AAPL shares at the current price"),
    ("Is Apple stock above $300?", "Yes, the current share price of AAPL"), ("Is Apple stock below $300?", "No, the current share price of AAPL")])
def test_amounts_and_yes_or_no(question, start):
    assert ask("us-share", question, Exchange({("AAPL", "bsc"): (340, ROUND)}))["answer"].startswith(start)


def test_another_currency_several_shares_and_what_is_not_given():
    feeds = {("AAPL", "bsc"): (360, ROUND), ("JPM", "bsc"): (311, ROUND)}
    bank = json.dumps({"observations": [{"d": "2026-12-29", "FXUSDCAD": {"v": "1.5"}, "FXEURCAD": {"v": "1.8"}}]})
    assert "is $360.00 (300.00 EUR)" in ask("us-share", "Apple share price in euros", Exchange(feeds, pages={"bank-of-canada": bank}))["answer"]
    body = ask("us-share", "Share prices of Apple, JPMorgan and Pfizer, and the market cap?", Exchange(feeds))
    assert "Also: JPM $311.00." in body["answer"] and "No figure for market cap is given" in body["answer"] and body["confidence_rule"] == "partial"
    assert body["limits"][0] == "No price is given for PFE." and body["prices_usd"] == {"AAPL": 360, "JPM": 311}


@pytest.mark.parametrize(("question", "says"), [
    ("What did AAPL close at on 14 March 2026?", "newest price"), ("What was the price of Apple stock yesterday?", "newest price"), ("AAPL at 10:30 am today", "newest price"),
    ("What will Apple stock cost next month?", "future"), ("AAPL price on 14 March 2031", "future")])
def test_another_day_is_refused_and_not_answered_with_the_price_of_now(question, says):
    body = ask("us-share", question, Exchange({("AAPL", "bsc"): (340, ROUND)}))
    assert body["verdict"] == "not_covered" and body["price_usd"] is None and says in body["answer"]


def test_an_unknown_ticker_in_the_parameter_is_not_replaced_by_a_name_in_the_question():
    body = ask("us-share", "What is the share price of Alphabet?", Exchange({("GOOGL", "bsc"): (286, ROUND)}), ticker="GOOG")
    assert body["verdict"] == "not_covered" and "GOOG is not among" in body["answer"]


def test_the_reference_of_the_gate_reads_the_token_of_another_issuer(monkeypatch):
    from ukur import rujukan

    class Page:
        def raise_for_status(self):
            return self

        def json(self):
            return {"coins": {"coingecko:a-ondo": {"price": 12.5}}}
    monkeypatch.setattr("httpx.get", lambda url, **more: Page())
    assert rujukan.other_tokens({"ondo": {"url": "https://example.org/", "shares": {"A": "a-ondo"}}}) == {"A": 12.5}
