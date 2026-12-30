"""An invoice whose lines, rates or counts are written out in the question: every line is worked out and the sum is set beside the ledger.

The reading is all or nothing. Each figure of the question must have a part (a line, a rate, a reference, a date, the ledger, a payment); with one figure left
over this module answers nothing and the general reading of teras/invois.py takes the question.
"""
import re
from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

from teras import patahbaris
from teras.soalan import WORDS, sentences
from teras.tarikh import DATE
from teras.tetapan import currencies

MONEY = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
CODE = r"(?:[$€£¥]|(?-i:[A-Z]{3})\s?)?\s?"
LINE = re.compile(rf"(?<![\w.,])(?P<n>{MONEY})\s*(?:x|×|\*)\s*(?P<item>[a-z][^;,|@:]{{0,60}}?)\s+(?:at|@)\s+{CODE}(?P<price>{MONEY})(?![\d,]*\d)(?:\s+(?:each|net"
                  rf"|per\s+unit))?", re.I)
RATE = re.compile(rf"{CODE}(?P<price>{MONEY})\s+(?:per|for\s+each|for\s+every)\s+(?P<item>(?:[a-z-]+\s+){{0,3}}?[a-z-]+)(?=\s+and\b|\s*[,;.]|\s+plus\b|$)", re.I)
COUNT = re.compile(rf"\b(?P<n>\d{{1,4}}|{'|'.join(sorted(WORDS, key=len, reverse=True))})(?=(?P<words>(?:\s+[a-z-]+){{1,4}}))", re.I)
FREE = re.compile(r"\b(?:free|fail\w*|cancel\w*|waived?|exclud\w*|void\w*|reject\w*|not\s+(?:billable|charged|chargeable)|no\s+charge)\b", re.I)
TAX = re.compile(r"(?P<rate>\d+(?:\.\d+)?)\s*%\s*(?P<name>vat|gst|sst|tax|sales\s+tax)\b|\b(?P<name2>vat|gst|sst|sales\s+tax|tax)\s+(?:at|of"
                 r"|is)\s+(?P<rate2>\d+(?:\.\d+)?)\s*%", re.I)
LESS = re.compile(r"(?P<rate>\d+(?:\.\d+)?)\s*%\s*(?:trade\s+|volume\s+)?discount\b|\bdiscount\s+(?:of|at)\s+(?P<rate2>\d+(?:\.\d+)?)\s*%", re.I)
INCLUDED = re.compile(r"\b(?:incl\w*|gross\s+(?:unit\s+)?prices?|already\s+contain\w*)\b", re.I)
OTHER_PAPERS = re.compile(r"\b(?<!no )(?<!no separate )(?:purchase\s+orders?|p\.?o\.?s?(?=\W)|goods\s+receipts?|grns?|credit\s+(?:note|memo)s?|debit\s+notes?"
                          r"|freight|shipping|"
                          r"withh\w+|retention|deposit|exchange\s+rate|statement|refund\w*)\b", re.I)
NO_ORDER = re.compile(r"\b(?:there\s+is\s+no|no|without(?:\s+a)?)\s+(?:purchase\s+order|p\.?o\.?)\b(?:\s+(?:or|and)\s+(?:goods\s+)?receipt\b)?", re.I)
LEDGER = re.compile(rf"\bledger\b[^.;\d]{{0,60}}?{CODE}(?P<sum>{MONEY})(?!\s*%)", re.I)
PAID = re.compile(rf"\b(?:payments?|paid)\b[^.;\d]{{0,40}}?{CODE}(?P<sum>{MONEY})(?!\s*%)", re.I)
MORE = re.compile(rf"\s*(?:on\s*)?(?:,|;|&|\band\b|\bthen\b)[\s,]*(?:and\s+|then\s+)?{CODE}(?P<sum>{MONEY})(?!\s*%)", re.I)
COUNTED = re.compile(r"\b(?:payments?|paid)\b[^.;\d$€£]{0,40}?(?<![\w.,])\d{1,4}\s+(?!(?:on|and|plus|by|in|to|against|for|then|as|is|was|were|with|from|at|via)\b)[a-z]+"
                     r"", re.I)
