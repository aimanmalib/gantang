"""A cancellation deadline in hours when the two times stand in the question, also on clocks that differ: hours before departure against the hours the rule asks for."""
import re
from decimal import Decimal
from typing import NamedTuple

from teras.tarikh import DATE, dates

CLOCK = r"(?<![\d:])(?P<h>\d{1,2})(?::(?P<m>[0-5]\d))?\s*(?P<half>am|pm|a\.m\.|p\.m\.)?(?![\d:])"
DAY = r"(?:[^.;?\d]{0,30}?\b(?:the\s+)?(?P<day>\d{1,2})(?:st|nd|rd|th)\b)"
MOMENT = re.compile(rf"\bat\s+{CLOCK}{DAY}", re.I)
DAY_FIRST = re.compile(rf"\b(on\s+)?(the\s+)?(\d{{1,2}}(?:st|nd|rd|th))\b,?\s+(?:at\s+(?:about\s+)?(?={CLOCK})|(?=\d{{1,2}}:\d\d))"
                       rf"(?P<clock>\d{{1,2}}(?::\d\d)?(?:\s*(?:am|pm|a\.m\.|p\.m\.))?)", re.I)   # turned round before it is read
FEE = re.compile(r"\b(?:fees?|charges?|penalt\w+|per\s?cent)\b|%", re.I)
NOON = re.compile(r"\bat\s+noon\b", re.I)
MONTH = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\b(?:\s+(?:19|20)\d{2}\b)?", re.I)
APART = re.compile(r"\b(?P<n>\d{1,2})(?:\.(?P<half>5))?\s+hours?\s+(?P<way>ahead\s+of|behind|earlier\s+than|later\s+than)\b", re.I)
RULE = re.compile(r"\b(?P<how>more\s+than|at\s+least|no\s+(?:less|later)\s+than|not\s+less\s+than|over|minimum\s+of)?\s*(?P<n>\d{1,3})\s*(?:-\s*)?hours?\b"
                  r"(?!\s+(?:ahead|behind|earlier|later))", re.I)
GONE = re.compile(r"\bcancel\w*", re.I)
LEFT = re.compile(r"\b(?:plane|flight|train|departure|depart\w*|left|leaves?|take\s?-?off)\b", re.I)
OTHER_CLOCK = re.compile(r"\b(?:local\s+time|time\s+zone|clock)\b", re.I)
HOME = re.compile(r"\b(?:ahead\s+of|behind)\s+(?:yours|your\s+(?:home|own|clock)|home|mine|ours)\b", re.I)


class Deadline(NamedTuple):
    before: Decimal    # hours between the cancellation and the departure
    asked: Decimal
    strict: bool       # "more than": the exact hour is too late

    @property
    def kept(self):
        return self.before > self.asked if self.strict else self.before >= self.asked


def minutes(m):
    hour, minute = int(m["h"]), int(m["m"] or 0)
    if m["half"]:
        hour = hour % 12 + (12 if m["half"].lower().startswith("p") else 0)
    return hour * 60 + minute if hour < 24 else None


def read(question, today):
    """The Deadline of a question with one time of cancelling, one of departure and one rule in hours; None when anything is left open."""
    if FEE.search(question):   # not whether, but how much
        return None
    if len({m[2].lower() for m in MONTH.finditer(question)}) > 1:
        return None
    question = DAY_FIRST.sub(lambda m: f"at {m['clock']} on the {m[3]}", MONTH.sub(lambda m: f"the {m[1]}th", NOON.sub("at 12:00", question)))
    found, rules, shift = list(MOMENT.finditer(question)), list(RULE.finditer(question)), APART.search(question)
    if len(found) != 2 or len(rules) != 1 or len(APART.findall(question)) > 1 or DATE.search(question) and len({day for _, day in dates(question, today)}) > 2:
        return None
    if OTHER_CLOCK.search(question) and not shift and not re.search(r"\bsame\s+(?:time\s+)?(?:zone|clock)\b", question, re.I):
        return None   # two clocks, and nothing says how far apart they are
    if shift and not HOME.search(question, shift.start()):
        return None
    held = {}
    for index, m in enumerate(found):
        before = question[found[index - 1].end() if index else 0:m.start()]
        role = max(((hit.start(), kind) for kind, form in (("gone", GONE), ("left", LEFT)) for hit in form.finditer(before)), default=(0, None))[1]
        if role is None or role in held or minutes(m) is None:
            return None
        held[role] = int(m["day"]) * 1440 + minutes(m)
    if set(held) != {"gone", "left"} or held["left"] < held["gone"] - 1440:   # over the end of a month the days alone say too little
        return None
    ahead = Decimal(f"{shift['n']}.{shift['half'] or 0}") * (1 if re.match(r"ahead|later", shift["way"], re.I) else -1) if shift else Decimal(0)
    apart = Decimal(held["left"] - held["gone"]) / 60 - ahead
    return Deadline(apart, Decimal(rules[0]["n"]), bool(re.match(r"more|over", rules[0]["how"] or "", re.I))) if apart > 0 else None


def hours(value):
    return f"{value:.2f}".rstrip("0").rstrip(".") + (" hour" if value == 1 else " hours")


def written(held):
    gap = abs(held.before - held.asked)
    rule = f"{'more than' if held.strict else 'at least'} {hours(held.asked)}"
    if held.kept and not gap:
        return f"Yes, a refund is due: the cancellation came {hours(held.before)} before departure, exactly what the rule needs ({rule})."
    if held.kept:
        return f"Yes, a refund is due: the cancellation came {hours(held.before)} before departure, {hours(gap)} more than the rule needs ({rule})."
    short = f"{hours(gap)} too late" if gap else "exactly at the limit"
    return f"No, no refund is due: the cancellation came {hours(held.before)} before departure, {short} for a rule of {rule}."
