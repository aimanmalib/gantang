"""An invoice written as "qty 2 x $4,600.00, tax 8%" against one ledger amount: subtotal, tax, total and discrepancy."""
import re
from decimal import Decimal
from typing import NamedTuple

from teras.invoisbaris import cents, currency, number

MONEY = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
SIGN = r"(?:[$€£]\s?|\b(?-i:(?!VAT|GST|TAX|INV|QTY)[A-Z]{3})\s)"
LINE = re.compile(rf"\b(?:qty|quantity)\.?\s*:?\s*(?P<n>{MONEY})\s*(?:x|×|\*|@|at)\s*{SIGN}?(?P<price>{MONEY})(?![\d,]*\d)", re.I)
TAX = re.compile(r"\b(?:sales\s+)?(?:tax|vat|gst)\b(?:\s+rate)?\s*(?:of|at|:|=)?\s*(?P<a>\d+(?:\.\d+)?)\s*%|(?P<b>\d+(?:\.\d+)?)\s*%\s*(?:sales\s+)?(?:tax|vat|gst)\b", re.I)
LEDGER = re.compile(rf"\b(?:ledger|posting|posted|booked|settlement)\b[^.?!\d$€£]{{0,60}}?{SIGN}(?P<sum>{MONEY})(?![\d,]*\d)", re.I)
AMOUNT = re.compile(rf"{SIGN}(?P<sum>{MONEY})(?![\d,]*\d)", re.I)
ELSE = re.compile(r"\b(?:discount|credit|deposit|freight|shipping|instal+ments?|partial\w*|payments?|paid|receipts?|inclusive|including|included|rebate|fees?|exchange"
                  r"|rate\s+of|purchase\s+order|PO|withh\w+|exempt|half|partly|portion|refund\w*)\b", re.I)


class Told(NamedTuple):
    good: bool
    gap: Decimal       # ledger minus invoice
    text: str
    code: str
    subtotal: Decimal
    tax: Decimal
    total: Decimal
    ledger: Decimal


def read(question):
    """The Told of a question that gives quantities, prices, one tax rate and one ledger amount and nothing else, or None."""
    lines, rates, booked = list(LINE.finditer(question)), list(TAX.finditer(question)), LEDGER.search(question)
    if rates and re.match(r"\s*(?:on|for|off)\b", question[rates[0].end():]):   # a tax on some of the lines
        return None
    if not lines or len(rates) != 1 or not booked or ELSE.search(question):
        return None
    ledger, rate = number(booked["sum"]), Decimal(rates[0]["a"] or rates[0]["b"])
    rest = LINE.sub(" ", question)
    if any(number(m["sum"]) != ledger for m in AMOUNT.finditer(rest)) or len(set(re.findall(r"[$€£]", question))) > 1 or len(re.findall(r"\d\s*%", question)) != 1:
        return None
    subtotal = sum((number(m["n"]) * number(m["price"]) for m in lines), Decimal(0))
    subtotal, tax = cents(subtotal), cents(subtotal * rate / 100)
    total, code = subtotal + tax, currency(question) or ""
    gap = ledger - total

    def show(value):
        return f"{code} {value:,.2f}".strip() if value >= 0 else f"-{show(-value)}"
    if gap:
        lead = f"No, the invoice does not reconcile: the ledger is {show(abs(gap))} {'higher' if gap > 0 else 'lower'} than the invoice."
    else:
        lead = "Yes, the invoice reconciles with the ledger."
    text = (f"{lead} Subtotal {show(subtotal)}, tax {show(tax)} ({rate.normalize():f}%), invoice total {show(total)}, ledger {show(ledger)}, "
            f"discrepancy (ledger minus invoice) {show(gap)}.")
    return Told(not gap, gap, text, code, subtotal, tax, total, ledger)
