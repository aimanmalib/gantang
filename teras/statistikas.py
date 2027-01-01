"""Monthly figures of the US Bureau of Labor Statistics and the total public debt of the US Treasury: read when a question names the month, the quarter or the publisher."""
import calendar
import datetime as dt
import re
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple

from teras.tempatdalam import place_in
from teras.tetapan import sources

MONTHS = {name.lower(): number for names in (calendar.month_name, calendar.month_abbr) for number, name in enumerate(names) if name} | {"sept": 9}
NAMES = "|".join(sorted(MONTHS, key=len, reverse=True))
MONTH = re.compile(rf"\b(20\d\d)[- ]?M(1[0-2]|0?[1-9])\b|\b(20\d\d)-(1[0-2]|0[1-9])\b(?!-?\d)|\b({NAMES})\.?,?\s+(?:of\s+)?(20\d\d)\b", re.I)
QUARTER = re.compile(r"\bQ([1-4])\s*,?\s*(?:of\s+)?(20\d\d)\b|\b(20\d\d)[- ]?Q([1-4])\b|\b(first|second|third|fourth)\s+quarter\s+(?:of\s+)?(20\d\d)\b", re.I)
ORDINAL = ("first", "second", "third", "fourth")
DAY = re.compile(rf"\b(20\d\d)-(\d\d)-(\d\d)\b|\b(\d{{1,2}})\s+({NAMES})\.?,?\s+(20\d\d)\b|\b({NAMES})\.?\s+(\d{{1,2}}),?\s+(20\d\d)\b", re.I)
AMERICA = re.compile(r"\b(?:US|U\.S\.|USA|United\s+States|America(?:n|['’]s)?)(?![\w])")
BUREAU = re.compile(r"\b(?:US\s*)?BLS\b|\bBureau\s+of\s+Labor\s+Statistics\b", re.I)
OWNER = r"(?:US|U\.S\.|United\s+States|America(?:n|['’]s)?)(?:['’]s?)?"
DEBT = re.compile(rf"\btotal\s+public\s+debt(?:\s+outstanding)?\b|\bdebt\s+to\s+the\s+penny\b"
                  rf"|\b{OWNER}\s+(?:(?:total|gross|outstanding|overall)\s+){{0,2}}(?:national|federal|public)\s+debt\b"
                  rf"|\b(?:national|federal|public)\s+debt\s+of\s+(?:the\s+)?(?:US|U\.S\.|United\s+States|America)(?!\w)", re.I)
FISCAL = re.compile(r"\bfiscal\s+(?:year|quarter)|\bFY\s?\d", re.I)
SHARE = re.compile(r"%\s+of\s+GDP|\bpercent(?:age)?\s+of\s+GDP\b|\bto[- ]GDP\b|\bper\s+(?:capita|person|head)\b", re.I)
OTHER_FORM = re.compile(r"\b(?:youth|teen\w*|female|women|male|men|black|hispanic|asian|white|veterans?|state|U-?[1-6]|not\s+seasonally|unadjusted|NSA"
                        r"|core|monthly\s+(?:change|rise|fall|increase|decrease|drop)|(?<!\w)monthly(?=[^.?!]{0,30}\b(?:inflation|CPI))"
                        r"|month[- ](?:over|on)[- ]month|MoM|index|excluding|food|energy|people|persons)\b", re.I)


class Told(NamedTuple):
    text: str
    value: float | None
    unit: str
    fields: dict
    sure: str


def months_of(text):
    """[(year, month)] of the months named, the earliest first."""
    return sorted({(int(m[1] or m[3] or m[6]), int(m[2] or m[4] or MONTHS[m[5].lower()])) for m in MONTH.finditer(text)})


