"""Stock questions whose groups cannot simply be added up: two flags that share units, a batch of returns that is inspected, and a count set beside postings that are
still open. Every figure needs a part in the sum, or nothing is worked out."""
import re
from dataclasses import dataclass, field
from decimal import Decimal

from teras.soalan import WORDS, number
from teras.stok import DAY_OF, SKU
from teras.tarikh import DATE

NUM = r"\d{1,3}(?:,\d{3})+|\d+"
FIGURE = re.compile(rf"(?<![\w.,-])({NUM})(?![\w%-]|[.,]\d)|\b({'|'.join(word for word, value in WORDS.items() if value > 1)})(?=\s+[a-z])", re.I)
TIME = re.compile(r"T?\b\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:\s?(?:Z|UTC|GMT))?|(?<=\d)T\d{2}:\d{2}(?::\d{2})?Z?")
CLAUSE = re.compile(r"[;?!\n()\[\]]|[.,](?=\s|$)|(?<=\d):\s|\s(?:and|with|but(?!\s+not\b)|while|whereas)\s", re.I)
BOTH = re.compile(r"\bboth\b|(?<!\bno )(?<!\bnot )(?<!\bwithout )\boverlap\w*|\bin\s+each\s+group\b"
                  r"|\balso\s+(?:on\s+hold|held|damaged|reserved|recalled|expired|flagged|allocated|awaiting)\b", re.I)
CLEAN, ORDERED = r"\b(?:unflagged|unmarked|clean|unaffected|other|remaining)\b", r"\b(?:orders?|reserved|promised|allocated|belong\w*|customers?)\b"
PROMISED = re.compile(rf"{CLEAN}[^.]*{ORDERED}|{ORDERED}[^.]*{CLEAN}", re.I)
OUT_OF = re.compile(rf"\b(?:(?:out\s+)?of|from)\s+(?:the\s+)?(?:{NUM})\s", re.I)
WHOLE = re.compile(r"\bout\s+of\b|\bon[- ]hand\b|\bcount(?:ed)?\b|\bin\s+(?:total|stock|all)\b|\bthere\s+are\b|\btotal\b|\bstore[sd]?\b", re.I)
FLAG = re.compile(r"\b(?:holds?|damaged?|await\w*|inspect\w*|reserv\w*|quarantin\w*|recall\w*|blocked|expired|allocat\w*|flag\w*|faulty|defective|committed)\b", re.I)
ASKS_BLOCKED = re.compile(r"\b(?:how\s+many|count\s+the)\b[^?.]*\b(?:blocked|blocks|held|holds?\s+back|keeps?\s+back|kept\s+back|flagged)\b", re.I)
OPENING = re.compile(r"\b(?:opening|started|starting|beginning)\b", re.I)
BACK = re.compile(r"\breturn(?:s|ed)?\b", re.I)
OUT = re.compile(r"\b(?:shipped|sold|dispatched|issued|picked)\b", re.I)
GOOD = re.compile(r"\b(?:re-?stock\w*|resal\w+|resell\w+|sellable|passed|undamaged|fit)\b", re.I)
BAD = re.compile(r"\b(?:damaged|quarantin\w*|scrap\w*|fail\w*|unsellable|unfit|rejected)\b", re.I)
IN = re.compile(r"\b(?:received|receipts?|inbound|deliver\w+)\b", re.I)
SYSTEM = re.compile(r"\b(?:system|wms|erp|book)\b", re.I)
COUNTED = re.compile(r"\bcount(?:ed)?\b", re.I)
OPEN = re.compile(r"\b(?:unposted|not\s+(?:yet\s+)?(?:posted|booked))\b", re.I)
LEAVES = re.compile(r"\b(?:issues?|pick\w*|shipments?|dispatch\w*|sales)\b", re.I)
PLACES = re.compile(r"\bboth\s+(?:of\s+)?(?:the\s+|our\s+)?(?:warehouses?|depots?|sites?|stores?|shops?|locations?|places?|cities"
                    r"|halls?|rooms?|bins?|shifts?|days?|sizes?|colou?rs?)\b", re.I)
SENTENCE = re.compile(r"[;?!\n]|\.(?=\s|$)")
MOST = 8   # a question with more figures is no question of this kind


@dataclass
class Sum:
    text: str
    quantity: Decimal | None   # what can be sold or picked; for a count: what was counted
    on_hand: Decimal | None
    more: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)


def plain(value):
    return f"{value:,.0f}"


def placed(text, parts):
    """{part: [figures]} with the first part of `parts` whose pattern fits the clause of a figure; None when one figure has no part or a clause holds two."""
    held, ends = {}, [0, *(m.end() for m in CLAUSE.finditer(text)), len(text)]
    figures = list(FIGURE.finditer(text))
    if not figures or len(figures) > MOST:
        return None
    for a, b in zip(ends, ends[1:], strict=False):
        here = [m for m in figures if a <= m.start() < b]
        if not here:
            continue
        name = next((name for name, pattern in parts if pattern.search(text[a:b])), None)
        if name is None or len(here) > 1:
            return None
        held.setdefault(name, []).append(Decimal(number(here[0][1] or here[0][2])))
    return held


def cleaned(question, code):
    for pattern in (DATE, TIME, SKU, DAY_OF, *([re.compile(re.escape(code), re.I)] if re.search(r"\d", code) else [])):
        question = pattern.sub(lambda m: " " * len(m[0]), question)
    return re.sub(rf"((?:{NUM})(?:\s+[a-z]+){{1,3}}):(?=\s)", r"\1;", question, flags=re.I)   # "300 boxes: 40 on hold" are two figures of two kinds


