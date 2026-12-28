"""What an uptime question says about its period, its target and its requests: a part of the year ("Q3", "July to September 2026"), hours written in
words ("an hour and a half"), requests that succeeded, and a percentage that is named as the target."""
import datetime as dt
import re
from decimal import Decimal
from itertools import pairwise

from teras import tarikh, tempoh
from teras.soalan import WORDS, sentences

PARTS = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4, "last": 4, "final": 4}
YEAR = r"(?:19|20)\d\d"
PART = re.compile(rf"\b(?:(?P<before>{YEAR})\s*)?(?:Q(?P<q>[1-4])|(?P<place>{'|'.join(PARTS)})\s+(?P<kind>quarter"
    rf"|half))\b(?:,?\s+(?:of\s+)?(?:FY\s*)?(?P<after>{YEAR})\b)?", re.I)
MONTH = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\b\.?"
RANGE = re.compile(rf"\b(?P<first>{MONTH})(?:\s+(?P<early>{YEAR}))?\s*(?P<join>to|through|until|till|and|-"
    rf"|–)\s*(?P<last>{MONTH})(?!\s+\d{{1,2}}\b)(?:,?\s+(?P<year>{YEAR})\b)?")
HOURS_IN_WORDS = "|".join(word for word, value in WORDS.items() if value)
NUMBER = rf"(?:\d{{1,3}}|an?|{HOURS_IN_WORDS})"
HALF_AFTER = re.compile(rf"\b({NUMBER})\s+hours?\s+and\s+a\s+half\b|\b({NUMBER})\s+and\s+a\s+half\s+hours?\b", re.I)
PART_HOUR = re.compile(r"\b(?:(three)\s+quarters\s+of\s+an\s+hour|(a\s+quarter)\s+of\s+an\s+hour|half\s+(?:an\s+)?hour)\b", re.I)
WHOLE_HOURS = re.compile(rf"\b(an|{HOURS_IN_WORDS})[ -]hours?\b(?!\s+and\s+\w)", re.I)
TENS = {word: 10 * value for value, word in enumerate("twenty thirty forty fifty".split(), 2)}
MINUTES = {word: value for value, word in enumerate("two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen "
                                                    "nineteen".split(), 2)} | TENS
MINUTES |= {f"{ten} {one}": size + value for ten, size in TENS.items() for value, one in enumerate("one two three four five six seven eight nine".split(), 1)}
IN_WORDS = "|".join(sorted((word.replace(" ", "[ -]") for word in MINUTES), key=len, reverse=True))
WORD_MINUTES = re.compile(rf"\b({IN_WORDS})(?=[ -]minutes?\b)", re.I)
HOUR_AND = re.compile(rf"\b({NUMBER})\s+hours?\s+(?:and\s+)?(\d{{1,2}})\s+minutes?\b(?!\s+(?:of\s+)?(?:planned|scheduled|maintenance))", re.I)   # one time
NAMED_TARGET = re.compile(r"\s*%\s+(?:(?:uptime|availability|service|contract\w*|(?:week|month|quarter)ly|annual|yearly)\s+){0,2}(?:target|sla|slo|goal|objective"
    r"|guarantee|commitment|threshold)\b", re.I)