def day_of(text, today):
    """The one day, or the end of the one quarter or month, that the text names; today when it names no time; None when it names several or the end is still ahead."""
    days = set()
    for m in DAY.finditer(text):
        year, month, day = (m[1], m[2], m[3]) if m[1] else (m[6], MONTHS[m[5].lower()], m[4]) if m[4] else (m[9], MONTHS[m[7].lower()], m[8])
        try:
            days.add(dt.date(int(year), int(month), int(day)))
        except ValueError:
            return None
    rest = DAY.sub(" ", text)
    for m in QUARTER.finditer(rest):
        quarter = int(m[1] or m[4] or ORDINAL.index(m[5].lower()) + 1)
        days.add(end_of(int(m[2] or m[3] or m[6]), quarter * 3))
    rest = QUARTER.sub(" ", rest)
    days |= {end_of(int(m[1] or m[3] or m[6]), int(m[2] or m[4] or MONTHS[m[5].lower()])) for m in MONTH.finditer(rest)}
    if not days and (years := set(re.findall(r"\b(20\d\d)\b", rest))):
        days = {end_of(int(year), 12) for year in years}
    day = today if not days else days.pop() if len(days) == 1 else None
    return day if day and day <= today else None


def end_of(year, month):
    return dt.date(year, month, calendar.monthrange(year, month)[1])


def series_of(text, rule):
    """(name, entry) of the one monthly series the text names, or None."""
    held = [(name, entry) for name, entry in rule["bls"].items() if any(re.search(rf"(?<!\w)(?:{word})(?!\w)", text, re.I) for word in entry["words"])]
    return held[0] if held else None


async def debt(client, text, today):
    if FISCAL.search(text) or SHARE.search(text) or (day := day_of(text, today)) is None:
        return None
    held = await client.fetch("treasury-debt", params={"filter": f"record_date:lte:{day.isoformat()}", "sort": "-record_date", "page[size]": 1})
    row = next(iter(held.json().get("data") or []), None)
    if not row or (day - dt.date.fromisoformat(row["record_date"])).days > 10:
        return None
    total, on = Decimal(row["tot_pub_debt_out_amt"]), dt.date.fromisoformat(row["record_date"])
    public, inside = (Decimal(row[key]) if row.get(key) not in (None, "null") else None for key in ("debt_held_public_amt", "intragov_hold_amt"))
    parts = f" Debt held by the public was ${public / 10**12:,.2f} trillion and intragovernmental holdings ${inside / 10**12:,.2f} trillion." if public and inside else ""
    return Told(f"US total public debt outstanding was ${total / 10**12:,.2f} trillion (${total:,.2f}) on {on.day} {on:%B %Y}, by the US Treasury (Debt to the Penny).{parts}",
                float(total), "US dollars", {"series": "Debt to the Penny", "as_of": on.isoformat()}, "single"), held


def key_held():
    """The key of the Bureau's API from the file named in the settings, or None. It is read at every call and written nowhere."""
    try:
        return Path(sources()["bls"]["key_file"]).read_text(encoding="utf-8").strip() or None
    except (OSError, UnicodeDecodeError):
        return None


async def asked_of(client, entry, start=None, end=None):
    """One reading of a series: with a key from version 2 of the API, the key in the body and never in the address; else from version 1."""
    if key := key_held():
        year = client.now().year
        return await client.fetch("bls-key", payload={"seriesid": [entry["id"]], "startyear": str(start or year - 3), "endyear": str(end or year), "registrationkey": key})
    if start is None:
        return await client.fetch("bls", path=f"/{entry['id']}")
    return await client.fetch("bls", path="/", payload={"seriesid": [entry["id"]], "startyear": str(start), "endyear": str(end)})


async def rows_of(client, entry, need, today):
    """({(year, month): value}, reading) of a series that reaches back to `need`. The plain reading holds about three years; older months are asked ten fixed years at a
    time, so that many questions share one of the 25 readings a day."""
    for recent in (True, False) if not need or need[0] >= today.year - 3 else (False,):
        if recent:
            held = await asked_of(client, entry)
        else:
            start = 2000 + (need[0] - 2000) // 9 * 9
            held = await asked_of(client, entry, start, min(start + 9, today.year))
        rows = {(int(row["year"]), int(row["period"][1:])): row["value"] for series in (held.json().get("Results") or {}).get("series", [])
                for row in series["data"] if re.fullmatch(r"M(?:0[1-9]|1[0-2])", row["period"]) and re.fullmatch(r"-?[\d.]+", row["value"])}
        if rows and (not need or need >= min(rows)):
            break
    return rows, held