OPEN = re.compile(r"\b(?:balance|outstanding|owed|owing|remain\w*|still\s+open)\b", re.I)   # what is left after a payment, not the amount posted
TOTAL = re.compile(rf"\b(?:(?:invoice|grand|stated)\s+total|total\s+(?:due|amount|of\s+the\s+invoice)|amount\s+due)\b[^.;\d]{{0,25}}?{CODE}(?P<sum>{MONEY})(?!\s*%)", re.I)
REF = re.compile(r"\b(?:invoice|inv|bill|ledger|gl|account|receipt|po|order)\s*(?:no\.?|number|#)?\s*:?\s*#?((?=[\w/-]*\d)[A-Z][\w/]*(?:-[\w/]+)*|\d{3,}(?![.,]?\d))", re.I)
CODES = re.compile(r"\b(?=[\w-]*\d)[A-Z]+[\w]*(?:-[\w]+)*\b")
SWAPPED = "two digits changed places when the amount was posted"
CENT = Decimal("0.01")
HEADS = {"n": r"qty|quantity|units?|pcs|count", "price": r"(?:net\s+)?(?:unit\s+)?(?:price|rate|cost)(?:\s+each)?"
                                                         r"|price\s+per\s+unit", "item": r"items?|description|goods|product|service"}


class Row(NamedTuple):
    count: Decimal
    item: str
    price: Decimal

    @property
    def worth(self):
        return self.count * self.price


class Read(NamedTuple):
    rows: list
    tax: Decimal | None
    tax_name: str
    less: Decimal | None
    total: Decimal | None     # the invoice total that the question states
    ledger: Decimal | None
    paid: list
    code: str
    billed_by: str            # "lines" or "agreement"
    free: str                 # what the agreement says is not charged


def number(text):
    return Decimal(WORDS[text.lower()]) if text.lower() in WORDS else Decimal(text.replace(",", ""))


def cents(value):
    return value.quantize(CENT, ROUND_HALF_UP)


def singular(word):
    word = word.lower()
    if word.endswith("ies"):
        return word[:-3] + "y"
    if re.search(r"(?:x|ch|sh|ss)es$", word):
        return word[:-2]
    return word[:-1] if word.endswith("s") and not word.endswith("ss") else word


def currency(text):
    """The one currency of the question, "" when it names none, None when it names several."""
    known = currencies()["symbols"]
    found = {m for m in re.findall(r"\b[A-Z]{3}\b", text) if m in set(known.values())}
    found |= {code for sign, code in known.items() if len(sign) == 1 and not sign.isalpha() and sign in text}
    found |= set(re.findall(r"\bcurrency:?\s+([A-Z]{3})\b", text))
    return None if len(found) > 1 else next(iter(found), "")


def table(text):
    """(rows, text without the table) of a table with | whose header names a quantity and a price."""
    cells = patahbaris.rows(text)
    if len(cells) < 2:
        return [], text
    at = {key: next((i for i, cell in enumerate(cells[0]) if re.fullmatch(form, cell.strip(), re.I)), None) for key, form in HEADS.items()}
    if None in at.values():
        return [], text
    found = []
    for row in cells[1:]:
        price = re.sub(rf"^{CODE}", "", row[at["price"]].strip())
        if not re.fullmatch(MONEY, row[at["n"]].strip()) or not re.fullmatch(MONEY, price):
            return [], text
        found.append(Row(number(row[at["n"]].strip()), row[at["item"]].strip(), number(price)))
    first, last = text.index("|"), text.rindex("|")
    return found, text[:first] + " " + text[last + 1:]


def take(pattern, text, group="sum"):
    """(the amounts a pattern finds, the text without them)."""
    found = [m for m in pattern.finditer(text)]
    for m in reversed(found):
        text = text[:m.start(group)] + " " * len(m[group]) + text[m.end(group):]
    return [number(m[group]) for m in found], text


def payments(text):
    """Every amount of "payments posted: 1,000.00 and 1,521.13": the first one, then those that a comma or an "and" adds (the dates are gone already)."""
    found = []
    while m := PAID.search(text):
        found.append(number(m["sum"]))
        at = m.end("sum")
        while more := MORE.match(text, at):
            found.append(number(more["sum"]))
            at = more.end("sum")
        text = text[:m.start()] + " " * (at - m.start()) + text[at:]
    return found, text


def percent(pattern, text):
    found = [(Decimal(m["rate"] or m["rate2"]), m) for m in pattern.finditer(text)]
    return found, pattern.sub(" ", text)


def by_agreement(text):
    """(rows, what is free, text without them): prices "per box" and the one count that goes with each."""
    rates = [(m, singular(m["item"].split()[-1])) for m in RATE.finditer(text)]
    if not rates or len({head for _, head in rates}) != len(rates):
        return [], "", text
    rest = RATE.sub(lambda m: " " * len(m[0]), text)
    rows, free = [], []
    for start, end in sentences(rest):
        for m in re.finditer(r"[^,;]+", rest[start:end]):
            if FREE.search(m[0]) and COUNT.search(m[0]):
                free.append(" ".join(m[0].strip(" .").split()))
                rest = rest[:start + m.start()] + " " * len(m[0]) + rest[start + m.end():]
    for rate, head in rates:
        near = [(m, number(m["n"])) for m in COUNT.finditer(rest) if head in map(singular, m["words"].split())]
        if len({n for _, n in near}) != 1:
            return [], "", text
        rows.append(Row(near[0][1], next(word for word in near[0][0]["words"].split() if singular(word) == head).lower(), number(rate["price"])))
        for m, _ in near:
            rest = rest[:m.start("n")] + " " * len(m["n"]) + rest[m.end("n"):]
    return rows, "; ".join(free), rest


