"""Storms: figures and warnings stated in a question, the past window it asks about, and the warnings that were in force then."""

import datetime as dt
import re
from dataclasses import dataclass

from teras import cuaca, cuacalalu, lalu

FIGURE = r"(\d+(?:\.\d+)?)"
SPEED = r"\s*(km/?h|kmh|kph|kilomet(?:er|re)s?\s+(?:per|an)\s+hour|mph|miles\s+(?:per|an)\s+hour|knots?|kts?|m/s)\b"
DEPTH = r"\s*(mm|millimet(?:er|re)s?|cm|centimet(?:er|re)s?|in(?:ch(?:es)?)?)\b"
KMH = {"kn": 1.852, "kt": 1.852, "k": 1, "mp": 1.609344, "mi": 1.609344, "m/": 3.6}   # the first start that fits counts
MM = {"m": 1, "c": 10, "i": 25.4}
RANGE = rf"{FIGURE}(?:\s*(?:-|to)\s*{FIGURE})?{SPEED}"
GUST = re.compile(rf"\b(?:gust|wind)\w*\b[^.?!;\d]{{0,40}}{RANGE}|{RANGE}\s+(?:\w+\s+){{0,2}}(?:gust|wind)", re.I)
RAIN = re.compile(rf"\b(?:rain|precipitation|downpour)\w*\b[^.?!;\d]{{0,40}}{FIGURE}{DEPTH}|{FIGURE}{DEPTH}\s+(?:of\s+)?(?:\w+\s+)?(?:rain|precipitation)", re.I)
LIMIT = re.compile(r"\b(?:exceed\w*|above|over|more\s+than|at\s+least|below|under|less\s+than|stronger\s+than|reach\w*|threshold\w*|limit\w*)\b", re.I)
KIND = r"((?:[a-z]+\s+){0,3}?)(warning|watch|advisory|alert)(?:s|es)?\b"
NAMED = re.compile(r"\b((?:[A-Z][a-z]+\s+){1,3}(?:Warning|Watch|Advisory))\b")
ASSERTED = re.compile(r"^\W*(?:\w+\s+){0,3}?(?:is|was|are|remains?|has\s+been|have\s+been)?\s*(?:now\s+|currently\s+)?(?:in\s+(?:effect|force|place)|active|issued)\b", re.I)


@dataclass(frozen=True)
class Stated:
    gust_kmh: float | None = None
    rain_mm: float | None = None
    warning: str = ""


def hours_in(text):
    """The length of the window a question gives ("in 12 hours", "over 2 days"), or None."""
    found = re.search(r"\b(\d{1,3})[- ](hour|day)s?\b", text, re.I)
    return int(found[1]) * (24 if found[2].lower() == "day" else 1) if found else None


def is_question(text, at):
    """Whether the sentence around a position asks something."""
    end = re.search(r"[.!?](?:\s|$)", text[at:])
    return bool(end) and end.group().startswith("?")


def figure(pattern, units, text, per_match):
    """The largest value a pattern finds, in the unit of the tables. A limit that the question asks about is no fact and is left out."""
    found = []
    for held in pattern.finditer(text):
        if LIMIT.search(text[max(0, held.start() - 25):held.end()]) and is_question(text, held.start()):
            continue
        groups = [group for group in held.groups() if group]
        unit = groups[-1].lower()
        found.append(max(float(value) for value in groups[:-1]) * next(rate for start, rate in units.items() if unit.startswith(start)))
    return round(per_match(found), 1) if found else None


def limit_asked(text):
    """(km/h, whether the question is if the gusts stay under it) of "Will gusts exceed 90 km/h?", or None."""
    for held in GUST.finditer(text):
        about = LIMIT.search(text[max(0, held.start() - 25):held.end()])
        if about and is_question(text, held.start()):
            *values, unit = [group for group in held.groups() if group]
            return float(values[0]) * next(rate for start, rate in KMH.items() if unit.lower().startswith(start)), bool(re.match(r"below|under|less", about[0], re.I))
    return None


def stated(text):
    """Gusts, rain and an official warning that the question gives as facts."""
    warning = ""
    for held in NAMED.finditer(text):
        words = held[1].split()
        while len(words) > 2 and words[0] in ("The", "A", "An", "Is", "This", "Under"):
            words.pop(0)
        if ASSERTED.match(text[held.end():]) and not is_question(text, held.start()):
            warning = " ".join(words)
            break
    return Stated(figure(GUST, KMH, text, max), figure(RAIN, MM, text, sum), warning)


