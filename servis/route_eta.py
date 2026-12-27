"""Driving time between two places, from a routing engine over OpenStreetMap roads: seconds, distance and the two points it was measured between."""

import re

from teras import alamat
from teras.balasan import missing, reply
from teras.klien import SourceDown

VERSION = "1.1.0"
METHOD = (
    "Towns are looked up in GeoNames through Open-Meteo, airports in OurAirports, landmarks in Wikipedia and street addresses on OpenStreetMap; latitude,longitude is taken "
    "as given. duration is the driving time in seconds of the fastest car route between "
    "those two points, computed by OSRM on OpenStreetMap roads with their speed limits and road classes; ferries that carry cars count. No traffic, stops or closures of "
    "the day are in it. An end that lies far from any road, or a pair that no road joins, gets no figure. When the question states both a distance and a speed, duration is "
    "distance / speed."
)
WHY_DISTINCT = (
    "States the two coordinates it measured between and the snap distance to the road, so the same route can be asked again, and refuses pairs no road joins."
)
EXAMPLE = "How long does it take to drive from London to Manchester?"
END = (
    r"(?=\s+(?:by|in|at|on|with|via|if|when|leaving|departing|starting|right|today|tomorrow|now|without|using|take|driving|currently|and\s+(?:how|what))\b"
    r"|,?\s+(?:eta|(?:driving|drive|travel|journey)\s+(?:time|duration)|drive|please)\b|\s*[?;!]|\.(?:\s|$)|\s*$)"
)
PLACE = r"([^?;!\n]{2,80}?)"
PAUSE = r"(?=\s+(?:at|on|around|by|now|and|for|to|heading|going|bound|right|today|tomorrow|this)\b|\s*(?-i:[;.]|,(?!\s*[A-Z])))"
PAIRS = [re.compile(rf"\bfrom\s+{PLACE}\s+to\s+{PLACE}{END}", re.I), re.compile(rf"\bbetween\s+{PLACE}\s+and\s+{PLACE}{END}", re.I)]
REVERSED = re.compile(rf"\b(?:to|reach|get\s+to|arrive\s+(?:in|at))\s+{PLACE}\s+from\s+{PLACE}{END}", re.I)
LEAVING = re.compile(
    rf"\b(?:leav(?:e|es|ing)|depart(?:s|ing)?(?:\s+from)?|start(?:s|ing)?\s+(?:in|from|at)"
    rf"|set(?:s|ting)?\s+off\s+from|(?:I['\u2019]?m|I\s+am|we['\u2019]?re|we\s+are)\s+(?:in|at))\s+{PLACE}{PAUSE}",
    re.I,
)
BOUND_FOR = re.compile(
    r"\b(?:arriv(?:e|es|ing)\s+(?:in|at)|reach(?:es|ing)?|get(?:s|ting)?\s+to|be\s+(?:in|at)|bound\s+for|(?:heading|going|drive|driving)\s+to|for|to)"
    rf"\s+(?!be\b|get\b|reach\b|arrive\b|drive\b|go\b){PLACE}{END}",
    re.I,
)
BARE = re.compile(
    rf"(?:^\W*(?:route|trip|journey|eta|drive)\s*:\s*|^|[:,]\s*"
    rf"|\b(?:eta|drive|driving\s+time|route|distance|trip)\s+){PLACE}\s*(?:\bto\b|→|->)\s*{PLACE}{END}",
    re.I,
)
NO_PLACE = re.compile(r"(?:how|what|when|which|is|can|could|will|would|do|does|the\s+(?:drive|trip|way|route)|i|we)\b", re.I)  # the start of a sentence, not a town
TRAVEL = re.compile(r"^(?:(?:get|go|drive|travel|commute|reach|arrive|make it)\s+)?(?:(?:to|in|at)\s+)?", re.I)
OTHER_MODE = re.compile(
    r"\b(?:walk(?:ing)?|on foot|cycl(?:e|ing)|bik(?:e|ing)|bicycle|train|rail|bus|fly|flight|flying|plane|by air|by sea|ship|sail(?:ing)?)\b", re.I
)
MILE = 1.609344  # km
SPEED = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(km/h|kmh|kph|km per hour|kilomet(?:er|re)s (?:per|an) hour|mph|mi/h|miles (?:per|an) hour)\b", re.I)
LENGTH = re.compile(r"(\d[\d,]*(?:\.\d+)?)[\s-]*(km|kms|kilomet(?:er|re)s?|mi|miles?)\b", re.I)
WITHIN = re.compile(r"\b(?:in|within|under|less than)\s+(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?)\b", re.I)


def ends_in(question, size=600):
    """(origin, destination) as written, or None. Of a long text the first and the last `size` characters are read: the patterns are slow on more."""
    text = question.strip()
    return ends_of(text[:size]) or (ends_of(text[-size:]) if len(text) > size else None)


def ends_of(text):
    found = REVERSED.search(text)
    if found and not re.search(r"\bto\b", found[2], re.I):  # "to drive from A to B" is the usual order after all
        return found[2].strip(" ,"), TRAVEL.sub("", found[1]).strip(" ,")
    for pattern in PAIRS:
        if found := pattern.search(text):
            return found[1].strip(" ,"), found[2].strip(" ,")
    if (left := LEAVING.search(text)) and (right := BOUND_FOR.search(text, left.end(), left.end() + 200)):   # in two steps: one pattern for both is slow on long text
        return left[1].strip(" ,"), right[1].strip(" ,")
    if (found := BARE.search(text)) and not NO_PLACE.match(found[1]):
        return found[1].strip(" ,"), found[2].strip(" ,")
    return None


