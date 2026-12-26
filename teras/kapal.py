"""Ships as the coastal AIS receivers of Fintraffic hear them: which ship a question means, and its newest position report. Covers the northern Baltic Sea."""

import datetime as dt
import re
from dataclasses import dataclass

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