def floor(event, severity, rule):
    """The lowest score while a warning is in force: by the severity the agency gives, else by the last word of its name."""
    return rule["alert_floor"].get(severity, 0) if severity else max(
        [rule["event_floor"].get(event.split()[-1].lower(), 0), *(value for name, value in rule["event_floor"].items() if " " in name and name in event.lower())])


def counts(event, rule):
    return bool(re.search("|".join(rule["alert_words"]), event, re.I))


def past_window(text, hours, now, zone):
    """A window that starts before now, or None. A day is the local day; a clock time in the question starts a window of `hours`.
    `zone` is the time zone of the place."""
    moment, timed = lalu.moment_in(text, now) or (None, False)
    clock = now if timed else now.astimezone(zone).replace(tzinfo=dt.UTC)   # "yesterday" is a day of the place
    if past := cuacalalu.days_in(text, clock):
        first, last, label, _ = past
        if timed and moment.time() != dt.time(23, 59, 59):
            hours = hours or cuaca.settings()["default_hours"]
            start = moment.astimezone(zone).replace(tzinfo=None)
            return cuaca.Window(start, start + dt.timedelta(hours=hours), f"in the {hours} hours from {moment:%H:%M} UTC on {moment.day} {moment:%B %Y}")
        start = dt.datetime.combine(first, dt.time())
        if hours and hours != 24 and first == last:
            return cuaca.Window(start, start + dt.timedelta(hours=hours), f"in the {hours} hours from {first.day} {first:%B %Y}")
        return cuaca.Window(start, dt.datetime.combine(last, dt.time()) + dt.timedelta(days=1), label)
    if found := re.search(r"\b(?:last|past|previous)\s+(\d{1,3})\s+(hour|day)s?\b", text, re.I):
        back = int(found[1]) * (24 if found[2].lower() == "day" else 1)
        end = now.astimezone(zone).replace(tzinfo=None, minute=0, second=0, microsecond=0)
        return cuaca.Window(end - dt.timedelta(hours=back), end, f"over the past {back} hours")
    return None


def span(client, start, end):
    """(source, dates to ask for): the forecast address keeps its own recent past, the historical analysis everything older."""
    recent = (client.now().date() - end.date()).days <= cuaca.settings()["analysis_lag_days"]
    return "open-meteo" if recent else "open-meteo-archive", {"start_date": start.date().isoformat(), "end_date": end.date().isoformat()}


async def past_warnings(client, place, start, end, rule):
    """([{event}] in force at a point during a past window, reading) from the archive of the Iowa Environmental Mesonet. A row that ends before it starts was withdrawn.
    The archive lists warnings by the day of issue, so it is asked for the days before the window as well."""
    earlier = dt.timedelta(days=rule["issued_back_days"])
    reading = await client.fetch("iem-warnings", params={"lat": round(place.lat, 3), "lon": round(place.lon, 3), "sdate": (start - earlier).date().isoformat(),
                                                         "edate": (end + dt.timedelta(days=1)).date().isoformat()})
    found = {}
    for row in reading.json().get("events") or []:
        begins, ends = cuaca.utc(row["issue"]), cuaca.utc(row["expire"])
        if begins < ends and begins < end and ends > start and counts(row["name"], rule):
            found[row["name"]] = {"event": row["name"], "severity": None}
    return list(found.values()), reading


def event_asked(text):
    """The kind of warning a yes/no question is about: "tornado warning", "storm alert"; None when it asks for the risk."""
    if held := re.match(rf"\W*(?:is|are|was|were)\s+(?:there\s+)?(?:an?\s+|any\s+|the\s+)?(?:active\s+|official\s+|current\s+)?{KIND}", text, re.I):
        return " ".join(f"{held[1]}{held[2]}".lower().split())
    return None


def answers(kind, event):
    """Whether a warning in force is one of the kind asked. "Alert", and a plain "storm warning" or "weather warning", take every storm warning."""
    *what, last = kind.split()
    if last != "alert" and last not in event.lower():
        return False
    return not [word for word in what if word not in ("storm", "weather", "severe", "nws")] or " ".join(what) in event.lower()

