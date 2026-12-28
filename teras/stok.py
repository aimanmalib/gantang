"""Read stock counts and movements from a text: each number takes the label of its own clause; a number without one is reported, not guessed."""

import re
from dataclasses import dataclass, field
from decimal import Decimal

from teras.soalan import number
from teras.tarikh import DATE

NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
# Order matters: the first label that fits a clause wins.
LABELS = [
    (kind, re.compile(rf"\b(?:{words})\b", re.I))
    for kind, words in (
        ("lead_days", r"lead[- ]times?"),
        ("demand_day", r"(?:per|a|each|every) day|daily|/ ?day|average daily (?:usage|demand|sales)"),
        ("demand_week", r"(?:per|a|each|every) week|weekly"),
        ("demand_month", r"(?:per|a|each|every) month|monthly"),
        ("demand_year", r"(?:per|a|each|every) year|yearly|annual(?:ly)?"),
        ("safety", r"safety stock|buffer stock"),
        ("target", r"max(?:imum)?(?: stock| level)?|order[- ]up[- ]to(?: level)?|target(?: stock| level)?|par level|capacity"),
        ("reorder_point", r"re-?order(?: point| level| threshold| at| when)?|minimum(?: stock| level)?|min(?: stock| level)?|threshold|rop|replenish\w*(?: point| level)?"),
        ("incoming", r"on order|incoming|inbound|in[- ]transit|on the way|arriving|expected|due in|ordered from|open purchase orders?|on po|to be received"),
        ("counted", r"physical(?:ly)? count\w*|cycle count\w*|counted|count shows|physical inventory|scan(?:ned)? count"),
        ("system", r"system(?: shows| says| count| record)?|wms(?: shows| says)?|erp(?: shows| says)?|book(?:ed)? stock|records? shows?|recorded"),
        ("damaged", r"damaged|defective|quarantined?|on hold|expired|unsellable|written off|scrapped|blocked"),
        ("allocated", r"allocated|reserved|committed|earmarked|set aside|assigned to orders|open orders|back-?orders?|held for"),
        ("needed", r"order (?:for|of)|customer (?:wants|needs|orders)|need(?:s|ed)?|require[sd]?|requested|fulfil+|ship an order|to ship"),
        ("received", r"received|receipts?|arrived|delivered|put away|added|restocked|replenished"),
        ("returned", r"returned|returns?|took back|taken back"),
        ("shipped", r"shipped|shipments?|dispatched|picked|sold|issued|consumed|used|removed|transferred out|sent out|moved out"),
        (
            "on_hand",
            r"on[- ]hand|in stock|in (?:the )?(?:warehouse|bin|inventory)|stock(?:ed)?(?: level)?|opening(?: stock| balance)?|started with|had|has|have|holds?"
            r"|contains?|there (?:are|were)|inventory|"
            r"quantity|qty|units? (?:at|in)|physical|available|balance",
        ),
    )
]
CASES = re.compile(
    rf"\b({NUM})\s+(?:full\s+)?(?:cases?|pallets?|cartons?|boxes|box|packs?|crates?|totes?)\s+(?:of|x|×|with|at|each (?:with|of|holding))\s+({NUM})(?:\s+(?:units?"
    rf"|pcs|pieces|each))*",
    re.I,
)
DAY = r"(?:day|week|month|quarter|year|shift|morning|(?:mon|tues|wednes|thurs|fri|satur|sun)day)"
OPENED = re.compile(rf"\b(?:started|start|began|begin|opened|open)s?\s+(?:(?:off|on|the|this|last)\s+)*(?:{DAY}\s+)?(?:with|at)\b", re.I)  # "opened the week with"
ORDERS = re.compile(rf"\b({NUM})\s+(?:customer\s+|sales\s+)?orders\s+of\s+({NUM})", re.I)  # "3 orders of 25 units" is one need of 75
SKU = re.compile(
    r"\b(?:SKU|item|part|product|article)\s*(?:number|no\.?|code|#|:)?\s*[:#]?\s*((?=[\w./-]*\d)[A-Za-z0-9][\w./-]*[A-Za-z0-9])|(?<![\w-])([A-Z]{2,}[A-Z0-9]*-[A-Z0-9][A-Z0-9-]*|[A-Z]{2,6}\d{2,8})(?![\w-])"
)
PLACE = re.compile(
    r"\b(?:(?:warehouse|bin|location|depot|DC|distribution cent(?:er|re)|aisle|rack|zone|store)\s+(?:#\s?)?(?-i:[A-Z][\w-]*|\d[\w-]*))\b"
    r"|(?-i:\b(?:[A-Z][a-z]+\s+){1,2})(?:warehouse|depot|DC|distribution cent(?:er|re))\b",
    re.I,
)
HOUSE = r"(?:warehouse|depot|DC|distribution cent(?:er|re)|store)"
TWO_HOUSES = re.compile(  # "40 units of X in the east warehouse and 25 in the west"
    rf"\b({NUM})\s+(?:units?\s+|pcs\s+|pieces\s+)?((?:of\s+)?(?:SKU\s+)?[\w-]{{0,20}}?)\s*\b(?:in|at)\s+(?:the\s+|our\s+)?([a-z]+)\s+{HOUSE}s?\s*,?\s+and\s+"
    rf"({NUM})\s+(?:units?\s+|pcs\s+|pieces\s+)?(?:in|at)\s+(?:the\s+|our\s+)?([a-z]+)\b(?:\s+{HOUSE})?", re.I
)
SPLIT = re.compile(r";|\n|[()]|,(?!\d{3}(?!\d))|[.?!](?=\s|$)|\b(?:and|but|with|while|less|minus|plus|of which|then|after|against|versus|vs|if)\b", re.I)


