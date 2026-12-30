"""Calendar dates written in a question: 2027-01-05, 5 January 2027, Jan 5. A date in figures only (01/05/27) is not read, because its order is not known."""

import datetime as dt
import re

MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
MON = r"((?i:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec))(?i:uary|ruary|ch|il|e|y|ust|t|tember|ober|ember)?\.?"   # "6 decimals" is no day of December
DATE = re.compile(rf"\b(\d{{4}})-(\d{{2}})-(\d{{2}})\b|\b(\d{{1,2}})(?:st|nd|rd|th)?\s+{MON},?(?:\s+(\d{{4}}))?\b|\b{MON}\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(\d{{4}}))?")


def dates(text, today):
    """[(position, date)] in the order written. Without a year: the nearest one that is not more than 60 days ago."""
    found = []
    for m in DATE.finditer(text):
        try:
            if m[1]:
                day = dt.date(int(m[1]), int(m[2]), int(m[3]))
            else:
                number, month, year = (m[4], m[5], m[6]) if m[4] else (m[8], m[7], m[9])
                if month.lower()[:3] not in MONTHS:
                    continue
                day = dt.date(int(year) if year else today.year, MONTHS[month.lower()[:3]], int(number))
                if not year and day < today - dt.timedelta(days=60):
                    day = day.replace(year=today.year + 1)
        except ValueError:
            continue
        found.append((m.start(), day))
    return found
