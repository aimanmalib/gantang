"""Bring the counts of a stock question to one unit before they are read: "14 pallets" with "a pallet holds 480 boxes" becomes 6,720 boxes, "3 dozen"
becomes 36, "750 ml" in the name of the goods is no count, and "2 deliveries of 300" are 600. What cannot be brought together is named as a doubt."""
import datetime as dt
import re
from dataclasses import dataclass, field
from decimal import Decimal

from teras.soalan import WORDS, number, sentences
from teras.tarikh import DATE

NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
N = rf"(?<![\w.,-])(?:{NUM})(?![\w%]|[.,]\d)"
BOX = (r"(?:(?:case|pallet|carton|pack|crate|tote|bag|sack|tray|bundle|roll|reel|drum|barrel|skid|packet|sleeve|bale|keg)s?|box(?:es)?)")
EXTRA = r"(?:(?:full|whole|more|further|mixed|sealed|closed|unopened|complete)\s+)"
LOOSE = r"(?:loose|single|individual|odd|separate|unpacked)"
WORD = "|".join(word for word, value in WORDS.items() if value > 1)
EVENT = r"(?:deliver(?:y|ies)|shipments?|batch(?:es)?|loads?|consignments?|transfers?)"
HOUSES = r"(?:warehouses|depots|stores|shops|sites|locations|bins|shelves|branches|halls)"
VERB = r"(?:sold|sell|shipped|dispatched|received|returned|bought|sent|used|picked|damaged|reserved|have|had|hold|need)"
SPELLED = re.compile(rf"\b({VERB}\s+)?({WORD})(?=\s+(?:{EXTRA}|{LOOSE}\s+)*({BOX}|{EVENT}|dozen|hundred|thousand|units?|pieces?|pcs|{HOUSES})\b|\s+[a-z])", re.I)
SCALED = re.compile(rf"({N})\s+(?:more\s+|full\s+)?(dozens?|hundred|thousand)\b(?:\s+more\b)?|(?<![\w.,-])({NUM})\s?k\b", re.I)
A_DOZEN = re.compile(r"\b(half\s+a|a)\s+dozen\b", re.I)
MEASURE = (r"(?:ml|cl|l|lit(?:er|re)s?|g|gr|grams?|kg|kilos?|mg|mm|cm|m|met(?:er|re)s?|inch(?:es)?|ft|feet|oz|ounces?|lbs?|pounds?|gal|gallons?|w|watts?|v|volts?|gb|tb"
           r"|mah|gsm|ply)")
