"""Purchase orders written out in a question: a table or a register brought to one order, line items added up, and ordered, received and billed quantities compared."""
import itertools
import re
from decimal import Decimal
from typing import NamedTuple

NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
CUR = r"(?:[$€£]|(?:USD|EUR|GBP|MYR|RM|CAD|AUD|SGD)\s?)"
RULE = re.compile(r"[\s|:-]+")   # the line under the heading of a table
ITEM = re.compile(rf"(?<![\w.,-])({NUM})\s*(?:[a-z][\w-]*\s+){{0,5}}?(?:at|x|×|@)\s*{CUR}({NUM})(?![\w%])", re.I)
EXTRA = re.compile(rf"\b(tax|vat|gst|sst|shipping|freight|delivery|handling|discount)\b[^$€£\n;.]{{0,20}}?(?:\d+\s?%\)?[^$€£\n;.]{{0,6}})?{CUR}({NUM})", re.I)
TOTAL = re.compile(rf"(?<![\w-])total\b(?!\s+of\s+\d+\s+[a-z])[^$€£\n;?]{{0,40}}?{CUR}({NUM})", re.I)
OTHER_PAPER = re.compile(r"\b(?:invoic\w*|bill(?:s|ed)?|receipts?|received|records?|erp|system)\b", re.I)
PAPERS = {"billed": re.compile(r"\b(?:invoic\w*|bill(?:s|ed)?)\b", re.I), "received": re.compile(r"\b(?:receipts?|received|delivered|grn)\b", re.I),
          "ordered": re.compile(r"\b(?:PO\b|PO-|purchase order|ordered)", re.I)}
PART = re.compile(r"[;\n]|[.?!](?=\s|$)|,(?!\d{3})|\b(?:and|but|while|whereas)\b(?=[^.;?!\n]*?\b(?:invoic|bill|receipt|received|delivered|grn|PO\b|order))", re.I)
NOT_GOODS = (r"(?:for|at|and|of|in|on|to|from|by|was|is|days?|weeks?|months?|percent|January|February|March|April|May|June|July|August|September|October"
             r"|November|December)")
UNITS = re.compile(rf"(?<![\w.,$€£-])({NUM})\s+(?!{NOT_GOODS}\b)[a-z]+", re.I)
PRICE = re.compile(rf"(?:\bat|@|x|×)\s*{CUR}({NUM})\s*(?:each|per\s+\w+|/\s?\w+|apiece)?", re.I)


def items(text):
    """The matches of ITEM; the digits of an order number in front of "at" are no count."""
    return [match for match in ITEM.finditer(text) if not re.search(r"(?:\bPO|\border|\bno\.?|\bnumber|#)[\s:#-]*$", text[:match.start()][-20:], re.I)]


def amount(text):
    return Decimal(text.replace(",", ""))


def money(value):
    return f"{value:,.2f}"


def table(lines):
    """The rows of one table as sentences. With two columns each row is one fact ("| Vendor | Acme |"), unless its first column holds numbers."""
    cells = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in lines if not RULE.fullmatch(line)]
    if len(cells[0]) == 2 and not (len(cells) > 1 and re.search(r"\d", cells[1][0])):
        return [f"{': '.join(row)}." for row in cells]
    return [", ".join(f"{name}: {cell}" for name, cell in zip(cells[0], row, strict=False)) + "." for row in cells[1:]]


def rows(text):
    """The text with every table in it written as sentences, so that it reads like the same facts in prose."""
    out = []
    for is_table, group in itertools.groupby(text.split("\n"), key=lambda line: line.count("|") > 1):
        lines = list(group)
        out += table(lines) if is_table and not all(RULE.fullmatch(line) for line in lines) else lines
    return "\n".join(out)


def register(text, po, order):
    """The line of a register that holds the order asked for, or None when the text is no register. `order` = the pattern of an order number."""
    lines = [(line, {re.sub(r"\W", "", m.group()).upper() for m in order.finditer(line)}) for line in text.split("\n")]
    held = [(line, found) for line, found in lines if len(found) == 1 and not line.rstrip().endswith("?")]
    if not po or len(set().union(*(found for _, found in held), set())) < 2:
        return None
    wanted = re.sub(r"\W", "", po).upper()
    return next((line for line, found in held if wanted in found or f"PO{wanted}" in found), "")


class Sum(NamedTuple):
    lines: Decimal
    extras: list
    total: Decimal

    @property
    def due(self):
        return self.lines + sum((-value if name == "discount" else value for name, value in self.extras), Decimal(0))


