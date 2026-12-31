"""Read stock counts and movements from a text: each number takes the label of its own clause; a number without one is reported, not guessed."""

import re
from dataclasses import dataclass, field
from decimal import Decimal

from teras import stokpek
from teras.soalan import number
from teras.tarikh import DATE

NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
# Order matters: the first label that fits a clause wins.
LABELS = [
    (kind, re.compile(rf"\b(?:{words})\b", re.I))
    for kind, words in (
        ("lead_days", r"lead[- ]times?|to (?:deliver|arrive)|deliver(?:y|ies) takes?|(?:arrives?|delivers?) (?:in|within)|takes? \d+ \w+ to"),
        ("demand_day", r"(?:per|a|each|every) day|daily|/ ?day|average daily (?:usage|demand|sales)"),
        ("demand_week", r"(?:per|a|each|every) week|weekly"),
        ("demand_month", r"(?:per|a|each|every) month|monthly"),
        ("demand_year", r"(?:per|a|each|every) year|yearly|annual(?:ly)?"),
        ("safety", r"safety stock|buffer stock"),
        ("target", r"max(?:imum)?(?: stock| level)?|order[- ]up[- ]to(?: level)?|target(?: stock| level)?|par level|capacity"),
        ("reorder_point", r"re-?order(?: point| level| threshold| at| when)?|minimum(?: stock| level)?|min(?: stock| level)?|threshold|rop|replenish\w*(?: point| level)?"),
        ("incoming", r"on order|incoming|inbound|in[- ]transit|on the way|arriving|expected|due in|ordered from|open purchase orders?|on po|to be received"),
        ("counted", r"physical(?:ly)? count\w*|cycle count\w*|counted|count shows|stock[- ]?take|physical inventory|scan(?:ned)? count"
                    r"|(?:shelf|actual|manual|floor|hand|bin) count|count (?:is|was|gave|gives|came to|found)"),
        ("system", r"system(?: shows| says| count| record)?|computer|software|ledger|spreadsheet|wms(?: shows| says)?|erp(?: shows| says)?|book(?:ed)? stock"
                   r"|records? shows?|recorded"),
        ("shipped", r"thrown (?:away|out)|discarded|disposed of|orders? (?:of|for) [^.;,]{0,30}?(?:is|was|are|were|has been) (?:shipped|sent|dispatched|filled)"),
        ("damaged", r"on (?:\w+ )?hold|damaged|broken|spoil(?:ed|t)|faulty|cracked|unusable|defective|quarantined?|expired|unsellable|written off|scrapped|blocked"
                    r"|bent|torn|rusty|scratched|chipped|dented|leaking|rejected"),
        ("allocated", r"allocated|reserved|committed|earmarked|set aside|assigned to orders|open orders|back-?orders?|held for|picked for|promised|spoken for"),
        ("needed", r"order (?:for|of)|customer orders|wants?|asks? for|need(?:s|ed)?|require[sd]?|requested|fulfil+|ship an order|to ship"),
        ("shipped", r"(?:delivered|returned|sent back|went back) [^.;,]{0,40}?to (?:the |our |a )?(?:customers?|clients?|suppliers?|vendors?|manufacturers?)"),
        ("received", r"received|receipts?|arrived|deliver(?:ed|y|ies)|c[ao]me in|got(?= \d)|got in|took in|bought|purchase[ds]|put away|added|restocked|replenished"),
        ("returned", r"(?:got|took|taken|had) [^.;,]{0,20}?back|returned|returns?|took back|taken back|c[ao]me back|brought back|sent back"),
        ("shipped", r"shipped|shipments?|dispatched|picked|sold|issued|consumed|used|removed|transferred out|sent out|moved out"
                    r"|went out|gone out|go(?:es)? out|will leave|sent|lost|stolen|went missing|sales|broke|breakages?"),
        (
            "on_hand",
            r"on[- ]hand|in stock|in (?:the )?(?:warehouse|bin|inventory)|stock(?:ed)?(?: level)?|opening(?: stock| balance)?|started with|had|has|have|holds?|held"
            r"|keeps?|kept|stored|from(?= \d)|on (?:the |our )?(?:shelf|shelves|racks?)"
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
MONTH = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
DAY = (r"(?:day|week|month|quarter|year|shift|morning|(?:mon|tues|wednes|thurs|fri|satur|sun)day|january|february|march|april|may|june|july"
       r"|august|september|october|november|december)")
OPENED = re.compile(rf"\b(?:started|start|began|begin|opened|open)s?\s+(?:(?:off|on|the|this|last|our|first|second|third|fourth|new)\s+)*(?:{DAY}\s+)?(?:with"
    rf"|at)\b", re.I)  # "opened the week with"
DAY_OF = re.compile(   # "By 30 November", "November 2026": the figure counts no goods
    r"\b(?:\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?(?-i:MO)|(?-i:MO)\s+\d{1,2}(?:st|nd|rd|th)?|(?-i:MO)\s+(?:19|20)\d\d)\b(?!,?\d)".replace("MO", MONTH), re.I)
ORDERS = re.compile(rf"\b({NUM})\s+(?:customer\s+|sales\s+)?orders\s+of\s+({NUM})", re.I)  # "3 orders of 25 units" is one need of 75
SKU = re.compile(
    r"\b(?:SKU|[Ii]tem|[Pp]art|[Pp]roduct|[Aa]rticle)\s*(?:number|no\.?|code|#|:)?\s*[:#]?\s*((?=[\w./-]*\d)[A-Za-z0-9][\w./-]*[A-Za-z0-9])"
    r"|(?<![\w-])([A-Z]{2,}[A-Z0-9]*-[A-Z0-9][A-Z0-9-]*|[A-Z]{2,6}\d{2,8}|\d{3,}-[A-Z][A-Z0-9]*)(?![\w-])"
)
PLACE = re.compile(
    r"\b(?:(?:warehouse|bin|location|depot|DC|distribution cent(?:er|re)|aisle|rack|zone|store|shelf|branch|shop|site|hall)\s+(?:#\s?)?(?-i:[A-Z][\w-]*|\d[\w-]*))\b"
    r"|(?-i:\b(?:[A-Z][a-z]+\s+){1,2})(?:warehouse|depot|DC|distribution cent(?:er|re))\b",
    re.I,
)
OWN = re.compile(r"(?:(?:Our|The)\s+(?=[A-Z][a-z]+\s))?")   # "Our Rotterdam warehouse"
MORE_PLACES = r"(?:shelf|branch|shop|site|store ?room|hub|hall)"
HOLDER = re.compile(r"\b(?!(?:We|They|It|He|She|You|The|Our|This|That|There|Supplier|System|Stock|Inventory|Customer|Each|Today|Yesterday|Which|What|Who|How|Item|SKU)\b)"
                    r"([A-Z][a-z]{2,})\s+(?:still\s+|also\s+|now\s+)?(?:has|had|holds?|held|stores|keeps)\b(?!\s+(?:ordered|asked|reserved|requested|sent|received))")
TOWN_AFTER = re.compile(r"\b(?:has|had|holds?|held|stores|keeps)\s+\d[^.;?!]{0,40}?(?:\band|,)\s+([A-Z][a-z]{2,})\s+(?=\d)")
MOVED = re.compile(rf"\b(?:mov(?:ed?|ing)|transfer(?:red|ring)?|shift(?:ed)?|sent"
    rf"|shipped)\s+({NUM})\s+(?:[a-z-]+\s+){{0,3}}?from\s+([^.;?!,\d]{{2,40}}?)\s+to\s+([^.;?!,\d]{{2,30}})")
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
    unit: str = "units"
    aside: list = field(default_factory=list)  # figures that play no part in the stock
    margin: object = None  # the share a count may differ by, when the question names it


RECAP = re.compile(r"\s*(?:units?\s+)?(?:allocated|reserved|committed)\b[^:]*:\s*\d[\d,]*\s*(?:units?)?\s*", re.I)   # "Units allocated to open orders: 36"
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


LAST_WORD = re.compile(rf"\b(?:{HOUSE}|{MORE_PLACES}|bin|location|aisle|rack|zone|the|our)\b", re.I)
LOOSE = re.compile(rf"[\s\w]{{0,20}}?\b(?:{NUM})\s+{stokpek.LOOSE}\b", re.I)
TIME = re.compile(r"\s*-?\s*(?:hours?|days?|weeks?|months?|years?)\b", re.I)
MORE = re.compile(rf"\s*(?:(?:in|on)\s+[a-z]+\s+)?(?:another\s+|then\s+|a\s+further\s+)?(?:{NUM})(?:\s+(?:more\s+)?([a-z]+))??(?:\s+(?:on|in|from|at|last|this|yesterday"
    rf"|today|during|more)\b\D*)?\s*", re.I)
OTHER_END = re.compile(r"\b(to|from)\s+(?:the\s+|our\s+)?$")
FOR = re.compile(rf"\s*(?:{NUM})\s+(?:more\s+)?for\s+[a-z\s]+", re.I)
WAITING = re.compile(rf"\D{{0,60}}(?:{NUM})\s*")


def names_of(text, places):
    """Further mentions of the places: "Brno" after "Warehouse Brno", and towns that hold stock ("Riga holds ... and Oslo has ...")."""
    known = {" ".join(LAST_WORD.sub(" ", name).split()): name for _, _, name in places}
    towns = {m[1] for m in HOLDER.finditer(text)}
    if towns:   # "Turin has 640 tyres and Milan 410"
        towns |= {m[1] for m in TOWN_AFTER.finditer(text)}
    if len(towns) > 1 or towns and re.search(rf"\b{HOUSE}s\b", text, re.I) or towns and re.search(r"\b(?:in|at)\s+[A-Z][a-z]+\s+and\s+[A-Z][a-z]+", text):
        towns |= {town for m in re.finditer(r"\b(?:in|at)\s+([A-Z][a-z]{2,})(?:,\s*([A-Z][a-z]{2,}))?\s+and\s+([A-Z][a-z]{2,})", text) for town in m.groups() if town}
        known = {town: town for town in towns} | known
    known = {short: name for short, name in known.items() if re.fullmatch(r"[A-Z][a-z]{2,}(?: [A-Z][a-z]+)?", short)}
    if not known:
        return {}, []
    found = re.finditer(rf"\b(?:{'|'.join(map(re.escape, sorted(known, key=len, reverse=True)))})\b", text)
    return known, [(m.start(), m.end(), known[m.group()]) for m in found if not any(a <= m.start() < b for a, b, _ in places)]


def transfers(text, known, out):
    """The text without the moves between two known places, which are booked on both sides."""
    def booked(m):
        ends = [next((name for short, name in known.items() if re.search(rf"\b{re.escape(short)}\b", part)), None) for part in (m[2], m[3])]
        if None in ends or ends[0] == ends[1]:
            return m.group()
        _put(out, ends[0], "shipped", number(m[1]))
        _put(out, ends[1], "received", number(m[1]))
        return " " * len(m.group())
    return MOVED.sub(booked, text)


def read(text, code=""):
    """Everything the text states about the stock. `code` = the product number, when it is known: its digits are no count."""
    ready = stokpek.prepare(text)
    out, text = Read({}, unread=list(ready.doubts), unit=ready.unit, aside=ready.aside, margin=ready.margin), ready.text
    text = TWO_HOUSES.sub(lambda m: f"{m[2]}. Warehouse {m[3].title()}: {m[1]} on hand; Warehouse {m[5].title()}: {m[4]} on hand", text)
    if match := SKU.search(text):
        out.sku = match.group(1) or match.group(2)
    blank = list(re.sub(r"(?<=[A-Za-z])_(?=[A-Za-z])", " ", text))  # on_hand=18
    places = [(m.start() + lead, m.end(), tidy(m.group()[lead:])) for m in PLACE.finditer(text)
              if (lead := OWN.match(m.group()).end()) is not None and m.group()[lead:].split()[0].lower() not in ("the", "our", "is", "does", "which", "total")]
    known, more = names_of(text, places)
    places = sorted(places + more)
    blank = list(transfers("".join(blank), known, out))
    codes = [re.compile(re.escape(code), re.I)] if re.search(r"\d", code) else []
    for start, end in [m.span() for pattern in (SKU, DATE, DAY_OF, *codes) for m in pattern.finditer(text)] + [(a, b) for a, b, _ in places]:
        blank[start:end] = " " * (end - start)
    plain = "".join(blank)
    plain = OPENED.sub(lambda m: "opening".ljust(len(m.group())), plain)
    plain = ORDERS.sub(lambda m: f"; need {number(m.group(1)) * number(m.group(2))}".ljust(len(m.group())), plain)
    plain = CASES.sub(lambda m: str(number(m.group(1)) * number(m.group(2))).ljust(len(m.group())), plain)
    plain = re.sub(r"\b\d{1,2}:\d{2}\b", lambda m: " " * len(m.group()), plain)
    last_question = max((m.start() for m in re.finditer(r"(?:^|[.!\n])[^.!?\n]*\?", text)), default=None)
    current, previous = "", None
    last, waiting, reached, sides = None, [], 0, []  # the label of the figure before, and figures whose label may still come ("1,200 and 750 came in")
    for start, end in _spans(plain):
        for at, _, name in places:
            if start - 12 <= at < end and (at >= start or not plain[at:start].strip()):
                if (way := OTHER_END.search(text[max(0, at - 10):at])) and re.search(r"\d", plain[start:at]):
                    sides.append((name, "received" if way[1] == "to" else "shipped", start, end))  # "sent 25 to the Oslo store": the stock here is meant
                elif last_question is not None and at >= last_question and out.places:
                    out.asked = name
                else:
                    current = name
        added = "plus" in plain[reached:start].lower()
        if re.search(r"[.?!;\n]", plain[reached:start]):
            out.unread += waiting
            last, waiting = None, []
        reached = end
        clause, here = plain[start:end], any(start - 12 <= at < end for at, _, _ in places)
        numbers = list(re.finditer(rf"(?<![\w.,-])({NUM})(?![\w%]|[.,]\d)", clause))
        label = next((kind for kind, pattern in LABELS if pattern.search(clause)), None)
        if label != "lead_days":  # "expected in 3 days" counts no goods
            out.aside += [clause[m.start():].split(",")[0].strip()[:20] for m in numbers if TIME.match(clause, m.end())]
            numbers = [m for m in numbers if not TIME.match(clause, m.end())]
        if not numbers:
            if label and clause.strip():
                previous = label if clause.rstrip().endswith(":") else None
            continue
        if len(numbers) > 1:
            label = _nearest(clause, numbers, out, current) and None
            continue
        label = label or previous
        if label is None and here and re.fullmatch(rf"[\s:=-]*(?:{NUM})\s*(?:[a-z]+)?\s*", clause, re.I):
            label = "on_hand"  # "Warehouse A: 100"
        value = number(numbers[0].group(1))
        if label == "on_hand" and LOOSE.match(clause) and last == "on_hand" and "on_hand" in out.places.get(current, Stock()).figures:
            label = None   # "36 cases and 11 loose cans in stock": the loose ones are more of the same
        if label is None and (added or LOOSE.match(clause)) and "on_hand" in out.places.get(current, Stock()).figures:
            out.places[current].figures[last if last in ADDS else "on_hand"] += value  # "9 pallets plus 130 loose boxes"
        elif label is None and last == "needed" and FOR.fullmatch(clause):
            out.places[current].figures["needed"] += value  # "need 400 for Paris and 600 for Nice"
        elif label is None and last in ADDS and (tail := MORE.fullmatch(clause)) and (not tail[1] or text.lower().count(tail[1].lower()) > 1):
            _put(out, current, last, value)  # "sold 75 on Monday, 82 on Tuesday"
        elif label is None and WAITING.fullmatch(clause):
            waiting.append(value)
        elif label is None:
            out.unread.append(value)
        else:
            if label in ADDS and re.match(r"\s*\d", clause):
                for early in waiting:
                    _put(out, current, label, early)
            else:
                out.unread += waiting
            waiting, last = [], label
            if label == "allocated" and RECAP.fullmatch(clause) and out.places.get(current, Stock()).figures.get(label) == value:
                continue   # the same reservation told a second time, as a heading with its figure
            _put(out, current, label, _days(label, value, clause))
        previous = None
    out.unread += waiting
    for name, label, start, end in sides:  # the other side of a move, when its stock is given as well
        if name in out.places and (figure := re.search(rf"(?<![\w.,-])({NUM})", plain[start:end])):
            _put(out, name, label, number(figure[1]))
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
