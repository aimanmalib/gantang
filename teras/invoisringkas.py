"""Two short invoice questions: a price per thousand of something of which only the valid part counts, and an amount that was keyed in wrongly.
Every amount of the question needs its part, or nothing is read here."""
import re
from decimal import Decimal
from typing import NamedTuple

from teras.invoisbaris import SWAPPED, cents, currency, number
from teras.tarikh import DATE

MONEY = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
AMOUNT = re.compile(rf"(?:[$€£]\s?|\b(?-i:[A-Z]{{3}})\s)(?P<sum>{MONEY})(?![\d,]*\d|\s*%)", re.I)
RATE = re.compile(rf"(?:[$€£]\s?|\b(?-i:[A-Z]{{3}})\s)(?P<price>{MONEY})\s+(?:per|for\s+(?:each|every))\s+(?P<size>100|1,?000|10,?000|1,?000,?000|thousand|hundred|million)\s+"
                  r"(?:[a-z-]+\s+){0,2}?(?P<item>[a-z]+s)\b", re.I)
SIZES = {"hundred": 100, "thousand": 1000, "million": 10**6}
LOST = re.compile(rf"(?P<n>{MONEY})\s+(?:[a-z-]+\s+){{0,3}}?(?:invalid|rejected|fraudulent|bot|duplicate[sd]?|void|disallowed|excluded|not\s+valid)\b", re.I)
WHOLE = re.compile(r"\b(?:no\s+prorat\w*|(?:full|whole|complete)\s+(?:thousands?|blocks?|hundreds?)\s+only|only\s+(?:full|whole|complete))\b", re.I)
CODES = re.compile(r"\b(?=[\w-]*\d)[A-Z]+[\w]*(?:-[\w]+)*\b|#\s?\d+")
KEYED = re.compile(r"\b(?:keyed|entered|typed|posted|booked|recorded|captured)\b", re.I)
PAID = re.compile(r"\bpaid\b", re.I)
ANYTHING_ELSE = re.compile(r"\b(?:tax|vat|gst|freight|shipping|discount|credit|debit|deposit|instal+ments?|partial\w*|receipts?|order(?:ed)?|units?|each|balance|too"
                           r"|more|less|higher|lower|short|over|under|by|off|twice|double\w*|duplicate\w*|again|both|second|differen\w+)\b|%", re.I)


class Told(NamedTuple):
    good: bool
    gap: Decimal
    text: str
    code: str
    invoice: Decimal
    other: Decimal    # what the agreement or the ledger gives


def by_thousand(text, code):
    """USD 726 for 121,000 valid views at $6 per 1,000."""
    rate = RATE.search(text)
    if not rate or len(RATE.findall(text)) != 1:
        return None
    size = Decimal(SIZES.get(rate["size"].lower()) or number(rate["size"]))
    rest = text[:rate.start()] + " " * len(rate[0]) + text[rate.end():]
    billed = {number(m["sum"]) for m in AMOUNT.finditer(rest)}
    rest = AMOUNT.sub(lambda m: " " * len(m[0]), rest)
    lost = list(LOST.finditer(rest))
    counts = [number(m[1]) for m in re.finditer(rf"(?<![\w.,-])({MONEY})\s+(?:[a-z-]+\s+){{0,3}}?{rate['item']}\b", rest, re.I)]
    bad = number(lost[0]["n"]) if len(lost) == 1 else Decimal(0)
    counts = [count for count in counts if count != bad]
    if len(billed) != 1 or len(lost) > 1 or len(counts) != 1 or len(re.findall(rf"(?<![\w.,-])(?:{MONEY})", CODES.sub(" ", rest))) != 1 + len(lost) or bad > counts[0]:
        return None
    valid, invoice = counts[0] - bad, billed.pop()
    due = cents((valid // size if WHOLE.search(text) else valid / size) * number(rate["price"]))
    less = f" ({counts[0]:,f} less {bad:,f} invalid)" if bad else ""
    sums = f"{valid:,f} valid {rate['item']}{less} at {number(rate['price']):,.2f} per {size:,f} make {code} {due:,.2f}"
    gap = abs(invoice - due)
    if not gap:
        return Told(True, gap, f"Yes, the invoice reconciles, with a discrepancy of {code} 0.00: {sums}, the amount invoiced.", code, invoice, due)
    return Told(False, gap, f"No, the discrepancy is {code} {gap:,.2f}: {sums}, but {code} {invoice:,.2f} was invoiced, "
                            f"{code} {gap:,.2f} too {'much' if invoice > due else 'little'}.",
                code, invoice, due)


def keyed(text, code):
    """An invoice of one amount and a posting of another."""
    found = list(AMOUNT.finditer(text))
    if len(found) != 2 or ANYTHING_ELSE.search(text) or re.search(r"\d", CODES.sub(" ", AMOUNT.sub(" ", text))):
        return None
    between, after = text[found[0].end():found[1].start()], text[found[1].end():]
    first, second = (number(m["sum"]) for m in found)
    if not KEYED.search(between) or KEYED.search(text[:found[0].start()]) or re.search(r"[?]", between):
        return None
    gap = abs(first - second)
    if not gap:
        return Told(True, gap, f"Yes, they match: {code} {first:,.2f} on the invoice and in the ledger, a discrepancy of {code} 0.00.", code, first, second)
    swapped = sorted(f"{first:.2f}") == sorted(f"{second:.2f}") and gap * 100 % 9 == 0
    done = "and paid " if PAID.search(after.split("?")[0]) or PAID.search(between) else ""
    text = (f"No, the discrepancy is {code} {gap:,.2f}: the invoice is {code} {first:,.2f}, but {code} {second:,.2f} was entered in the ledger {done}"
            f"({code} {gap:,.2f} too {'much' if second > first else 'little'})")
    return Told(False, gap, text + (f"; {SWAPPED}." if swapped else "."), code, first, second)


def read(question, params):
    """The Told of a question of one of the two kinds, or None."""
    code = currency(question)
    if not code:
        return None
    text = DATE.sub(" ", question)
    for name in sorted({value for value in params.values() if value and re.search(r"\d", value) and not re.fullmatch(MONEY, value)
                        or value and re.fullmatch(r"\d{3,}", value)}, key=len, reverse=True):
        text = re.sub(rf"(?<![\w.,])#?{re.escape(name)}(?![\w]|[.,]\d)", " ", text)
    return by_thousand(text, code) or keyed(text, code)
