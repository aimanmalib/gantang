"""Driving time between two places, from a routing engine over OpenStreetMap roads: seconds, distance and the two points it was measured between."""

import re

from teras import cuaca
from teras.balasan import missing, reply
from teras.klien import SourceDown

VERSION = "1.0.0"
METHOD = (
    "Both places are looked up in GeoNames through Open-Meteo (or taken as latitude,longitude). duration is the driving time in seconds of the fastest car route between "
    "those two points, computed by OSRM on OpenStreetMap roads with their speed limits and road classes; ferries that carry cars count. No traffic, stops or closures of "
    "the day are in it. An end that lies far from any road, or a pair that no road joins, gets no figure."
)
WHY_DISTINCT = (
    "States the two coordinates it measured between and the snap distance to the road, so the same route can be asked again, and refuses pairs no road joins."
)
EXAMPLE = "How long does it take to drive from London to Manchester?"
END = (
    r"(?=\s+(?:by|in|at|on|with|via|if|when|leaving|departing|starting|right|today|tomorrow|now|without|using|take|driving|currently|and\s+(?:how|what))\b"
    r"|\s*[?;!]|\.(?:\s|$)|\s*$)"
)
PLACE = r"([^?;!\n]{2,80}?)"
PAIRS = [re.compile(rf"\bfrom\s+{PLACE}\s+to\s+{PLACE}{END}", re.I), re.compile(rf"\bbetween\s+{PLACE}\s+and\s+{PLACE}{END}", re.I)]
REVERSED = re.compile(rf"\b(?:to|reach|get\s+to|arrive\s+(?:in|at))\s+{PLACE}\s+from\s+{PLACE}{END}", re.I)
BARE = re.compile(rf"(?:^|[:,]\s*|\b(?:eta|drive|driving\s+time|route|distance|trip)\s+){PLACE}\s*(?:\bto\b|→|->)\s*{PLACE}{END}", re.I)
TRAVEL = re.compile(r"^(?:(?:get|go|drive|travel|commute|reach|arrive|make it)\s+)?(?:(?:to|in|at)\s+)?", re.I)
OTHER_MODE = re.compile(
    r"\b(?:walk(?:ing)?|on foot|cycl(?:e|ing)|bik(?:e|ing)|bicycle|train|rail|bus|fly|flight|flying|plane|by air|by sea|ship|sail(?:ing)?)\b", re.I
)
WITHIN = re.compile(r"\b(?:in|within|under|less than)\s+(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?)\b", re.I)


def ends_in(question):
    """(origin, destination) as written, or None."""
    text = question.strip()
    found = REVERSED.search(text)
    if found and not re.search(r"\bto\b", found[2], re.I):  # "to drive from A to B" is the usual order after all
        return found[2].strip(" ,"), TRAVEL.sub("", found[1]).strip(" ,")
    for pattern in (*PAIRS, BARE):
        if found := pattern.search(text):
            return found[1].strip(" ,"), found[2].strip(" ,")
    return None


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


async def answer(ask, client):
    pair = ends_in(ask.question)
    origin, destination = ask.get("origin") or (pair[0] if pair else ""), ask.get("destination") or (pair[1] if pair else "")
    lost = [label for label, value in (("the origin", origin), ("the destination", destination)) if not value]
    if lost:
        return missing(lost, EXAMPLE, METHOD)
    places, evidence = [], []
    for written in (origin, destination):
        spot = cuaca.COORDS.search(written)
        place, reading = await cuaca.find(client, spot.group() if spot else re.sub(r"^(?:the\s+)?(?:city\s+of\s+)?", "", written, flags=re.I))
        if place is None:
            return missing([f"a place the gazetteer knows ({written[:60]} was not found; latitude,longitude also works)"], EXAMPLE, METHOD)
        places.append(place)
        evidence += [reading.evidence()] if reading else []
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
