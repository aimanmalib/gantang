"""A period written in a question: "last 12 months", "past 90 days", "2025", "Q3 2026", "since 1 March 2026", "2026-01-01 to 2026-06-30", "this year".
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
THIS = re.compile(r"\b(this year|year to date|ytd|so far this year|this month|this quarter)\b", re.I)
SINCE = re.compile(r"\b(?:since|from|after)\b", re.I)


@dataclass(frozen=True)
class Period:
    start: dt.date
    end: dt.date
    label: str


def span(start, end):
    return f"from {start.isoformat()} to {end.isoformat()}"


def period(text, today):
    """The period the text names, or None."""
    text = text or ""
    found = sorted(tarikh.dates(text, today))
    if len(found) >= 2:
        start, end = sorted([found[0][1], found[1][1]])
        return Period(start, end, span(start, end))
    if found and SINCE.search(text[:found[0][0]]):
        return Period(found[0][1], today, f"since {found[0][1].isoformat()}")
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
    years = [int(y) for y in YEAR.findall(text) if 1990 <= int(y) <= today.year]
    if len(years) == 1:
        start, end = dt.date(years[0], 1, 1), min(dt.date(years[0], 12, 31), today)
        return Period(start, end, str(years[0]))
    return None