MUST = re.compile(r"\b(?:must|should|has\s+to|have\s+to|needs?\s+to|required\s+to|supposed\s+to)\b[^.?!;%]*$", re.I)
DOWN_SHARE = re.compile(r"\s*%\s+(?:of\s+)?(?:downtime|unavailab\w+|outage)", re.I)
MAY = re.compile(r"\b(?:allow\w*|permit\w*|accept\w*|tolerat\w*|budget|limit\w*|max\w*|at\s+most|up\s+to|no\s+more\s+than|sla|contract)\b[^.?!;%]*$", re.I)
MAY_BE = re.compile(r"\b(?:allow\w*|permit\w*|budget|limit|maximum)\s+(?:(?:is|of|only|at\s+most|up\s+to)\s+)*(?=\d+(?:\.\d+)?\s*%)", re.I)
NUMBERED = re.compile(r"\b(week|day|month)\s+\d{1,2}\b(?!\s*(?:hours?|minutes?|h|m|%))", re.I)   # "in week 2" is no count
ONE_YEAR = re.compile(rf"\b(\d{{1,2}})\s+({MONTH})\s*(to|and|until|till|through|-|–)\s*(\d{{1,2}})\s+({MONTH})\s+({YEAR})\b")   # "1 July to 30 September 2026"
WORD_DAYS = re.compile(rf"\b({HOURS_IN_WORDS})([ -])(days?|weeks?)\b", re.I)
IN_MONTH = re.compile(rf"\b(?:in|during|over|for)\s+{MONTH}(?:\s+{YEAR})?")
PERIOD_TOLD = re.compile(rf"\b(?:in|during|over|for|through)\s+(?:the\s+)?(?:Q[1-4]\b|(?:{'|'.join(PARTS)})\s+(?:quarter|half)\b|year\b|(?={YEAR}\b))"
                         rf"(?:,?\s*(?:of\s+)?{YEAR}\b)?", re.I)
A_DAY = re.compile(r"\b(?:for\s+)?(\d{1,2}(?:\.5)?)\s*(?:(?:business|working|service|support|opening)\s+)?hours?\s+(?:a|per|each|every)\s+"
                   r"(?:(?:working|business)\s+)?day\b", re.I)
WORKED = re.compile(r"\b(\d{1,3})\s+(?:(?:working|business|week|service|opening|trading)\s*)?days\b", re.I)
CLOCK = re.compile(r"\b(?:from|between)\s+(\d{1,2}):(\d\d)\s*(?:to|until|till|and|-|–)\s*(\d{1,2}):(\d\d)\b", re.I)
UP_OF = re.compile(r"\b(?:up|available|online|running|reachable)\s+(?:for\s+)?(\d[\d,]*(?:\.\d+)?)\s*(?:(hours?|minutes?)\s+)?(?:out\s+)?of\s+(?:the\s+|a\s+total\s+of\s+)?"
                   r"(\d[\d,]*(?:\.\d+)?)(?:\s*(hours?|minutes?))?\b(?!\s*%)", re.I)
WHAT_WAS = re.compile(r"\b(?:what|which|how)\b[^.?!]*$", re.I)


PERIOD_DAYS = re.compile(r"\b(\d{1,4})[- ]?(day|week)s?\b", re.I)
PERIOD_WORDS = {r"\b(?:month|monthly)\b": "month_days", r"\b(?:quarter|quarterly)\b": "quarter_days", r"\b(?:year|annual|yearly)\b": "year_days",
                r"\b(?:week|weekly)\b": "week_days", r"\b(?:in|for|over|during|per|on)\s+(?:one|a|that|the|this|1)\s+(?:single\s+|whole\s+)?day\b|\bdaily\b": "day_days"}
NAMED = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?(?:\s+(?:\d{1,2}(?:st|nd|rd|th)?,?\s+)?((?:19|20)\d\d))?\b", re.I)
MONTHLY = re.compile(r"\b(?:monthly|(?:per|each|every|a)\s+(?:calendar\s+)?month)\b", re.I)
PARTLY = re.compile(r"\b(?:quarter|half|year)\b", re.I)
BETWEEN = re.compile(r"\s*(to|and|until|till|through|-|–)\s*", re.I)
TWO_ENDS = re.compile(r"\bbetween\s+$", re.I)
ONE_MONTH = re.compile(rf"\b(\d{{1,2}})\s*(to|and|until|till|through|-|–)\s*(\d{{1,2}}\s+)({MONTH}(?:\s+{YEAR})?)")   # "1 to 31 October 2026"
WEEK_OF = re.compile(r"\bweek\s+(?:of|from|starting|beginning)\s+(?:on\s+)?(?:Monday,?\s+)?", re.I)
PREVIOUS = re.compile(r"(?<!\bthe )(?<!\bthis )\b(?:last|previous)\s+(?:calendar\s+)?(month|quarter|year)\b", re.I)
HAD = re.compile(r"\b(?:had|got|saw|recorded|reached|achieved|managed|was|were)\s+(?:(?:an?|only|about)\s+)*$", re.I)
USED = re.compile(r"\b(?:how\s+much|what\s+(?:share|part|percentage|fraction))\b[^?]*\b(?:budget|allowance)\b[^?]*\bus(?:e|ed)\b"
                  r"|\b(?:how\s+much|what\s+(?:share|part|percentage|fraction))\b[^?]*\bused?\b[^?]*\b(?:budget|allowance)\b", re.I)