def stated(question):
    """(km, km/h) when the question gives exactly one distance and one speed, else None."""
    speeds = {float(number.replace(",", "")) * (MILE if unit[0] in "mM" else 1) for number, unit in SPEED.findall(question)}
    lengths = {float(number.replace(",", "")) * (MILE if unit[0:2].lower() == "mi" else 1) for number, unit in LENGTH.findall(SPEED.sub(" ", question))}
    return (*lengths, *speeds) if len(speeds) == len(lengths) == 1 and min(*speeds, *lengths) > 0 else None


def spell(seconds):
    hours, minutes = divmod(round(seconds / 60), 60)
    return " ".join(part for part in (f"{hours} h" if hours else "", f"{minutes} min" if minutes or not hours else "") if part)


async def drive(client, start, stop):
    """(route or None, waypoints, reading)."""
    points = ";".join(f"{place.lon:.5f},{place.lat:.5f}" for place in (start, stop))
    reading = await client.fetch("osrm", path=f"/{points}", params={"overview": "false"}, empty=400)  # 400 also carries "NoRoute"
    body = reading.json()
    if body.get("code") in ("NoRoute", "NoSegment"):
        return None, [], reading
    if body.get("code") != "Ok" or not body.get("routes"):
        raise SourceDown("the routing engine gave no usable reply")
    return body["routes"][0], body["waypoints"], reading


def by_figures(km, speed):
    """The arithmetic a question asks for when it brings its own distance and speed."""
    seconds = round(km / speed * 3600)
    return reply(
        f"The driving time is {seconds:,} seconds (about {spell(seconds)}): {km:,.4g} km at {speed:,.4g} km/h.",
        value=seconds,
        unit="seconds",
        method=METHOD,
        confidence="computed",
        fields={"duration": seconds},
        distance_km=round(km, 1),
        limitations=["Distance and speed are taken from the question; stops and traffic are not included."],
    )


async def answer(ask, client):
    size = ask.options["read_chars"]
    if len(ask.question) <= size and (given := stated(ask.question)):
        return by_figures(*given)
    pair = ends_in(ask.question, size)
    origin, destination = ask.get("origin") or (pair[0] if pair else ""), ask.get("destination") or (pair[1] if pair else "")
    lost = [label for label, value in (("the origin", origin), ("the destination", destination)) if not value]
    if lost:
        return missing(lost, EXAMPLE, METHOD)
    written = [re.sub(r"^(?:the\s+)?(?:city\s+of\s+)?", "", name, flags=re.I) for name in (origin, destination)]
    places, readings = await alamat.both(client, *written, ask.options)
    for name, place in zip(written, places, strict=True):
        if place is None:
            return missing([f"a place that can be found on the map ({name[:60]} was not; latitude,longitude also works)"], EXAMPLE, METHOD)
    evidence = [reading.evidence() for reading in readings]
    start, stop = places
    route, points, reading = await drive(client, start, stop)
    evidence.append(reading.evidence())
    snapped = [round(point["distance"]) for point in points]
    rule = ask.options
    if route is None or max(snapped) > rule["snap_max_m"]:
        why = (
            "no road or car ferry joins them"
            if route is None
            else f"no road or car ferry joins them; the nearest road that does is {max(snapped) / 1000:,.0f} km from {places[snapped.index(max(snapped))].name}"
        )
        return reply(
            f"No driving time from {start.name} to {stop.name}: {why}.",
            verdict="no_route",
            method=METHOD,
            confidence="single",
            fields={"duration": None},
            origin=start.name,
            destination=stop.name,
            evidence=evidence,
            limitations=["Only roads and car ferries on OpenStreetMap are searched."],
        )
    seconds, km = round(route["duration"]), round(route["distance"] / 1000, 1)
    notes = ["No live traffic is included; a rush hour can add much to it."]
    other = OTHER_MODE.search(ask.question)
    if other:
        notes.insert(0, f"This is the time by car; {other.group().lower()} is not computed here.")
    asked = WITHIN.search(ask.question)
    lead = ""
    if asked and re.match(r"\W*(?:can|could|is|will|would|do|does)\b", ask.question, re.I):
        limit = float(asked[1]) * (3600 if asked[2].lower().startswith("h") else 60)
        lead = "Yes, " if seconds <= limit else "No, "
    text = f"{'the' if lead else 'The'} driving time from {start.name} to {stop.name} is {seconds:,} seconds (about {spell(seconds)}) over {km:,g} km."
    return reply(
        lead + text,
        value=seconds,
        unit="seconds",
        method=METHOD,
        confidence="partial" if other else "single",
        fields={"duration": seconds},
        distance_km=km,
        origin=start.name,
        destination=stop.name,
        origin_coordinates=[start.lat, start.lon],
        destination_coordinates=[stop.lat, stop.lon],
        snap_m=snapped,
        evidence=evidence,
        limitations=[
            *notes,
            "A town is one point here, so another address in it changes the figure by minutes.",
            "Routes from OSRM on data © OpenStreetMap contributors, ODbL.",
        ],
    )
