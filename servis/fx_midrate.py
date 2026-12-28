"""Mid-market exchange rates: the median of an on-chain price feed and the central banks. A past day is answered from the dated series of a central bank."""
import datetime as dt
import re
from decimal import Decimal

from teras import arah, kadar, lalu, tarikh
from teras.balasan import missing, reply, unavailable
from teras.klien import SourceDown
from teras.soalan import currency_words, tokens
from teras.tetapan import currencies

VERSION = "1.1.0"
METHOD = ("Rate = USD value of one unit of the first currency / USD value of one unit of the second. The USD value is the median of the "
          "newest on-chain feed round inside the age limit and the rates of the newest day the central banks have published. Every reading is compared with it.")
WHY_DISTINCT = "Derives the cross rate itself from price-feed rounds read on chain and central bank rates, takes the median, and reports how far each reading is from it."
EXAMPLE = "What is the current USD/EUR exchange rate?"
PAST_METHOD = ("Rate of a past day = USD value of one unit of the first currency / USD value of one unit of the second, both from the daily averages the Bank of Canada "
               "published for that day, or for the last working day before it.")
NOW_WORDS = re.compile(r"\b(?:now|today|currently|current|latest|at the moment|at present)\b", re.I)
AHEAD = re.compile(r"\b(?:will|going to|forecast|predict\w*|expected)\b", re.I)
WORKING_GAP = 7   # days: the longest run of days without a published rate
CODE = re.compile(r"\b([A-Z]{3})\s?[/-]?\s?([A-Z]{3})\b")


def known(code):
    return code.upper() if code and code.upper() in currencies()["names"] else None


def mentioned(text):
    """Currencies in the order they appear: codes and names in any case, symbols next to a figure."""
    found, taken = [], [False] * len(text)
    for word, code in currency_words().items():
        pattern = rf"\b{code}\b" if code in currencies()["capitals_only"] and word == code.lower() else rf"(?i:\b{re.escape(word)}s?\b)"
        for match in re.finditer(pattern, text):
            if not any(taken[match.start():match.end()]):
                taken[match.start():match.end()] = [True] * (match.end() - match.start())
                found.append((match.start(), code))
    for first, second in CODE.findall(text):
        if known(first) and known(second) and not any(code in (first, second) for _, code in found):
            found += [(text.index(first), first), (text.index(second, text.index(first) + 3), second)]
    found += [(t.start, t.extra) for t in tokens(text) if t.kind == "money" and not taken[t.start]]
    return [code for _, code in sorted(found)]


def understand(ask):
    """(base, quote, amount): how many `quote` one `base` buys."""
    bare = tarikh.DATE.sub(" ", lalu.plain_dates(ask.question))   # the figures of a date are no amount
    source, target, single = known(ask.get("from_currency")), known(ask.get("to_currency")), known(ask.get("currency"))
    figures = tokens(ask.question)
    limit = limit_in(ask.question)
    amount = next((t.value for t in figures if t.kind == "money"), None)
    amount = None if limit and amount == limit[0] else amount
    if ask.get("amount"):
        amount = next((t.value for t in tokens(ask.get("amount")) if t.kind in ("money", "number", "quantity")), amount)
    if single and not (source or target):
        return "USD", single, amount
    if source or target:
        return source or "USD", target or ("USD" if source and source != "USD" else None), amount
    order = list(dict.fromkeys(mentioned(ask.question)))
    if not order:
        return None, None, amount
    if len(order) == 1:
        return ("USD", order[0], amount) if order[0] != "USD" else ("USD", None, amount)
    first, second = order[:2]
    asks_back = re.search(r"\bhow (?:many|much)\b(?P<unit>.*?)\b(?:is|are|for|does|do|can|will|would|per|in|to|equals?)\b", ask.question, re.I)
    if asks_back and first in mentioned(asks_back["unit"]) and not any(c.isdigit() for c in asks_back["unit"]):
        return second, first, amount  # "how many euros is 100 dollars", "how many yen per dollar"
    if re.search(r"\bper\b", ask.question, re.I) and not re.search(r"\d", bare):
        return second, first, amount  # "euros per US dollar"
    return first, second, amount


def limit_in(question):
    """The limit of a yes/no question that holds the rate against one ("is the euro above 1.10 dollars?"), or None. It is no amount to convert."""
    bare = re.sub(r"[$€£¥]\s?(?=\d)", "", question)
    held = arah.OVER.search(bare) if arah.STARTS.match(question) else None
    return (Decimal(held[2]), bare) if held else None


def verdict_of(question, rate, amount):
    """"Yes, " or "No, " for a rate held against a limit; "" for any other question."""
    return f"{arah.compared(limit_in(question)[1], rate)}, " if amount is None and limit_in(question) else ""


def show(value):
    """Six significant digits, never in exponent form."""
    return f"{value:.{max(2, 6 - len(str(int(value))) if value >= 1 else 6 - value.adjusted() - 1)}f}"


def untold(first, base, quote, amount, *limitations):
    """No rate for the time asked, and no rate of another time in its place."""
    return reply(first, verdict="not_covered", method=PAST_METHOD, confidence="none", fields={"rate": None, "converted_amount": None}, base=base, quote=quote,
                 amount=amount, limitations=[*limitations, "The rate of now is not given in its place; ask for the current rate to get it."])


def written(day):
    return f"{day.day} {day:%B %Y}"


