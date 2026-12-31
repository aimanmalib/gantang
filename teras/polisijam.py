"""A return or complaint deadline in hours that the question states, with the moments of its case: delivered at 10:00, now 20:00 the next day.
Days are left to teras/polisi.py. Two moments without a clock time decide only when every hour of those days gives the same answer."""
import datetime as dt
import re
from typing import NamedTuple

from teras import tarikh

START = r"(?:delivery|receipt|receiving|arrival|purchase|pick-?up|collection|buying|the\s+(?:delivery|purchase|sale))"
WINDOW = re.compile(rf"\b(?:within|inside|in\s+the\s+first|up\s+to|no\s+later\s+than)\s+(\d{{1,3}})\s*(?:hours?|hrs?|h)\b(?:\s+(?:of|after|from)\s+{START})?"
                    rf"|\b(\d{{1,3}})[- ]?(?:hour|hr|h)\b[- ](?:\w+[- ]){{0,2}}?(?:window|limit|deadline|return|refund|complaint|claim|policy)s?\b", re.I)
CLOCK = re.compile(r"^\W{0,3}(?:at\s+|around\s+|by\s+)?(\d{1,2})(?::([0-5]\d))?\s*(am|pm|a\.m\.|p\.m\.)?(?![\w%]|[.,:]\d)", re.I)
EARLIER_CLOCK = re.compile(r"(\d{1,2}):([0-5]\d)\s*(am|pm|a\.m\.|p\.m\.)?\s*(?:on\s+)?$", re.I)
HOUR = re.compile(r"(?<![\w:.,-])(\d{1,2})(?::([0-5]\d))?\s*(am|pm|a\.m\.|p\.m\.)?(?![\w%:]|[.,]\d)", re.I)
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
WEEKDAY = re.compile(r"\b(mon|tues?|wednes|thurs?|fri|satur|sun)day\b(?:\s+(?:morning|afternoon|evening))?", re.I)
SAME_DAY = re.compile(r"\b(?:the\s+)?same\s+(?:day|morning|afternoon|evening)\b", re.I)
AGO = re.compile(r"\b(\d{1,3})\s*(hours?|hrs?|h|days?)\s+(?:ago|have\s+passed|later|after\s+(?:delivery|they\s+(?:came|arrived)|it\s+(?:came|arrived)))\b", re.I)
OTHER = re.compile(r"\b\d{1,3}[- ]?(?:calendar[- ]|business[- ])?(?:days?|weeks?|months?|nights?)\b", re.I)
ABOUT = re.compile(r"\b(?:returns?|returned|refunds?|complaints?|claims?|covered|report\w*|replacement|exchange\w*|cancel\w*|money\s+back|too\s+late|in\s+time)\b", re.I)
BUSINESS = re.compile(r"\b(?:business|working|opening|office)\s+hours?\b", re.I)
THEIR_PART = re.compile(r"\b(?:arrives?|paid|processed|issued|credited|refund\s+(?:should|will|takes|comes))\b", re.I)   # a promise of the shop, no deadline of the buyer
PROOF = {"photos": re.compile(r"\b(?:photos?|pictures?|photographs?|images?)\b", re.I), "the receipt": re.compile(r"\breceipt\b(?!\s+of)", re.I),
         "a video": re.compile(r"\bvideos?\b", re.I)}
LACKS = re.compile(r"\b(?:no|not|without|never|didn['’]t|did\s+not|don['’]t|do\s+not|haven['’]t|have\s+no|lost|forgot|threw)\b[^.;]{0,30}$", re.I)


class Told(NamedTuple):
    text: str
    allowed: bool | None
    hours: int
    used: float | None     # hours since the goods came
    until: dt.datetime | None
    notes: list


def by_weekday(text):
    """(hours apart, the clock time they came) of "arrived Monday 08:00, reported Tuesday 18:00" or "at 7 am ... at 6 pm the same day", or None."""
    named = list(WEEKDAY.finditer(text))
    if len(named) == 2 and not SAME_DAY.search(text):
        first, then = (DAYS.index(m[1].lower()[:3]) for m in named)
        clocks = [CLOCK.match(text[m.end():]) for m in named]
        apart = (then - first) % 7
    elif not named and SAME_DAY.search(text):
        clocks, apart = list(HOUR.finditer(text)), 0
    else:
        return None
    if len(clocks) != 2 or not all(m and (m[2] or m[3]) for m in clocks) or not apart and named:
        return None
    came, now = (dt.timedelta(hours=int(m[1]) % 12 + 12 * (m[3].lower()[0] == "p") if m[3] else int(m[1]), minutes=int(m[2] or 0)) for m in clocks)
    hours = apart * 24 + (now - came).total_seconds() / 3600
    return hours if hours >= 0 and max(came, now) < dt.timedelta(days=1) else None


