"""Day-ahead prices of whole European market areas: one interval, a stretch of hours, a whole day. SMARD publishes a file per area and week, Elering the days asked.

A question can ask more than one interval: the mean of a morning, the cheapest three hours in a row, the dearest hour, or a price beside the day's average."""
import datetime as dt
import re
from collections import defaultdict
from dataclasses import dataclass, field

from teras import lalu, tarikh
from teras.klien import SourceDown

COUNT = {word: value for value, word in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}
LOW = r"cheapest|lowest(?:[- ]priced)?|least\s+expensive"
HIGH = r"dearest|priciest|(?:most|highest)[- ](?:expensive|priced)|highest"
STRETCH = re.compile(rf"\b(?:(?P<low>{LOW})|(?P<high>{HIGH}))\b[^.?!\d]{{0,40}}?(?:\b(?P<count>\d{{1,2}}|{'|'.join(COUNT)})[- ]?(?:consecutive\s+|straight\s+)?(?:hours?|h)\b"
                     r"|\b(?P<single>hour(?:ly)?)\b)", re.I)
EXTREME = re.compile(rf"\b(?:(?P<low>{LOW}|minimum)|(?P<high>{HIGH}|maximum))\b\s+(?:(?:day[- ]ahead|spot|power|electricity|wholesale|quarter[- "
    r"]hour(?:ly)?)\s+)*(?P<single>prices?)\b", re.I)
CLOCK = r"(\d{1,2})(?::(\d\d))?\s*(am|pm|a\.m\.|p\.m\.)?"
SWAPPED = re.compile(rf"\b(?P<count>\d{{1,2}}|{'|'.join(COUNT)})\s+(?:(?:consecutive|straight|successive)\s+hours|hours\s+(?:in\s+a\s+row|running))\b"
                     rf"[^.?!\d]{{0,30}}?\b(?:(?P<low>{LOW})|(?P<high>{HIGH}))\b", re.I)
SPAN = re.compile(rf"\b(?:from|between)\s+{CLOCK}\s*(?:to|and|until|till|-|–)\s*{CLOCK}(?![\d%])", re.I)
MEAN = re.compile(r"\b(?:average|mean|averaged)\b", re.I)
WHOLE_DAY = re.compile(r"\b(?:daily|day(?:['’]s)?|base[- ]?load)\s+(?:average|mean|price)\b|\b(?:average|mean)\b[^.?!]{0,60}\b(?:day|on)\b", re.I)
BESIDE = re.compile(r"\b(?:above|below|higher|lower|cheaper|dearer|more expensive|over|under|compar\w+|against|versus)\b[^.?!]{0,40}\b(?:average|mean)\b", re.I)
QUARTER = re.compile(r"\b(?:15|fifteen)[- ]?min\w*\b|\bquarter[- ]?hour\w*\b", re.I)
DAYS = re.compile(r"\b\d{1,2}(?:st|nd|rd|th)?\s*(?:to|-|–|until|till|and|through)\s*\d{1,2}(?:st|nd|rd|th)?"
                  r"\s+(?:of\s+)?(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)", re.I)
IN_UTC = re.compile(r"\d\s*(?:UTC|GMT|Z)\b")
HOUR = dt.timedelta(hours=1)


@dataclass(frozen=True)
class Told:
    """`text` without its first word "The", the mean price in EUR per MWh, the first interval, and what goes beside them."""
    text: str
    price: float
    start: dt.datetime
    reading: object
    notes: list = field(default_factory=list)
    details: dict = field(default_factory=dict)


def euros(value):
    return f"{'-' if round(value, 2) < 0 else ''}€{abs(value):,.2f}"


async def smard(client, area, day):
    """({start: price}, reading): the quarter hours of the local week the day lies in. A file is named by the Monday it begins with, in milliseconds."""
    monday = dt.datetime.combine(day.date() - dt.timedelta(days=day.weekday()), dt.time(), day.tzinfo)
    reading = await client.fetch("smard", path=f"/{area}/DE/{area}_DE_quarterhour_{round(monday.timestamp() * 1000)}.json", empty=404)
    try:
        rows = reading.json().get("series") or []
    except SourceDown:   # a week without a file is answered with a page
        rows = []
    return {dt.datetime.fromtimestamp(at / 1000, dt.UTC): price for at, price in rows if price is not None}, reading


