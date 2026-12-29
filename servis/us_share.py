"""Price of a US share in US dollars: the newest round of its on-chain feeds, with the price of the tokenised share beside it and the state of the market."""
import asyncio
from decimal import Decimal

from teras import lalu, saham, tarikh
from teras.balasan import missing, reply, unavailable
from teras.harga import AHEAD, NOW_WORDS, clock, given, left_out, named, other_currency, rate_of, show, spoken, stamped, stranger, untold
from teras.tetapan import shares

VERSION = "1.0.0"
METHOD = ("The Chainlink feeds of the share on Arbitrum One, BNB Chain and Polygon are read from their contracts, and the newest round is the price. "
          "The price of the tokenised share in DefiLlama's open list stands beside it as a check. "
          "Outside the hours of the New York exchanges the price is that of the last session. "
          "The value is in US dollars for one share.")
UNIT = "US dollars"   # the word of the node's own description of the intent (D84)
WHY_DISTINCT = ("Reads the share price from feed contracts on up to three networks, says when it was written and whether the market is open, "
                "and names a share it has no feed for instead of guessing.")
EXAMPLE = "What is the current share price of AAPL in US dollars?"


def unknown(name):
    held = shares()["known"]
    return untold(METHOD, f"Cannot tell: {name[:40]} is not among the {len(held)} US shares this service has a price feed for.",
                  f"It has: {', '.join(held)}.", "Nothing was guessed from a similar name.")


def market(now):
    """(whether the market is open, a sentence about it)."""
    opening, closing = saham.sessions(now, 1)[0]
    if now < closing:
        return True, f"The US market is open until {closing:%H:%M} UTC."
    return False, f"The US market is closed; its last session ended at {clock(closing)}."


def not_now(question, ticker, moment):
    """The refusal for a past or future price, or None when the price of now is asked."""
    if NOW_WORDS.search(question):
        return None
    today = moment.date()
    if AHEAD.search(question) or any(day > today for _, day in tarikh.dates(question, today)):
        return untold(METHOD, f"Cannot tell: the price of {ticker} in the future is not known, and this service makes no forecast.")
    past = lalu.asked(question, moment)
    if (past and past.moment) or lalu.today_at(question):
        return untold(METHOD, f"Cannot tell: this service gives the newest price of {ticker} only, not that of a past day or hour.")
    return None


async def answer(ask, client):
    question, rule = ask.question, ask.options
    spans, word = named(question, shares), ask.get("ticker")
    first = given(word, shares) if word else None
    if word and not first:
        return unknown(word)
    if not first and (other := stranger(question, shares)):
        return unknown(other)
    tickers = list(dict.fromkeys([*([first] if first else []), *(ticker for ticker, _, _ in spans)]))
    if not tickers:
        return missing(["the share (a ticker or company, such as AAPL or Apple)"], EXAMPLE, METHOD)
    ticker, wanted, more = tickers[0], tickers[:rule["shares_max"]], tickers[rule["shares_max"]:]
    if refused := not_now(question, ticker, client.now()):
        return refused
    code = other_currency(question, spans)
    prices, exchange = await asyncio.gather(saham.now(client, wanted, rule), rate_of(client, code) if code else asyncio.sleep(0))
    price, token = prices[ticker]
    if not price:
        return unavailable(f"no feed of {ticker} returned a price of the last two sessions", METHOD)
    is_open, state = market(client.now())
    company = shares()["known"][ticker]["company"]
    start = next((start for name, start, _ in spans if name == ticker), 0)
    lead, amounts = spoken(question, start, price.usd, (code, exchange[0]) if exchange else None,
                           subject=f"share price of {ticker} ({company})", units=f"{ticker} shares", each="share", verb="are")
    text = f"{lead} ({price.name}, {clock(price.as_of)}). {state}"
    apart = round((token.usd / price.usd - 1) * 100, 2) if token else None
    if token:
        text += f" The tokenised share trades at ${show(token.usd)}, {abs(apart)} % {'more' if apart >= 0 else 'less'} ({token.name}, {token.as_of:%H:%M} UTC)."
    others = [f"{name} ${show(found.usd)}" for name, (found, _) in prices.items() if name != ticker and found]
    text += f" Also: {', '.join(others)}." if others else ""
    left = left_out(question, shares()["not_given_words"])
    text += f" No figure for {left} is given by this service." if left else ""
    limits = ["The feed is written when the price moves by 0.3 to 0.5 percent or once a day, in the regular trading hours, so it can lag by that step.",
              "The tokenised share is another instrument: it trades around the clock and can stand apart from the share."]
    lost = [*(name for name, (found, _) in prices.items() if not found), *more]
    if code and not exchange:
        limits.insert(0, f"No rate for {code} could be read, so the price is given in US dollars only.")
    if lost:
        limits.insert(0, f"No price is given for {', '.join(lost)}.")
    differs = apart is not None and abs(apart) > Decimal(str(rule["apart_pct"]))
    return reply(text, method=METHOD, confidence="partial" if left or (code and not exchange) else "differs" if differs else "agreed" if token else "single",
                 value=price.usd, unit=UNIT, fields={"price_usd": price.usd}, ticker=ticker, company=company, price_as_of=stamped(price.as_of), market_open=is_open,
                 difference_pct=apart, **amounts, prices_usd={name: found.usd for name, (found, _) in prices.items() if found},
                 evidence=[*(found.evidence for pair in prices.values() for found in pair if found), *(exchange[1] if exchange else [])], limitations=limits)
