"""One end of a journey: coordinates as written, a town, an airport, a landmark or a street address."""

import csv
import re
from functools import cache

from teras import cuaca, syarikat
from teras.klien import SourceDown
from teras.tempat import Place
from teras.tetapan import ROOT

AIRPORT = re.compile(r"\b(?:air\s?port|aerodrome|airfield)\b", re.I)
CODE = re.compile(r"^([A-Z]{3})(?:\s+(?i:(?:international\s+)?airport))?$")
NOT_NAMED = re.compile(r"\b(?:the|air\s?port|aerodrome|airfield|international|intl|terminal\s+\w+)\b", re.I)
MIDDLE = re.compile(r"^(?:central|inner|(?:the\s+)?(?:city\s+)?cent(?:re|er)\s+of)\s+(?=\S)", re.I)
JSON_MARKS = re.compile(r"[{}\"'\[\]]")


@cache
def airports():
    with open(ROOT / "config" / "lapangan.csv", encoding="utf-8", newline="") as handle:
        return {row["iata"]: row for row in csv.DictReader(handle)}


def airport(written):
    """The airport of a three-letter code ("JFK", "SFO airport") or of a name that says airport ("Heathrow Airport"), or None."""
    text = written.partition(",")[0].strip()
    code = CODE.match(text)
    if code and code[1] in airports() and (AIRPORT.search(text) or code[1].lower() not in cuaca.settings()["same_place"]):
        found = airports()[code[1]]
    elif AIRPORT.search(text):
        words = [fold for word in re.split(r"[\s/-]+", NOT_NAMED.sub(" ", text)) if (fold := cuaca.fold(word))]
        held = [row for row in airports().values() if words and all(word in cuaca.fold(row["name"] + row["town"]) for word in words)]
        if not held:
            return None
        found = min(held, key=lambda row: (row["size"] != "large", cuaca.fold(row["town"].partition("(")[0]) != "".join(words), len(row["name"])))
    else:
        return None
    town = "" if found["town"] in found["name"] else f", {found['town']}"
    return Place(f"{found['name']}{town}", float(found["lat"]), float(found["lon"]), found["country"])


def same_town(written, name):
    """Whether the gazetteer's town is the one written: "Boston", "Springfield, IL", "London UK"; not Big Bend for "Big Ben"."""
    city, first = written.partition(",")[0].strip(), cuaca.fold(name.partition(",")[0])
    land = syarikat.place(city)[2]
    shorter = re.sub(rf"\s+{re.escape(land)}\.?$", "", city, flags=re.I) if land else city
    known = cuaca.settings()["same_place"].get(written.lower().rstrip("."), city)
    plain = re.sub(r"\s+city$", "", city, flags=re.I)   # "New York City"
    return first in {cuaca.fold(text) for text in (city, shorter, plain, known.partition(",")[0], written)}


async def town(client, written):
    """(Place, reading) when the text gives coordinates or is the name of a town; (None, None) otherwise."""
    place, reading = await cuaca.find(client, written)
    return (place, reading) if place and (reading is None or same_town(written, place.name)) else (None, None)


async def middle(client, written, people):
    """(Place, reading) of the city in "central London". Only a city of `people` or more counts: "Central Park" is not the town of Park."""
    city = MIDDLE.sub("", written)
    if city == written:
        return None, None
    place, reading = await town(client, city)
    rows = rows_of(reading) if place else []
    large = any((row.get("population") or 0) >= people and round(row["latitude"], 2) == round(place.lat, 2) for row in rows)
    return (place, reading) if large else (None, None)


def alike(written, text):
    """Whether the text holds at least half of the words asked for. Both searches are lenient, and a word they did not know must not become a place."""
    held = cuaca.fold(text)
    words = [fold for word in re.split(r"[\s-]+", written.partition(",")[0]) if (fold := cuaca.fold(word))]
    return bool(words) and 2 * sum(word in held for word in words) >= len(words)


async def landmark(client, written, near, reach, exact=False):
    """(Place, reading) of the first article Wikipedia finds that has a position and such a title, within `reach` km of `near`."""
    query = {"action": "query", "generator": "search", "gsrsearch": written, "gsrlimit": 8, "prop": "coordinates", "colimit": "max", "format": "json", "formatversion": 2}
    reading = await client.fetch("wikipedia", params=query)
    for page in sorted(reading.json().get("query", {}).get("pages", []), key=lambda page: page["index"]):
        at = next(((spot["lat"], spot["lon"]) for spot in page.get("coordinates", [])), None)
        same = cuaca.fold(page["title"].partition("(")[0]) == cuaca.fold(written) if exact else alike(written, page["title"])
        if at and same and (not near or cuaca.distance_km(near.lat, near.lon, *at) <= reach):
            return Place(page["title"], *(round(figure, 6) for figure in at)), reading
    return None, reading


