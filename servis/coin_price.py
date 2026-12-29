"""Price of a coin in US dollars: the newer of an on-chain price feed and a list of market prices, each checked against the other."""
import asyncio
import datetime as dt
import re
from decimal import Decimal

from teras import arah, kadar, lalu, syiling, tarikh
from teras.balasan import missing, reply, unavailable
from teras.soalan import NUMBER, currency_words, number
from teras.tetapan import coins, currencies

VERSION = "1.0.1"
METHOD = ("Two readings are taken: the newest round of the coin's Chainlink feed on Arbitrum One, read from the contract, and the market price in DefiLlama's open list. "
          "The newer one is the price; the gap to the other is shown. A past day is answered with the price at its end, 24:00 UTC. "
          "The value is in US dollars for one coin.")
UNIT = "US dollars"  # the word of the node's own description of the intent (D84)
WHY_DISTINCT = ("Reads the price from the feed contract itself beside a market list, gives the time of each reading and the gap between them, "
                "and prices a past day or an amount too.")
EXAMPLE = "What is the current price of BTC in US dollars?"
NOW_WORDS = re.compile(r"\b(?:now|currently|current|latest|at the moment|at present|live)\b", re.I)
AHEAD = re.compile(r"\b(?:will|going to|forecast\w*|predict\w*|tomorrow|next (?:week|month|year))\b", re.I)
HOW_MANY = re.compile(r"\bhow (?:many|much)\s+$|\bworth of\s+$", re.I)
AMOUNT = re.compile(rf"(?<![\w.,$€£-])({NUMBER})\s*(k|thousand|million|m)?\s*(?:units? of|coins? of|tokens? of|of)?\s*$", re.I)
DOLLARS = re.compile(rf"\$\s?({NUMBER})\s?(k|thousand|million|m)?\b|(?<![\w.,-])({NUMBER})\s?(k|thousand|million|m)?\s?(?:us )?(?:dollars?|usd[tc]?)\b", re.I)
SCALE = {"k": 1000, "thousand": 1000, "m": 10**6, "million": 10**6}


def show(value, digits=6):
    """Two decimals from one dollar up, else six significant digits, never in exponent form."""
    value = Decimal(value)
    if value >= 1 or not value:
        return f"{value:,.2f}"
    return f"{value:.{digits - 1 - value.adjusted()}f}".rstrip("0")


def scaled(figure, scale):
    return number(figure) * SCALE.get((scale or "").lower(), 1)


def written(day):
    return f"{day.day} {day:%B %Y}"


def clock(moment):
    return f"{moment:%H:%M} UTC on {written(moment)}"


def other_currency(text, spans):
    """The currency other than the US dollar in which the price is asked, or None. Names of coins are taken out first."""
    for _, start, end in spans:
        text = text[:start] + " " * (end - start) + text[end:]
    found = []
    for word in re.finditer(r"(?<![\w-])[A-Za-z][\w.]*(?: [A-Za-z][\w.]*){0,2}", text):
        parts = word.group().split(" ")
        for first in range(len(parts)):
            for last in range(len(parts), first, -1):
                said = " ".join(parts[first:last])
                code = currency_words().get(said.lower().rstrip(".")) or currency_words().get(said.lower().rstrip(".s"))
                if code and code != "USD" and (code not in currencies()["capitals_only"] or said.upper() != code or said.isupper()):
                    found.append(code)
    signs = [code for sign, code in currencies()["symbols"].items() if code != "USD" and sign in text]
    return next(iter([*found, *signs]), None)


def plain_figures(question):
    """The question with "$50k" and "50,000" written as 50000, for a comparison."""
    text = re.sub(r"(?<=\d),(?=\d{3})", "", re.sub(r"[$€£¥]\s?(?=\d)", "", question))
    return re.sub(r"\b(\d+(?:\.\d+)?)\s?(k|thousand|million)\b", lambda m: f"{scaled(m[1], m[2]).normalize():f}", text, flags=re.I)