def moments(text, today):
    """[(date and time, whether a clock time was given)] of the dates written, in order."""
    out = []
    for at, day in tarikh.dates(text, today):
        written = tarikh.DATE.match(text, at)
        beside = CLOCK.match(text[written.end():]) or EARLIER_CLOCK.search(text[:at])
        if beside and (beside[2] or beside[3]):
            hour, half = int(beside[1]), (beside[3] or "").lower()[:1]
            hour = hour % 12 + 12 * (half == "p") if half else hour
            if hour > 23:
                return []
            out.append((dt.datetime.combine(day, dt.time(hour, int(beside[2] or 0))), True))
        else:
            out.append((dt.datetime.combine(day, dt.time()), False))
    return out


def span(text, today):
    """(least, most hours since the goods came, the moment they came or None when it has no clock time), or None."""
    if found := AGO.findall(text):
        if len(found) != 1:
            return None
        count = int(found[0][0])
        return (count, count, None) if found[0][1].lower().startswith("h") else (count * 24 - 12, count * 24 + 12, None)
    held = moments(text, today)
    if not held and (hours := by_weekday(text)) is not None:
        return hours, hours, None
    if len(held) != 2 or held[1][0] < held[0][0]:
        return None
    (came, exact), (then, also) = held
    apart = (then - came).total_seconds() / 3600
    return apart - (0 if exact else 24), apart + (0 if also else 24), came if exact else None


def proof(terms, case):
    """(what the terms ask for and the case has, what it says it lacks, what it does not mention)"""
    has, lacks, open_ones = [], [], []
    for name, form in PROOF.items():
        if form.search(terms):
            said = form.search(case)
            (open_ones if not said else lacks if LACKS.search(case[:said.start()]) else has).append(name)
    return has, lacks, open_ones


def read(question, today):
    """The Told of a question with one deadline in hours and the moments of its case, or None."""
    found = list(WINDOW.finditer(question))
    if len(found) != 1 or OTHER.search(AGO.sub(" ", question)) or not ABOUT.search(question) or BUSINESS.search(question):
        return None
    limit = int(found[0][1] or found[0][2])
    left = max((m.end() for m in re.finditer(r"[.;!?]\s", question[:found[0].start()])), default=0)
    right = next((m.start() for m in re.finditer(r"[.;!?](?:\s|$)", question[found[0].end():])), len(question) - found[0].end()) + found[0].end()
    terms, case = question[left:right], question[:left] + " " + question[right:]
    if not limit or THEIR_PART.search(terms) or not (held := span(case, today)):
        return None
    least, most, came = round(held[0], 2), round(held[1], 2), held[2]
    if most > limit >= least and least != most:
        return Told(
            f"Cannot tell: between {max(least, 0):g} and {most:g} hours have passed, and the limit is {limit} hours. The exact times are needed.", None, limit, None, None, [])
    has, lacks, open_ones = proof(terms, case)
    until = came + dt.timedelta(hours=limit) if came else None
    ends = f" at {until:%H:%M} on {until.day} {until:%B}" if until else ""
    size = f"{most:g} hours have passed" if least == most else f"{'no more than' if most <= limit else 'at least'} {most if most <= limit else least:g} hours have passed"
    exact = most if least == most else None
    if least > limit:
        return Told(f"No, it is too late: {size} and the limit is {limit} hours" + (f", which ended{ends}." if ends else "."), False, limit, exact, until, [])
    if lacks:
        text = f"No: {size}, inside the {limit} hours, but the terms ask for {' and '.join(lacks)}, and you do not have that."
        return Told(text, False, limit, exact, until, [])
    said = f"Yes, you are still in time: {size}, inside the {limit} hours" + (f", which end{ends}" if ends else "")
    return Told(said + (f". You have {' and '.join(has)}, as the terms ask." if has else "."), True, limit, exact, until,
                [f"The terms ask for {' and '.join(open_ones)}; the question does not say whether you have it."] if open_ones else [])
