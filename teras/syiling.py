"""Coins: which ones a text names, and what one costs now or cost at a past moment."""
import asyncio
import datetime as dt
import re
from dataclasses import dataclass
from decimal import Decimal
from functools import cache

from teras import kadar
from teras.klien import SourceDown, stamp
from teras.tetapan import coins


@dataclass(frozen=True)
class Price:
    usd: Decimal
    name: str
    as_of: dt.datetime
    evidence: dict


@cache
def _pattern():
    """(one pattern for every coin, {lower-case name or symbol: symbol}). Longer names come first; a symbol may carry its quote: BTCUSDT, ETH/USD."""
    known, strict = coins()["coins"], set(coins()["capitals_only"])
    names = {name.lower(): symbol for symbol, row in known.items() for name in row["names"]}
    quote = "|".join(coins()["quote_suffixes"])
    longest = sorted(names, key=lambda name: (-len(name), name))
    loose = "|".join(sorted((re.escape(symbol) for symbol in known if symbol not in strict), key=lambda s: (-len(s), s)))
    exact = "|".join(sorted((re.escape(symbol) for symbol in strict), key=lambda s: (-len(s), s)))
    pattern = re.compile(rf"(?<![\w.-])(?:(?P<name>(?i:{'|'.join(map(re.escape, longest))}))s?|(?P<symbol>(?i:{loose})|(?-i:{exact}))(?:\s?[/-]?\s?(?:{quote}))?)(?![\w-])")
    return pattern, names


def named(text):
    """[(symbol, start, end)] of the coins a text names, each coin once, in the order written."""
    pattern, names = _pattern()
    found = {}
    for match in pattern.finditer(text):
        symbol = names[match["name"].lower()] if match["name"] else match["symbol"].upper()
        found.setdefault(symbol, (symbol, match.start(), match.end()))
    return list(found.values())


def given(word):
    """The coin of the parameter `symbol`, in any case ("btc", "Bitcoin", "$LINK", "ETH-USD"), or None."""
    word = word.strip().strip("$").strip()
    held = named(word) or named(word.upper())
    return held[0][0] if held else None


async def feed(client, symbol, max_age_h):
    """The newest round of the coin's price feed, or None when it has no feed or the round is too old."""
    address = coins()["coins"][symbol].get("feed")
    if not address:
        return None
    _, rate = await kadar.feed(client, symbol, {"chain": coins()["chain"], "address": address})
    moment = dt.datetime.fromisoformat(rate.as_of)
    return Price(rate.usd_per_unit, rate.name, moment, rate.evidence) if client.now() - moment <= dt.timedelta(hours=max_age_h) else None


def _listed(reading, symbol, label):
    """The price of one coin in a reply of the list, or None."""
    row = (reading.json().get("coins") or {}).get(f"coingecko:{coins()['coins'][symbol]['id']}") or {}
    if not row.get("price") or not row.get("timestamp"):
        return None
    moment = dt.datetime.fromtimestamp(row["timestamp"], dt.UTC)
    return Price(Decimal(str(row["price"])), label, moment, reading.evidence(as_of=stamp(moment)))


async def listed(client, symbols, max_age_h):
    """{symbol: price} from the list of market prices; one request for all of them."""
    reading = await client.fetch("price-now", path="/" + ",".join(f"coingecko:{coins()['coins'][symbol]['id']}" for symbol in symbols))
    held = {symbol: _listed(reading, symbol, "DefiLlama") for symbol in symbols}
    return {symbol: price for symbol, price in held.items() if price and client.now() - price.as_of <= dt.timedelta(hours=max_age_h)}


async def now(client, symbols, rule):
    """{symbol: [prices, newest first]}. A source that does not answer is left out."""
    done = await asyncio.gather(listed(client, symbols, rule["list_max_age_h"]), *(feed(client, symbol, rule["feed_max_age_h"]) for symbol in symbols),
                                return_exceptions=True)
    for item in done:
        if isinstance(item, Exception) and not isinstance(item, SourceDown):
            raise item
    table, *rounds = (None if isinstance(item, Exception) else item for item in done)
    return {symbol: sorted((price for price in (held, (table or {}).get(symbol)) if price), key=lambda price: price.as_of, reverse=True)
            for symbol, held in zip(symbols, rounds, strict=True)}


async def at(client, symbol, moment, gap_h):
    """The price nearest to a past moment, or None when the list has none within `gap_h` hours of it."""
    reading = await client.fetch("price-at", path=f"/{int(moment.timestamp())}/coingecko:{coins()['coins'][symbol]['id']}")
    price = _listed(reading, symbol, "DefiLlama")
    return price if price and abs(price.as_of - moment) <= dt.timedelta(hours=gap_h) else None
