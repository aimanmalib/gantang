"""One invoice over several purchase orders: each billed line is set beside its own order and its own receipt, in the order they are written."""
import re
from decimal import Decimal
from typing import NamedTuple

from teras.invoisbaris import CODE, MONEY, cents, currency, number, singular
from teras.soalan import sentences

ORDER = re.compile(rf"\b(?P<ref>P\.?O\.?[- ]?#?\d[\w-]*)\s*(?::|is\s+for|covers|orders|has|=)\s*(?P<n>{MONEY})\s*(?:x\s*)?(?P<item>[a-z][^.;,|@\d]{{0,50}}?)\s*(?:at"
                   rf"|@)\s*{CODE}(?P<price>{MONEY})", re.I)
BILLED = re.compile(rf"(?<![\w.,-])(?P<n>{MONEY})\s*(?:x\s*)?(?:[a-z][^.;,|@\d]{{0,50}}?)?\s*(?:at|@)\s*{CODE}(?P<price>{MONEY})", re.I)
RECEIVED = re.compile(r"\b(?:gr|grn|goods\s+receipts?|receipts?|received|delivery\s+notes?)\b", re.I)
INVOICE = re.compile(r"\b(?:invoice|inv|billed|bills?)\b", re.I)
REFS = re.compile(r"\b(?=[\w-]*\d)[A-Z]+[A-Z\d]*-[\w-]+\b")
COUNT = re.compile(r"(?<![\w.,$€£-])(\d{1,6})(?![\w-]|[.,]\d)")
TOTAL = re.compile(rf"\btotal\w*\b[^.;\d]{{0,20}}?{CODE}(?P<sum>{MONEY})", re.I)


class Line(NamedTuple):
    ref: str
    item: str
    ordered: Decimal
    agreed: Decimal
    received: Decimal | None
    billed: Decimal
    price: Decimal

    @property
    def payable(self):
        return min(self.billed, self.ordered, *([self.received] if self.received is not None else []))

    @property
    def over(self):
        return self.billed * self.price - self.payable * min(self.price, self.agreed)


def read(question):
    """([Line], the invoice total stated, the currency), or no lines when the lines of the orders, the receipt and the invoice do not go together one by one."""
    orders = list(ORDER.finditer(question))
    if len(orders) < 2 or len({m["ref"].upper() for m in orders}) != len(orders):
        return [], None, ""
    billed, received, total = [], [], None
    names = {m[1].upper() for m in re.finditer(r"\b(?:invoice|inv|bill)\s+(?:no\.?\s*)?#?((?=[\w-]*\d)[A-Z][\w-]*)", question, re.I)}
    for a, b in sentences(question):
        part = question[a:b]
        if ORDER.search(part) or part.rstrip().endswith("?"):
            continue
        plain = REFS.sub(" ", part)
        if (INVOICE.search(part) or names & set(re.findall(r"[\w-]+", part.upper()))) and (found := list(BILLED.finditer(plain))):
            billed += [(number(m["n"]), number(m["price"])) for m in found]
            total = number(m["sum"]) if (m := TOTAL.search(plain)) else total
        elif RECEIVED.search(part) and (counts := COUNT.findall(plain)):
            received += [Decimal(n) for n in counts]
    if len(billed) != len(orders) or received and len(received) != len(orders):
        return [], None, ""
    lines = [Line(m["ref"].upper(), " ".join(m["item"].split()), number(m["n"]), number(m["price"]), received[i] if received else None, *billed[i])
             for i, m in enumerate(orders)]
    return lines, total, currency(question) or ""


def goods(line):
    """"packs of washers" stays, "pack" for one."""
    first, *rest = line.item.split(" ")
    return " ".join([singular(first) if line.billed == 1 else first, *rest])


def told(lines, total, code):
    """(matches, amount billed too much, answer)."""
    money = lambda value: f"{code} {cents(value):,.2f}".strip()  # noqa: E731
    wrong, said = [line for line in lines if line.over or line.billed != line.payable or line.price != line.agreed], []
    for line in wrong:
        parts = []
        if line.billed > line.payable:
            if line.received is None:
                limit = f"{line.ordered:,f} were ordered"
            elif line.received == line.ordered:
                limit = f"{line.ordered:,f} were ordered and received"
            else:
                limit = f"{line.ordered:,f} were ordered and {line.received:,f} received"
            extra = line.billed - line.payable
            parts.append(f"the invoice bills {line.billed:,f} {goods(line)} but {limit}, {extra:,f} too many ({extra:,f} x {line.price:,.2f} = {money(extra * line.price)})")
        if line.price != line.agreed:
            parts.append(f"the invoice price is {line.price:,.2f} and the order price {line.agreed:,.2f}")
        said.append(f"{line.ref} ({line.item}) does not match: {' and '.join(parts)}")
    over = sum((line.over for line in lines), Decimal(0))
    due = sum((line.billed * line.price for line in lines), Decimal(0))
    adds = "" if total is None or abs(due - total) <= Decimal("0.01") else f" The lines add up to {money(due)}, not the stated {money(total)}."
    if not wrong:
        papers = "its order and receipt" if lines[0].received is not None else "its order"
        if adds:
            return False, abs(due - total), f"No, the total is wrong, although every line matches {papers}.{adds}"
        return True, over, f"Yes, every line matches {papers}: {money(due)} in all."
    fine = [line.ref for line in lines if line not in wrong]
    rest = f" {' and '.join(fine)} {'matches' if len(fine) == 1 else 'match'}." if fine else ""
    return False, over, f"{'; '.join(said)}.{rest} The supported invoice amount is {money(due - over)} instead of {money(due)}.{adds}"