def up_of(m):
    """"up 719 hours out of 720" as the time it was down."""
    whole, up = (Decimal(m[key].replace(",", "")) for key in (3, 1))
    unit = m[2] or m[4]
    return f"down for {whole - up} {unit}" if unit and whole >= up and (not m[4] or not m[2] or m[2][0].lower() == m[4][0].lower()) else m.group()


def spelled(text):
    """The text with hours that are written in words, and halves and quarters of an hour, in figures; both days of "1 to 31 October" get their month."""
    def count(word):
        return int(word) if word.isdigit() else 1 if word.lower() in ("a", "an") else WORDS[word.lower()]
    def early(m):
        year = int(m[6]) - (tempoh.MONTHS.index(m[2][:3].lower()) > tempoh.MONTHS.index(m[5][:3].lower()))
        return f"{m[1]} {m[2]} {year} {m[3]} {m[4]} {m[5]} {m[6]}"
    text = ONE_YEAR.sub(early, WORD_DAYS.sub(lambda m: f"{WORDS[m[1].lower()]}{m[2]}{m[3]}", text))
    text = ONE_MONTH.sub(lambda m: f"{m[1]} {m[4]} {m[2]} {m[3]}{m[4]}", text)
    text = HALF_AFTER.sub(lambda m: f"{count(m[1] or m[2]) * 60 + 30} minutes", text)
    text = WORD_MINUTES.sub(lambda m: str(MINUTES[m[1].lower().replace("-", " ")]), text)
    text = HOUR_AND.sub(lambda m: f"{count(m[1]) * 60 + int(m[2])} minutes", text)
    text = PART_HOUR.sub(lambda m: "45 minutes" if m[1] else "15 minutes" if m[2] else "30 minutes", text)
    text = UP_OF.sub(up_of, CLOCK.sub(lambda m: f"for {(int(m[3]) * 60 + int(m[4]) - int(m[1]) * 60 - int(m[2])) % 1440} minutes", text))
    return WHOLE_HOURS.sub(lambda m: f"{count(m[1])} hours", text)


def without_period(text):
    """The text without "in October 2026", "in the third quarter of 2026": what is left between two counts says how they belong together."""
    return PERIOD_TOLD.sub("", IN_MONTH.sub("", text))


def service_hours(text):
    """(text without them, minutes, label) when the SLA counts service hours only and the text gives both hours a day and days: "10 hours a day, 22 working days"."""
    each, days = A_DAY.search(text), WORKED.findall(text)
    if not each or len(days) != 1 or not 0 < float(each[1]) <= 24 or not int(days[0]):
        return None
    hours = Decimal(each[1]) * int(days[0])
    return WORKED.sub(" ", A_DAY.sub(" ", text)), hours * 60, f"{hours.normalize():f} service hours ({each[1]} a day on {days[0]} days)"


SHARE_OF_BUDGET = re.compile(r"\b\d+(?:\.\d+)?\s*%(?=[^.?!%]{0,40}\b(?:budget|allowance)\b(?![^?]*\b(?:planned|scheduled|maintenance|exclud\w*|except\w*)\b))", re.I)


