"""A reserve and a supply that a question states itself ("reserves of $110 billion and 105 billion tokens in circulation")."""

import re
from dataclasses import dataclass
from decimal import Decimal

SCALE = {"": 1, "k": 10**3, "thousand": 10**3, "m": 10**6, "mn": 10**6, "million": 10**6, "b": 10**9, "bn": 10**9, "billion": 10**9, "t": 10**12, "trillion": 10**12}
UNIT = r"k|thousand|mn?|million|bn?|billion|t|trillion"
FIGURE = rf"[$€£]?\s?(\d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*({UNIT})?(?![\w%]|:\d|\.\d|-\d|\s*(?:{UNIT})\b)"
PART = r"(?:cash|treasur\w+|t-?bills|bills|bonds|deposits|repos?|gold|commercial\s+paper|money\s+market\w*)"   # what a reserve is made of
RESERVE = r"(?:reserves?|assets|collateral|backing|custod\w+|holdings?|held|vaults?|holds)"
SUPPLY = r"(?:supply|circulat\w+|outstanding|issued|liabilit\w+|minted|tokens?)"
REACH = 120   # characters on each side of a figure in which its word is looked for
WORDS = re.compile(rf"\b(?:({RESERVE})|({SUPPLY})|({PART}))\b", re.I)


@dataclass(frozen=True)
class Stated:
    reserve: Decimal
    supply: Decimal
    yes_no: bool


def side(text, start, end):
    """"reserve", "supply" or "part" (of a reserve) for the figure at this place: the nearest of the three kinds of words in its own clause, a word after the
    figure winning a tie. "Holds 1.2bn in treasuries" names a part: the verb only says who has it."""
    first, limit = max(start - REACH, 0), min(end + REACH, len(text))   # a word further away says nothing, and a long text stays quick
    left = max([at + 1 for mark in (";", ". ", ", ", " and ", " while ", " against ", " vs ", " but ") if (at := text.rfind(mark, first, start)) >= 0], default=first)
    stops = [at for mark in (";", ". ", ", ", "?", " and ", " while ", " against ", " vs ", " but ") if (at := text.find(mark, end, limit)) >= 0]
    near = []
    for match in WORDS.finditer(text, left, min(stops, default=limit)):
        far = match.start() - end if match.start() >= end else start - match.end() + 0.5
        near.append((far + (100 if match[0] in ("holds", "held") else 0), "reserve" if match[1] else "supply" if match[2] else "part"))
    return min(near)[1] if near else None


def stated(question):
    """The one reserve and the one supply the question gives, else None."""
    text, held = question.lower(), {"reserve": [], "supply": [], "part": []}
    for match in re.finditer(r"(?<![\w.,$-])" + FIGURE, text):
        if kind := side(text, match.start(), match.end()):
            held[kind].append(Decimal(match[1].replace(",", "")) * SCALE[match[2] or ""])
        elif match[2]:   # an amount whose place is not clear: a ratio without it could be wrong
            return None
    if held["part"]:   # "1.2bn in treasuries and 300m in cash": the parts make up the reserve, unless the whole is given too
        held["reserve"] = [sum(held["part"])] if not held["reserve"] else held["reserve"]
    if len(held["reserve"]) != 1 or len(held["supply"]) != 1 or not held["supply"][0] or not held["reserve"][0]:
        return None
    return Stated(held["reserve"][0], held["supply"][0], bool(re.search(r"(?:^|[.?!]\s+)(?:is|are|does|do|was)\b[^.?!]*\?", text)))
