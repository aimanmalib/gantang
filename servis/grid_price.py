"""Wholesale power price for one interval or a stretch of hours: NYISO zones, CAISO hubs and nodes, and the day-ahead price of 19 European market areas."""

import csv
import datetime as dt
import io
import re
from functools import partial
from zoneinfo import ZoneInfo

from teras import hargagb, lalu, pasaran, pasarzon, pecahanlmp
from teras.ambang import decided
from teras.balasan import missing, reply

VERSION = "2.1.0"
METHOD = (
    "The market is named in the question, or follows from the zone or node. NYISO: zonal LBMP from its daily CSV files, and from the monthly archive for older days. "
    "CAISO: LMP of the hub or node from OASIS (PRC_LMP day-ahead, PRC_INTVL_LMP real-time). Estonia, Latvia, Lithuania, Finland: the Nord Pool day-ahead price Elering "
    "publishes, in euros. Germany/Luxembourg, Austria, Belgium, Czechia, Denmark, France, Hungary, the Netherlands, southern Norway, Poland, Slovenia, "
    "southern Sweden and Switzerland: the day-ahead price that the German Bundesnetzagentur publishes on SMARD, by the hour (the mean of its quarters) or the quarter hour "
    "when that is asked. For the European areas also the mean over the hours named, the cheapest or dearest hours in a row, and the day's average. Day-ahead: the hour, or in "
    "the Nord Pool areas since October 2025 the quarter hour, that contains the time asked. "
    "Great Britain: the system price of a settlement period, from Elexon. "
    "Real-time: the dispatch interval that contains it. A time without a zone is read as market time. "
    "Energy + congestion + loss given in the question are added without reading a market."
)
WHY_DISTINCT = "Reads the operator's own published price for the exact interval, years back, says whether it is day-ahead or real-time, and converts the time to market time."
UNREAD = "PJM, ISO-NE, MISO, ERCOT and the European areas not named in the method are not read."
EXAMPLE = "What was the CAISO day-ahead price at SP15 on 2025-06-01 at 18:00?"
WHEN = re.compile(r"\b(\d{4}-\d{2}-\d{2})(?:[T ](\d{1,2}):(\d{2})(?::\d{2}(?:\.\d+)?)?)?\s*(Z|[+-]\d{2}:?\d{2}|UTC|GMT)?", re.I)
HOUR = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b|\b(\d{1,2}):(\d{2})\b", re.I)
ENDING = re.compile(r"\b(?:hour[- ]ending|HE)\s*(\d{1,2})\b", re.I)
STAMPED = re.compile(r"\b(?:time[- ]?stamp(?:ed)?|stamped)\b", re.I)   # NYISO stamps a real-time interval with its end
CLOSING = re.compile(r"\b(?:interval|minutes?)\s+(?:that\s+)?end(?:s|ing|ed)\b|\bending\s+(?:at\s+)?\d{1,2}:\d{2}", re.I)
FIVE = dt.timedelta(minutes=5)
PART = r"\b(?:{})\b[^.\d$-]{{0,30}}(-?\s?\$?-?\d+(?:\.\d+)?)"
PARTS = {name: re.compile(PART.format(words), re.I) for name, words in (("energy", "energy|MCE"), ("congestion", "congestion|MCC"), ("loss", "loss(?:es)?|MCL"))}


