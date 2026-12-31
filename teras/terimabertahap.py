"""Several invoices and several goods receipts against one order: which invoice bills more than was received. Every figure of the question needs its part."""
import re
from decimal import Decimal
from typing import NamedTuple

from teras.invoisbaris import cents, currency, number, singular

MONEY = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
SIGN = r"(?:[$€£]\s?|(?-i:[A-Z]{3})\s)"
ITEM = r"(?P<item>[a-z][a-z -]{0,40}?)"
IS = r"\s*(?::|=|,|\b(?:is|was)\s+for\b|\bfor\b|\bcovers\b|\bbills\b|\bbilled\b|\breceived\b|\brecorded\b|\bshows\b)\s*"
ORDER = re.compile(rf"\b(?:PO|P\.O\.|purchase\s+order|order)(?:[-\s#]*(?=[\w-]*\d)[\w-]+)?{IS}(?P<n>{MONEY})\s+{ITEM}\s*(?:at|@|x)\s*"
                   rf"{SIGN}(?P<price>{MONEY})(?:\s+(?:each|apiece))?", re.I)
ORDERED = re.compile(rf"\bordered\s+(?P<n>{MONEY})\s+{ITEM}\s*(?:at|@|x)\s*{SIGN}(?P<price>{MONEY})(?:\s+(?:each|apiece))?", re.I)
RECEIPT = re.compile(rf"\b(?:receipt\s+(?=G?R[N\d-]))?(?P<ref>(?:GRN?|R|receipt)[-\s#]*\d[\w-]*){IS}(?P<n>{MONEY})(?!\s*(?:%|[.,]\d))(?:\s+(?!and\b)[a-z]+)?", re.I)
INVOICE = re.compile(rf"\b(?:invoice\s+(?=INV))?(?P<ref>(?:INV|invoice|bill)[-\s#]*(?=[a-z-]{{0,4}}\d)[\w-]+){IS}(?P<n>{MONEY})\s+{ITEM}\s*"
                     rf"(?:,|for|at|=|totall?ing|\()\s*(?:a\s+total\s+of\s+)?"
                     rf"{SIGN}(?P<sum>{MONEY})(?P<each>\s+(?:each|apiece))?\)?", re.I)
REF = re.compile(r"\b(?:PO|GRN?|R|INV|invoices?|receipts?|account)[-\s#]*\d[\w-]*|\b\d{3,6}\s+(?:account|ledger)\b", re.I)


class Told(NamedTuple):
    good: bool
    gap: Decimal
    text: str
    code: str
    invoice: Decimal
    supported: Decimal


def paired(bills, stock):
    """[(invoice, receipt or None)]: by equal quantity first, the rest in the order they are written."""
    left, out = list(stock), {}
    for bill in bills:
        if same := next((held for held in left if held[1] == bill[1]), None):
            left.remove(same)
            out[bill[0]] = same
    for bill in bills:
        if bill[0] not in out:
            out[bill[0]] = left.pop(0) if left else None
    return [(bill, out[bill[0]]) for bill in bills]


def read(question):
    """The Told of the question, or None."""
    code, orders = currency(question), list(ORDER.finditer(question)) or list(ORDERED.finditer(question))
    receipts, invoices = list(RECEIPT.finditer(question)), list(INVOICE.finditer(question))
    if not code or len(orders) != 1 or len(invoices) < 2 or len(receipts) != len(invoices):
        return None
    rest = question
    for m in [*orders, *receipts, *invoices]:
        rest = rest.replace(m[0], " ", 1)
    if re.search(r"\d", REF.sub(" ", rest)) or re.search(r"\b(?:tax|vat|discount|credit|freight|partial)\b", rest, re.I):
        return None
    order, price, item = number(orders[0]["n"]), number(orders[0]["price"]), " ".join(orders[0]["item"].split())
    bills = [(m["ref"], number(m["n"]), number(m["sum"]) * (number(m["n"]) if m["each"] else 1)) for m in invoices]
    stock = [(m["ref"], number(m["n"])) for m in receipts]
    if len({ref for ref, *_ in bills}) != len(bills) or len({singular(m["item"].split()[-1].lower()) for m in [*orders, *invoices]}) != 1:
        return None
    money = lambda value: f"{code} {cents(value):,.2f}"  # noqa: E731
    wrong, fine, supported = [], [], Decimal(0)
    for (ref, count, total), receipt in paired(bills, stock):
        came = receipt[1]
        due = min(count, came) * price
        if total > due or count > came:
            extra = count - came
            why = f"it bills {count:,f} {item} but {receipt[0]} shows {came:,f} received, {extra:,f} too many" if extra > 0 else \
                f"it bills {money(total)}, but {count:,f} {item} cost {money(due)}"
            tail = f" ({extra:,f} x {price:,.2f} = {money(extra * price)})" if extra > 0 else ""
            tail += f"; its total is {money(total)}, not {money(count * price)}" if extra > 0 and total != count * price else ""
            wrong.append(f"{ref} does not tie out: {why}{tail}")
        elif total < due:
            return None   # billed below the order price: no plain case
        else:
            fine.append(f"{ref} matches {receipt[0]} ({count:,f} {item}, {money(total)})")
        supported += min(due, total)
    billed, whole = sum((count for _, count, _ in bills), Decimal(0)), sum((total for *_, total in bills), Decimal(0))
    if not wrong:
        if billed > order:
            return None
        return Told(True, Decimal(0), f"Every invoice ties out: {'; '.join(fine)}.", code, whole, supported)
    text = "; ".join(wrong) + "." + (f" {'; '.join(fine)}." if fine else "")
    text += f" Together {billed:,f} were billed, {sum(count for _, count in stock):,f} received and {order:,f} ordered; the supported total is {money(supported)}."
    return Told(False, whole - supported, text, code, whole, supported)
