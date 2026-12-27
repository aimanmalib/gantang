"""The way between two points on OpenStreetMap: Valhalla first; OSRM when Valhalla is down, when the way is longer than it accepts, or beside it when a ferry is on the way."""

import json
import re
from dataclasses import dataclass

from teras.klien import SourceDown

HEADING = re.compile(r"\s+(?:North|South|East|West)(?:bound)?$")
BOARDING = 28   # the kind of step in which Valhalla boards a ferry or a shuttle train; `has_ferry` leaves out the trains
TOO_FAR, NO_WAY = {154}, {170, 171, 442}   # Valhalla's error codes: longer than the server accepts; no road near an end, or none that joins them


@dataclass(frozen=True)
class Way:
    seconds: int
    km: float
    engine: str
    roads: tuple = ()
    ferry: bool = False
    snapped: tuple = ()   # metres from each end to its road, when the engine tells


@dataclass(frozen=True)
class Gap:
    """No way: `why` is "none" (no road joins the ends) or "far" (longer than the engine computes)."""
    why: str
    snapped: tuple = ()


def roads_of(maneuvers, km, rule):
    """The names of the roads that carry the longest parts of the way, in the order in which they are taken."""
    held = {}
    for step in maneuvers:
        if names := step.get("street_names"):
            name = HEADING.sub("", names[0])
            held[name] = held.get(name, 0) + step["length"]
    longest = sorted((name for name in held if held[name] >= rule["road_share"] * km), key=held.get, reverse=True)[: rule["roads_max"]]
    return tuple(name for name in held if name in longest)


async def valhalla(client, start, stop, mode, rule):
    """(Way or Gap, reading)."""
    ends = [{"lat": round(place.lat, 5), "lon": round(place.lon, 5), "search_cutoff": rule["snap_max_m"]} for place in (start, stop)]
    asked = {"locations": ends, "costing": mode, "units": "kilometers", "shape_format": "no_shape", "costing_options": rule["costing"]}
    reading = await client.fetch("valhalla", params={"json": json.dumps(asked, separators=(",", ":"))}, empty=400)
    body = reading.json()
    if code := body.get("error_code"):
        if code in TOO_FAR | NO_WAY:
            return Gap("far" if code in TOO_FAR else "none"), reading
        raise SourceDown("the routing engine gave no usable reply")
    trip = body["trip"]
    total = trip["summary"]
    steps = [step for leg in trip["legs"] for step in leg["maneuvers"]]
    boards = bool(total.get("has_ferry")) or any(step.get("type") == BOARDING for step in steps)
    return Way(round(total["time"]), round(total["length"], 1), "Valhalla", roads_of(steps, total["length"], rule), boards), reading


async def osrm(client, start, stop, rule):
    """(Way or Gap, reading) of the way by car."""
    points = ";".join(f"{place.lon:.5f},{place.lat:.5f}" for place in (start, stop))
    reading = await client.fetch("osrm", path=f"/{points}", params={"overview": "false"}, empty=400)  # 400 also carries "NoRoute"
    body = reading.json()
    if body.get("code") in ("NoRoute", "NoSegment"):
        return Gap("none"), reading
    if body.get("code") != "Ok" or not body.get("routes"):
        raise SourceDown("the routing engine gave no usable reply")
    snapped = tuple(round(point["distance"]) for point in body["waypoints"])
    if max(snapped) > rule["snap_max_m"]:
        return Gap("none", snapped), reading
    found = body["routes"][0]
    return Way(round(found["duration"]), round(found["distance"] / 1000, 1), "OSRM", snapped=snapped), reading


async def between(client, start, stop, mode, rule):
    """(Way or Gap, readings). `mode` is a costing model of Valhalla: auto, pedestrian or bicycle. OSRM knows cars only."""
    found, readings = None, []
    try:
        found, reading = await valhalla(client, start, stop, mode, rule)
        readings.append(reading)
    except SourceDown:
        if mode != "auto":
            raise
    if mode != "auto" or isinstance(found, Way) and not found.ferry or isinstance(found, Gap) and found.why == "none":
        return found, readings
    try:
        other, reading = await osrm(client, start, stop, rule)
    except SourceDown:
        if isinstance(found, Way):
            return found, readings
        raise
    if isinstance(found, Way) and not (isinstance(other, Way) and other.seconds < found.seconds):
        return found, readings
    return other, [reading]
