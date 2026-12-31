"""Storms: figures and warnings stated in a question, and the past window it asks about."""

import datetime as dt
import re
from dataclasses import dataclass

from teras import cuaca, cuacalalu, lalu, tarikh

FIGURE = r"(?<![\d.])(\d+(?:\.\d+)?)"
SPEED = r"\s*(km/?h|kmh|kph|kilomet(?:er|re)s?\s+(?:per|an)\s+hour|mph|miles\s+(?:per|an)\s+hour|knots?|kts?|m/s)\b"
DEPTH = r"\s*(mm|millimet(?:er|re)s?|cm|centimet(?:er|re)s?|in(?:ch(?:es)?)?)\b"
KMH = {"kn": 1.852, "kt": 1.852, "k": 1, "mp": 1.609344, "mi": 1.609344, "m/": 3.6}   # the first start that fits counts
MM = {"m": 1, "c": 10, "i": 25.4}
RANGE = rf"{FIGURE}(?:\s*(?:-|to)\s*{FIGURE})?{SPEED}"
GUST = re.compile(rf"\b(?:gust|wind)\w*\b[^.?!;\d]{{0,40}}{RANGE}|{RANGE}\s+(?:\w+\s+){{0,2}}(?:gust|wind)", re.I)
RAIN = re.compile(rf"\b(?:rain|precipitation|downpour)\w*\b[^.?!;\d]{{0,40}}{FIGURE}{DEPTH}|{FIGURE}{DEPTH}\s+(?:of\s+)?(?:\w+\s+)?(?:rain|precipitation)", re.I)
LIMIT = re.compile(r"\b(?:exceed\w*|above|over|more\s+than|at\s+least|below|under|less\s+than|stronger\s+than|reach\w*|threshold\w*|limit\w*)\b", re.I)
NAMED = re.compile(r"\b((?:[A-Z][a-z]+\s+){1,3}(?:Warning|Watch|Advisory))\b")
ASSERTED = re.compile(r"^\W*(?:\w+\s+){0,3}?(?:is|was|are|remains?|has\s+been|have\s+been)?\s*(?:now\s+|currently\s+)?(?:in\s+(?:effect|force|place)|active|issued)\b", re.I)


@dataclass(frozen=True)
class Stated:
    gust_kmh: float | None = None
    rain_mm: float | None = None
    warning: str = ""


def hours_in(text):
    """The length of the window a question gives ("in 12 hours", "over 2 days"), or None."""
    found = re.search(r"\b(\d{1,3})[- ](hour|day)s?\b", cuaca.in_figures(text), re.I)
    return int(found[1]) * (24 if found[2].lower() == "day" else 1) if found else None


def days_ahead(text):
    """4 for "in the coming 4 days", else None."""
    found = re.search(r"\b(?:next|coming|following)\s+(\d{1,2})\s+days\b", cuaca.in_figures(text), re.I)
    return int(found[1]) if found else None


def asked_hours(text, hours, most):
    """The hours of the parameter; four days' worth for "in the coming 4 days" with a 4 in the parameter for hours."""
    days = days_ahead(text)
    return days * 24 if days and hours == days and days * 24 <= most else hours


CLOCK = r"(\d{1,2})(?::([0-5]\d))?\s*(am|pm|a\.m\.|p\.m\.)?"
EVENT = re.compile(r"\b((?:[A-Z][a-z]+\s+){1,4}(?:Warning|Watch|Advisory|Alert))\b")
FROM_TO = re.compile(rf"\b(?:from|between)\s+{CLOCK}\s*(?:to|until|till|and|-|–)\s*{CLOCK}", re.I)
AT = re.compile(rf"\b(?:at|by)\s+{CLOCK}(?![\d%])", re.I)
STILL = re.compile(r"\b(?:still|then|by\s+then|at\s+that\s+time)\b[^.?!]*\?", re.I)
WEEKDAY = re.compile(r"\b((?:mon|tues|wednes|thurs|fri|satur|sun)day)\b", re.I)
IN_EFFECT = re.compile(r"\b(?:in\s+(?:effect|force)|active|valid|expired?|over|running)\b[^.?!]*\?", re.I)


def in_effect(text):
    """(whether the warning runs at the time asked, the sentence, its name) from the hours a question states for it on one day, or None. Times without am, pm or minutes,
    more than one other time, or a second day are not read."""
    event, hours = EVENT.search(text), list(FROM_TO.finditer(text))
    if not event or len(hours) != 1 or not STILL.search(text) or not IN_EFFECT.search(text) or re.search(r"\btomorrow|next day|overnight|midnight\b", text, re.I):
        return None
    m = hours[0]
    others = [at for at in AT.finditer(text) if not m.start() <= at.start() < m.end()]
    ends = [(m[1], m[2], m[3] or m[6]), (m[4], m[5], m[6]), *((at[1], at[2], at[3]) for at in others)]
    if len(others) != 1 or any(not minute and not half for _, minute, half in ends) or len({bool(half) for *_, half in ends}) > 1:
        return None
    if len({day.lower() for day in WEEKDAY.findall(text)}) > 1 or len({day for _, day in tarikh.dates(text, dt.date.today())}) > 1:   # two days
        return None
    clocks = [lalu.clock(hour, minute, 0, half) for hour, minute, half in ends]
    if not all(clocks):
        return None
    first, last, asked = (part[0].hour * 60 + part[0].minute for part in clocks)
    if first >= last:
        return None
    name, kept = event[1], first <= asked < last
    said = [" ".join(filter(None, [f"{hour}:{minute or '00'}", (half or "").upper().replace(".", "")])) for hour, minute, half in ends]
    if kept:
        return True, f"Yes, the {name} is still in effect at {said[2]}: it runs from {said[0]} to {said[1]}, {last - asked} minutes longer.", name
    if asked == last:
        return False, f"No, the {name} ends at {said[1]}, the very time asked.", name
    if asked > last:
        return False, f"No, the {name} is no longer in effect at {said[2]}: it ended at {said[1]}, {asked - last} minutes earlier.", name
    return False, f"No, the {name} is not yet in effect at {said[2]}: it begins at {said[0]}, {first - asked} minutes later.", name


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