def moment(text, market_zone, now):
    """The start of the interval asked, in market time, or None. "2026-12-25T18:00", "25 December 2026 at 6 pm", "2026-12-25 HE18"."""
    m = WHEN.search(text)
    if not m or m[2] is None:
        ending = ENDING.search(text)
        found = lalu.moment_in(HOUR.sub(" ", text) if ending else text, now)
        if found is None:
            return None
        when, timed = found
        if not ending and lalu.HOURS.search(text):   # "5 hours ago" is counted in UTC; prices are kept per hour
            return when.replace(minute=0, second=0, microsecond=0).astimezone(market_zone)
        if ending and 1 <= int(ending[1]) <= 24:
            return when.replace(hour=int(ending[1]) - 1, minute=0, tzinfo=market_zone)
        if not timed:  # a time that does not stand beside the date
            hour = HOUR.search(text)
            if not hour:
                return None
            clock = lalu.clock(hour[1] or hour[4], hour[2] or hour[5], 0, hour[3])
            if clock is None:
                return None
            when = dt.datetime.combine(when.date(), clock[0], dt.UTC)
        return when.astimezone(market_zone) if re.search(r"\d\s*(?:UTC|GMT|Z)\b|(?<!\d)1\d{9}(?!\d)", text) else when.replace(tzinfo=market_zone)
    day = dt.date.fromisoformat(m[1])
    hour, minute = int(m[2]), int(m[3])
    if hour > 23 or minute > 59:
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
    """(price, interval stamp) from one daily CSV, or (None, None). A real-time row is stamped with the end of its interval."""
    rows = [(stamp(row["Time Stamp"]), float(row["LBMP ($/MWHr)"])) for row in csv.DictReader(io.StringIO(body)) if row["Name"] == zone]
    naive = start.replace(tzinfo=None)
    if real_time:
        later = sorted(row for row in rows if row[0] > naive)
        return (later[0][1], later[0][0]) if later else (None, None)
    hour = naive.replace(minute=0)
    return next(((price, when) for when, price in rows if when == hour), (None, None))


async def nyiso(client, zone, start, real_time):
    """(price, interval stamp, reading). The daily file stays for some days; after that the day is in the archive of its month."""
    source, kind = ("nyiso-rt", "realtime") if real_time else ("nyiso-dam", "damlbmp")
    held = await client.fetch(source, path=f"/{start:%Y%m%d}{kind}_zone.csv", empty=404)
    if not held.body.startswith((b'"Time Stamp"', b"Time Stamp")) and start < client.now():
        day = f"{start:%Y%m%d}"
        held = await client.fetch(source, path=f"/{start:%Y%m}01{kind}_zone_csv.zip", empty=404, shrink=partial(pasaran.opened, day=day), part=day)
    body = held.body.decode("utf-8", "replace")
    price, when = price_at(body, zone, start, real_time) if body.startswith(('"Time Stamp"', "Time Stamp")) else (None, None)
    return price, when, held


def added(question):
    """The reply for an LMP whose three parts stand in the question, or None."""
    found = {name: pattern.search(question) for name, pattern in PARTS.items()}
    if not all(found.values()):
        return None
    parts = {name: float(re.sub(r"[\s$]", "", match[1])) for name, match in found.items()}
    total = round(sum(parts.values()), 6)
    return reply(
        f"The LMP is {'-' if total < 0 else ''}${abs(total):,.2f} per MWh.",
        value=total,
        unit="USD/MWh",
        method=METHOD,
        confidence="computed",
        fields={"lmp_usd_per_mwh": total, "node_or_zone": None, "market": None, "interval_start": None, "currency": "USD"},
        components=parts,
        limitations=[f"Energy {parts['energy']} + congestion {parts['congestion']} + loss {parts['loss']}, as given in the question; no market was read."],
    )


def market_of(given, text, rule):
    """(market, zone or node or None). A market word decides; without one, the parameter's name, then the question's."""
    lists = {"nyiso": rule["zones"], "caiso": rule["caiso_nodes"], "elering": rule["areas"], "smard": rule["smard_areas"]}
    named = [market for market, entry in rule["markets"].items() if re.search(entry["words"], f"{given} {text}", re.I)]
    for market in named or lists:
        for part in (given, text):
            if part and (zone := pasaran.node_of(part, lists[market], written=market == "caiso")):
                return market, zone
    return (named[0] if named else None), None


async def answer(ask, client):
    body = decided(ask.question, await priced(ask, client))
    if body.get("value") is not None and re.match(r"\W*(?:is|was|did|does|were)\b[^?]*\b(?:negative|below zero)\b", ask.question, re.I) and body["answer"].startswith("The "):
        body["answer"] = f"{'Yes' if body['value'] < 0 else 'No'}, the{body['answer'][3:]}"
    return body