def told(text):
    """The text without the question sentences that state no outage: "how much of the allowance is left?", "how much of a 99.9% budget did we use?"."""
    text = NUMBERED.sub(r"\1", MAY_BE.sub("", text))

    def only_asks(part):
        rest = SHARE_OF_BUDGET.sub(" ", part)
        return part.rstrip().endswith("?") and not re.search(r"\d", rest)
    return "".join(" " * (b - a) if only_asks(text[a:b]) else text[a:b] for a, b in sentences(text))


def named_months(text):
    """[(month, year written or None)] of the months the text names, with those inside a date."""
    return [(tempoh.MONTHS.index(m[1][:3].lower()) + 1, int(m[2]) if m[2] else None) for m in NAMED.finditer(text)]


def single_months(text, today):
    """A doubt when two parts of the year are named, or a monthly target stands against outages of several months; else None."""
    parts = {part[3] for m in PART.finditer(text) if (part := numbered(m, today))}
    if len(parts) > 1:
        return f"downtime of different periods is named ({', '.join(sorted(parts))})"
    found = {month for month, _ in named_months(text)}
    if len(found) > 1 and MONTHLY.search(text) and not joined(text, today) and not PARTLY.search(text):
        return f"outages of {len(found)} months are named, and a monthly target counts for each month alone"
    return None


def joined(text, today):
    """True when two dates or two months are the ends of one period: "from 1 May to 9 June", "July to September"."""
    named = [(m.start(), m.end()) for m in tarikh.DATE.finditer(text)]
    if any((m := BETWEEN.fullmatch(text[a:b])) and (m[1].lower() != "and" or TWO_ENDS.search(text[:start])) for (start, a), (b, _) in pairwise(named)):
        return True
    return any(m["join"] != "and" or TWO_ENDS.search(text[:m.start()]) for m in RANGE.finditer(text))


def around(text, today):
    """The period around outages that are dated one by one: their month, the quarter when a quarter is spoken of, or the months from first to last."""
    if joined(text, today) or not (named := named_months(text)):
        return None
    if (m := WEEK_OF.search(text)) and (day := tarikh.dates(text[m.end():], today)) and day[0][0] < 5:
        first = day[0][1]
        return first, first + dt.timedelta(days=7), 7, f"the week of {first.isoformat()}", False
    first, last = min(month for month, _ in named), max(month for month, _ in named)
    years = {year for _, year in named if year}
    quarterly = re.search(r"\bquarter", text, re.I) and (first - 1) // 3 == (last - 1) // 3
    if len(years) > 1 or first == last:   # one month alone is read by `window`, also against a quarterly target
        years, month = years or {None}, first
        if len(years) > 1 or len(named) < 2 or not tarikh.dates(text, today):
            return None
        year = years.pop() or today.year - (month > today.month)
        return months(year, month, month, f"{dt.date(year, month, 1):%B} {year}")
    year = years.pop() if years else today.year - (first > today.month)
    if quarterly:
        place = (first - 1) // 3 + 1
        return months(year, place * 3 - 2, place * 3, f"Q{place} {year}")
    return months(year, first, last, f"{dt.date(year, first, 1):%B} to {dt.date(year, last, 1):%B} {year}")


def before_this(text, today):
    """The calendar month, quarter or year before this one: "last month", not "over the last month"."""
    if not (m := PREVIOUS.search(text)):
        return None
    size = {"month": 1, "quarter": 3, "year": 12}[m[1].lower()]
    now = today.year * 12 + today.month - 1
    first = now - now % size - size
    year, month = divmod(first, 12)
    label = {1: f"{dt.date(year, month + 1, 1):%B} {year}", 3: f"Q{month // 3 + 1} {year}", 12: f"{year}"}[size]
    return months(year, month + 1, month + size, label)


