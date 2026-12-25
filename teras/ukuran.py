"""Electrical and thermal figures written in prose, and what a question asks about them: yes or no, over or under, a limit or a claim."""

import re
from dataclasses import dataclass, field
from decimal import Decimal

from teras.soalan import WORDS, sentences
from teras.tetapan import telemetry

NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
UNITS = [  # pattern after the number, kind, factor
    (r"GWh", "energy", 10**6),
    (r"MWh", "energy", 1000),
    (r"(?:kWh|kilowatt[- ]hours?)", "energy", 1),
    (r"Wh", "energy", Decimal("0.001")),
    (r"MVA", "kva", 1000),
    (r"kVA", "kva", 1),
    (r"VA", "kva", Decimal("0.001")),
    (r"(?:MW|megawatts?)", "power", 1000),
    (r"(?:kW|kilowatts?)", "power", 1),
    (r"(?:W|[Ww]atts?)", "power", Decimal("0.001")),
    (r"(?:k|thousand )(?:BTU|Btu)(?:s)?(?:\s?(?:/|per )\s?h(?:ou)?r?)?", "btu", 1000),
    (r"(?:BTU|Btu)s?(?:\s?(?:/|per )\s?h(?:ou)?r?|h)?", "btu", 1),
    (r"(?:tons?|TR|RT)(?: of (?:cooling|refrigeration))?", "tons", 1),
    (r"(?:°\s?C|C|degrees? C(?:elsius)?|deg C|degrees|°)", "temp", 1),
    (r"(?:°\s?F|F|degrees? F(?:ahrenheit)?|deg F)", "temp_f", 1),
    (r"kV", "volts", 1000),
    (r"(?:V|[Vv]olts?)(?:AC)?", "volts", 1),
    (r"(?:A|[Aa]mps?|[Aa]mperes?)", "amps", 1),
    (r"(?:%|percent|per cent)(?:\s?RH)?", "percent", 1),
    (r"(?:minutes?|mins?)", "hours", Decimal(1) / 60),
    (r"(?:hours?|hrs?|h)", "hours", 1),
    (r"days?", "hours", 24),
    (r"weeks?", "hours", 168),
    (r"(?:seconds?|s)", "hours", Decimal(1) / 3600),
]
QUANTITY = re.compile(
    rf"(?<![\w.,:$€£-])(-?(?:{NUM}))(?:\s?-\s?|\s(?:consecutive|continuous|straight|full|whole)\s|\s?)(?:"
    + "|".join(f"(?P<u{i}>{p})" for i, (p, *_) in enumerate(UNITS))
    + r")(?![\w/]|-\d)"
)
PF = re.compile(rf"\b(?:PF|pf|power factor|cos ?(?:phi|φ))\s*(?:of|is|=|:|at)?\s*({NUM})|({NUM})\s*(?:PF|pf|power factor)\b")
PUE = re.compile(
    r"\bPUE\b(?:\s+(?!and\b)[a-z]+){0,4}\s*(?:=|:|~|≈)?\s*"
    r"(?<![\d.])(\d\.\d+|(?:"
    r"(?<=PUE )|(?<=of )|(?<=is )|(?<=at )|(?<=was )|(?<=[=:~≈] )|(?<=[=:~≈]))\d)(?![\d%]|\.\d|\s?(?:%|kW|MW|W|h|V|A)\b)|(?<![\w.])(\d\.\d+)\s+PUE\b", re.I
)
BREAK = re.compile(r"[.;](?:\s|$)|,\s|\n|\)|\(|\b(?:and|while|but|with|against|versus|vs)\b")


@dataclass(frozen=True)
class Quantity:
    kind: str
    value: Decimal
    before: str  # the words of its own clause, before and after it
    after: str
    raw: str
    start: int
    end: int

    def near(self, pattern):
        return re.search(pattern, self.before[-60:], re.I) or re.search(pattern, self.after[:30], re.I)


@dataclass
class Result:
    head: str
    verdict: str = "computed"
    power: Decimal | None = None
    temp: Decimal | None = None
    pue: Decimal | None = None
    at: str | None = None
    sure: bool = True
    notes: list = field(default_factory=list)