async def address(client, written, near):
    """(Place, reading) of a street address or another name on OpenStreetMap."""
    params = {"q": written, "limit": 5, "lang": "en"} | ({"lat": round(near.lat, 2), "lon": round(near.lon, 2)} if near else {})
    try:
        reading = await client.fetch("photon", params=params)
    except SourceDown:
        raise SourceDown(f"the map search that places {written[:60]} did not answer") from None
    for row in reading.json().get("features") or []:
        about, (lon, lat) = row["properties"], row["geometry"]["coordinates"]
        if alike(written, " ".join(str(value) for value in about.values())):
            street = " ".join(part for part in (about.get("housenumber"), about.get("street")) if part)
            parts = (about.get("name") or street or written, about.get("city"), about.get("country"))
            return Place(", ".join(dict.fromkeys(part for part in parts if part)), round(lat, 6), round(lon, 6), about.get("countrycode", "")), reading
    return None, reading


async def spot(client, written, near, rule):
    """(Place or None, reading or None) of a name that is neither a town nor an airport."""
    rest = written.partition(",")[2].strip()
    hint = (await town(client, rest))[0] if rest else None
    searched = None
    if not written[:1].isdigit():
        try:
            place, searched = await landmark(client, written, hint or near, rule["around_km"] if hint else rule["reach_km"])
            if place:
                return place, searched
        except SourceDown:   # the map search can still know the place
            pass
    try:
        return await address(client, written, hint or near)
    except SourceDown:
        if searched:         # one search was made and knows no such place
            return None, searched
        raise


def rows_of(reading):
    return (reading.json().get("results") or []) if reading and reading.source == "open-meteo-places" else []


def people_of(place, reading):
    """The number of inhabitants of a town the gazetteer gave."""
    return next((row.get("population") or 0 for row in rows_of(reading) if (row["latitude"], row["longitude"]) == (place.lat, place.lon)), 0)


async def sight(client, written, ends, found, rule):
    """The two ends, a small town moved to the landmark of its name near the other end: Union Station to the White House stays in Washington."""
    if None in ends or cuaca.distance_km(*(figure for place in ends for figure in (place.lat, place.lon))) <= rule["sight_km"]:
        return ends, None
    for index, text in enumerate(written):
        if "," in text or " " not in text or not rows_of(found[index]) or people_of(ends[index], found[index]) >= rule["namesake_people"]:
            continue
        try:
            place, reading = await landmark(client, text, ends[1 - index], rule["sight_km"], exact=True)
        except SourceDown:
            continue
        if place:
            return [place if at == index else end for at, end in enumerate(ends)], reading
    return ends, None


async def nearer(client, written, ends, found, rule):
    """The two ends, one of them moved when they lie farther apart than anyone drives: Boston to Manchester is meant in New Hampshire, JFK to Central Park in New York.
    A small town some hundred kilometres away gives way only to a landmark of exactly its name."""
    def far(place, other):
        return cuaca.distance_km(place.lat, place.lon, other.lat, other.lon) > rule["reach_km"]

    if None in ends or not far(*ends):
        return await sight(client, written, ends, found, rule)
    bare = [index for index, text in enumerate(written) if "," not in text and rows_of(found[index])]
    others = [(row["population"], index, cuaca.placed(row)) for index in bare for row in rows_of(found[index]) if cuaca.fold(row["name"]) == cuaca.fold(written[index])
              and (row.get("population") or 0) >= rule["namesake_people"] and not far(cuaca.placed(row), ends[1 - index])]
    if others:
        _, index, place = max(others, key=lambda other: other[0])
        return [place if at == index else end for at, end in enumerate(ends)], None
    for index in bare:
        if people_of(ends[index], found[index]) < rule["city_people"]:
            try:
                place, reading = await landmark(client, written[index], ends[1 - index], rule["reach_km"])
            except SourceDown:
                continue
            if place:
                return [place if at == index else end for at, end in enumerate(ends)], reading
    return ends, None


async def both(client, origin, destination, rule):
    """([Place or None, Place or None], readings). Towns and airports are settled first: they help to tell which "Big Ben" is meant."""
    written = [JSON_MARKS.sub(" ", text).replace("lng", "lon").strip() if text[:1] in "{[" else text for text in (origin, destination)]
    written = [rule["airport_names"].get(cuaca.fold(text), text) for text in written]
    ends, found, readings = [], [], []
    for text in written:
        place, reading = (field, None) if (field := airport(text)) else await middle(client, text, rule["city_people"])
        if place is None:
            place, reading = await town(client, text)
        ends.append(place)
        found.append(reading)
    ends, reading = await nearer(client, written, ends, found, rule)
    readings += [held for held in (*found, reading) if held]
    for index, text in enumerate(written):
        if ends[index] is None and re.search(r"\w{2}", text):
            ends[index], reading = await spot(client, text, ends[1 - index], rule)
            readings += [reading] if reading else []
            ends, reading = await sight(client, written, ends, found, rule)
            readings += [reading] if reading else []
    return ends, readings