def window(text, today, rule):
    """(first day, day after the last, days, label, assumed) of the period the text names; the default number of days up to today when it names none."""
    if m := PERIOD_DAYS.search(text):
        days = int(m[1]) * (7 if m[2].lower() == "week" else 1)
        return today - dt.timedelta(days=days), today + dt.timedelta(days=1), days, f"{days} days", False
    if part := part_of_year(text, today) or around(text, today) or before_this(text, today):
        return part
    found = tempoh.period(text, today)
    if found and (tarikh.dates(text, today) or not NAMED.search(text)):
        days = (found.end - found.start).days + (not tempoh.LAST.search(text))   # "last week" ends now: 7 days, not 8 calendar dates
        return found.start, found.end + dt.timedelta(days=1), days, f"{found.label} ({days} days)", False
    if named := named_months(text):
        month, year = named[0]
        year = year or today.year - (month > today.month)
        return months(year, month, month, f"{dt.date(year, month, 1):%B} {year}")
    for pattern, key in PERIOD_WORDS.items():
        if re.search(pattern, text, re.I):
            return today - dt.timedelta(days=rule[key]), today + dt.timedelta(days=1), rule[key], f"{rule[key]} days", False
    days = rule["default_days"]
    return today - dt.timedelta(days=days), today + dt.timedelta(days=1), days, f"{days} days", True


def months(year, first, last, label):
    """(first day, day after the last, days, label, assumed): whole months, also when the last of them is not over, because the allowance counts all."""
    start, end = dt.date(year, first, 1), tempoh.month_end(year + (last < first), last)
    days = (end - start).days + 1
    return start, end + dt.timedelta(days=1), days, f"{label} ({days} days)", False


def part_of_year(text, today):
    """The period of "Q3", "the third quarter of 2026", "the first half of 2026" or "July to September"; the latest that has begun when no year is given."""
    if len(tarikh.dates(text, today)) > 1:
        return None
    if (m := PART.search(text)) and (part := numbered(m, today)):
        return part
    for m in RANGE.finditer(text):
        first, last = (tempoh.MONTHS.index(m[key][:3].lower()) + 1 for key in ("first", "last"))
        if first == last or m["join"] == "and" and last != first + 1 and not TWO_ENDS.search(text[:m.start()]):
            continue
        year = int(m["early"]) if m["early"] else int(m["year"]) - (last < first) if m["year"] else today.year - (first > today.month)
        if dt.date(year, first, 1) <= today:
            return months(year, first, last, f"{dt.date(year, first, 1):%B} to {dt.date(year, last, 1):%B} {year + (last < first)}")
    return None


def numbered(m, today):
    place, size = (int(m["q"]), 3) if m["q"] else (PARTS[m["place"].lower()], 6 if m["kind"].lower() == "half" else 3)
    written = m["after"] or m["before"]
    vague = not written and (size == 6 or (m["place"] or "").lower() in ("last", "final"))   # "the second half" can be of anything
    if size == 6 and (m["place"] or "").lower() in ("last", "final"):
        place = 2
    if place * size > 12 or vague:
        return None
    first = place * size - size + 1
    year = int(written) if written else today.year - (first > today.month)
    label = f"Q{place}" if size == 3 else ("the first half of", "the second half of")[place - 1]
    return months(year, first, place * size, f"{label} {year}") if dt.date(year, first, 1) <= today else None


def is_target(text, m):
    """True when the words around a percentage make it the target: "the 99.5% target", "must be up 99.95%"."""
    return bool(NAMED_TARGET.match(text, m.end() - 1) or MUST.search(text[max(0, m.start() - 80):m.start()]))


def of_downtime(text, m):
    """"target" or "measured" for a percentage of downtime ("allows 0.1% downtime", "had 0.3% downtime"), else None."""
    if not DOWN_SHARE.match(text, m.end() - 1):
        return None
    return "target" if MAY.search(text[max(0, m.start() - 60):m.start()]) else "measured"


def is_measured(text, m):
    """True for "had 99.2% uptime", which is a measurement although the word comes after the figure."""
    before = text[max(0, m.start() - 80):m.start()]
    return bool(re.match(r"\s*%\s+(?:uptime|availab)", text[m.end() - 1:m.end() + 20], re.I) and HAD.search(before) and not WHAT_WAS.search(before))