def added(text):
    """The line items added up beside the total that is stated, for one order on its own; None when there are no items, no total, or a second paper."""
    items, totals = ITEM.findall(text), TOTAL.findall(text)
    if not items or not totals or OTHER_PAPER.search(text):
        return None
    return Sum(sum((amount(count) * amount(price) for count, price in items), Decimal(0)), [(name.lower(), amount(value)) for name, value in EXTRA.findall(text)],
               amount(totals[-1]))


ASKS_TOTAL = re.compile(r"\b(?:what|which|compute|calculate|give|state|work out|find|report|how much)\b[^?;]{0,70}\b(?:total|amount|value|worth|cost)\b"
                        r"|\btotal_?\w*\b[^?.;]{0,30}\?|_total", re.I)
WRITTEN = re.compile(rf"\btotal(?:\s+(?:value|amount|price))?\s*(?:is|was|of|:|=|shows)\s*(?:{NUM})(?!\s*[A-Za-z@×]|[\d,.]*\d)", re.I)   # without a currency
ANY_MONEY = re.compile(rf"{CUR}({NUM})|({NUM})\s?(?:USD|EUR|GBP|MYR|CAD|AUD|SGD)\b", re.I)
SYMBOL = re.compile(r"[$€£]|USD|EUR|GBP|MYR|RM|CAD|AUD|SGD", re.I)


def unstated(text, ceiling):
    """(currency, [(units, unit price)], extras, total, ceiling or None) of an order whose total is asked and not written. None when an amount, a percentage or a second
    set of quantities has no part in the sum. `ceiling` = the pattern of the words in front of a budget or limit."""
    found = items(text)
    if not found or WRITTEN.search(text) or not ASKS_TOTAL.search(text) or re.search(r"\d\s?(?:%|percent\b)", text):
        return None
    extras = {match.start(2): (match[1].lower(), amount(match[2])) for match in EXTRA.finditer(text)}
    known, limit = {match.start(2) for match in found} | set(extras), None
    for match in ANY_MONEY.finditer(text):
        at = match.start(1) if match[1] else match.start(2)
        if at in known:
            continue
        if limit is not None or not ceiling.search(text[max(0, match.start() - 40):match.start()]):
            return None
        limit = amount(match[1] or match[2])
    signs = {sign.upper() for match in found for sign in SYMBOL.findall(match.group())}
    if len(signs) != 1:
        return None
    lines = [(amount(match[1]), amount(match[2])) for match in found]
    whole = Sum(sum((count * price for count, price in lines), Decimal(0)), list(extras.values()), Decimal(0))
    return signs.pop(), lines, whole.extras, whole.due, limit


def quantities(text):
    """{"ordered" / "received" / "billed": (units, unit price or None)} when each paper names one quantity, else {}."""
    found = {}
    for part in PART.split(text):
        if not part or "?" in part or not (figures := {amount(value) for value in UNITS.findall(part)}):
            continue
        paper = next((name for name, pattern in PAPERS.items() if pattern.search(part)), None)
        if paper is None or paper in found or len(figures) > 1:
            return {}
        price = PRICE.search(part)
        found[paper] = figures.pop(), amount(price[1]) if price else None
    return found if "ordered" in found and len(found) > 1 else {}


def three_way(name, found):
    """(whether the papers agree, the sentence)."""
    said = ", ".join(f"{count:,f} {paper}" + (f" at {money(price)}" if price is not None else "") for paper in ("ordered", "received", "billed") if paper in found
                     for count, price in [found[paper]])
    count, price = found["ordered"]
    got, billed = found.get("received", (count, None))[0], found.get("billed")
    faults = [f"{abs(got - count):,f} {'fewer' if got < count else 'more'} received than ordered"] if got != count else []
    if billed and billed[0] != count:
        faults.append(f"{abs(billed[0] - count):,f} {'more' if billed[0] > count else 'fewer'} billed than ordered")
    if billed and billed[0] > got:
        faults.append(f"{billed[0] - got:,f} billed but not received")
    if billed and None not in (price, billed[1]) and price != billed[1]:
        faults.append(f"billed at {money(billed[1])} each against {money(price)} on the order")
    if not faults:
        return True, f"Verified: {name} matches: {said}."
    owed = f" Payable on what was ordered and received: {money(min(got, count) * price)}." if billed and price is not None else ""
    return False, f"Not verified: {name} does not match: {said}; {', '.join(faults)}.{owed}"