async def dated(client, question, base, quote, amount, past):
    """The rate of a past day from the dated series, never the rate of now."""
    day = past.moment.date()
    try:
        rates = {"USD": None, **await kadar.on_day(client, day, WORKING_GAP)}
    except (SourceDown, ValueError):   # no working day of the series is near: it starts in 2017
        rates = {}
    if not rates.keys() >= {base, quote}:
        return untold(f"Cannot tell: the {base}/{quote} rate of {written(day)} could not be read from the dated central bank series.", base, quote, amount,
                      "The Bank of Canada's daily averages start in January 2017 and cover some 25 currencies.")
    usd = {code: rates[code].usd_per_unit if rates[code] else Decimal(1) for code in (base, quote)}
    held = next((rates[code] for code in (base, quote) if rates[code]), None)
    rate, size = usd[base] / usd[quote], amount if amount is not None else Decimal(1)
    of = dt.date.fromisoformat(held.as_of) if held else day
    moved = "" if of == day else f" No rate was published for {written(day)}, so this is the one of the last working day before it."
    lead = f"{size:,f} {base} = {size * rate:,.2f} {quote}" if size != 1 else f"1 {base} = {show(rate)} {quote}"
    facing = verdict_of(question, rate, amount)
    lead += f" at {show(rate)} {quote} per {base}" if size != 1 else ""
    return reply(f"{facing}{'on' if facing else 'On'} {written(of)}, {lead} (daily average of the Bank of Canada).{moved} "
                 f"The other way round, 1 {quote} = {show(1 / rate)} {base}.",
                 method=PAST_METHOD, confidence="partial" if moved or past.vague or past.has_time else "single", value=round(rate, 8), unit=f"{quote} per {base}",
                 fields={"rate": round(rate, 8), "converted_amount": round(size * rate, 6)}, base=base, quote=quote, amount=size, checks=[], rate_date=of,
                 evidence=[held.evidence] if held else [],
                 limitations=[*past.note(), *(["A daily average is given; the rate at the time of day asked is not known."] if past.has_time else []),
                              "Another central bank fixes its rate at another hour of the day, so its figure can differ by some tenths of a percent."])


async def answer(ask, client):
    base, quote, amount = understand(ask)
    if not quote:
        return missing(["the currency"], EXAMPLE, METHOD)
    if not NOW_WORDS.search(ask.question):
        past = lalu.asked(ask.question, client.now())
        if past and past.moment:
            return await dated(client, ask.question, base, quote, amount, past)
        ahead = next((day for _, day in tarikh.dates(ask.question, client.now().date()) if day > client.now().date()), None)
        if AHEAD.search(ask.question) and (ahead or re.search(r"\b(?:tomorrow|next (?:week|month|year))\b", ask.question, re.I)):
            when = written(ahead) if ahead else "a day ahead"
            return untold(f"Cannot tell: the {base}/{quote} rate of {when} is not known yet, and this service makes no forecast.", base, quote, amount)
    settings = ask.options
    rates = await kadar.read(client, dict.fromkeys((base, quote)), settings["feed_max_age_h"])
    if any(not found for found in rates.values()):
        gone = ", ".join(code for code, found in rates.items() if not found)
        return unavailable(f"no source returned a rate for {gone}", METHOD)

    middle = {code: kadar.middle(found) for code, found in rates.items()}

    def usd(code):
        return Decimal(1) if code == "USD" else middle[code][0]

    rate = usd(base) / usd(quote)
    checks, used, seen = [], [], []
    for code, found in rates.items():
        used += middle[code][1]
        for other in found if len(found) > 1 else []:
            gap = (usd(code) / other.usd_per_unit - 1) * 100
            checks.append({"currency": code, "source": other.name, "as_of": other.as_of, "difference_pct": round(-gap if code == quote else gap, 3)})
            seen += [other] if other not in middle[code][1] else []
    size = amount if amount is not None else Decimal(1)
    converted = size * rate
    where = "; ".join(dict.fromkeys(f"{r.name}, {r.as_of}" for r in used)) or "same currency"
    where = f"median of {where}" if any(len(votes) > 1 for _, votes in middle.values()) else where
    if amount is not None and amount != 1:
        head = f"{amount:,f} {base} = {converted:,.2f} {quote} at the mid-market rate of {show(rate)} {quote} per {base} ({where})."
    else:
        head = f"{verdict_of(ask.question, rate, amount)}1 {base} = {show(rate)} {quote} at the mid-market rate ({where})."
    head += f" The other way round, 1 {quote} = {show(1 / rate)} {base}."
    apart = [c for c in checks if abs(c["difference_pct"]) > Decimal(str(settings["show_difference_pct"]))]
    if apart:
        head += " " + " ".join(f"{c['source']} ({c['as_of']}) differs by {abs(c['difference_pct']):.2f} % for {c['currency']}." for c in apart)
    elif checks:
        head += f" All {len(checks)} readings agree within {settings['show_difference_pct']} %."
    confidence = "differs" if apart else "agreed" if checks and all(len(found) > 1 for found in rates.values()) else "single" if rates else "computed"
    limitations = ["Mid-market reference, not a price a bank or card will give you.",
                   "On-chain feeds move when the price moves past a set step or once a day; central bank rates are set once per working day."]
    if any(all(r.kind == "central-bank" for r in votes) for _, votes in middle.values()):
        limitations.append("No on-chain feed is configured or fresh for one of the currencies, so its rate comes from the latest daily central bank rates.")
    return reply(head, method=METHOD, confidence=confidence, value=round(rate, 8), unit=f"{quote} per {base}",
                 fields={"rate": round(rate, 8), "converted_amount": round(converted, 6)}, base=base, quote=quote, amount=size, checks=checks,
                 evidence=[r.evidence for r in [*used, *seen]], limitations=limitations)
