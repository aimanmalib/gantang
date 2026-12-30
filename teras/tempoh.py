"""A period written in a question: "last 12 months", "past 90 days", "2025", "Q3 2026", "since 1 March 2026", "2026-01-01 to 2026-06-30", "this year",
"December 2026", "since 2020", "2023 to 2025".
Narrow reading (KG12): only these forms are read. Anything else is no period, and the caller says which one it used instead."""

import datetime as dt
import re
from dataclasses import dataclass

from teras import tarikh

UNITS = {"day": 1, "week": 7, "month": 30.4375, "year": 365.25}
WORDS = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "eighteen": 18,
         "twenty-four": 24}
LAST = re.compile(r"\b(?:last|past|previous|recent|trailing)\s+(\d{1,4}|" + "|".join(WORDS) + r")?\s*(day|week|month|year)s?\b", re.I)
QUARTER = re.compile(r"\bQ([1-4])\s*(?:of\s+)?(?:FY\s*)?((?:19|20)\d\d)\b|\b((?:19|20)\d\d)\s*Q([1-4])\b", re.I)
YEAR = re.compile(r"\b(?:in|during|for|of|year|calendar year|FY)?\s*((?:19|20)\d\d)\b", re.I)
NAME = (r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
        r"\b\.?")
MONTH = re.compile(rf"\b{NAME}(?:\s+(?:of\s+)?((?:19|20)\d\d)\b|(?=\s*(?:to|and|through|until|-|–)\s*{NAME.replace('(', '(?:', 1)}\s+(?:19|20)\d\d))", re.I)
BARE = re.compile(rf"\b(in|during|since)\s+{NAME}(?!\s*\d)", re.I)
UNTIL = re.compile(rf"\b(?:before|until|till|prior to|up to)\s+(?:the\s+)?(?:end\s+of\s+)?(?:{NAME}\s+)?(?:19|20)\d\d\b", re.I)
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
THIS = re.compile(r"\b(this year|year to date|ytd|so far this year|this month|this quarter)\b", re.I)
SINCE = re.compile(r"\b(?:since|from|after)\b", re.I)


@dataclass(frozen=True)
class Period:
    start: dt.date
    end: dt.date
    label: str


def span(start, end):
    return f"from {start.isoformat()} to {end.isoformat()}"


def between(first, last, today, label):
    """From the first day to the last one, never past today; None when it lies wholly in the future."""
    return Period(first, min(last, today), label) if first <= min(last, today) else None


def month_end(year, month):
    return dt.date(year + (month == 12), month % 12 + 1, 1) - dt.timedelta(days=1)


def in_months(text, today):
    """"December 2026", "March 2026 to June 2026", "March to June 2026", "since May 2025"."""
    named = list(MONTH.finditer(text))
    last = next(int(m[2]) for m in reversed(named) if m[2])
    found = [(m.start(), int(m[2] or last), MONTHS.index(m[1].lower()[:3]) + 1) for m in named]
    found = list({held[1:]: held for held in reversed(found)}.values())[::-1]   # a filled-in period repeats its month
    (at, year, month), (_, last_year, last_month) = found[0], found[-1]
    first, end = dt.date(year, month, 1), month_end(last_year, last_month)
    if len(found) == 1 and (word := SINCE.search(text[:at])):
        first = end + dt.timedelta(days=1) if word.group().lower() == "after" else first
        return between(first, today, today, f"since {first.isoformat()}")
    return between(first, end, today, f"{first:%B} {year}" if len(found) == 1 else span(first, min(end, today)))


NAMED_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?"
DAY_SPAN = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s*(?:to|and|through|until|-|–)\s*(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({NAMED_MONTH})\s+((?:19|20)\d\d)\b", re.I)
MONTH_SPAN = re.compile(rf"\b({NAMED_MONTH})\s+(\d{{1,2}})(?:st|nd|rd|th)?\s*(?:to|and|through|until|-|–)\s*(\d{{1,2}})(?:st|nd|rd|th)?,?\s+((?:19|20)\d\d)\b", re.I)


def both_ends(text):
    """"1 to 15 October 2026" and "October 1-15, 2026" with the month and the year at both ends."""
    text = DAY_SPAN.sub(r"\1 \3 \4 to \2 \3 \4", text)
    return MONTH_SPAN.sub(r"\2 \1 \4 to \3 \1 \4", text)


def period(text, today, one_day=False):
    """The period the text names, or None. A single date is a period of one day only for a caller that asks for `one_day`."""
    text = both_ends(text or "")
    found = sorted(tarikh.dates(text, today))
    days = list(dict.fromkeys(day for _, day in found))   # a filled-in period repeats its dates
    if len(days) >= 2:
        start, end = sorted(days[:2])
        return Period(start, end, span(start, end))
    if found and SINCE.search(text[:found[0][0]]):
        return Period(found[0][1], today, f"since {found[0][1].isoformat()}")
    if not found and UNTIL.search(text):   # an end without a beginning is no period
        return None
    if not found and MONTH.search(text):
        return in_months(text, today)
    if m := THIS.search(text):
        word = m[1].lower()
        if "month" in word:
            start = today.replace(day=1)
        elif "quarter" in word:
            start = today.replace(month=(today.month - 1) // 3 * 3 + 1, day=1)
        else:
            start = today.replace(month=1, day=1)
        return Period(start, today, span(start, today))
    if m := LAST.search(text):
        count = m[1] or "1"
        number = int(count) if count.isdigit() else WORDS[count.lower()]
        if number == 0:
            return None
        start = today - dt.timedelta(days=round(number * UNITS[m[2].lower()]))
        return Period(start, today, f"the last {number} {m[2].lower()}{'s' if number != 1 else ''}")
    if m := QUARTER.search(text):
        quarter, year = (int(m[1]), int(m[2])) if m[1] else (int(m[4]), int(m[3]))
        start = dt.date(year, 3 * quarter - 2, 1)
        end = (dt.date(year + (quarter == 4), (3 * quarter) % 12 + 1, 1)) - dt.timedelta(days=1)
        return Period(start, min(end, today), f"Q{quarter} {year}")
    if found:   # its year is part of a date, not a period of its own
        return Period(found[0][1], found[0][1], f"on {found[0][1].isoformat()}") if one_day else None
    if m := BARE.search(text):
        month = MONTHS.index(m[2].lower()[:3]) + 1
        first = dt.date(today.year - (month > today.month), month, 1)
        since = m[1].lower() == "since"
        return Period(first, today, f"since {first.isoformat()}") if since else between(first, month_end(first.year, month), today, f"{first:%B} {first.year}")
    years = list(dict.fromkeys(int(y) for y in YEAR.findall(text) if 1990 <= int(y) <= today.year))   # a filled-in period repeats the year
    if len(years) == 1 and (word := SINCE.search(text[:text.index(str(years[0]))])):
        start = dt.date(years[0] + (word.group().lower() == "after"), 1, 1)
        return between(start, today, today, f"since {start.isoformat()}")
    if len(years) == 2 and re.search(rf"{years[0]}\s*(?:to|and|through|until|-|–)\s*{years[1]}", text) and years[0] < years[1]:
        end = min(dt.date(years[1], 12, 31), today)
        return Period(dt.date(years[0], 1, 1), end, span(dt.date(years[0], 1, 1), end))
    if len(years) == 1:
        start, end = dt.date(years[0], 1, 1), min(dt.date(years[0], 12, 31), today)
        return Period(start, end, str(years[0]))
    return None
