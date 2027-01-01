"""Ships as the coastal AIS receivers of Fintraffic hear them: which ship a question means, and its newest position report. Covers the northern Baltic Sea."""

import datetime as dt
import re
from dataclasses import dataclass

from teras import ribut
from teras.cuaca import distance_km
from teras.klien import SourceDown

MMSI = re.compile(r"\bMMSI\s*(?:number|no\.?)?\s*[:=#]?\s*(\d{9})\b|(?<![\w.])([2-7]\d{8})(?![\w.]\d|\d)", re.I)
IMO = re.compile(r"\bIMO\s*(?:number|no\.?)?\s*[:=#]?\s*(\d{7})\b", re.I)
AT_ANCHOR = 1
STATES = {
    0: "under way using engine",
    1: "at anchor",
    2: "not under command",
    3: "restricted in her ability to manoeuvre",
    4: "constrained by her draught",
    5: "moored",
    6: "aground",
    7: "engaged in fishing",
    8: "under way sailing",
}


def imo_holds(number):
    """The last digit of an IMO number checks the first six (weights 7 to 2)."""
    return sum(int(digit) * weight for digit, weight in zip(number[:6], range(7, 1, -1), strict=True)) % 10 == int(number[6])


def key(name):
    return re.sub(r"[^A-Z0-9]+", " ", name.upper()).strip()


@dataclass(frozen=True)
class Report:
    mmsi: int
    latitude: float
    longitude: float
    speed: float | None  # knots; None = the ship sends "not available"
    course: float | None
    state: int
    seen: dt.datetime


def report(row):
    about = row["properties"]
    lon, lat = row["geometry"]["coordinates"]
    speed, course = about.get("sog"), about.get("cog")
    return Report(
        row["mmsi"],
        lat,
        lon,
        speed if speed is not None and speed < 102.2 else None,
        course if course is not None and course < 360 else None,
        about.get("navStat", 15),
        dt.datetime.fromtimestamp(about["timestampExternal"] / 1000, dt.UTC),
    )


async def register(client):
    """([{mmsi, imo, name, ...}], reading) of the ships heard lately."""
    reading = await client.fetch("ais-vessels", headers={"Accept": "application/json"})
    return reading.json(), reading


async def positions(client, mmsi=None):
    """([Report], reading): one ship, or every ship heard lately."""
    reading = await client.fetch("ais-locations", params={"mmsi": mmsi} if mmsi else None)
    rows = reading.json().get("features")
    if rows is None:
        raise SourceDown("the AIS service returned no list of positions")
    return [report(row) for row in rows], reading


def match(ships, written):
    """Ships whose whole name is written in the text; the longest name wins, so MARIA II is not read as MARIA."""
    text = f" {key(written)} "
    held = [ship for ship in ships if len(key(ship["name"])) >= 3 and f" {key(ship['name'])} " in text]
    longest = max((len(key(ship["name"])) for ship in held), default=0)
    return [ship for ship in held if len(key(ship["name"])) == longest]


KM = {"n": 1.852, "k": 1.0, "m": 1.609344}   # by the first letter of the unit
LEG = re.compile(r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(nautical miles?|nmi?|km|kilomet(?:er|re)s?|miles?)\b[^?!;]{0,40}?"
                 r"\b(?:in|over|within|during)\s+(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|days?)\b", re.I)
SPOT = re.compile(r"(\d{1,2}(?:\.\d+)?)\s*°?\s*([NS])\W{1,3}(\d{1,3}(?:\.\d+)?)\s*°?\s*([EW])\b")
TIME = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d)(?![\d:]))?\b")
KNOTS = re.compile(r"(?<![\w.])(\d{1,2}(?:\.\d+)?)[\s-]*(?:knots?|kts?|kn)\b", re.I)


DAY = re.compile(r"\b\d{4}-\d\d-\d\d\b")


def worked_out(text):
    """(knots, how) from a distance and a time, or from two positions with their times, or None."""
    if held := LEG.search(text):
        hours = float(held[3]) * {"h": 1, "m": 1 / 60, "d": 24}[held[4][0].lower()]
        if hours:
            km = float(held[1].replace(",", "")) * KM[held[2][0].lower()]
            return km / 1.852 / hours, f"{held[1]} {held[2]} in {held[3]} {held[4]}"
    spots, times = SPOT.findall(text), TIME.findall(text)
    if len(spots) == 2 and len(times) == 2 and len(KNOTS.findall(text)) < 2:   # each position with its own speed: those are reports
        ends = [(float(lat) * (1 if ns == "N" else -1), float(lon) * (1 if ew == "E" else -1)) for lat, ns, lon, ew in spots]
        first, last = (int(hour) * 60 + int(minute) + int(second or 0) / 60 for hour, minute, second in times)
        if last < first and len(set(DAY.findall(text))) == 1:   # one day and the newer position first
            first, last = last, first
        minutes = (last - first) % 1440
        if minutes:
            miles = distance_km(*ends[0], *ends[1]) / 1.852
            return miles / (minutes / 60), f"{miles:.1f} nautical miles between the two positions in {minutes:g} minutes"
    return None


def speeds(text):
    """(speed stated as a fact or None, (limit, whether the question is if the ship stays under it) or None)."""
    fact = limit = None
    for held in KNOTS.finditer(text):
        about = ribut.LIMIT.search(text[max(0, held.start() - 30):held.end() + 12])
        if about and ribut.is_question(text, held.start()):
            limit = limit or (float(held[1]), bool(re.match(r"below|under|less", about[0], re.I)))
        else:
            fact = float(held[1]) if fact is None else fact
    return fact, limit