def read(question, params):
    """The invoice of the question, or None when a figure has no part in this reading."""
    code = currency(question)
    if code is None or INCLUDED.search(question):
        return None
    text = DATE.sub(" ", question)
    if PAID.search(text) and OPEN.search(text) or COUNTED.search(text):
        return None
    rows, text = table(text)
    named = [value for value in params.values() if value and not re.fullmatch(rf"{CODE}(?:{MONEY})", value.strip())]
    for ref in sorted({*named, *(m for m in REF.findall(text) if not re.fullmatch(rf"(?:{MONEY})", m) or len(m) > 2 and "." not in m)}, key=len, reverse=True):
        text = re.sub(rf"(?<![\w.,]){re.escape(ref)}(?![\w]|[.,]\d)", " ", text)
    lines = list(LINE.finditer(text))
    if lines and not rows:
        rows = [Row(number(m["n"]), " ".join(m["item"].split()), number(m["price"])) for m in lines]
        text = LINE.sub(" ", text)
    kind, free = "lines", ""
    if not rows:
        rows, free, text = by_agreement(text)
        kind = "agreement"
    if not rows:
        return None
    plain = NO_ORDER.sub(" ", text)
    if kind == "lines" and OTHER_PAPERS.search(plain):
        return None
    tax, text = percent(TAX, text)
    less, text = percent(LESS, text)
    if len({rate for rate, _ in tax}) > 1 or len({rate for rate, _ in less}) > 1:
        return None
    paid, text = payments(text)
    total, text = take(TOTAL, text)
    ledger, text = take(LEDGER, text)
    if kind == "agreement" and not total:
        total, text = take(re.compile(rf"(?:[$€£]\s?|\b(?-i:[A-Z]{{3}})\s)(?P<sum>{MONEY})(?!\s*%)"), text)
    if len(set(total)) > 1 or len(set(ledger)) > 1 or re.search(r"\d", CODES.sub(" ", text)):
        return None
    held = params.get("ledger", "").strip()
    if not ledger and re.fullmatch(rf"{CODE}(?:{MONEY})", held) and not held.isdigit():
        ledger = [number(re.sub(rf"^{CODE}", "", held))]
    if not ledger and not total:
        return None
    name = (tax[0][1]["name"] or tax[0][1]["name2"]) if tax else ""
    return Read(rows, tax[0][0] if tax else None, name.upper() if len(name) == 3 and name.lower() != "tax" else name.lower(), less[0][0] if less else None,
                total[0] if total else None, ledger[0] if ledger else None, paid, code, kind, free)


def worked(held):
    """(net, tax, total): the goods less the discount, the tax on them and both together. Rounded once, at the end."""
    net = sum((row.worth for row in held.rows), Decimal(0)) * (100 - (held.less or 0)) / 100
    tax = net * (held.tax or 0) / 100
    return net, tax, cents(net + tax)


def cause(held, gap):
    """What a difference equals, or "": the tax, the discount, one whole line, or some units of a line. `gap` = invoice - ledger."""
    net, tax, total = worked(held)
    up, less = 1 + (held.tax or Decimal(0)) / 100, 1 - (held.less or Decimal(0)) / 100
    size, short = abs(gap), gap > 0
    same = lambda value: abs(cents(value) - size) <= CENT  # noqa: E731
    if held.tax and same(tax):
        return f"the {held.tax_name}, which is {'missing from' if short else 'counted twice in'} the ledger"
    if held.less and not short and same(net / less * up - net * up):
        return "the discount, which the ledger leaves out"
    for row in held.rows if len(held.rows) > 1 else []:
        if same(row.worth * up * less):
            return f"the line for {row.item}, which is {'missing from' if short else 'counted twice in'} the ledger"
    for row in held.rows:
        many = size / (row.price * up * less)
        if row.price and many >= 1 and abs(many - round(many)) * row.price <= CENT and round(many) < row.count:
            return f"{round(many)} {'unit' if round(many) == 1 else 'units'} of {row.item} at {row.price:,.2f}{' with ' + held.tax_name if held.tax else ''}"
    ledger = total - gap
    if sorted(f"{ledger:.2f}") == sorted(f"{total:.2f}") and size * 100 % 9 == 0:
        return SWAPPED
    return ""