@dataclass
class Stock:
    figures: dict = field(default_factory=dict)  # label -> Decimal
    twice: list = field(default_factory=list)  # labels given more than once with different figures


@dataclass
class Read:
    places: dict  # warehouse name or "" -> Stock
    sku: str | None = None
    unread: list = field(default_factory=list)  # numbers without a label
    asked: str | None = None  # warehouse named in the question sentence
    as_of: object = None


ADDS = {"received", "returned", "shipped", "incoming", "allocated", "damaged"}


def _spans(text):
    at = 0
    for match in SPLIT.finditer(text):
        yield at, match.start()
        at = match.end()
    yield at, len(text)


PERIODS = {"demand_week": 7, "demand_month": 30, "demand_year": 365}


def tidy(place):
    return " ".join(place.split()) if place else place


def read(text, today_dates=()):
    """Everything the text states about the stock."""
    out = Read({})
    text = TWO_HOUSES.sub(lambda m: f"{m[2]}. Warehouse {m[3].title()}: {m[1]} on hand; Warehouse {m[5].title()}: {m[4]} on hand", text)
    if match := SKU.search(text):
        out.sku = match.group(1) or match.group(2)
    blank = list(re.sub(r"(?<=[A-Za-z])_(?=[A-Za-z])", " ", text))  # on_hand=18
    places = [(m.start(), m.end(), tidy(m.group())) for m in PLACE.finditer(text) if m.group().split()[0].lower() not in ("the", "our", "is", "does", "which", "total")]
    for start, end in [(m.start(), m.end()) for pattern in (SKU, DATE) for m in pattern.finditer(text)] + [(a, b) for a, b, _ in places]:
        blank[start:end] = " " * (end - start)
    plain = "".join(blank)
    plain = OPENED.sub(lambda m: "opening".ljust(len(m.group())), plain)
    plain = ORDERS.sub(lambda m: f"; need {number(m.group(1)) * number(m.group(2))}".ljust(len(m.group())), plain)
    plain = CASES.sub(lambda m: str(number(m.group(1)) * number(m.group(2))).ljust(len(m.group())), plain)
    plain = re.sub(r"\b\d{1,2}:\d{2}\b", lambda m: " " * len(m.group()), plain)
    last_question = max((m.start() for m in re.finditer(r"(?:^|[.!\n])[^.!?\n]*\?", text)), default=None)
    current, previous = "", None
    for start, end in _spans(plain):
        for at, _, name in places:
            if start - 12 <= at < end and (at >= start or not plain[at:start].strip()):
                if last_question is not None and at >= last_question and out.places:
                    out.asked = name
                else:
                    current = name
        clause, here = plain[start:end], any(start - 12 <= at < end for at, _, _ in places)
        numbers = list(re.finditer(rf"(?<![\w.,-])({NUM})(?![\w%]|[.,]\d)", clause))
        label = next((kind for kind, pattern in LABELS if pattern.search(clause)), None)
        if not numbers:
            if label and clause.strip():
                previous = label if clause.rstrip().endswith(":") else None
            continue
        if len(numbers) > 1:
            label = _nearest(clause, numbers, out, current) and None
            continue
        label = label or previous
        if label is None and here and re.fullmatch(rf"[\s:=-]*(?:{NUM})\s*(?:units?|pcs|pieces|items)?\s*", clause, re.I):
            label = "on_hand"  # "Warehouse A: 100"
        if label is None:
            out.unread.append(number(numbers[0].group(1)))
        else:
            _put(out, current, label, _days(label, number(numbers[0].group(1)), clause))
        previous = None
    return out


def _nearest(clause, numbers, out, place):
    """Several numbers in one clause ("120 on hand 30 allocated"): each takes the label between it and the next number, else the one before it."""
    for index, match in enumerate(numbers):
        after = clause[match.end() : numbers[index + 1].start() if index + 1 < len(numbers) else len(clause)]
        before = clause[numbers[index - 1].end() if index else 0 : match.start()]
        label = next((kind for part in (after, before) for kind, pattern in LABELS if pattern.search(part)), None)
        if label:
            _put(out, place, label, _days(label, number(match.group(1)), clause[match.start() :]))
        else:
            out.unread.append(number(match.group(1)))
    return True


def _days(label, value, clause):
    """A lead time in weeks or months, in days."""
    unit = re.search(r"\d\s*-?\s*(week|month)", clause, re.I) if label == "lead_days" else None
    return value * {"week": 7, "month": 30}[unit.group(1).lower()] if unit else value


def _put(out, place, label, value):
    stock = out.places.setdefault(place, Stock())
    if label in PERIODS:
        label, value = "demand_day", value / PERIODS[label]
    held = stock.figures.get(label)
    if held is None:
        stock.figures[label] = Decimal(value)
    elif label in ADDS:
        stock.figures[label] = held + value
    elif held != value:
        stock.twice.append(label)
