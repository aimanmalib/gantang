"""Price of a coin in US dollars: the newer of an on-chain price feed and a list of market prices, each checked against the other."""
import asyncio
import datetime as dt
from decimal import Decimal

from teras import lalu, syiling, tarikh
from teras.balasan import missing, reply, unavailable
from teras.harga import AHEAD, NOW_WORDS, clock, given, left_out, named, other_currency, rate_of, show, spoken, stamped, stranger, untold, verdict, written
from teras.tetapan import coins

VERSION = "1.0.2"
METHOD = ("Two readings are taken: the newest round of the coin's Chainlink feed on Arbitrum One, read from the contract, and the market price in DefiLlama's open list. "
          "The newer one is the price; the gap to the other is shown. A past day is answered with the price at its end, 24:00 UTC. "
          "The value is in US dollars for one coin.")
UNIT = "US dollars"  # the word of the node's own description of the intent (D84)
WHY_DISTINCT = ("Reads the price from the feed contract itself beside a market list, gives the time of each reading and the gap between them, "
                "and prices a past day or an amount too.")
EXAMPLE = "What is the current price of BTC in US dollars?"


async def dated(client, question, symbol, past, rule):
    """The price at a past moment, or at the end of a past day with the one at its start beside it."""
    end = past.until or past.moment
    asks = [syiling.at(client, symbol, end, rule["past_gap_h"])]
    if past.until and not past.vague:
        asks.append(syiling.at(client, symbol, past.moment, rule["past_gap_h"]))
    price, *start = await asyncio.gather(*asks)
    day = written(past.moment)
    if not price:
        return untold(METHOD, f"Cannot tell: no price of {symbol} near {day} is held by the source.", "The list of past prices starts when the coin was first listed.")
    held = verdict(question, price.usd)
    when = f"at the end of {day} (24:00 UTC)" if past.until else f"at {clock(past.moment)}"
    first = f"{held + ', ' if held else ''}{'the' if held else 'The'} price of {symbol} {when} was ${show(price.usd)}, by DefiLlama's list of past prices."
    if start and start[0]:
        first += f" At the start of that day it was ${show(start[0].usd)}."
    return reply(first, method=METHOD, confidence="partial" if past.vague else "single", value=price.usd, unit=UNIT, fields={"price_usd": price.usd},
                 symbol=symbol, price_as_of=stamped(price.as_of), evidence=[found.evidence for found in [price, *start] if found],
                 limitations=[*past.note(), "Markets differ by some tenths of a percent, and \"closing price\" means 24:00 UTC here because coins trade without a break."])


def gap(prices):
    """How far the second reading lies from the first, in percent; None with a single reading."""
    return round((prices[1].usd / prices[0].usd - 1) * 100, 2) if len(prices) > 1 else None


def unknown(name):
    return untold(METHOD, f"Cannot tell: {name[:40]} is not among the {len(coins()['known'])} coins this service knows.", "Nothing was guessed from a similar name.")


async def answer(ask, client):
    question, rule = ask.question, ask.options
    spans, quotes = named(question, coins), coins()["quote_suffixes"]
    word = ask.get("symbol")
    first = given(word, coins) if word else None
    if word and not first and all(symbol in quotes for symbol, _, _ in spans):   # "KNC in USDT" asks for KNC
        return unknown(word)
    if not first and (other := stranger(question, coins, quotes)):
        return unknown(other)
    symbols = list(dict.fromkeys([*([first] if first else []), *(symbol for symbol, _, _ in spans)]))
    if not symbols:
        return missing(["the coin (a symbol or name, such as BTC or bitcoin)"], EXAMPLE, METHOD)
    symbols = [symbol for symbol in symbols if symbol == symbols[0] or symbol not in quotes]   # "BTC in USDT" asks for one price
    if not NOW_WORDS.search(question):
        past = lalu.asked(question, client.now())
        if (hour := lalu.today_at(question)) and (moment := dt.datetime.combine(client.now().date(), hour, dt.UTC)) <= client.now():
            past = lalu.Past(moment=moment)
        if past and past.moment:
            return await dated(client, question, symbols[0], past, rule)
        today = client.now().date()
        if AHEAD.search(question) or any(day > today for _, day in tarikh.dates(question, today)):
            return untold(METHOD, f"Cannot tell: the price of {symbols[0]} in the future is not known, and this service makes no forecast.")
    wanted, more = symbols[:rule["coins_max"]], symbols[rule["coins_max"]:]
    code = other_currency(question, spans)
    prices, exchange = await asyncio.gather(syiling.now(client, wanted, rule), rate_of(client, code) if code else asyncio.sleep(0))
    symbol = wanted[0]
    if not prices[symbol]:
        return unavailable(f"neither source returned a fresh price for {symbol}", METHOD)
    held, apart = prices[symbol], gap(prices[symbol])
    start = next((start for name, start, _ in spans if name == symbol), 0)
    lead, amounts = spoken(question, start, held[0].usd, (code, exchange[0]) if exchange else None, subject=f"price of {symbol}", units=symbol, each=symbol)
    text = f"{lead} ({held[0].name}, {clock(held[0].as_of)})."
    if apart is not None:
        text += f" {held[1].name} reads ${show(held[1].usd)}, {abs(apart)} % {'more' if apart >= 0 else 'less'} ({held[1].as_of:%H:%M} UTC)."
    others = [f"{name} ${show(found[0].usd)}" for name, found in prices.items() if name != symbol and found]
    text += f" Also: {', '.join(others)}." if others else ""
    left = left_out(question, coins()["not_given_words"])
    text += f" No figure for {left} is given by this service." if left else ""
    differs = apart is not None and abs(apart) > Decimal(str(rule["apart_pct"]))
    limits = ["A market price differs by some hundredths to tenths of a percent between exchanges, and a sale costs a fee on top.",
              "The feed is written on chain when the price moves past a set step or once a day, so it can lag by that step."]
    if code and not exchange:
        limits.insert(0, f"No rate for {code} could be read, so the price is given in US dollars only.")
    if more or any(not found for found in prices.values()):
        limits.insert(0, f"No price is given for {', '.join([*(name for name, found in prices.items() if not found), *more])}.")
    return reply(text, method=METHOD, confidence="partial" if left or (code and not exchange) else "differs" if differs else "agreed" if apart is not None else "single",
                 value=held[0].usd, unit=UNIT, fields={"price_usd": held[0].usd}, symbol=symbol, price_as_of=stamped(held[0].as_of), difference_pct=apart, **amounts,
                 prices_usd={name: found[0].usd for name, found in prices.items() if found},
                 evidence=[*(price.evidence for found in prices.values() for price in found), *(exchange[1] if exchange else [])], limitations=limits)
