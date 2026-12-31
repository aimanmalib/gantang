"""An order and an invoice in two currencies with one stated rate: the invoice is turned into the currency of the order and set against it.
Every amount of the question needs its part, or nothing is read here."""
import re
from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

from teras.tarikh import DATE

MONEY = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
SIGN = {"$": "USD", "€": "EUR", "£": "GBP"}
CODE = r"(?-i:[A-Z]{3})"
AMOUNT = re.compile(rf"(?:\b(?P<code>{CODE})\s?|(?P<sign>[$€£])\s?)(?P<sum>{MONEY})(?![\d,]*\d|\s*%)|(?<![\w.,-])(?P<bare>{MONEY})\s?(?P<behind>{CODE})\b", re.I)
RATE = [re.compile(rf"(?<![\w.,-])1(?:\.0+)?\s?(?P<one>{CODE})\s*(?:=|is|equals|buys|:|→|->)\s*(?P<rate>\d+(?:\.\d+)?)\s?(?P<other>{CODE})\b", re.I),
        re.compile(rf"(?<![\w.,-])(?P<rate>\d+(?:\.\d+)?)\s?(?P<other>{CODE})\s*(?:per|for\s+(?:one|1|each)|/)\s*(?P<one>{CODE})\b", re.I),
        re.compile(rf"\b(?P<one>{CODE})\s?/\s?(?P<other>{CODE})\s*(?:rate\s*)?(?:=|is|at|of|:)?\s*(?P<rate>\d+(?:\.\d+)?)(?![\d%])", re.I)]
ORDER = re.compile(r"\b(?:PO|purchase\s+orders?|orders?|contract)\b", re.I)
INVOICE = re.compile(r"\b(?:invoiced?|bill(?:ed|s)?|charged?|charges)\b", re.I)
LABEL = re.compile(r"\b(?:PO|INV|GR|GRN|invoice|order|no\.?)\s*[-#:]?\s*#?\d[\w-]*|\b(?=[\w-]*\d)[A-Z]+[\w]*(?:-[\w]+)*\b|#\s?\d+", re.I)
MORE = re.compile(r"\b(?:tax|vat|gst|freight|shipping|discount|credit|debit|deposit|instal+ments?|partial\w*|each|units?|tolerance|short|twice|half)\b|%", re.I)


PRICED = re.compile(r"\d\s+(?:\w+\s+){0,3}(?:at|x|×|@)\s+(?:[A-Z]{3}\s?|[$€£]\s?)\d")   # "5 pumps at EUR 100" is a price, no sum


class Told(NamedTuple):
    good: bool
    gap: Decimal
    text: str
    code: str
    invoice: Decimal    # in the currency of the order
    order: Decimal


def number(text):
    return Decimal(text.replace(",", ""))


def cents(value):
    return value.quantize(Decimal("0.01"), ROUND_HALF_UP)


def parts(text):
    """[(value, currency, "order" or "invoice")]: the document named last before an amount is the one it belongs to."""
    out = []
    for m in AMOUNT.finditer(text):
        before = text[:m.start()]
        near = [max((found.end() for found in form.finditer(before)), default=-1) for form in (ORDER, INVOICE)]
        if max(near) < 0:
            return None
        code = m["code"] or m["behind"] or SIGN[m["sign"]]
        out.append((number(m["sum"] or m["bare"]), code.upper(), "order" if near[0] > near[1] else "invoice"))
    return out


def read(question):
    """The Told of one order amount, one invoice amount in another currency and the rate between them, or None."""
    found = [m for form in RATE for m in form.finditer(question)]
    if len(found) != 1 or MORE.search(question) or PRICED.search(question):
        return None
    one, other, rate = found[0]["one"].upper(), found[0]["other"].upper(), Decimal(found[0]["rate"])
    text = question[:found[0].start()] + " " * len(found[0][0]) + question[found[0].end():]
    held = parts(text)
    if not held or len(held) != 2 or {row[2] for row in held} != {"order", "invoice"} or not rate or re.search(r"\d", LABEL.sub(" ", AMOUNT.sub(" ", DATE.sub(" ", text)))):
        return None
    (order, home), (invoice, foreign) = ((value, code) for kind in ("order", "invoice") for value, code, own in held if own == kind)
    if {home, foreign} != {one, other} or home == foreign:
        return None
    worth = cents(invoice * rate if foreign == one else invoice / rate)
    gap = worth - order
    turned = f"{foreign} {invoice:,.2f} is {home} {worth:,.2f} at the stated rate of {rate:f} {other} for 1 {one}"
    if not gap:
        return Told(True, gap, f"Yes, the invoice matches the order: {turned}, the amount of the order.", home, worth, order)
    text = f"No, the invoice does not match the order: {turned}, {home} {abs(gap):,.2f} {'more' if gap > 0 else 'less'} than the {home} {order:,.2f} ordered."
    return Told(False, gap, text + (" The figure is the same on both, but the currency is not." if invoice == order else ""), home, worth, order)