SIZE = re.compile(rf"(?<![\w.,-])(?:(?:{NUM})\s*[x×]\s*)?({NUM})\s*-?\s*({MEASURE})\b(?!\s*(?:of|in\s+stock|on\s+hand|left|available)\b)", re.I)
STOCKED = re.compile(rf"\b(?:{VERB}|holds|has|stock\s+(?:is|was))\s+(?:about\s+|another\s+)?$", re.I)
EVENTS = re.compile(rf"({N})\s+((?:[a-z]+\s+)?{EVENT})\s+(?:of|with|at)\s+({N})(\s*(?:,|and\b|&)\s*(?:and\s+)?\d)?", re.I)
PLACES_EACH = re.compile(rf"\b(\d{{1,2}})\s+(?:[a-z]+\s+)?{HOUSES}\s+(?:(?:that|which)\s+)?(?:each\s+)?(?:with|holding|hold|have)\s+({N})([^.;?!\d]{{0,30}}?\beach\b)?", re.I)
PLACES = re.compile(rf"\b\d{{1,2}}(?=\s+(?:[a-z]+\s+)?{HOUSES}\b)", re.I)
DAYS_BETWEEN = re.compile(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s*(?:and|to|until|-|–)\s*(?={DATE.pattern})")
THING = r"((?:[a-z][a-z-]*\s+){0,2}?[a-z][a-z-]*)"
HOLDS = [   # (pattern, group of the container, of the figure, of what is inside)
    (re.compile(rf"\b(?:an?|one|1|each|every|per|the)\s+(?:(?:full|standard|whole)\s+)*({BOX})\s+(?:holds?|contains?|has|is|carries|carry|takes|fits|equals|=|comes\s+with)"
                rf"\s+({N})(?:\s+([a-z]+))?(?:\s+each\b)?", re.I), 1, 2, 3),
    (re.compile(rf"({N})\s+{THING}\s+(?:per|to\s+(?:an?|the|each|every)|(?:in|on)\s+(?:an?|each|every|one)|an?|each)\s+(?:(?:full|standard"
        rf"|whole)\s+)*({BOX})\b", re.I), 3, 1, 2),
    (re.compile(rf"({N})(?:\s*/\s*|\s+(?:per|to\s+(?:an?|the|each))\s+)()({BOX})\b", re.I), 3, 1, 2),
    (re.compile(rf"\b({BOX})\s+(?:size|pack|quantity|qty)\s*(?:of|is|:)?\s*({N})()", re.I), 1, 2, 3),
    (re.compile(rf"(?<!\d )(?<!\d full )\b({BOX})\s+(?:hold|contain|carry|have|of)\s+({N})(?:\s+([a-z]+))?\s+each\b", re.I), 1, 2, 3)]
INLINE = re.compile(rf"({N})(\s+{EXTRA}*)({BOX})\s+(?:of|x|×|with|at|holding|containing|each\s+(?:with|of"
    rf"|holding))\s+({N})(?:\s+(?!(?:{MEASURE})\b)([a-z]+))?(?:\s+each\b)?", re.I)
EACH = re.compile(rf"(?:,\s*)?\b(?:with|holding|containing|at|of)\s+({N})(?:\s+([a-z]+))?\s+(?:each|apiece)\b", re.I)
EACH_WITH = re.compile(rf"(?:,\s*)?\beach\s+(?:with|holding|containing|of)\s+({N})(?:\s+([a-z]+))?", re.I)
OF_WHICH = re.compile(rf"({N})\s+of\s+(?:which|them|those|these)\b", re.I)
COUNTED = re.compile(rf"({N})(\s+(?:{EXTRA}|{LOOSE}\s+)*)({BOX})\b", re.I)
JOINS = r"(?:of|per|an?|the|each|every|in|on|to|from|for|with|by|at|and|or|x|is|are|was|were|has|have|had)"
DESCRIBED_BOX = re.compile(rf"({N})\s+((?:(?!{JOINS}\b)[a-z-]+\s+){{1,2}}?)({BOX})\b", re.I)   # "3 blue boxes" are boxes, not single units
PART_FULL = re.compile(r"\b(?:open(?:ed)?|part(?:ly|ial|ially)?|started|incomplete)\b", re.I)
ONE = re.compile(rf"\b({VERB}|got|and|plus|another)\s+(?:an?|one)\s+((?:{EXTRA})*{BOX})\b", re.I)
WANTED = re.compile(rf"\bhow\s+(?:many|much)\s+(?:{EXTRA}|{LOOSE}\s+|spare\s+|usable\s+|total\s+)*([a-z]+)|\bin\s+({BOX})\s*(?:\?|$|in\s+total|altogether)", re.I)
RECENT = re.compile(rf"\b(?:sold|used|shipped|consumed|sell|use)\s+({N})\s+(?:[a-z-]+\s+){{0,3}}?(?:in|over|during)\s+(?:the\s+)?(?:last|past"
    rf"|previous)\s+(?:({N})\s+)?(day|week|month)s?\b", re.I)
NO_GOODS = re.compile(r"(?:hour|day|week|month|year|more|of|can|is|are|do|will|should|would|and)s?", re.I)
SPEED = re.compile(r"\b(?:how\s+long|how\s+many\s+(?:days|weeks)|days\s+of|cover|re-?order|run\s+out)\b", re.I)
SHARE = re.compile(rf"(?<![\w.,-])({NUM})\s*(?:%|percent\b)", re.I)
MARGIN = re.compile(r"\b(?:more\s+than|less\s+than|within|over|under|above|below|exceed\w*|tolerance(?:\s+(?:of|is))?|allow\w*|up\s+to|than)\s+(?:an?\s+|the\s+"
    r"|our\s+)?$", re.I)
MARGIN_AFTER = re.compile(r"\s*(?:tolerance|limit|threshold|margin|allowed)\b", re.I)
IS_COUNT = re.compile(r"\b(?:damaged|thrown|broken|reserved|allocated|sold|shipped|returned|defective|spoiled|lost|received)\b", re.I)


@dataclass
class Ready:
    text: str
    unit: str = "units"                          # what the counts are in
    doubts: list = field(default_factory=list)   # what the stock figure would depend on and was not understood
    aside: list = field(default_factory=list)    # figures that play no part in it
    margin: Decimal | None = None                # the share a count may differ by, when the question names one


MOST = 20   # statements of what a container holds that are looked at


def singular(word):
    word = word.lower()
    return "box" if word.startswith("box") else word.removesuffix("s")


def plural(word):
    return word if word.endswith("s") else word + ("es" if word.endswith(("x", "ch", "sh")) else "s")


def shown(value):
    """The figure as text that `number` reads back."""
    return f"{value.normalize():f}" if value == value.to_integral_value() else f"{value:.4f}".rstrip("0").rstrip(".")


def sizes(text, asked):
    """The text without the size in the name of the goods ("olive oil 750 ml", "5 litre cans"), unless the stock itself is counted in that measure."""
    found = list(SIZE.finditer(text))
    if not found or len({(m[1], m[2].lower()) for m in found}) > 1 or asked and re.fullmatch(MEASURE, asked, re.I):
        return text
    if any(STOCKED.search(text[max(0, m.start() - 30):m.start()]) for m in found) or len(re.findall(N, SIZE.sub(" ", text))) < 1:
        return text
    return SIZE.sub(" ", text)


def factors(text, doubts):
    """(text without the statements of what a container holds, {container: (how many, of what)})."""
    held = {}

    def put(box, figure, inside):
        box, inside = singular(box), (inside or "").split()[-1:] or ["unit"]
        pair = (number(figure), "unit" if inside[0].lower() in ("each", "pcs", "piece", "pieces", "is", "and") else singular(inside[0]))
        if held.setdefault(box, pair)[0] != pair[0]:
            doubts.append(f"what a {box} holds ({shown(held[box][0])} or {shown(pair[0])})")
    inline = {}
    for m in INLINE.finditer(text):
        inline.setdefault(singular(m[3]), set()).add(number(m[4]))

    def one_size(m):
        if len(inline[singular(m[3])]) > 1:   # "3 cases of 12 and 4 cases of 24": each is multiplied where it stands
            return f"{shown(number(m[1]) * number(m[4]))} {m[5] or 'units'}"
        put(m[3], m[4], m[5])
        return f"{m[1]}{m[2]}{m[3]}"
    text = INLINE.sub(one_size, text)
    for pattern, box, figure, inside in HOLDS:
        def taken(m, box=box, figure=figure, inside=inside):
            if singular(m[box]) == singular((m[inside] or "unit").split()[-1]):
                return m.group()
            put(m[box], m[figure], m[inside])
            return " "
        text = pattern.sub(taken, text)
    for m in sorted([*EACH.finditer(text), *EACH_WITH.finditer(text)], key=lambda m: -m.start())[:MOST]:
        if before := list(COUNTED.finditer(text[:m.start()])):
            put(before[-1][3], m[1], m[2])
            text = f"{text[:m.start()]} {text[m.end():]}"
    return text, held


def size_of(box, held):
    """Smallest units in one container, through a container inside it."""
    size, seen = Decimal(1), set()
    while box in held and box not in seen:
        seen.add(box)
        size, box = size * held[box][0], held[box][1]
    return size, box


def one_unit(text, asked, doubts):
    """(the text with every container count in one unit, the name of that unit)."""
    text, held = factors(text, doubts)
    text = ONE.sub(r"\1 1 \2", text)

    def described(m):
        if singular(m[3]) not in held or COUNTED.fullmatch(m[0]):
            return m[0]
        if PART_FULL.search(m[2]):
            doubts.append(f"how much the {m[2].strip()} {singular(m[3])} holds")
        return f"{m[1]} {m[3]}"
    text = DESCRIBED_BOX.sub(described, text)
    want = singular(asked) if asked else None
    whole = size_of(want, held)[0] if want in held else Decimal(1)
    counted = {singular(m[3]) for m in COUNTED.finditer(text)}
    if held:
        inner = {size_of(box, held)[1] for box in held}
        if whole > 1:   # asked in pallets: loose boxes are parts of a pallet
            names = "|".join(re.escape(plural(name)) for name in sorted(inner))
            text = re.sub(rf"({N})((?:\s+{LOOSE})?\s+(?:{names}))\b", lambda m: f"{shown(number(m[1]) / whole)}{m[2]}", text, flags=re.I)
            known = re.compile(rf"\s+(?:(?:{EXTRA}|{LOOSE}\s+))*(?:{names}|{BOX})\b|\s*-?\s*(?:hours?|days?|weeks?|months?)\b", re.I)
            dated = [m.span() for m in DATE.finditer(text)]
            bare = [m.group() for m in re.finditer(N, text) if not known.match(text, m.end()) and not any(a <= m.start() < b for a, b in dated)]
            if bare:
                doubts.append(f"whether {bare[0]} counts {plural(want)} or {plural(sorted(inner)[0])}")
        text = COUNTED.sub(lambda m: f"{shown(number(m[1]) * size_of(singular(m[3]), held)[0] / whole)}{m[2]}{m[3]}" if singular(m[3]) in held else m.group(), text)
        counted = {size_of(box, held)[1] if box in held else box for box in counted}
        name = plural(want if whole > 1 else sorted(inner)[0])
    else:
        name = "units"
    others = counted - ({size_of(want, held)[1], want} if want else set())
    if others and (len(counted) > 1 or want and (want in ("unit", "piece", "item") or re.search(rf"\d\s+(?:{LOOSE}\s+)?{re.escape(want)}s?\b", text, re.I))):
        doubts.append(f"how much a {sorted(others)[0]} holds, which is not given")
    return text, name


PART_OF = re.compile(rf"(?:(?<![\w.,-])({NUM})\s*(?:%|percent)|\b(half|a\s+third|a\s+quarter))\s+(?=of\s+(?:them|these|those|it|the|our|all)\b)", re.I)
WASTED = re.compile(r"\bdamaged\b[^.;?!\d]{0,30}?\band\s+(?:were\s+|was\s+)?(?=thrown|discarded|disposed|destroyed)", re.I)


def parts(text):
    """"15% of them were damaged" as a figure, when one count alone stands before it; with more counts it stays a share, which is a doubt."""
    dated = [m.span() for m in DATE.finditer(text)]
    counts = [m for m in re.finditer(N, text) if not any(a <= m.start() < b for a, b in dated)][:2] if PART_OF.search(text) else []

    def figure(m):
        before = [one.group() for one in counts if one.start() < m.start()]
        clause = re.split(r"[.;?!,](?:\s|$)", text[m.end():m.end() + 60])[0]
        share = number(m[1]) / 100 if m[1] else Decimal(1) / {"half": 2, "a third": 3, "a quarter": 4}[" ".join(m[2].lower().split())]
        if not IS_COUNT.search(clause):
            return m.group()
        value = share * number(before[0]) if len(before) == 1 else None
        return f"{shown(value)} " if value is not None and value == value.to_integral_value() else f"{shown(share * 100)}% "
    return WASTED.sub("", PART_OF.sub(figure, text))


def shares(text, ready):
    """Percentages: a margin for a count is kept, a share of the stock is a doubt, anything else is set aside."""
    for m in SHARE.finditer(text):
        clause = re.split(r"[.;?!,](?:\s|$)", text[m.end():m.end() + 60])[0]
        if MARGIN.search(text[max(0, m.start() - 40):m.start()]) or MARGIN_AFTER.match(text, m.end()):
            ready.margin = number(m[1])
        elif IS_COUNT.search(clause) or IS_COUNT.search(re.split(r"[.;?!,]\s", text[max(0, m.start() - 40):m.start()])[-1]):
            ready.doubts.append(f"the share {m.group()}")
        else:
            ready.aside.append(m.group())


def spelled(text):
    """Counts written in words, dozens and thousands in figures."""
    def figure(m):
        return f"{m[1] or ''}{WORDS[m[2].lower()]}" if m[1] or m[3] else m.group()
    text = A_DOZEN.sub(lambda m: "12" if m[1].lower() == "a" else "6", SPELLED.sub(figure, text))
    return SCALED.sub(lambda m: shown(number(m[1]) * {"d": 12, "h": 100, "t": 1000}[m[2][0].lower()]) if m[1] else shown(number(m[3]) * 1000), text)


def grouped(m):
    """"2 deliveries of 300" are 600; in "2 deliveries of 300 and 200" the 2 only counts the list."""
    return f"{m[2]} of {m[3]}{m[4]}" if m[4] else f"{m[2]} of {shown(number(m[1]) * number(m[3]))}"


MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
A_MONTH = rf"((?:{'|'.join(MONTHS)})[a-z]*)"
A_DAY = re.compile(rf"\b(?:(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{A_MONTH}|{A_MONTH}\s+(\d{{1,2}})(?:st|nd|rd|th)?)\b(?:,?\s+((?:19|20)\d\d))?", re.I)
AS_OF = re.compile(r"\b(?:at|by|on|of|as\s+of|until|after)\s+(?:the\s+)?(?:(?:end|close|evening|morning|start)\s+(?:of\s+)?)?(?:business\s+on\s+)?$", re.I)
CLAUSE = re.compile(r"[;,](?!\d{3})|[.?!](?=\s|$)|\band\b|\bthen\b", re.I)
MOVES = re.compile(rf"\b(?:{VERB}|shipping|receiving|deliver\w*|arriv\w*|took|take|issued?|came|went|return\w*|dispatch\w*|writ\w+)\b", re.I)


def day_of(m, year):
    """The day a match of A_DAY names, with `year` when it names none; None when there is no such day."""
    try:
        return dt.date(int(m[5] or year), MONTHS.index((m[2] or m[3])[:3].lower()) + 1, int(m[1] or m[4]))
    except ValueError:
        return None


def until(text, today):
    """(text without the movements after the day the question asks about, that day or None, those movements). "How many were there at the end of
    10 December?" leaves out what was shipped on the 15th."""
    parts = [text[a:b] for a, b in sentences(text)]
    asked = [m for part in parts if part.rstrip().endswith("?") for m in A_DAY.finditer(part) if AS_OF.search(part[:m.start()])]
    named = next((m[5] for m in A_DAY.finditer(text) if m[5]), today.year)
    if len(asked) != 1 or not (day := day_of(asked[0], named)):
        return text, None, []
    out, late = [], []
    for part in parts:
        at, carried = 0, False
        for end in [*(m.end() for m in CLAUSE.finditer(part)), len(part)]:
            clause, at = part[at:end], end
            found = A_DAY.search(clause)
            after = bool(found and (when := day_of(found, named)) and when > day)
            if found:   # "On 15 December we shipped 620 and received 40": the day holds for both
                carried = after and not re.search(r"\d", clause[:found.start()])
            if (after or carried and not found) and MOVES.search(clause) and re.search(r"\d", A_DAY.sub(" ", clause)):
                late.append(clause.strip(" ,.;").removesuffix(" and"))
                clause = " " * (len(clause) - 1) + (clause[-1] if clause[-1] in ".;" else " ")
            out.append(clause)
    return "".join(out), day, late


OF_THE = re.compile(rf"\b({N}|{WORD}|one)\s+of\s+(?:the|these|those|our|its|your)\s+(?=(?:[a-z-]+\s+)?{BOX}\b)", re.I)   # "3 of the cartons are damaged"
VERBS = (r"(?:are|is|were|was|do|does|did|can|could|will|would|should|must|have|has|had|remain|left|on|in|at|of|for|to|still|now|we|i|per|after|available|need|"
         r"stay|may|might|shall|from|and|or|then|there)")
GOODS = re.compile(rf"\bhow\s+many\s+((?!(?:{EXTRA}|{LOOSE}\s|more\s|spare\s|usable\s|total\s))[a-z-]+)\s+({BOX})\b", re.I)


DESCRIBED = re.compile(rf"\b(?:{N})\s+((?!(?:{EXTRA}|{LOOSE}\s|{BOX}\s|(?:of|and|x)\s|spare\s|usable\s))[a-z-]+)\s+{BOX}\s+(?:of|holding|containing|with|x)\s+(?:{N})", re.I)


def goods_named_as_boxes(text):
    """(text, name) with "folding crates" counted as goods, unless the text says what such a crate holds: "40 storage boxes of 12 mugs" are boxes."""
    found, described = GOODS.search(text), {m[1] for m in DESCRIBED.finditer(text)}
    if described or found and factors(text, [])[1]:
        for word in described | ({found[1]} if found else set()):
            text = re.sub(rf"\b{re.escape(word)}\s+(?={BOX}\b)", "", text, flags=re.I)
        return text, None
    if not found:
        return text, None
    return re.sub(rf"\b{re.escape(singular(found[2]))}(?:e?s)?\b", "units", text, flags=re.I), f"{found[1]} {plural(found[2])}".lower()


KEPT_BACK = (r"(?:reserved|allocated|committed|earmarked|promised|damaged|broken|spoil(?:ed|t)|faulty|cracked|unusable|defective|quarantined|expired|blocked|set\s+aside"
             r"|bent|torn|rusty|scratched|chipped|dented|leaking|rejected"
             r"|spoken\s+for|held\s+(?:back|for)|on\s+hold)")
GONE = r"(?:sold|shipped|dispatched|sent\s+out|picked|used|lost|stolen|missing|returned|thrown\s+(?:away|out)|discarded|scrapped)"
BEEN = r"(?:(?:are|were|is|was|went|(?:has|have|had)(?:\s+already)?\s+been)\s+(?:(?:already|now|also|currently)\s+)*)"
APART = rf"(?:{BEEN}(?:{KEPT_BACK}|{GONE})|{KEPT_BACK})\b(?!\s+(?:\d|(?:{WORD}|one|an?)\b))"   # not "two clients reserved 40"
BESIDE = r"(?!(?:of|are|were|is|was|has|have|had|went)\b)[a-z-]+\s+"
ONE_BACK = re.compile(   # "One closed box is reserved", "one valve is damaged"
    rf"\b(?:(?:one|an?|another|a\s+single)\s+(?=(?:[a-z-]+\s+){{0,2}}?{BOX}\s+{APART})|(?:one|a\s+single)\s+(?=(?:{BESIDE}){{1,3}}?{BEEN}(?:{KEPT_BACK}|{GONE})\b))", re.I)
SPELLED_BACK = re.compile(   # "two valves are reserved", "reserved: one box"
    rf"\b({WORD}|one)(?=\s+(?:{BESIDE}){{1,3}}?{APART})|(?<=:\s)({WORD}|one)\b(?=\s+[a-z])", re.I)
PLAIN_ONE = r"(?!(?:few|lot|couple|number|third|half|quarter|dozen|hundred|thousand)\b)"
OF_GOODS = re.compile(   # "a lamp is broken", "one bracket was bent", "six tiles chipped"; what is not understood of it is a doubt later
    rf"(?<!per )(?<!in )\b(?:(an?|another)\s+{PLAIN_ONE}((?:{BESIDE}){{0,2}}?([a-z-]+)\s+)(?={BEEN}(?!not\b)[a-z])|(one|{WORD})\s+((?:{BESIDE}){{0,2}}?([a-z-]+))\b"
    rf"(?!\s+(?:is|are|was|were|has|have)\s+(?:not|never)\b)(?=[^.?!]*(?:[.!]|$)))", re.I)
MOVED_END = re.compile(   # "received 30 and sold two"
    rf"\b({VERB}|delivered|scrapped|lost|added|removed|broke"
    rf"|(?:got|gave|brought|sent|took|put|threw)\s+(?:back|away|out))\s+({WORD}|one)\b(?=\s*(?:[.,;!?]|$)"
    r"|\s+(?:and|but|more|yesterday|today|on|to|from|this|last|so)\b)", re.I)
HALF_BOX = re.compile(rf"\bhalf\s+(?:an?\s+)?(?:(?:full|empty|open)\s+)?{BOX}\b|\b{BOX}\s+(?:is\s+|was\s+)?half[\s-]+(?:used|full|empty)\b", re.I)
BARE = re.compile(rf"\b({WORD}|one)(?=\s+(?:{KEPT_BACK}|on\s+order|in\s+transit|incoming)\b)", re.I)   # "four allocated"
BEFORE_NOUN = re.compile(rf"\b({N}|{WORD}|one)\s+({KEPT_BACK})\s+((?!(?:and|or|by|for|in|on|at|to|from)\b)[a-z]+)\b", re.I)   # "2 damaged boxes"
VAGUE = re.compile(rf"\b(?:{WORD}|one|some|several|few|couple|many|most|part|half|both|rest|remainder|others?|last"
                   rf"|(?:an?|another)\s+(?:[a-z-]+\s+){{0,2}}?(?:{BOX}|unit|piece))\b"
                   rf"[^\d]{{0,60}}?\b(?:{KEPT_BACK}|{BEEN}{GONE})\b", re.I)
SETTLED = re.compile(r"\b(?:not|never|no\s+longer|none|how\s+(?:many|much)|what|which)\b|n['’]t\b", re.I)


def kept_back(text):
    """Goods that are kept back, counted in figures and with the noun first: "two damaged boxes" becomes "2 boxes damaged"."""
    def figure(word):
        return str(WORDS.get(word.lower(), "1" if word.lower() in ("a", "an", "another") else word))
    goods = {singular(m[1]) for m in re.finditer(rf"{N}\s+(?:[a-z-]+\s+){{0,2}}?([a-z-]+)\b", text, re.I)}   # what the text counts in figures
    text = OF_GOODS.sub(lambda m: f"{figure(m[1] or m[4])} {m[2] or m[5]}" if singular(m[3] or m[6]) in goods else m[0], text)
    text = MOVED_END.sub(lambda m: f"{m[1]} {figure(m[2])}", text)
    text = BEFORE_NOUN.sub(lambda m: f"{figure(m[1])} {m[3]} {m[2]}", ONE_BACK.sub("1 ", text))
    text = SPELLED_BACK.sub(lambda m: figure(m[1] or m[2]), text)
    return text if re.search(rf"\b{BOX}\b", text, re.I) else BARE.sub(lambda m: figure(m[1]), text)   # with boxes about, "one damaged" can be either


def uncounted(text):
    """The statement that some goods are kept back without a figure ("some are reserved"), or None: the free stock then depends on it."""
    for clause in re.split(r"[;!?]|[,.](?!\d)|\b(?:and|but)\b", text):
        if (m := VAGUE.search(clause)) and not re.search(r"\d", clause) and not SETTLED.search(clause):
            return " ".join(m[0].split())
    return None


PER_ONE = r"(?:unit|item|piece|one|pc)"
COST = re.compile(rf"(?:\b(?:(?:unit|average|standard|purchase)\s+)?(?:cost|price|value|worth|valued)\b(?:\s+(?:per|of|a|each)\s+{PER_ONE})?"
                  rf"\s*(?:is|was|of|at|:|=)?\s*)?(?:(?:at|of|for|worth)\s+)?(?:[$€£]|\b(?:USD|EUR|GBP|MYR|RM)\s?)({NUM})"
                  rf"(?:\s*(?:/|per|each|a|an)\s*{PER_ONE}?\b)?", re.I)


def cost(text):
    """(text without the prices, the one price of a unit or None): money counts no goods."""
    found = {m[1] for m in COST.finditer(text)}
    return COST.sub(" ", text), number(found.pop()) if len(found) == 1 else None


def prepare(text):
    text = kept_back(OF_THE.sub(r"\1 ", text))
    text, goods = goods_named_as_boxes(text)
    question = " ".join(text[a:b] for a, b in sentences(text) if text[a:b].rstrip().endswith("?"))
    wanted = WANTED.search(question)
    asked = (wanted[1] or wanted[2]) if wanted else None
    ready = Ready(OF_WHICH.sub(r"\1", DAYS_BETWEEN.sub(" ", text)))
    ready.text = EVENTS.sub(grouped, spelled(sizes(ready.text, asked)))
    ready.text = PLACES_EACH.sub(lambda m: f"we have {shown(number(m[1]) * number(m[2]))}" if m[3] or "each" in m.group() else m.group(), ready.text)
    ready.text = PLACES.sub("", ready.text)
    if SPEED.search(question):
        ready.text = RECENT.sub(lambda m: f"daily {shown(number(m[1]) / number(m[2] or '1') / {'d': 1, 'w': 7, 'm': 30}[m[3][0].lower()])}", ready.text)
    ready.text, ready.unit = one_unit(parts(ready.text), asked, ready.doubts)
    if ready.unit == "units" and asked and not NO_GOODS.fullmatch(asked) and re.search(rf"\d\s+(?:[a-z-]+\s+){{0,2}}?{re.escape(asked)}\b", text, re.I):
        named = re.search(rf"\b{re.escape(asked)}(?:\s+(?!{VERBS}\b)[a-z-]+)?", question[wanted.start():], re.I)
        ready.unit = (named[0] if named else asked).lower()   # "how many cordless drills": the answer counts cordless drills
    ready.unit = goods or ready.unit
    if part := HALF_BOX.search(ready.text):
        ready.doubts.append(f"how much {part[0]} holds")
    if vague := uncounted(ready.text):
        ready.doubts.append(f"how many are meant by \"{vague}\"")
    shares(ready.text, ready)
    return ready
