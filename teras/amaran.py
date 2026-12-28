"""Official warnings: which kinds a question asks about, which are in force at a place in the United States, and the first words of the answer. Read by storm-alert."""
import asyncio
import datetime as dt
import math
import re
from dataclasses import dataclass, replace

from teras import cuaca, ribut
from teras.klien import SourceDown

WARNING = r"(warning|watch|advisory|alert)(?:s|es)?\b|(watches|advisories)\b"
KINDS = rf"((?:[a-z]+(?:,\s*(?:(?:or|and)\s+)?|\s+|/)){{0,12}}?)(?:{WARNING})"
LEAD = r"\W*(?:[^?!,]{1,40},\s+)?"   # "As of now, is ..."
BE = rf"{LEAD}(?:is|are|was|were)\s+"
ASKED = [re.compile(form, re.I) for form in (
    rf"{BE}(?:there\s+)?(?:currently\s+|now\s+)?(?:an?\s+|any\s+|the\s+)?{KINDS}",
    rf"{BE}[^?!]{{1,80}}?\bunder\s+(?:an?\s+|any\s+|the\s+)?{KINDS}",
    rf"{LEAD}(?:do|does|did|has|have|had)\s+[^?!]{{1,80}}?\b(?:an?|any)\s+{KINDS}",
    rf"{LEAD}(?:has|have)\s+(?:an?\s+|any\s+)?{KINDS}",
    rf"{LEAD}any\s+{KINDS}")]
LISTED = re.compile(rf"{LEAD}(?:which|what)\s+{KINDS}", re.I)
SENTENCE = re.compile(r"(?<=[.?!])\s+(?=(?:is|are|was|were|do|does|did|has|have|had|any|which|what|when|how|until)\b)", re.I)
UNTIL = re.compile(rf"\W*(?:when|until when|till when|how long|what time)\b[^?!]{{1,40}}?\b(?:the|an?|any)\s+{KINDS}", re.I)
AGENCY = re.compile(r"\b(?:us|u\.s\.|national weather service|nws|noaa|official|active|current|new|other|kind of|type of|of|the|an?|any)\b", re.I)
CLAUSE = {"in", "for", "with", "at", "on", "under", "despite", "it", "risk", "to", "safe", "if", "because", "that", "during", "by", "is", "are", "was",
          "were", "do", "does", "should"}   # with one of these, the words before the warning are no name of it
ANY_KIND = {"", "weather", "severe", "severe weather"}
ARCHIVE_STEP = 0.02   # degrees
SEA_FROM_M = 10_000   # a point further from the nearest town belongs to the sea alone
STORMY = {"storm", "severe storm"}


@dataclass(frozen=True)
class Notice:
    event: str
    severity: str | None = None
    begins: dt.datetime | None = None
    ends: dt.datetime | None = None
    storm: bool = True   # of the kind that raises the storm score

    def shown(self):
        return {"event": self.event, "severity": self.severity} | ({"from": self.begins.isoformat(), "until": self.ends.isoformat()} if self.ends else {})


@dataclass(frozen=True)
class Question:
    kinds: tuple      # ("high wind warning",), several for "wind, flood or tornado warning"
    form: str         # "yes" for a yes/no question, "list" for which, "until" for when it ends


def kinds_of(match):
    """The kinds named before the word warning, or None when those words are a clause of another question."""
    before, last = match[1].lower(), (match[2] or {"watches": "watch", "advisories": "advisory"}[match[3].lower()]).lower()
    if CLAUSE & set(re.findall(r"[a-z]+", before)) - {"of"}:
        return None
    names = [" ".join(part.split()) for part in re.split(r",|/|\bor\b|\band\b", AGENCY.sub(" ", before))]
    return tuple(dict.fromkeys(f"{name} {last}".strip() for name in names if name)) or (last,)


def asked(text):
    """What a question wants to know about warnings, or None when it asks for the storm risk. Each question sentence is looked at by itself."""
    for part in SENTENCE.split(text):
        for form, patterns in (("yes", ASKED), ("list", [LISTED]), ("until", [UNTIL])):
            for pattern in patterns:
                if (held := pattern.match(part)) and (kinds := kinds_of(held)):
                    return Question(kinds, form)
    return None


def fits(kind, notice):
    """Whether a notice is one of the kind asked. A plain "alert" takes every grade; "weather" every subject; "storm" the storm, wind and flood ones."""
    *what, last = kind.split()
    event, what = notice.event.lower(), " ".join(what)
    if last != "alert" and last not in event:
        return False
    return what in ANY_KIND or (what in STORMY and notice.storm) or what in event


async def places(client, place):
    """(the place, and for a point in a sea zone the town's own point on land; whether the zones could be read). A town on the coast lies on the border of a land
    zone and a sea zone, and the service answers such a point with the warnings of the sea alone."""
    try:
        about = (await client.fetch("nws", path=f"/points/{round(place.lat, 4)},{round(place.lon, 4)}")).json().get("properties") or {}
        near = about.get("relativeLocation") or {}
        far = ((near.get("properties") or {}).get("distance") or {}).get("value")
        if about.get("type") != "marine" or far is None or far > SEA_FROM_M:
            return [place], bool(about)
        lon, lat = near["geometry"]["coordinates"]
        return [place, replace(place, lat=lat, lon=lon)], True
    except (SourceDown, KeyError, ValueError, TypeError):
        return [place], False


