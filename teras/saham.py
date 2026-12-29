"""Shares: the newest round of their price feeds, and the trading hours that say how old a price may be."""
import asyncio
import datetime as dt
from zoneinfo import ZoneInfo

from teras import kadar, syiling
from teras.klien import SourceDown
from teras.syiling import Price
from teras.tetapan import shares


def sessions(now, count):
    """The newest `count` trading sessions that have begun, newest first: [(opening, closing)] in UTC."""
    rule, found = shares()["session"], []
    zone, off, early = ZoneInfo(rule["zone"]), set(shares()["holidays"]), set(shares()["early"])
    day = now.astimezone(zone).date()
    while len(found) < count:
        opening, closing = (dt.datetime.combine(day, dt.time.fromisoformat(rule[key]), zone).astimezone(dt.UTC)
                            for key in ("opens", "closes_early" if day in early else "closes"))
        if day.weekday() < 5 and day not in off and opening <= now:
            found.append((opening, closing))
        day -= dt.timedelta(days=1)
    return found


async def _round(client, ticker, chain, address):
    _, rate = await kadar.feed(client, ticker, {"chain": chain, "address": address})
    return Price(rate.usd_per_unit, rate.name, dt.datetime.fromisoformat(rate.as_of), rate.evidence)


async def _settled(jobs):
    """Results in order, None for a source that does not answer."""
    done = await asyncio.gather(*jobs, return_exceptions=True)
    for item in done:
        if isinstance(item, Exception) and not isinstance(item, SourceDown):
            raise item
    return [None if isinstance(item, Exception) else item for item in done]


async def now(client, tickers, rule):
    """{ticker: (newest round of its feeds or None, price of the tokenised share or None)}. A round from before the last but one session is not a current price."""
    known, oldest = shares()["known"], sessions(client.now(), 2)[-1][0]
    asks = [(ticker, chain, address) for ticker in tickers for chain, address in known[ticker]["feeds"].items()]
    tokens = {ticker: known[ticker]["token"] for ticker in tickers if "token" in known[ticker]}
    listed = [syiling.listed(client, tokens, rule["token_max_age_h"], "DefiLlama")] if tokens else []
    done = await _settled([*(_round(client, *ask) for ask in asks), *listed])
    table = (done[len(asks):] or [None])[0] or {}
    rounds = {ticker: [found for ask, found in zip(asks, done, strict=False) if ask[0] == ticker and found and found.as_of >= oldest] for ticker in tickers}
    return {ticker: (max(rounds[ticker], key=lambda price: price.as_of, default=None), table.get(ticker)) for ticker in tickers}
