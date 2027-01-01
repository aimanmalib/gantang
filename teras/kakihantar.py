"""A shipment in legs, each with its own share of late (or on-time) runs, and the limits of the grades that the question sets itself.
A share or a limit that cannot be placed makes the reading say so: a chance for one leg is never given as the chance for all."""
import re
from typing import NamedTuple

LEG = r"(?:legs?|stages?|segments?|sections?|hops?)"
PCT = r"(\d{1,3}(?:\.\d+)?)\s?(?:%|percent\b|per\s+cent\b)"
SHARE = re.compile(PCT, re.I)
LEGS = re.compile(rf"\b(?:{LEG}\s+(?:one|two|three|four|five|[1-5A-E])|(?:first|second|third|fourth|last|final|other)\s+{LEG})\b", re.I)
GRADE = re.compile(rf"\b(low|medium|moderate|high|severe)\b\s*(?:risk\s*)?"
                   rf"(?:is\s+|means\s+|=\s*|:\s*)?(?:(from|at|above|over|under|below|up\s+to|>=|>|<=|<|≥|≤)\s*(?:least\s+|or\s+above\s+)?){PCT}", re.I)
ALONE = re.compile(r"(?<!not )(?<!n't )(?<!never )\bindependent(?:ly)?\b(?!\s+of\s+(?!each|one|the\s+other))", re.I)
LATE, FINE = re.compile(r"\b(?:late|delayed?|miss(?:es|ed)?)\b", re.I), re.compile(r"\bon[- ]time\b|\bpunctual\b", re.I)
EVERY = re.compile(r"\b(?:both|all|every|each)\s+(?:of\s+the\s+)?(?:\w+\s+)?legs?\s+(?:are|is|run|must\s+be)\s+late\b", re.I)


ON_TIME_ASKED = re.compile(r"\bon[- ]time\b[^.!]*\?|\bno\s+delay\b[^.!]*\?", re.I)


ROOM = re.compile(r"\b(?:buffer|slack|margin|leeway|cushion|absorb\w*|deadline|recover\w*|(?:make|makes|made|catch\w*)\s+up|unless|if"
                  r"|exactly|only\s+one|just\s+one|neither)\b",
                  re.I)   # a late leg need not be a late trip


class Told(NamedTuple):
    text: str
    level: str | None
    chance: float | None


def limits(text):
    """([(grade, lowest share)], the text without them) of grades given as "high from 30%"; None when one is written from above."""
    found = []
    for m in GRADE.finditer(text):
        if re.match(r"under|below|up|<|≤", m[2], re.I):
            if m[1].lower() != "low":
                return None, text
            continue
        found.append((float(m[3]), m[1].lower(), m[2].lower() in ("above", "over", ">")))
    return sorted(found), GRADE.sub(" ", text)


def grade(chance, own, levels):
    """The grade by the limits of the question, else by the configured ones."""
    if own:
        held = [name for low, name, above in own if (chance * 100 > low + 1e-9 if above else chance * 100 >= low - 1e-9)]
        return held[-1] if held else "low"
    return next((name for name, upper in levels if chance < upper), "severe")


def read(question, levels):
    """The Told of a question that gives two or more legs with their shares, or None when it does not speak of legs with shares."""
    own, rest = limits(question)
    named, shares = list(LEGS.finditer(rest)), list(SHARE.finditer(rest))
    if len({m[0].lower() for m in named}) < 2 or len(shares) < 2:
        return None
    unsure = Told("Cannot tell for certain: the question gives shares for the legs of the trip, but not every one could be placed, so no chance is worked out. "
                  "Write each leg with its share of late runs, and say whether the legs are independent.", None, None)
    kinds, rows, carried = [], [], None
    for m, end in zip(named, [*(m.start() for m in named[1:]), len(rest)], strict=True):
        part = re.split(r"[.;?!](?:\s|$)", rest[m.end():end])[0]
        here = SHARE.findall(part)
        kind = "late" if LATE.search(part) else "fine" if FINE.search(part) else None
        if LATE.search(part) and FINE.search(part):
            return unsure
        if not here:
            continue
        carried = kind or carried
        if len(here) != 1 or carried is None or float(here[0]) > 100 or re.search(r"\b(?:not|never)\s+(?:late|delayed|on[- ]time)\b", part, re.I):
            return unsure
        kinds.append(carried)
        rows.append(float(here[0]) / 100)
    if own is None or ROOM.search(question) or len(rows) != len(shares) or len(rows) < 2 or len(rows) != len({m[0].lower() for m in named}) or not ALONE.search(question):
        return unsure
    late = [share if kind == "late" else 1 - share for share, kind in zip(rows, kinds, strict=True)]
    product = 1.0
    for share in late:
        product *= share if EVERY.search(question) else 1 - share
    chance = product if EVERY.search(question) else 1 - product
    level = grade(chance, own, levels)
    shown = f"{chance * 100:.1f}".rstrip("0").rstrip(".")
    sums = " × ".join(f"{(share if EVERY.search(question) else 1 - share):.4g}" for share in late)
    by = "the limits in the question" if own else "the limits of this service"
    how = f"all legs late = {sums}" if EVERY.search(question) else f"1 − {sums}, the chance that at least one leg is late"
    rest = f"{100 - chance * 100:.1f}".rstrip("0").rstrip(".")
    spare = f" The chance of no delay is {rest}%." if ON_TIME_ASKED.search(question) else ""
    return Told(f"{level.capitalize()} delay risk: a {shown}% chance of a delay ({how}).{spare} The grade follows {by}.", level, round(chance, 6))
