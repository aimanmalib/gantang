"""What a question about filings asks beside a count: the latest one of a form, the one for a reporting period, or how things stood on a day."""
import datetime as dt
import re

from teras import tarikh, tempoh

LATEST = re.compile(r"\b(?:latest|newest|most\s+recent(?:ly)?|last\s+(?=(?:10|20|40|8|6|filed|filing|annual|quarterly|report))|filing\s+status"
                    r"|filing\s+currency|current\s+in\s+its"
                    r"|up[- ]to[- ]date|accession(?:\s+(?:numbers?|no\.?))?|which\s+fiscal\s+year|what\s+(?:fiscal\s+)?(?:year|period)\s+does)\b", re.I)
FILED = re.compile(r"\b(?:has|have|had|did)\b[^.?!]{0,80}\b(?:filed?|submitted|submit|been\s+filed|reached|arrived|appeared|landed)\b"
                   r"|\bis\b[^.?!]{0,80}\bon\s+(?:SEC\s+)?EDGAR\b", re.I)
COUNT = re.compile(r"\bhow\s+many\b(?!\s+days\b)|(?<!accession\s)\bnumber\s+of\b|\bcount\b(?!\s+returned)", re.I)
WEEKDAY = re.compile(r"\bweek\s?day\b|\bday\s+of\s+the\s+week\b", re.I)
PERIODIC = re.compile(r"\bperiodic\b", re.I)
AS_OF = re.compile(r"\b(?:as\s+(?:of|at)|by|until|up\s+to)\s+(?:the\s+end\s+of\s+)?$", re.I)
AS_OF_MONTH = re.compile(rf"\bas\s+(?:of|at)\s+(?:the\s+end\s+of\s+)?{tempoh.NAME}\s+((?:19|20)\d\d)\b", re.I)
UP_TO = re.compile(r"\b(?:the\s+)?(?:(?P<n>\d{1,2}|one|two|three|six|twelve)\s+)?(?P<unit>year|months?|weeks?|quarter)"
                   r"\s+(?:up\s+)?(?:to|ending|ended|until)\s+(?:on\s+)?$", re.I)
FOR_PERIOD = re.compile(r"\b(?P<kind>fiscal\s+year|financial\s+year|fiscal\s+quarter|quarter|(?:three|six|nine|twelve)\s+months|quarterly\s+period|year|period)\s+"
                        r"(?:that\s+)?(?:end(?:ed|ing|s)?|of\s+report)\s+(?:on\s+)?$", re.I)
NEAR_DAYS = 7   # a year of 52 or 53 weeks ends within a week of the month's end
COVERS = {"10-K": "fiscal year", "20-F": "fiscal year", "40-F": "fiscal year", "10-Q": "quarter"}


def as_of(text, today):
    """The day a question looks from ("as of 5 May 2026", "as of November 2026"), or None."""
    if m := AS_OF_MONTH.search(text):
        return min(tempoh.month_end(int(m[2]), tempoh.MONTHS.index(m[1].lower()[:3]) + 1), today)
    return next((min(day, today) for at, day in tarikh.dates(text, today) if AS_OF.search(text[:at])), None)


def up_to(text, today):
    """The period of "filed in the year to 9 May 2026": it ends on that day, or None. A fiscal year that ended is no period of filing."""
    for at, day in tarikh.dates(text, today):
        if (m := UP_TO.search(text[:at])) and not re.search(r"\b(?:fiscal|financial|for\s+the)\s+$", text[:m.start()] + text[m.start():m.start("unit")], re.I):
            count, unit = m["n"] or "1", m["unit"].lower().rstrip("s")
            count = int(count) if count.isdigit() else tempoh.WORDS[count.lower()]
            back = day - dt.timedelta(days=round(count * (91.3125 if unit == "quarter" else tempoh.UNITS[unit])))
            return tempoh.Period(back, min(day, today), tempoh.span(back, min(day, today)))
    return None


def reported(text, today, days):
    """The end of the reporting period a question names ("the quarter ended May 2, 2026"), or one of its dates that is the end of a filed period, or None."""
    held = tarikh.dates(text, today + dt.timedelta(days=60))
    for at, day in held:
        if FOR_PERIOD.search(text[:at]):
            return day
    return next((day for _, day in held if day.isoformat() in days), None)


def older_files(files, period):
    """The names of EDGAR's older files that can hold the report for a period: it is filed within a year and a half of its end."""
    last = (period + dt.timedelta(days=550)).isoformat()
    return [f"/{row['name']}" for row in files or [] if row["filingTo"] >= period.isoformat() and row["filingFrom"] <= last][:2]


def newest(rows, forms, until, period=None):
    """The newest filing of one of the forms up to a day; with a period, the one that reports on it (the original before its amendment)."""
    held = [row for row in rows if (not forms or row["form"] in forms) and row["filingDate"] <= until.isoformat()]
    if period:
        held = [row for row in held if row.get("reportDate") and abs((dt.date.fromisoformat(row["reportDate"]) - period).days) <= NEAR_DAYS]
    return max(held, key=lambda row: row["filingDate"], default=None)


def told(name, row, first="filed its latest"):
    """"Apple Inc. filed its latest 10-K on 2026-10-30, for the fiscal year ended 2026-09-26 (accession 0000320193-26-000100)"."""
    about = f", for the {COVERS[row['form'].removesuffix('/A')]} ended {row['reportDate']}" if row.get("reportDate") and row["form"].removesuffix("/A") in COVERS else ""
    return f"{name} {first} {row['form']} on {row['filingDate']}{about} (accession {row['accessionNumber']})"


def wants(question):
    """True when the question is about a certain filing, not about how many there are."""
    return bool(LATEST.search(question) or FILED.search(question)) and not COUNT.search(question)