def num(text):
    return Decimal(WORDS[text.lower()]) if text.lower() in WORDS else Decimal(text.replace(",", ""))


def show(value, places=2):
    value = Decimal(value)
    if abs(value) >= 1000:
        places = min(places, 1)
    return f"{value.quantize(Decimal(1).scaleb(-places)).normalize():,f}"


def quantities(text):
    out, ends = [], [m.span() for m in BREAK.finditer(text)]
    for m in QUANTITY.finditer(text):
        i = next(i for i in range(len(UNITS)) if m[f"u{i}"] is not None)
        _, kind, factor = UNITS[i]
        value = num(m[1].lstrip("-")) * factor * (-1 if m[1].startswith("-") else 1)
        if kind == "temp_f":
            kind, value = "temp", (value - 32) * 5 / 9
        low = max([0, *(b for _, b in ends if b <= m.start())])
        high = min([len(text), *(a for a, _ in ends if a >= m.end())])
        out.append(Quantity(kind, value, text[low : m.start()], text[m.end() : high], m.group().strip(), m.start(), m.end()))
    return out


def polarity(asked):
    """'over' or 'under': what a yes would mean. 'not exceed' turns it round."""
    cfg = telemetry()
    over, under = re.search(cfg["over"], asked, re.I), re.search(cfg["under"], asked, re.I)
    side = "over" if over and (not under or over.start() < under.start()) else "under" if under else None
    if side and re.search(rf"\b(?:not|never|without|n't|avoid)\s+(?:\w+\s+){{0,2}}{re.escape((over if side == 'over' else under).group())}", asked, re.I):
        side = "under" if side == "over" else "over"
    return side


def question(text):
    """The sentences that ask."""
    asked = " ".join(text[a:b] for a, b in sentences(text) if text[a:b].rstrip().endswith("?"))
    return asked or text


def _sentence(text, end):
    """The sentence that ends here."""
    return next((text[a:b] for a, b in sentences(text) if a < end <= b), "")


def yes_no(text):
    """A question answered by yes or no, also a short one without its verb ("inside 18-27 C?")."""
    if any(not re.match(r"\W*how (?:much|many)\b", _sentence(text, m.end()), re.I) or re.match(r"\W*and\b", m.group(), re.I)  # "How much energy, in kWh, will it use?"
           for m in re.finditer(telemetry()["yes_no"], text, re.I)):
        return True
    if re.search(
        r"(?:^|[.?!:]\s{1,3}|\n)\W{0,3}(?:please\s+)?(?:verify|confirm|check whether|check if|validate)\b|\btrue or false\b"
        r"|\b(?:true|right|correct|fair|ok(?:ay)?) or not\b|\bis (?:that|it|this) (?:true|right|correct)\b|\bcan you (?:check|confirm|verify)|\bany (?:breach|violation)",
        text,
        re.I,
    ):
        return True
    asked = question(text)
    return asked.rstrip().endswith("?") and len(asked) < 90 and bool(polarity(asked)) and not re.search(r"\b(?:wh\w+|how|list|name)\b", asked, re.I)


def pue_stated(text):
    """(value, 'limit' or 'claim'): "a PUE under 1.2" and "1.20 or lower" are limits, "reports a PUE of 1.25" is a claim."""
    m = PUE.search(text)
    if not m:
        return None, None
    lead, tail = text[max(0, m.start() - 25) : m.end()], text[m.end() : m.end() + 15]
    limit = re.search(
        r"\b(?:under|below|less than|no more than|"
        r"no (?:higher|greater|worse) than|not exceed|within|up to|at most|target|limit|max\w*|threshold|cap(?:s|ped)?)\b|[<≤]", lead, re.I
    ) or re.match(r"\s*(?:or (?:lower|less|below|better))", tail, re.I)
    return num(m[1] or m[2]), "limit" if limit else "claim"


def told(text, held):
    """Quantities written as a claim, not as a measurement."""
    claim = re.compile(telemetry()["claim"], re.I)
    return [q for q in held if claim.search(q.before)]


def agree(a, b):
    return abs(a - b) <= abs(b) * Decimal(str(telemetry()["constants"]["equal_share"]))