async def elering(client, area, day):
    first = dt.datetime.combine(day.date(), dt.time(), day.tzinfo).astimezone(dt.UTC)
    last = dt.datetime.combine(day.date() + dt.timedelta(days=1), dt.time(), day.tzinfo).astimezone(dt.UTC) - dt.timedelta(seconds=1)
    reading = await client.fetch("elering", params={"start": f"{first:%Y-%m-%dT%H:%M:%SZ}", "end": f"{last:%Y-%m-%dT%H:%M:%SZ}"})
    rows = ((reading.json().get("data") or {}).get(area)) or []
    return {dt.datetime.fromtimestamp(row["timestamp"], dt.UTC): row["price"] for row in rows}, reading


def by_hour(table, day):
    """{start of the hour: mean price} of one local day, in order. An hour counts only with all its quarters; before October 2025 there is one price an hour."""
    held = defaultdict(list)
    for at, price in table.items():
        if at.astimezone(day.tzinfo).date() == day.date():
            held[at.replace(minute=0)].append(price)
    size = max(map(len, held.values()), default=0)
    return {at: sum(prices) / size for at, prices in sorted(held.items()) if len(prices) == size}


def whole_day(day):
    """How many hours the local day has: 23 or 25 when the clocks change."""
    first, last = (dt.datetime.combine(day.date() + dt.timedelta(days=add), dt.time(), day.tzinfo) for add in (0, 1))
    return round((last.astimezone(dt.UTC) - first.astimezone(dt.UTC)) / HOUR)


def day_of(question, given, zone, now):
    """The local day a question asks about, from its own date first, then from the parameter."""
    for text in (question, given):
        if found := tarikh.dates(text, now.date()):
            return dt.datetime.combine(found[0][1], dt.time(), zone)
        if moment := lalu.moment_in(text, now):
            return dt.datetime.combine(moment[0].astimezone(zone).date(), dt.time(), zone)
    return None


def between(question, day):
    """(first moment, last moment) of "between 9:00 and 13:00" on the day, or None. A bare "from 3 to 5" is no time of day."""
    text = re.sub(r"\b(?:from|between)\s+midnight\b", "from 12 am", re.sub(r"\bnoon\b", "12 pm", tarikh.DATE.sub(" ", question), flags=re.I), flags=re.I)
    m = SPAN.search(re.sub(r"\bmidnight\b", "24:00", text, flags=re.I))
    if not m or not (m[2] or m[5] or m[3] or m[6]):
        return None
    first, last = lalu.clock(m[1], m[2], 0, m[3] or m[6]), lalu.clock(m[4] if m[4] != "24" else "0", m[5], 0, m[6])
    if not first or not last:
        return None
    zone = dt.UTC if IN_UTC.search(question) else day.tzinfo
    start, end = (dt.datetime.combine(day.date(), part[0], zone) for part in (first, last))
    return start.astimezone(dt.UTC), (end if end > start else end + dt.timedelta(days=1)).astimezone(dt.UTC)


def clock(moment, zone):
    return f"{moment.astimezone(zone):%H:%M}"