def notices(reading, start, end, rule):
    held = []
    for row in reading.json().get("features") or []:
        about = row["properties"]
        begins, ends = cuaca.utc(about.get("onset") or about["effective"]), cuaca.utc(about.get("ends") or about["expires"])
        if begins < end and ends > start:
            held.append(Notice(about["event"], about["severity"], begins, ends, ribut.counts(about["event"], rule)))
    return held


async def in_force(client, spot, start, end, rule):
    """([Notice] during the window, readings, whether the land zone of a coastal town could be told) from the US National Weather Service."""
    async def alerts(point):
        where = f"zone={','.join(spot.codes)}" if spot.codes else f"area={spot.state}" if spot.state else f"point={round(point.lat, 4)},{round(point.lon, 4)}"
        return await client.fetch("nws", path=f"/alerts/active?{where}")
    if spot.codes or spot.state:
        readings, sure = [await alerts(spot.place)], True
    else:
        first, (points, sure) = await asyncio.gather(alerts(spot.place), places(client, spot.place))
        readings = [first, *[await alerts(point) for point in points[1:]]]
    found = [notice for reading in reversed(readings) for notice in notices(reading, start, end, rule)]   # the land first
    return list(dict.fromkeys(found)), readings, sure


def inland(sea, land):
    """The land point, moved on in the same direction until it is `ARCHIVE_STEP` away: the archive keeps one reply for all points that round to the same place."""
    far = math.hypot(land.lat - sea.lat, land.lon - sea.lon)
    grow = max(1.0, ARCHIVE_STEP / far) if far else 1.0
    return replace(land, lat=sea.lat + (land.lat - sea.lat) * grow, lon=sea.lon + (land.lon - sea.lon) * grow)


async def in_force_then(client, spot, start, end, rule):
    """As `in_force`, for a past window, from the archive of the Iowa Environmental Mesonet. A row that ends before it starts was withdrawn.
    The archive lists warnings by the day of issue, so it is asked for the days before the window as well."""
    points, sure = await places(client, spot.place)
    first, last = (start - dt.timedelta(days=rule["issued_back_days"])).date().isoformat(), (end + dt.timedelta(days=1)).date().isoformat()
    found, readings = [], []
    for point in [points[0], *(inland(points[0], other) for other in points[1:])]:
        readings.append(await client.fetch("iem-warnings", params={"lat": round(point.lat, 3), "lon": round(point.lon, 3), "sdate": first, "edate": last}))
        rows = [(row["name"], cuaca.utc(row["issue"]), cuaca.utc(row["expire"])) for row in readings[-1].json().get("events") or []]
        found = [Notice(name, None, begins, ends, ribut.counts(name, rule)) for name, begins, ends in rows if begins < ends and begins < end and ends > start] + found
    return list({notice.event: notice for notice in found}.values()), readings, sure


def article(event):
    return f"{'an' if event[0] in 'AEIOU' else 'a'} {event}"


def joined(names, last="and"):
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} {last} {names[-1]}"


def named(kinds):
    """("storm warning", "flood warning") as "storm or flood warning"."""
    last = {kind.split()[-1] for kind in kinds}
    if len(last) > 1 or any(" " not in kind for kind in kinds):
        return joined(list(kinds), "or")
    return joined([kind.rsplit(" ", 1)[0] for kind in kinds], "or") + f" {last.pop()}"


def tail(held, now, rule):
    """The warnings by name, those that start later apart. `now` is None for a past window."""
    later = [notice.event for notice in held if now and notice.begins and notice.begins > now]
    begun = [notice.event for notice in held if not (now and notice.begins and notice.begins > now)]
    later = [event for event in later if event not in begun]
    parts = [(word, list(dict.fromkeys(events))[:rule["named_max"]]) for word, events in (("In force" if now else "In force then", begun), ("Starting later", later))]
    return "".join(f" {word}: {', '.join(events)} (US National Weather Service)." for word, events in parts if events)


def opening(question, held, now, zone, over, rule, where):
    """The words before "the storm risk", for a question about warnings that were read. `now` is None when a whole window is asked."""
    fitting = [notice for notice in held if any(fits(kind, notice) for kind in question.kinds)]
    begun = [notice for notice in fitting if now is None or notice.begins is None or notice.begins <= now < notice.ends]
    names = list(dict.fromkeys(notice.event for notice in begun))[:rule["named_max"]]
    kinds = named(question.kinds)

    def at(moment):
        return f"{moment.astimezone(zone):%Y-%m-%d %H:%M} local time"
    if names and question.form == "until" and begun[0].ends:
        return f"The {begun[0].event} in {where} {'ran' if over else 'runs'} until {at(max(n.ends for n in begun if n.event == begun[0].event))}: the"
    if names:
        apply = f"{'applied' if over else 'applies' if len(names) == 1 else 'apply'}: the"
        said = joined([article(name) for name in names])
        return f"Yes, {said} {apply}" if question.form == "yes" else f"{said[0].upper()}{said[1:]} {apply}"
    if fitting:
        first = min(fitting, key=lambda notice: notice.begins)
        return f"No {kinds} is in force yet, but {article(first.event)} starts at {at(first.begins)}: the"
    return f"No {kinds} was found in force: the"