def thing(text):
    """What is counted: "trays" of "Out of 118 trays"; else units."""
    m = re.search(rf"\b(?:of|from)\s+(?:the\s+)?(?:{NUM})\s+([a-z]+s)\b", text, re.I)
    return m[1].lower() if m else "units"


def groups(text):
    """Two flags with units in both: the shared units are taken off once."""
    held = placed(text, (("both", BOTH), ("promised", PROMISED), ("whole", OUT_OF), ("flag", FLAG), ("whole", WHOLE)))
    if not held or {name: len(rows) for name, rows in held.items() if name != "promised"} != {"both": 1, "whole": 1, "flag": 2} or len(held.get("promised", [])) > 1:
        return None
    (whole,), (one, other), (both,), promised = held["whole"], held["flag"], held["both"], sum(held.get("promised", []), Decimal(0))
    blocked = one + other - both
    free = whole - blocked - promised
    if both > min(one, other) or free < 0:
        return None
    name = thing(text)
    less = f" − {plain(promised)} for the order" if promised else ""
    lead = f"{plain(blocked)} {name} are blocked and {plain(free)} are free" if ASKS_BLOCKED.search(text) else f"{plain(free)} {name} are free to pick"
    sums = f"{plain(one)} + {plain(other)} − {plain(both)} in both groups = {plain(blocked)} blocked; {plain(whole)} − {plain(blocked)}{less} = {plain(free)}"
    return Sum(f"{lead}: {sums}.", free, whole, {"blocked": blocked}, ["Units in both groups are counted once."])


def inspected(text):
    """Opening stock, what left, and a batch of returns of which only the good part goes back into stock."""
    held = placed(text, (("opening", OPENING), ("back", BACK), ("good", GOOD), ("bad", BAD), ("out", OUT), ("in", IN)))
    if not held or len(held.get("opening", [])) != 1 or len(held.get("back", [])) != 1 or any(len(held.get(name, [])) > 1 for name in ("good", "bad")):
        return None
    (opening,), (back,) = held["opening"], held["back"]
    good, bad = (held.get(name, [None])[0] for name in ("good", "bad"))
    if good is None and bad is None:
        return None
    good, bad = back - bad if good is None else good, back - good if bad is None else bad
    out, more = sum(held.get("out", []), Decimal(0)), sum(held.get("in", []), Decimal(0))
    left = opening - out + more + good
    if good + bad != back or min(good, bad, left) < 0:
        return None
    steps = plain(opening) + (f" − {plain(out)} shipped" if out else "") + (f" + {plain(more)} received" if more else "") + f" + {plain(good)} restocked"
    kept = f" The {plain(bad)} damaged ones stay out of it." if bad else ""
    return Sum(f"{plain(left)} units are sellable on hand: {steps} = {plain(left)}.{kept}", left, left, {"restocked": good, "damaged": bad})


def reconciled(text):
    """A count beside the system figure when some postings are still open and some units are scrap."""
    held = placed(text, (("open", OPEN), ("counted", COUNTED), ("system", SYSTEM), ("bad", BAD)))
    if not held or any(len(held.get(name, [])) != 1 for name in ("open", "counted", "system")) or len(held.get("bad", [])) > 1:
        return None
    clause = next(part for part in CLAUSE.split(text) if OPEN.search(part) and FIGURE.search(part))
    if bool(LEAVES.search(clause)) == bool(IN.search(clause)):
        return None
    (waiting,), (count,), (system,), bad = held["open"], held["counted"], held["system"], sum(held.get("bad", []), Decimal(0))
    gone = bool(LEAVES.search(clause))
    due = system - waiting if gone else system + waiting
    gap, sign, what = count - system, "−" if gone else "+", "picked but not yet posted" if gone else "received but not yet posted"
    lead = f"The count is {plain(abs(gap))} units {'below' if gap < 0 else 'above'} the system" if gap else "The count equals the system"
    sums = f"{plain(system)} {sign} {plain(waiting)} {what}"
    notes = []
    if count == due:
        rest = f"and all of it is explained: {sums} = {plain(count)}"
    elif bad and count == due - bad:
        rest = f"and all of it is explained: {sums} − {plain(bad)} scrap = {plain(count)}"
        notes = ["The scrap explains its part only if it was left out of the count."]
    else:
        what = "are missing" if count < due else "too many remain"
        rest = f"and {plain(abs(count - due))} units {what} without an explanation: {sums} = {plain(due)}, against {plain(count)} counted"
    left = Decimal(0) if "all of it" in rest else count - due
    return Sum(f"{lead} ({plain(count)} against {plain(system)}), {rest}.", count, count, {"variance": gap, "unexplained": left}, notes)


def unsettled(text):
    """What a question tells with a figure and the plain sum would overlook: units in two groups at once, or postings still open beside a count."""
    parts = [part for part in SENTENCE.split(text) if FIGURE.search(part)]
    if len(FLAG.findall(text)) > 1 and any(BOTH.search(PLACES.sub(" ", part)) for part in parts):
        return "how many units are in both groups"
    if COUNTED.search(text) and SYSTEM.search(text) and any(OPEN.search(part) for part in parts):
        return "which postings are still open"
    return ""


def read(question, code=""):
    """The Sum of a question of one of these kinds, or None."""
    text = cleaned(question, code)
    if BOTH.search(text):
        found = groups(text)
    elif OPEN.search(text):
        found = reconciled(text)
    else:
        return inspected(text) if OPENING.search(text) and BACK.search(text) else None
    if found is None and (what := unsettled(text)):
        return Sum(f"Cannot tell for certain: it was not understood {what}, so no quantity is given.", None, None)
    return found
