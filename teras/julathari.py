"""Several days named in one question: "2026-11-08 and 2026-11-09", "from 9 to 12 October 2025", "2 and 3 January 2027"."""
import datetime as dt
import re

from teras.tarikh import DATE, MON, dates

DAY = r"\d{1,2}(?:st|nd|rd|th)?"
TO = r"\s*(?:,\s*and\b|-|–|—|\bto\b|\buntil\b|\bthrough\b|\btill\b|\band\b|&|,)\s*"
ROW = rf"(?P<row>{DAY}(?:{TO}{DAY})+)"
MOST = 31
# "9 to 12 October 2025", "20, 21 and 22 December 2026". At most MOST days, so that a long list is not walked to its
# end from each of its days; `spread` refuses such a list.
BEFORE = re.compile(rf"(?<![\w.,:-])(?P<row>{DAY}(?:{TO}{DAY}){{1,{MOST - 1}}})\s+(?:of\s+)?{MON}(?!\w)(?P<year>,?\s+\d{{4}}\b)?")
RUN = re.compile(rf"(?<!\w){DAY}(?:(?:{TO}|\s*(?:,\s*)?\bor\b\s*){DAY})*+")
MONTH_NEXT = re.compile(rf"\s+(?:of\s+)?{MON}(?!\w)")
MONTH_BEFORE = re.compile(rf"\b{MON}\s+$")
AFTER = re.compile(rf"\b{MON}\s+{ROW}\b(?!\s*(?:{MON}|:|\d))(?:(?P<year>,?\s+\d{{4}}\b)|(?=\s*(?:[.,;?!)]|$|(?:in|for|at|and|or|UTC)\b)))")   # "October 9-12, 2025"
YEAR = re.compile(r"\s*,?\s*((?:19|20)\d\d)\b")
LINKED = re.compile(r"\W*(?:to|until|through|till|and|up\s+to)?\W*(?:on\s+)?(?:the\s+)?", re.I)
STRETCH = re.compile(r"(?:-|–|—|\bto\b|\buntil\b|\bthrough\b|\btill\b)", re.I)
BETWEEN = re.compile(r"\bbetween\s*$", re.I)


def spread(text):
    """The text with the month and the year behind every day of a short form: "9 to 12 October 2025" becomes "9 October 2025 to 12 October 2025".
    None when a row in front of a month has more numbers than a month has days."""
    def full(m):
        month = next(part for part in m.groups() if part and part.isalpha() and part != m["row"])
        return re.sub(DAY, lambda day: f" {re.match(r'[0-9]+', day[0])[0]} {month}{(m['year'] or '').replace(',', '')} ", m["row"]).strip()
    text = AFTER.sub(full, text)
    if any(MONTH_NEXT.match(text, m.end()) and len(re.findall(DAY, m[0])) > MOST for m in RUN.finditer(text)):
        return None
    return BEFORE.sub(full, text)


def read(text, today):
    """[days] in order when the text names two or more days beside each other, as a list or a stretch; else None. A day without a year takes the year of the next one."""
    text = spread(text)
    if text is None:
        return None
    found = dates(text, today)
    if not 2 <= len(found) <= MOST:
        return None
    spots = {m.start(): m for m in DATE.finditer(text)}
    if any(at not in spots for at, _ in found):
        return None
    held = [(spots[at], day) for at, day in found]
    year = YEAR.search(held[-1][0][0])
    if year:   # "28 December to 2 January 2027": the first day has no year of its own
        fixed = []
        for m, day in held:
            if not re.search(r"\d{4}", m[0]):
                day = day.replace(year=held[-1][1].year)
                day = day.replace(year=day.year - 1) if day > held[-1][1] else day
            fixed.append((m, day))
        held = fixed
    days = [held[0][1]]
    for (one, first), (two, last) in zip(held, held[1:], strict=False):
        between = text[one.end():two.start()]
        if not LINKED.fullmatch(between) or last <= first:
            return None
        whole = STRETCH.search(between) or BETWEEN.search(text[:one.start()])
        if whole and (last - first).days >= MOST:
            return None
        days += [first + dt.timedelta(days=step) for step in range(1, (last - first).days + 1)] if whole else [last]
    return days


def rows_of_days(text):
    """[(start, end)] of every row of numbers that names days: beside a month, or three numbers and more ("in 6, 12 and 24 hours")."""
    return [m.span() for m in RUN.finditer(text)
            if MONTH_NEXT.match(text, m.end()) or MONTH_BEFORE.search(text[max(0, m.start() - 15):m.start()]) or len(re.findall(DAY, m[0])) > 2]


def whole(days):
    """True when no day is left out between the first and the last."""
    return (days[-1] - days[0]).days + 1 == len(days)


def label(days):
    """"from 9 to 12 October 2025", "on 20 and 21 December 2026"."""
    first, last = days[0], days[-1]
    same = (first.year, first.month) == (last.year, last.month)
    start = f"{first.day}" if same else f"{first.day} {first:%B}" + (f" {first.year}" if first.year != last.year else "")
    if len(days) == 2 or not whole(days):
        near = (last.year, last.month)
        early = [f"{day.day}" if (day.year, day.month) == near else f"{day.day} {day:%B}" + (f" {day.year}" if day.year != last.year else "") for day in days[:-1]]
        return f"on {', '.join(early)} and {last.day} {last:%B %Y}"
    return f"from {start} to {last.day} {last:%B %Y}"