async def several(client, read, area, label, place, question, given, zone):
    """The answer for a question about more than one interval, or None when it asks for one."""
    run, day = SWAPPED.search(question) or STRETCH.search(question), day_of(question, given, zone, client.now())
    if day is None or DAYS.search(question):
        return None
    window = between(question, day) if MEAN.search(question) else None
    priced = None if run or window else EXTREME.search(question)   # "the lowest price of the day": no hour is named
    timed = bool(re.search(r"\b\d{1,2}:\d\d\b|\b\d{1,2}\s*[ap]\.?m\b|\bhour[- ]ending\b|\b\d{1,2}\s*(?:to|-|–)\s*\d{1,2}\s*h\b", question, re.I))
    if not (run or window or priced and not timed or (WHOLE_DAY.search(question) and not timed)):
        return None
    table, reading = await read(client, area, day)
    hours = by_hour(table, day)
    if not hours:
        return Told(f"no day-ahead price for {label} on {day:%Y-%m-%d} is published", None, day, reading)
    mean = sum(hours.values()) / len(hours)
    notes = [] if len(hours) == whole_day(day) else [f"Only {len(hours)} hours of the day are published so far."]
    if window:
        first, last = window
        prices = [price for at, price in table.items() if first <= at < last]
        size = len([at for at in table if at.replace(minute=0) == min(table)]) or 1
        if len(prices) < (last - first) / HOUR * size - 0.01:
            return Told(f"day-ahead prices for {label} are not published for all of {clock(first, zone)} to {clock(last, zone)}", None, day, reading)
        value = sum(prices) / len(prices)
        text = f"average day-ahead price for {label} from {clock(first, zone)} to {clock(last, zone)} {place} time on {day:%Y-%m-%d} was {euros(value)} per MWh"
        return Told(text, value, first, reading, notes, {"interval_end": last.isoformat(), "lowest": min(prices), "highest": max(prices)})
    if priced and not timed:
        return extreme(priced, table, hours, day, (label, place), zone, reading, notes, mean)
    if run:
        size = 1 if run.groupdict().get("single") else COUNT.get(run["count"].lower()) or int(run["count"])
        starts = [at for at in hours if all(at + HOUR * step in hours for step in range(size))]
        if not 0 < size <= 24 or not starts:
            return None
        means = {at: sum(hours[at + HOUR * step] for step in range(size)) / size for at in starts}
        at = (min if run["low"] else max)(means, key=means.get)
        word, end = "cheapest" if run["low"] else "most expensive", at + HOUR * size
        kind = "hour" if size == 1 else f"{size}-hour stretch"
        text = f"{word} {kind} for {label} on {day:%Y-%m-%d} was {clock(at, zone)} to {clock(end, zone)} {place} time, at {euros(means[at])} per MWh"
        notes.append("Stretches that start on the hour are compared, by the mean of their hours.")
        return Told(text + (" on average" if size > 1 else ""), means[at], at, reading, notes, {"interval_end": end.isoformat(), "day_average": round(mean, 2)})
    text = f"average day-ahead price for {label} on {day:%Y-%m-%d} was {euros(mean)} per MWh"
    return Told(text, mean, day, reading, notes, {"lowest_hour": round(min(hours.values()), 2), "highest_hour": round(max(hours.values()), 2)})


def extreme(priced, table, hours, day, names, zone, reading, notes, mean):
    """The lowest or the highest price of the day: of its quarter hours where the market has them, and of the whole hour beside it."""
    (label, place), pick, word = names, *((min, "lowest") if priced["low"] else (max, "highest"))
    prices = {at: price for at, price in table.items() if at.astimezone(zone).date() == day.date()}
    at, hour = pick(sorted(prices), key=prices.get), pick(hours, key=hours.get)
    step = dt.timedelta(minutes=15) if len(prices) > len(hours) else HOUR
    text = f"{word} day-ahead price for {label} on {day:%Y-%m-%d} was {euros(prices[at])} per MWh, from {clock(at, zone)} to {clock(at + step, zone)} {place} time"
    alike = sum(price == prices[at] for price in prices.values())
    text += f" (the first of {alike} intervals at that price)" if alike > 1 else ""
    if step < HOUR:
        text += (f"; the {'cheapest' if priced['low'] else 'most expensive'} whole hour was {clock(hour, zone)} to {clock(hour + HOUR, zone)}, at {euros(hours[hour])} on "
            f"average")
    return Told(text, prices[at], at, reading, notes, {"interval_end": (at + step).isoformat(), "day_average": round(mean, 2)})


async def one(client, area, start, question):
    """(price, mean of the day or None, note, reading) at one moment: the quarter hour when it is asked or the time is not on the hour, else the mean of the hour."""
    table, reading = await smard(client, area, start)
    begin = start.astimezone(dt.UTC)
    quarter = table.get(begin.replace(minute=begin.minute // 15 * 15, second=0, microsecond=0))
    hours = by_hour(table, start)
    mean = sum(hours.values()) / len(hours) if len(hours) == whole_day(start) else None
    if quarter is None or QUARTER.search(question) or begin.minute:
        return quarter, mean, "", reading
    price = hours.get(begin.replace(minute=0, second=0, microsecond=0))
    note = "" if price is None or abs(price - quarter) < 0.005 else f"; that is the mean of the hour, whose first quarter hour was {euros(quarter)}"
    return (quarter if price is None else price), mean, note, reading


def beside(question, price, mean):
    """"above the day's average of ..." for a question that asks it, else ""."""
    if mean is None or not BESIDE.search(question):
        return ""
    side = "equal to" if abs(price - mean) < 0.005 else "above" if price > mean else "below"
    return f", {side} the day's average of {euros(mean)}"