def amount_of(question, span):
    """("coins", n) for "0.5 BTC", ("dollars", n) for "how many BTC is $1,000", else (None, None)."""
    _, start, _ = span
    if HOW_MANY.search(question[:start]) and (money := DOLLARS.search(question)):
        return "dollars", scaled(money[1] or money[3], money[2] or money[4])
    held = AMOUNT.search(question[max(0, start - 60):start])
    if held and scaled(held[1], held[2]) > 0 and not tarikh.DATE.search(question[max(0, start - 60):start]):
        return "coins", scaled(held[1], held[2])
    return None, None


def untold(first, *limitations):
    return reply(first, verdict="not_covered", method=METHOD, confidence="none", fields={"price_usd": None},
                 limitations=[*limitations, "The price of now is not given in its place; ask for the current price to get it."])


async def dated(client, question, symbol, past, rule):
    """The price at a past moment, or at the end of a past day with the one at its start beside it."""
    end = past.until or past.moment
    asks = [syiling.at(client, symbol, end, rule["past_gap_h"])]
    if past.until and not past.vague:
        asks.append(syiling.at(client, symbol, past.moment, rule["past_gap_h"]))
    price, *start = await asyncio.gather(*asks)
    day = written(past.moment)
    if not price:
        return untold(f"Cannot tell: no price of {symbol} near {day} is held by the source.", "The list of past prices starts when the coin was first listed.")
    held = arah.compared(plain_figures(question), price.usd) if arah.STARTS.match(question) else None
    when = f"at the end of {day} (24:00 UTC)" if past.until else f"at {clock(past.moment)}"
    first = f"{held + ', ' if held else ''}{'the' if held else 'The'} price of {symbol} {when} was ${show(price.usd)}, by DefiLlama's list of past prices."
    if start and start[0]:
        first += f" At the start of that day it was ${show(start[0].usd)}."
    return reply(first, method=METHOD, confidence="partial" if past.vague else "single", value=price.usd, unit=UNIT, fields={"price_usd": price.usd},
                 symbol=symbol, price_as_of=stamped(price), evidence=[found.evidence for found in [price, *start] if found],
                 limitations=[*past.note(), "Markets differ by some tenths of a percent, and \"closing price\" means 24:00 UTC here because coins trade without a break."])


def stamped(price):
    return price.as_of.replace(tzinfo=None).isoformat(timespec="seconds") + "Z"


def gap(prices):
    """How far the second reading lies from the first, in percent; None with a single reading."""
    return round((prices[1].usd / prices[0].usd - 1) * 100, 2) if len(prices) > 1 else None


async def rate_of(client, code):
    """(dollars for one unit of the currency, evidence) or None."""
    found = (await kadar.read(client, [code], 100))[code]
    if not found:
        return None
    middle, votes = kadar.middle(found)
    return middle, [vote.evidence for vote in votes]


def spoken(question, spans, symbol, prices, exchange):
    """The first sentence: yes or no, an amount, or the price."""
    usd = prices[0].usd
    code, unit = (exchange[0], usd / exchange[1]) if exchange else (None, usd)
    kind, amount = amount_of(question, next((span for span in spans if span[0] == symbol), (symbol, 0, 0)))
    each = f"${show(usd)}" + (f" ({show(unit)} {code})" if code else "")
    if kind == "dollars":
        return f"${show(amount)} buys {show(amount / usd)} {symbol} at the current price of ${show(usd)} per {symbol}", {"amount": amount / usd, "total_usd": amount}
    if kind == "coins" and amount != 1:
        total = f"${show(amount * usd)}" + (f" ({show(amount * unit)} {code})" if code else "")
        return f"{amount.normalize():,f} {symbol} is worth {total} at the current price of {each} per {symbol}", {"amount": amount, "total_usd": amount * usd}
    held = arah.compared(plain_figures(question), unit) if arah.STARTS.match(question) else None
    return f"{held + ', the' if held else 'The'} current price of {symbol} is {each}", {}


