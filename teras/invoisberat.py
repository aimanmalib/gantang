"""An invoice for goods sold by weight, with a receipt that weighs them with and without their packing: was the gross weight billed? Every figure needs its part."""
import re
from decimal import Decimal
from typing import NamedTuple

from teras.invoisbaris import cents, currency, number

N = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
KILO = r"(?P<unit>kgs?|kilograms?|tonnes?|MT|lbs?|pounds?)"
MONEY = r"(?:[$€£]\s?|(?-i:[A-Z]{3})\s)"
LINE = re.compile(rf"(?<![\w.,])(?P<n>{N})\s*{KILO}\b(?P<item>[^@;:.=\d]{{0,60}}?)\s*(?:@|\bat\b)\s*{MONEY}(?P<price>{N})(?:\s*(?:/|per\s+)\s*\w+)?"
                  rf"(?:\s*=\s*{MONEY}(?P<sum>{N}))?", re.I)
WEIGHT = {name: re.compile(rf"\b{word}\b[^.;\d]{{0,25}}?(?<![\w.,])({N})\s*(?:kgs?|kilograms?|tonnes?|MT|lbs?|pounds?)\b(?!\s*/)", re.I)
          for name, word in (("gross", "gross"), ("net", "net"))}
TARE = re.compile(rf"\b(?:total\s+tare|tare)\b(?:\s+weight)?[^.;\d]{{0,15}}?({N})\s*(?:kgs?|kilograms?|tonnes?|MT|lbs?|pounds?)\b(?!\s*/)", re.I)
TOTAL = re.compile(rf"\btotal(?!\s+tare)\b\s*(?::|=|of|is)?\s*{MONEY}({N})", re.I)
CHARGE = re.compile(rf"\b(?:handling|freight|shipping|delivery|packing|transport|insurance|surcharge)\b\s*(?:charge|fee|cost)?s?\s*(?::|=|of|is)?\s*{MONEY}({N})", re.I)
LEVIED = re.compile(r"\b(?:vat|tax|gst|duty|discount|credit)\b", re.I)
BILLS = re.compile(r"\b(?:invoice|inv|bills?|billed|billing)\b", re.I)


class Told(NamedTuple):
    good: bool
    gap: Decimal
    text: str
    code: str
    invoice: Decimal
    supported: Decimal


def read(question):
    """The Told of the question, or None."""
    code, lines = currency(question), list(LINE.finditer(question))
    weights = {name: {number(m[1]) for m in form.finditer(question)} for name, form in WEIGHT.items()}
    if not code or len(lines) != 2 or len(weights["gross"]) != 1 or len({m["unit"].lower().rstrip("s") for m in lines}) != 1:
        return None
    rest = re.sub(r"\b0(?:\.0+)?\s*%[^,.;]{0,40}?\b(?:vat|tax|gst|duty)\b", " ", question, flags=re.I)
    if LEVIED.search(rest):
        return None
    gross, tares = weights["gross"].pop(), {number(m[1]) for m in TARE.finditer(question)}
    nets = set(weights["net"]) or {gross - tare for tare in tares}
    order, bill = lines
    if len(nets) != 1 or BILLS.search(question[max(0, order.start() - 80):order.start()]) or not BILLS.search(question[order.end():bill.start()]):
        return None
    net, (asked, price), (billed, charged) = nets.pop(), *((number(m["n"]), number(m["price"])) for m in lines)
    if weights["net"] and tares and gross - net not in tares or not 0 < net < gross:
        return None
    between = question.find(".", order.end())
    sides = question[order.end():between if between > 0 else bill.start()], question[bill.end():]
    extras = [sum((number(m[1]) for m in CHARGE.finditer(part)), Decimal(0)) for part in sides]
    if any(m["sum"] and cents(number(m["n"]) * number(m["price"])) != number(m["sum"]) for m in lines) or billed not in (net, gross):
        return None
    payable = min(net, asked) * min(price, charged)
    whole, right = cents(billed * charged + extras[1]), cents(payable + min(extras[1], extras[0]))
    stated = [number(m[1]) for m in TOTAL.finditer(question[bill.end():])]
    if stated and stated[-1] != whole:
        return None
    money, unit = (lambda value: f"{code} {cents(value):,.2f}"), order["unit"]
    figures = lambda value: f"{value.normalize():,f}"  # noqa: E731
    if whole == right:
        return Told(True, Decimal(0), f"Yes, it matches: the invoice bills the net weight of {figures(net)} {unit}, as received, and comes to "
                                      f"{money(whole)}.", code, whole, right)
    why = []
    if billed > net:
        why.append(f"it bills the gross weight of {figures(billed)} {unit} instead of the net {figures(net)} {unit}, so {figures(billed - net)} {unit} of packing are charged "
                   f"({figures(billed - net)} x {charged:,.2f} = {money((billed - net) * charged)})")
    if net > asked:
        why.append(f"{figures(net)} {unit} came but {figures(asked)} {unit} were ordered")
    if charged > price:
        why.append(f"the price is {charged:,.2f} and not the {price:,.2f} ordered")
    if extras[1] > extras[0]:
        why.append(f"the charges are {money(extras[1])} and not {money(extras[0])}")
    if not why:
        return None
    text = f"No, the invoice does not match: {'; '.join(why)}. Overbilled: {money(whole - right)}. Pay {money(right)}, not {money(whole)}."
    return Told(False, whole - right, text, code, whole, right)
