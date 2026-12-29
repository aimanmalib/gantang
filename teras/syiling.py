"""Coins: what one costs now or cost at a past moment."""
import asyncio
import datetime as dt
from dataclasses import dataclass
from decimal import Decimal

from teras import kadar
from teras.klien import SourceDown, stamp
from teras.tetapan import coins


@dataclass(frozen=True)
class Price:
    usd: Decimal
    name: str
    as_of: dt.datetime
    evidence: dict


async def feed(client, symbol, max_age_h):
    """The newest round of the coin's price feed, or None when it has no feed or the round is too old."""
    address = coins()["known"][symbol].get("feed")
    if not address:
        return None
    _, rate = await kadar.feed(client, symbol, {"chain": coins()["chain"], "address": address})
    moment = dt.datetime.fromisoformat(rate.as_of)
    return Price(rate.usd_per_unit, rate.name, moment, rate.evidence) if client.now() - moment <= dt.timedelta(hours=max_age_h) else None


def _listed(reading, key, label):
    """The price of one entry in a reply of the list, or None."""
    row = (reading.json().get("coins") or {}).get(f"coingecko:{key}") or {}
    if not row.get("price") or not row.get("timestamp"):
        return None
    moment = dt.datetime.fromtimestamp(row["timestamp"], dt.UTC)
    return Price(Decimal(str(row["price"])), label, moment, reading.evidence(as_of=stamp(moment)))


async def listed(client, keys, max_age_h, label="DefiLlama"):
    """{symbol: price} from the list of market prices, for {symbol: its name in the list}; one request for all of them."""
    reading = await client.fetch("price-now", path="/" + ",".join(f"coingecko:{key}" for key in keys.values()))
    held = {symbol: _listed(reading, key, label) for symbol, key in keys.items()}
    return {symbol: price for symbol, price in held.items() if price and client.now() - price.as_of <= dt.timedelta(hours=max_age_h)}


async def now(client, symbols, rule):
    """{symbol: [prices, newest first]}. A source that does not answer is left out."""
    done = await asyncio.gather(listed(client, {symbol: coins()["known"][symbol]["id"] for symbol in symbols}, rule["list_max_age_h"]),
                                *(feed(client, symbol, rule["feed_max_age_h"]) for symbol in symbols),
                                return_exceptions=True)
    for item in done:
        if isinstance(item, Exception) and not isinstance(item, SourceDown):
            raise item
    table, *rounds = (None if isinstance(item, Exception) else item for item in done)
    return {symbol: sorted((price for price in (held, (table or {}).get(symbol)) if price), key=lambda price: price.as_of, reverse=True)
            for symbol, held in zip(symbols, rounds, strict=True)}


async def at(client, symbol, moment, gap_h):
    """The price nearest to a past moment, or None when the list has none within `gap_h` hours of it."""
    reading = await client.fetch("price-at", path=f"/{int(moment.timestamp())}/coingecko:{coins()['known'][symbol]['id']}")
    price = _listed(reading, coins()['known'][symbol]['id'], "DefiLlama")
    return price if price and abs(price.as_of - moment) <= dt.timedelta(hours=gap_h) else None