async def answer(ask, client):
    question, rule = ask.question, ask.options
    spans = syiling.named(question)
    word = ask.get("symbol")
    first = syiling.given(word) if word else None
    if word and not first and not spans:
        return untold(f"Cannot tell: {word[:40]} is not among the {len(coins()['coins'])} coins this service knows.", "Nothing was guessed from a similar name.")
    symbols = list(dict.fromkeys([*([first] if first else []), *(symbol for symbol, _, _ in spans)]))
    if not symbols:
        return missing(["the coin (a symbol or name, such as BTC or bitcoin)"], EXAMPLE, METHOD)
    symbols = [symbol for symbol in symbols if symbol == symbols[0] or symbol not in coins()["quote_suffixes"]]   # "BTC in USDT" asks for one price
    if not NOW_WORDS.search(question):
        past = lalu.asked(question, client.now())
        if (hour := lalu.today_at(question)) and (moment := dt.datetime.combine(client.now().date(), hour, dt.UTC)) <= client.now():
            past = lalu.Past(moment=moment)
        if past and past.moment:
            return await dated(client, question, symbols[0], past, rule)
        today = client.now().date()
        if AHEAD.search(question) or any(day > today for _, day in tarikh.dates(question, today)):
            return untold(f"Cannot tell: the price of {symbols[0]} in the future is not known, and this service makes no forecast.")
    wanted, more = symbols[:rule["coins_max"]], symbols[rule["coins_max"]:]
    code = other_currency(question, spans)
    prices, exchange = await asyncio.gather(syiling.now(client, wanted, rule), rate_of(client, code) if code else asyncio.sleep(0))
    symbol = wanted[0]
    if not prices[symbol]:
        return unavailable(f"neither source returned a fresh price for {symbol}", METHOD)
    held, apart = prices[symbol], gap(prices[symbol])
    lead, amounts = spoken(question, spans, symbol, held, (code, exchange[0]) if exchange else None)
    text = f"{lead} ({held[0].name}, {clock(held[0].as_of)})."
    if apart is not None:
        text += f" {held[1].name} reads ${show(held[1].usd)}, {abs(apart)} % {'more' if apart >= 0 else 'less'} ({held[1].as_of:%H:%M} UTC)."
    others = [f"{name} ${show(found[0].usd)}" for name, found in prices.items() if name != symbol and found]
    text += f" Also: {', '.join(others)}." if others else ""
    padded = f" {re.sub(r'[^a-z0-9-]+', ' ', question.lower())} "
    left = next((words for words in coins()["not_given_words"] if f" {words} " in padded), None)
    text += f" No figure for {left} is given by this service." if left else ""
    differs = apart is not None and abs(apart) > Decimal(str(rule["apart_pct"]))
    limits = ["A market price differs by some hundredths to tenths of a percent between exchanges, and a sale costs a fee on top.",
              "The feed is written on chain when the price moves past a set step or once a day, so it can lag by that step."]
    if code and not exchange:
        limits.insert(0, f"No rate for {code} could be read, so the price is given in US dollars only.")
    if more or any(not found for found in prices.values()):
        limits.insert(0, f"No price is given for {', '.join([*(name for name, found in prices.items() if not found), *more])}.")
    return reply(text, method=METHOD, confidence="partial" if left or (code and not exchange) else "differs" if differs else "agreed" if apart is not None else "single",
                 value=held[0].usd, unit=UNIT, fields={"price_usd": held[0].usd}, symbol=symbol, price_as_of=stamped(held[0]), difference_pct=apart, **amounts,
                 prices_usd={name: found[0].usd for name, found in prices.items() if found},
                 evidence=[*(price.evidence for found in prices.values() for price in found), *(exchange[1] if exchange else [])], limitations=limits)