async def monthly(client, text, asked, rule, today, earlier=None):
    """A month of a BLS series. `asked` = (year, month), or None for the newest."""
    if not (named := series_of(text, rule)) or OTHER_FORM.search(re.sub(r"(?i)consumer price index", " ", text)):
        return None
    if any(place in text for place in rule["places"]) or place_in(text, rule):   # a state or a city has a series of its own, which is not read here
        return None
    name, entry = named
    need = asked and min(asked, earlier or asked)
    need = (need[0] - 1, need[1]) if need and entry.get("yearly_change") else need
    rows, held = await rows_of(client, entry, need, today)
    if not rows or need and need < min(rows) or earlier and asked[0] > need[0] + 9:   # older than the reading holds: the yearly source answers
        return None
    newest = max(rows)
    when = asked or newest
    said = f"{calendar.month_name[when[1]]} {when[0]}"
    source = f"by the US Bureau of Labor Statistics ({entry['title']}, {entry['id']})"
    more = {"series": entry["id"], "as_of": f"{when[0]}-{when[1]:02d}"}
    if when not in rows:
        last = f"{calendar.month_name[newest[1]]} {newest[0]}"
        return Told(f"No {name} for {said} is published {source}; the newest is {figure(rows[newest], entry)} in {last}.", None, entry["unit"], more, "partial"), held
    if earlier:
        first, last = (rate_of(rows, month, entry) for month in (earlier, when))
        if first is None or last is None:
            absent = earlier if first is None else when
            return Told(f"The {name} cannot be compared: no figure for {calendar.month_name[absent[1]]} {absent[0]} is published {source}.", None,
                        entry["unit"], more, "partial"), held
        gap = last - first
        moved = f"{'rose' if gap > 0 else 'fell'} by {abs(gap)} percentage points" if gap else "did not change"
        return Told(f"The {name} in the United States {moved}, from {first}% in {calendar.month_name[earlier[1]]} {earlier[0]} to "
                    f"{last}% in {said}, {source}.", float(last), entry["unit"], more | {"earlier_value": float(first)}, "single"), held
    if entry.get("yearly_change"):
        before = (when[0] - 1, when[1])
        if before not in rows:
            return Told(f"The {name} for {said} cannot be worked out: no index for {calendar.month_name[before[1]]} {before[0]} is published {source}.", None, "percent", more,
                        "partial"), held
        rise = (Decimal(rows[when]) / Decimal(rows[before]) - 1) * 100
        return Told(f"The {name} in the United States was {rise:.1f}% over the 12 months to {said}, {source}: the index went from {rows[before]} to {rows[when]}.",
                    float(round(rise, 1)), "percent", more | {"index": float(rows[when])}, "single"), held
    return Told(f"The {name} in the United States was {figure(rows[when], entry)} in {said}, {source}.", float(rows[when]), entry["unit"], more, "single"), held


def rate_of(rows, when, entry):
    """The rate of a month in per cent, for the price index its rise over twelve months; None when a figure is missing."""
    before = (when[0] - 1, when[1])
    if when not in rows or entry.get("yearly_change") and before not in rows:
        return None
    return Decimal(rows[when]) if not entry.get("yearly_change") else ((Decimal(rows[when]) / Decimal(rows[before]) - 1) * 100).quantize(Decimal("0.1"))


def figure(value, entry):
    return f"{value}%" if entry["unit"] == "percent" else value


async def read(client, country, indicator, question, rule, today):
    """(Told, reading) for a US month or the US public debt, or None: the yearly series of the World Bank answers then."""
    text = f"{indicator}. {question}"
    if country and not AMERICA.search(country.upper() if len(country) <= 3 else country):
        return None
    if DEBT.search(text) and (country or AMERICA.search(question)):
        return await debt(client, question, today)
    months, latest = months_of(question), BUREAU.search(question) and not re.search(r"\b20\d\d\b", question)
    if not (country or AMERICA.search(question) or BUREAU.search(question)) or not (months or latest) or len(months) > 2:
        return None
    return await monthly(client, f"in {country}. {text}", months[-1] if months else None, rule, today, months[0] if len(months) == 2 else None)
