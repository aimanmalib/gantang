"""Mid-market exchange rates from on-chain price feeds, checked against central banks."""
import re
from decimal import Decimal

from teras import kadar
from teras.balasan import missing, reply, unavailable
from teras.soalan import currency_words, tokens
from teras.tetapan import currencies

VERSION = "1.0.0"
METHOD = ("Rate = USD value of one unit of the first currency / USD value of one unit of the second. The USD value is the newest on-chain feed round inside the age "
          "limit, or the newest central bank rate when no feed exists. Every other reading is compared with it.")
WHY_DISTINCT = "Derives the cross rate itself from price-feed rounds read on chain and reports how far each central bank is from it."
EXAMPLE = "What is the current USD/EUR exchange rate?"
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
    source, target, single = known(ask.get("from_currency")), known(ask.get("to_currency")), known(ask.get("currency"))
    figures = tokens(ask.question)
    amount = next((t.value for t in figures if t.kind == "money"), None)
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
    if re.search(r"\bper\b", ask.question, re.I) and not re.search(r"\d", ask.question):
        return second, first, amount  # "euros per US dollar"
    return first, second, amount


def show(value):
    """Six significant digits, never in exponent form."""
    return f"{value:.{max(2, 6 - len(str(int(value))) if value >= 1 else 6 - value.adjusted() - 1)}f}"


async def answer(ask, client):
    base, quote, amount = understand(ask)
    if not quote:
        return missing(["the currency"], EXAMPLE, METHOD)
    settings = ask.options
    rates = await kadar.read(client, dict.fromkeys((base, quote)), settings["feed_max_age_h"])
    if any(not found for found in rates.values()):
        gone = ", ".join(code for code, found in rates.items() if not found)
        return unavailable(f"no source returned a rate for {gone}", METHOD)

    def usd(code):
        return Decimal(1) if code == "USD" else rates[code][0].usd_per_unit

    rate = usd(base) / usd(quote)
    checks, used, seen = [], [], []
    for code, found in rates.items():
        used.append(found[0])
        for other in found[1:]:
            gap = (found[0].usd_per_unit / other.usd_per_unit - 1) * 100
            checks.append({"currency": code, "source": other.name, "as_of": other.as_of, "difference_pct": round(-gap if code == quote else gap, 3)})
            seen.append(other)
    size = amount if amount is not None else Decimal(1)
    converted = size * rate
    where = " and ".join(dict.fromkeys(f"{r.name}, {r.as_of}" for r in used)) or "same currency"
    if amount is not None and amount != 1:
        head = f"{amount:,f} {base} = {converted:,.2f} {quote} at the mid-market rate of {show(rate)} {quote} per {base} ({where})."
    else:
        head = f"1 {base} = {show(rate)} {quote} at the mid-market rate ({where})."
    head += f" The other way round, 1 {quote} = {show(1 / rate)} {base}."
    apart = [c for c in checks if abs(c["difference_pct"]) > Decimal(str(settings["show_difference_pct"]))]
    if apart:
        head += " " + " ".join(f"{c['source']} ({c['as_of']}) differs by {abs(c['difference_pct']):.2f} % for {c['currency']}." for c in apart)
    elif checks:
        head += f" {len(checks)} other reading{'s agree' if len(checks) > 1 else ' agrees'} within {settings['show_difference_pct']} %."
    confidence = "differs" if apart else "agreed" if checks and all(len(found) > 1 for found in rates.values()) else "single" if rates else "computed"
    limitations = ["Mid-market reference, not a price a bank or card will give you.",
                   "On-chain feeds move when the price moves past a set step or once a day; central bank rates are set once per working day."]
    if any(r.kind == "central-bank" for r in used):
        limitations.append("No on-chain feed is configured or fresh for one of the currencies, so its rate is the latest daily central bank rate.")
    return reply(head, method=METHOD, confidence=confidence, value=round(rate, 8), unit=f"{quote} per {base}",
                 fields={"rate": round(rate, 8), "converted_amount": round(converted, 6)}, base=base, quote=quote, amount=size, checks=checks,
                 evidence=[r.evidence for r in [*used, *seen]], limitations=limitations)