async def priced(ask, client):
    rule = ask.options
    text = " ".join(part for part in (ask.get("node_or_zone"), ask.get("interval_start"), ask.question) if part)
    if found := added(ask.question):
        return found
    if found := await hargagb.read(client, ask.get("node_or_zone"), ask.get("interval_start"), ask.question, METHOD):
        return found
    whole = f"{ask.get('node_or_zone')} {ask.question}"
    other = re.search(rule["unread_markets"], whole)
    if other and not any(re.search(entry["words"], whole, re.I) for entry in rule["markets"].values()):   # a northern hub of Texas is not the zone NORTH of New York
        return reply(f"Cannot tell: prices of {other[0]} are not read here, so no figure is given.", verdict="insufficient_input", method=METHOD, confidence="none",
                     fields=dict.fromkeys(("lmp_usd_per_mwh", "node_or_zone", "market", "interval_start", "currency")),
                     missing=["a market this service reads"], limitations=[UNREAD])
    market, zone = market_of(ask.get("node_or_zone"), ask.question, rule)
    if zone is None:
        names = {"nyiso": list(rule["zones"]), "caiso": list(rule["caiso_nodes"]), "elering": ["Estonia", "Latvia", "Lithuania", "Finland"],
                 "smard": [names[0] for names in rule["smard_areas"].values()]}
        known = names[market] if market else [f"NYISO: {', '.join(names['nyiso'])}", "CAISO: NP15, SP15, ZP26 or a node",
                                             "Estonia, Latvia, Lithuania, Finland", ", ".join(names["smard"])]
        return missing([f"a zone or node this service reads ({'; '.join(known)}; no other market)"], EXAMPLE, METHOD)
    market_zone, europe = ZoneInfo(rule["markets"][market]["time"]), market in ("elering", "smard")
    label = rule["areas"][zone][0] if market == "elering" else rule["smard_areas"][zone][0] if europe else ""
    if europe and (told := await pasarzon.several(client, getattr(pasarzon, market), zone, label, "Tallinn" if market == "elering" else "Berlin", ask.question,
                                                  ask.get("interval_start"), market_zone)):
        return over(told, zone, market, rule)
    start = moment(ask.question, market_zone, client.now()) if ENDING.search(ask.question) else None   # an hour ending says more than a time in a parameter
    start = start or moment(ask.get("interval_start"), market_zone, client.now()) or moment(ask.question, market_zone, client.now()) or moment(text, market_zone, client.now())
    if start is None:
        return missing(["the start of the interval, as a date and hour (2026-12-25 18:00)"], EXAMPLE, METHOD)
    real_time, currency = bool(re.search(rule["real_time_words"], text, re.I)) and not europe, "USD"
    pair = market == "caiso" and pecahanlmp.both(ask.question)   # both prices are asked: the day-ahead one leads
    real_time = real_time and not pair
    kind = "real-time" if real_time else "day-ahead"
    ends = real_time and not ENDING.search(ask.question) and bool(CLOSING.search(ask.question) or market == "nyiso" and STAMPED.search(ask.question))
    seek = start - dt.timedelta(seconds=1) if ends else start   # the time asked is the end of the interval, so a moment before it lies inside
    start -= FIVE if ends else dt.timedelta(0)
    notes = [] if re.search(rule["day_ahead_words"], text, re.I) or real_time or europe else ["No market was named, so the day-ahead price is given."]
    if market == "nyiso":
        price, when, held = await nyiso(client, zone, seek, real_time)
        operator, clock, label = "NYISO", "New York", f"NYISO zone {zone}"
        if real_time and when:
            notes.append(f"The real-time interval is the one NYISO stamps {when:%H:%M:%S} (its end).")
    elif market == "caiso":
        price, when, held = await pasaran.caiso(client, zone, seek, real_time)
        operator, clock, label = "CAISO", "Pacific", f"CAISO node {zone}"
    elif market == "smard":
        price, mean, more, held = await pasarzon.one(client, zone, start, ask.question)
        when, currency, operator, clock = start, "EUR", "SMARD", "Berlin"
    else:
        price, when, held = await pasaran.elering(client, zone, start.astimezone(dt.UTC))
        currency, operator, clock, label = "EUR", "Nord Pool", "Tallinn", f"the Nord Pool area {label}"
    if europe and re.search(rule["real_time_words"], text, re.I):
        notes.append("The day-ahead price is given; intraday and balancing prices are not read.")
    if europe and re.search(r"\b(?:USD|US dollars?|dollars?)\b", ask.question, re.I):
        notes.append("The market is priced in euros; the figure is not converted to dollars.")
    fields = {
        "lmp_usd_per_mwh": price if currency == "USD" else None,
        "node_or_zone": label if market == "smard" else zone,
        "market": f"{operator} {kind}",
        "interval_start": start.isoformat(),
        "currency": currency,
    }
    if price is None:
        return reply(
            f"{operator} has published no {kind} price for {label} at {start:%Y-%m-%d %H:%M} {clock} time. No figure is given.",
            verdict="not_published",
            method=METHOD,
            confidence="single",
            fields=fields,
            evidence=[held.evidence()],
            limitations=[
                "Day-ahead prices appear the day before; real-time prices during the day itself.",
                *(["CAISO keeps about three years."] if market == "caiso" else []),
            ],
        )
    sign = "€" if currency == "EUR" else "$"
    tense = "is" if start > client.now() else "was"
    at = f"in the interval that ends at {start + FIVE:%Y-%m-%d %H:%M}" if ends else f"at {start:%Y-%m-%d %H:%M}"
    noun = "price"
    if market == "caiso" and not real_time and ENDING.search(ask.question):   # the hour in the words of the question
        noun, at, clock = "LMP", f"in the hour ending {start.hour + 1:02d}:00", f"{clock} time on {start:%Y-%m-%d}"
    else:
        clock = f"{clock} time"
    text = f"The {kind} {noun} for {label} {at} {clock} {tense} {'-' if price < 0 else ''}{sign}{abs(price):,.2f} per MWh"
    split = pecahanlmp.parts(held, when) if market == "caiso" and pecahanlmp.ASKED.search(ask.question) else {}
    text += pecahanlmp.told(split)
    text += f"{pasarzon.beside(ask.question, price, mean)}{more}." if market == "smard" else "."
    text += pecahanlmp.APART if pair else ""
    return reply(
        text,
        value=round(price, 4),
        unit=f"{currency}/MWh",
        method=METHOD,
        confidence="partial" if notes and not real_time else "single",
        fields=fields,
        evidence=[held.evidence(interval=when.isoformat())],
        **({"components": split} if split else {}),
        limitations=[*notes, UNREAD, "A real-time price may be revised by the operator after the day."],
    )


def over(told, zone, market, rule):
    """The reply for a question about several intervals."""
    fields = {"lmp_usd_per_mwh": None, "node_or_zone": zone if market == "elering" else rule["smard_areas"][zone][0],
              "market": f"{'Nord Pool' if market == 'elering' else 'SMARD'} day-ahead", "interval_start": told.start.isoformat(), "currency": "EUR"}
    if told.price is None:
        return reply(f"{told.text[0].upper()}{told.text[1:]}. No figure is given.", verdict="not_published", method=METHOD, confidence="single", fields=fields,
                     evidence=[told.reading.evidence()], limitations=["Day-ahead prices appear the day before."])
    return reply(f"The {told.text}.", value=round(told.price, 4), unit="EUR/MWh", method=METHOD, confidence="partial" if told.notes and "Only" in told.notes[0] else "single",
                 fields=fields, evidence=[told.reading.evidence()], limitations=[*told.notes, UNREAD], **told.details)
