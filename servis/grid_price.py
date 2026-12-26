"""Wholesale power price of a New York (NYISO) zone for one interval: day-ahead by the hour, or real-time by the dispatch interval."""
import csv
import datetime as dt
import io
import re
from zoneinfo import ZoneInfo

from teras.balasan import missing, reply

VERSION = "1.0.0"
METHOD = ("The zone is found by its NYISO name or a listed common name. The price is the zonal LBMP NYISO publishes in its daily CSV files, in US dollars per "
          "MWh. Day-ahead: the hour that begins at the time asked. Real-time: the dispatch interval that contains the time asked (NYISO stamps each "
          "interval with its end). A time without a zone offset is read as New York time; one with an offset or Z is converted to it.")
WHY_DISTINCT = "Reads the operator's own published LBMP for the exact interval, says whether it is day-ahead or real-time, and converts the time to market time."
EXAMPLE = "What was the day-ahead price for NYC zone at 2026-12-25 18:00?"
WHEN = re.compile(r"\b(\d{4}-\d{2}-\d{2})(?:[T ](\d{1,2}):(\d{2})(?::\d{2})?)?\s*(Z|[+-]\d{2}:?\d{2}|UTC|GMT)?", re.I)
HOUR = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b|\b(\d{1,2}):(\d{2})\b", re.I)


def zone_of(text, rule):
    """The NYISO zone the text names, by the longest listed name; None when none is named."""
    found = []
    for zone, names in rule["zones"].items():
        for name in [zone, *names]:
            if m := re.search(rf"(?<![\w.]){re.escape(name)}(?![\w])", text, re.I):
                found.append((-len(name), m.start(), zone))
    return min(found)[2] if found else None


def moment(text, market_zone):
    """The start of the interval asked, in market time, or None. "2026-12-25T18:00", "2026-12-25 18:00Z", "2026-12-25 at 6 pm"."""
    m = WHEN.search(text)
    if not m:
        return None
    day = dt.date.fromisoformat(m[1])
    hour, minute = (int(m[2]), int(m[3])) if m[2] else (None, 0)
    if hour is None and (h := HOUR.search(text[m.end():])):
        hour, minute = (int(h[1]) % 12 + (12 if h[3].lower() == "pm" else 0), int(h[2] or 0)) if h[1] else (int(h[4]), int(h[5]))
    if hour is None or hour > 23 or minute > 59:
        return None
    when = dt.datetime(day.year, day.month, day.day, hour, minute)
    offset = (m[4] or "").upper()
    if not offset:
        return when.replace(tzinfo=market_zone)
    if offset in ("Z", "UTC", "GMT"):
        return when.replace(tzinfo=dt.UTC).astimezone(market_zone)
    sign, digits = (1 if offset[0] == "+" else -1), offset[1:].replace(":", "")
    return when.replace(tzinfo=dt.timezone(sign * dt.timedelta(hours=int(digits[:2]), minutes=int(digits[2:])))).astimezone(market_zone)


def stamp(text):
    return dt.datetime.strptime(text.strip('"'), "%m/%d/%Y %H:%M:%S" if text.count(":") == 2 else "%m/%d/%Y %H:%M")


def price_at(body, zone, start, real_time):
    """(price, interval stamp) from one daily CSV, or (None, None)."""
    rows = [(stamp(row["Time Stamp"]), float(row["LBMP ($/MWHr)"])) for row in csv.DictReader(io.StringIO(body)) if row["Name"] == zone]
    naive = start.replace(tzinfo=None)
    if real_time:
        later = sorted(row for row in rows if row[0] > naive)
        return (later[0][1], later[0][0]) if later else (None, None)
    hour = naive.replace(minute=0)
    return next(((price, when) for when, price in rows if when == hour), (None, None))


async def answer(ask, client):
    rule = ask.options
    text = " ".join(part for part in (ask.get("node_or_zone"), ask.get("interval_start"), ask.question) if part)
    zone = zone_of(text, rule)
    if zone is None:
        return missing([f"a NYISO zone ({', '.join(rule['zones'])}); other markets are not read"], EXAMPLE, METHOD)
    market_zone = ZoneInfo(rule["market_time"])
    start = moment(ask.get("interval_start") or text, market_zone)
    if start is None:
        return missing(["the start of the interval, as a date and hour (2026-12-25 18:00)"], EXAMPLE, METHOD)
    real_time = bool(re.search(rule["real_time_words"], text, re.I))
    market = "real-time" if real_time else "day-ahead"
    source = "nyiso-rt" if real_time else "nyiso-dam"
    held = await client.fetch(source, path=f"/{start:%Y%m%d}{'realtime' if real_time else 'damlbmp'}_zone.csv", empty=404)
    body = held.body.decode("utf-8", "replace")
    price, when = price_at(body, zone, start, real_time) if body.startswith(('"Time Stamp"', "Time Stamp")) else (None, None)
    if price is None:
        return reply(f"NYISO has published no {market} price for {zone} at {start:%Y-%m-%d %H:%M} New York time. No figure is given.", verdict="not_published",
                     method=METHOD, confidence="single", fields={"lmp_usd_per_mwh": None, "node_or_zone": zone, "market": f"NYISO {market}",
                                                                  "interval_start": start.isoformat(), "currency": "USD"},
                     evidence=[held.evidence()], limitations=["Day-ahead prices appear the day before; real-time prices during the day itself."])
    notes = [] if re.search(rule["day_ahead_words"], text, re.I) or real_time else ["No market was named, so the day-ahead price is given."]
    if real_time:
        notes.append(f"The real-time interval is the one NYISO stamps {when:%H:%M:%S} (its end).")
    text = f"The {market} price for NYISO zone {zone} at {start:%Y-%m-%d %H:%M} New York time is ${price:,.2f} per MWh."
    return reply(text, value=price, unit="USD/MWh", method=METHOD, confidence="partial" if notes and not real_time else "single",
                 fields={"lmp_usd_per_mwh": price, "node_or_zone": zone, "market": f"NYISO {market}", "interval_start": start.isoformat(), "currency": "USD"},
                 evidence=[held.evidence(interval=when.isoformat())],
                 limitations=[*notes, "Zonal prices only; NYISO generator buses and other markets (PJM, ISO-NE, MISO, CAISO, ERCOT, Europe) are not read.",
                              "Real-time prices may be revised by NYISO after the day."])
