"""Weather: which place, which hours, what each agency forecasts for them, and what the nearest station measures now."""
import datetime as dt
import math
import re
import unicodedata
from dataclasses import dataclass, field
from functools import cache

import yaml

from teras import julathari, syarikat, tempat
from teras.klien import SourceDown
from teras.tempat import Place
from teras.tempat import pair_in as pair_in
from teras.tetapan import ROOT

WORD = r"[^\W\d_a-z][\w'’.-]*"
NAME = rf"{WORD}(?:\s+(?:(?:de|la|le|el|of|upon|am|an|der|du|sur|da|do|di|des|del|los|las)\s+){{0,2}}{WORD}){{0,4}}"
AFTER = re.compile(rf"\b(?:[Ii]n|[Ff]or|[Aa]t|[Nn]ear|[Aa]round|[Oo]f)\s+(?:the\s+)?(?:city\s+of\s+)?({NAME}(?:,\s*{NAME}){{0,2}})")
ANY = re.compile(rf"{NAME}(?:,\s*{NAME}){{0,2}}")
PLAIN = re.compile(r"\b(?:in|for|at|near)\s+([a-z][a-z' -]{2,60})")
ENDS = re.compile(r"(?<=[^\W\d_]{4})\.\s+(?=\w)")   # the end of a sentence; "St. Louis" and "Washington D.C." hold shorter words
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


@cache
def settings():
    return yaml.safe_load((ROOT / "config" / "cuaca.yaml").read_text(encoding="utf-8"))


def trimmed(name):
    """Drop words that are never a place from both ends of a run of capitalised words."""
    parts = [part.split() for part in name.split(",")]
    skip = set(settings()["not_places"])
    for words in parts:
        while words and words[0].strip(".") in skip:
            words.pop(0)
        while words and words[-1].strip(".") in skip:
            words.pop()
    return ", ".join(" ".join(words).rstrip(".") for words in parts if words)


def place_name(text):
    """The place a question names, or None. Capitalised words after "in", "for", "at"; then any capitalised words; then plain words after "in"."""
    text = ENDS.sub(" ; ", text)
    for pattern in (AFTER, ANY):
        found = [name for m in pattern.finditer(text) if (name := trimmed(m.group(m.lastindex or 0))) and name not in settings()["lone_words"]]
        if found:
            return found[0]
    for match in PLAIN.finditer(text):
        words = []
        for word in match.group(1).split():
            if word in settings()["stop_words"]:
                break
            words.append(word)
        if words:
            return " ".join(words[:4])
    return None


def fold(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if c.isalnum())


async def quiet(task):
    try:
        return await task
    except (SourceDown, TimeoutError, KeyError, TypeError, ValueError):  # one agency less, never no answer
        return None


async def find(client, name):
    """(Place, reading) for a name or "latitude,longitude"; (None, reading) when the gazetteer has none."""
    if coords := tempat.by_figures(name) or tempat.by_figures(" ".join(re.findall(r"\(([^)]*)\)", name)), whole=False):
        lat, lon = coords
        return (Place(f"{lat}, {lon}", lat, lon) if abs(lat) <= 90 and abs(lon) <= 180 else None), None
    if station := tempat.by_station(name, settings()["stations"]):
        return station, None
    name = re.sub(r"\s*\([^)]*\)", "", name).strip()
    name = settings()["same_place"].get(name.lower().rstrip("."), name)
    city, _, rest = (part.strip() for part in name.partition(","))
    country, region, written = syarikat.place(rest or city)
    if not rest and written:
        shorter = re.sub(rf"\s+{re.escape(written)}\.?$", "", city, flags=re.I)  # "London UK", "Paris Texas"; never "Mexico City"
        if shorter == city:
            country = region = None
        city = shorter
    place, reading = await looked_up(client, city, country, region, rest)
    for name in tempat.shorter(city) if place is None else []:
        place, reading = await looked_up(client, name, country, region, rest)
        if place:
            break
    return place, reading


async def looked_up(client, city, country, region, rest):
    """(Place, reading) of the gazetteer's best row for a town, held against the country, state or region given."""
    reading = await client.fetch("open-meteo-places", params={"name": city, "count": 20})
    rows = [row for row in reading.json().get("results") or [] if row.get("feature_code", "").startswith(("PPL", "ADM", "PCL", "ISL"))]
    named = tempat.state_in([part.strip() for part in rest.split(",")]) if rest else None
    if named and (at_home := [row for row in rows if row.get("country_code") == "US" and (row.get("admin1") or "").lower() == named]):
        rows = at_home
    elif country:
        rows = [row for row in rows if row.get("country_code") == country]
        state = syarikat.settings()["us_states"].get(region.partition("-")[2]) if region else None
        rows = [row for row in rows if not state or (row.get("admin1") or "").lower() == state]
    elif rest:
        wanted = [fold(part) for part in rest.split(",")]
        rows = [row for row in rows if any(w and w in {fold(row.get(k) or "") for k in ("country", "admin1", "admin2", "country_code")} for w in wanted)]
    same = [row for row in rows if fold(row["name"]) == fold(city)] or rows[:1]
    if not same:
        return None, reading
    weight = settings()["city_weight"]  # Singapore the city, not the country; Penang the state, not a village elsewhere
    best = max(same, key=lambda row: ((row.get("population") or 0) * (weight if row["feature_code"].startswith("PPL") else 1), row["feature_code"].startswith("PPL")))
    return placed(best), reading


def placed(row):
    """The Place of one row of the gazetteer."""
    state = f", {row['admin1']}" if row.get("country_code") == "US" and row.get("admin1") else ""
    land = row.get("country") or row.get("country_code", "")
    return Place(", ".join(dict.fromkeys(part for part in (f"{row['name']}{state}", land) if part)), row["latitude"], row["longitude"], row.get("country_code", ""))


@dataclass(frozen=True)
class Window:
    start: dt.datetime   # local clock time
    end: dt.datetime
    label: str


def a_day(day, today, label=None):
    start = dt.datetime.combine(day, dt.time())
    return Window(start, start + dt.timedelta(days=1), label or f"on {day:%A} {day.day} {day:%B}" + (f" {day.year}" if day.year != today.year else ""))


def date_in(text, today):
    """A written date: 2026-12-26, 26 December, December 26. Without a year: the next one."""
    iso = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
    month = "|".join(MONTHS)
    words = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({month})[a-z]*(?:,?\s+(\d{{4}}))?|"
                      rf"\b({month})[a-z]*\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(\d{{4}}))?", text)
    try:
        if iso:
            return dt.date(*map(int, iso.groups()))
        if words:
            day, name, year = words.group(1, 2, 3) if words.group(1) else (words.group(5), words.group(4), words.group(6))
            found = dt.date(int(year or today.year), MONTHS.index(name) + 1, int(day))
            return found if year or found >= today else found.replace(year=today.year + 1)
    except ValueError:
        return None
    return None


COUNTS = {word: number for number, word in enumerate("two three four five six seven eight nine ten eleven twelve".split(), 2)}
COUNTS |= {f"{ten}{join}{word}": value * 10 + number for value, ten in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)
           for word, number in [("", 0), ("one", 1), *COUNTS.items()] if number < 10 for join in (("-", " ") if word else ("",))}
SPELLED = re.compile(rf"(?<![\w-])({'|'.join(sorted(COUNTS, key=len, reverse=True))})(?=[- ](?:hours?|days?|weeks?)\b)", re.I)
WEEKS = re.compile(r"\b(next|coming|following)\s+(\d{1,2})\s+weeks\b", re.I)
ON_THAT_DAY = re.compile(r"(?<!next )(?<!over )(?<!the )(?<!for )(?<!through )(?<!ahead )(?<!first )\b(\d{1,2})\s+days?\s+from\s+(?:now|today)\b"
                         r"|\bin\s+(\d{1,2})\s+days['’]?\s+time\b", re.I)
NEXT_HOURS = re.compile(r"\b(?:next|coming|following)\s+\d{1,3}\s+(?:hours?|days?)\b", re.I)
A_WEEK = re.compile(r"\b(?:the\s+)?(?:next|coming|following)\s+week\b|\bweek\s+ahead\b", re.I)


def in_figures(text):
    """"the next three days" as "the next 3 days", "the coming week" as "the next 7 days"."""
    text = SPELLED.sub(lambda m: str(COUNTS[m[1].lower()]), text)
    text = WEEKS.sub(lambda m: f"{m[1]} {int(m[2]) * 7} days", text)
    return text if NEXT_HOURS.search(text) else A_WEEK.sub("next 7 days", text)   # "next week I am away; any storm in the next 36 hours?"


def apart(text):
    """Whether the next hours or days are asked about in another sentence than tomorrow: "We sail tomorrow. Any gale in the next 3 days?"."""
    return any(NEXT_HOURS.search(part) and "tomorrow" not in part for part in re.split(r"[.?!;]\s", text))


def window(text, hours, now):
    """The local hours a question asks about, from `now` (local clock). Without any time word: the next `default_hours`."""
    text, hour = in_figures(text.lower()), now.replace(minute=0, second=0, microsecond=0, tzinfo=None)
    today = hour.date()
    ahead = re.search(r"\b(?:next|coming|following)\s+(\d{1,3})\s+(hour|day)s?|\b(\d{1,3})[- ](hour|day)s?\b", text)
    if ahead and not hours:
        hours = int(ahead.group(1) or ahead.group(3)) * (24 if "day" in ahead.group(2, 4) else 1)
    named = julathari.read(text, today)
    if named and julathari.whole(named) and len(named := [day for day in named if day >= today]) > 1:
        start = max(hour, dt.datetime.combine(named[0], dt.time()))
        return Window(start, dt.datetime.combine(named[-1], dt.time()) + dt.timedelta(days=1), julathari.label(named))
    written = date_in(text, today)
    if written:
        return a_day(written, today)
    if "day after tomorrow" in text:
        return a_day(today + dt.timedelta(days=2), today)
    if "tomorrow" in text and not (hours and apart(text)):
        return a_day(today + dt.timedelta(days=1), today)
    if later := ON_THAT_DAY.search(text):   # "two days from now" is one day, not the hours until then
        return a_day(today + dt.timedelta(days=int(later[1] or later[2])), today)
    if re.search(r"\bthis\s+week\b", text) and not (hours and NEXT_HOURS.search(text)):   # "netting goes up this week; outlook for the next 36 hours"
        return Window(hour, dt.datetime.combine(today + dt.timedelta(days=7 - today.weekday()), dt.time()), "for the rest of this week")
    if hours:
        return Window(hour, hour + dt.timedelta(hours=hours), f"over the next {hours} hours")
    if "tonight" in text:
        night = settings()["night"]
        start = max(hour, dt.datetime.combine(today, dt.time(night["start"])))
        return Window(start, dt.datetime.combine(today, dt.time(night["start"])) + dt.timedelta(hours=night["hours"]), "tonight")
    if "weekend" in text:
        start = dt.datetime.combine(today + dt.timedelta(days=(5 - today.weekday()) % 7 if today.weekday() != 6 else 0), dt.time())
        end = start + dt.timedelta(days=2 if today.weekday() != 6 else 1)
        return Window(max(start, hour), end, f"this weekend ({start.day} {start:%B} to {(end - dt.timedelta(days=1)).day} {end - dt.timedelta(days=1):%B})")
    for index, name in enumerate(DAYS):
        if re.search(rf"\b{name}\b", text):
            return a_day(today + dt.timedelta(days=(index - today.weekday()) % 7), today)
    if re.search(r"\btoday\b", text):
        return Window(hour, dt.datetime.combine(today + dt.timedelta(days=1), dt.time()), f"for the rest of today, {today.day} {today:%B}")
    return Window(hour, hour + dt.timedelta(hours=settings()["default_hours"]), f"over the next {settings()['default_hours']} hours")


def spoken(text, window):
    """The period in the question's own words ("tomorrow", "over the next 7 days"). A date the reader did not name stands in the field `when`, not in the sentence."""
    text, label = in_figures(text.lower()), window.label
    if label.startswith("on ") and not date_in(text, window.start.date()):
        day = next((name for name in DAYS if re.search(rf"\b{name}\b", text)), None)
        return "the day after tomorrow" if "day after tomorrow" in text else "tomorrow" if "tomorrow" in text else f"on {day.capitalize()}" if day else label
    days = round((window.end - window.start).total_seconds() / 86400)
    if label.startswith("over the next") and re.search(rf"\b{days}[- ]days?\b", text):
        return f"over the next {days} day{'s' if days > 1 else ''}"
    return label.split(" (")[0].split(", ")[0]


@dataclass
class Series:
    """One agency's hourly forecast, keyed by hour in UTC."""
    agency: str
    reading: object
    temperature: dict = field(default_factory=dict)
    rain: dict = field(default_factory=dict)
    code: dict = field(default_factory=dict)

    def inside(self, start, end):
        """(high, low, peak rain chance or None) for the hours in [start, end], or None when too few of them are covered."""
        hours = max(1, round((end - start).total_seconds() / 3600))
        held = [value for moment, value in self.temperature.items() if start <= moment < end]
        if len(held) < hours * settings()["coverage_min"]:
            return None
        rain = [value for moment, value in self.rain.items() if start <= moment < end]
        return max(held), min(held), max(rain) if rain else None


def utc(text):
    moment = dt.datetime.fromisoformat(text)
    return (moment if moment.tzinfo else moment.replace(tzinfo=dt.UTC)).astimezone(dt.UTC)


def values(moments, column):
    return {utc(moment): value for moment, value in zip(moments, column or [], strict=False) if value is not None}


async def open_meteo(client, place):
    """(Series, seconds the local clock is ahead of UTC)."""
    reading = await client.fetch("open-meteo", params={"latitude": round(place.lat, 3), "longitude": round(place.lon, 3), "timezone": "auto", "forecast_days": 16,
                                                       "hourly": "temperature_2m,precipitation_probability,weather_code"})
    body = reading.json()
    hourly, offset = body.get("hourly") or {}, body.get("utc_offset_seconds")
    if not hourly.get("time") or offset is None:
        raise SourceDown("Open-Meteo returned no hourly forecast")
    zone = dt.timezone(dt.timedelta(seconds=offset))
    moments = [dt.datetime.fromisoformat(moment).replace(tzinfo=zone).isoformat() for moment in hourly["time"]]
    return Series("Open-Meteo", reading, *(values(moments, hourly.get(k)) for k in ("temperature_2m", "precipitation_probability", "weather_code"))), offset


async def met_norway(client, place):
    reading = await client.fetch("met-norway", params={"lat": round(place.lat, 3), "lon": round(place.lon, 3)})
    rows = reading.json()["properties"]["timeseries"]
    return Series("MET Norway", reading, {utc(r["time"]): r["data"]["instant"]["details"]["air_temperature"] for r in rows if "next_1_hours" in r["data"]})


async def nws(client, place):
    point = (await client.fetch("nws", path=f"/points/{round(place.lat, 4)},{round(place.lon, 4)}")).json()["properties"]
    reading = await client.fetch("nws", path=f"/gridpoints/{point['gridId']}/{point['gridX']},{point['gridY']}/forecast/hourly")
    series = Series("US National Weather Service", reading)
    for row in reading.json()["properties"]["periods"]:
        moment, value = utc(row["startTime"]), row["temperature"]
        series.temperature[moment] = (value - 32) * 5 / 9 if row["temperatureUnit"] == "F" else value
        if (chance := (row.get("probabilityOfPrecipitation") or {}).get("value")) is not None:
            series.rain[moment] = chance
    return series


def distance_km(lat1, lon1, lat2, lon2):
    a, b, c, d = map(math.radians, (lat1, lon1, lat2, lon2))
    return 12742 * math.asin(math.sqrt(math.sin((c - a) / 2) ** 2 + math.cos(a) * math.cos(c) * math.sin((d - b) / 2) ** 2))


def report(text):
    """(time in UTC, whole degrees Celsius) of a METAR file: a line with the date and time, then the report."""
    first, _, rest = text.partition("\n")
    found = re.search(r"\s(M?)(\d\d)/(?:M?\d\d)?(?=[\s=]|$)", rest)
    if not found:
        raise SourceDown("the station's report has no temperature")
    try:
        moment = dt.datetime.strptime(first.strip(), "%Y/%m/%d %H:%M").replace(tzinfo=dt.UTC)
    except ValueError:
        raise SourceDown("the station's report has no time") from None
    return moment, -int(found[2]) if found[1] else int(found[2])


async def listed_station(client, place):
    """The same as `station`, from the files of the listed stations close to the place, nearest first."""
    rule, now = settings()["station"], client.now()
    near = sorted((distance_km(place.lat, place.lon, lat, lon), code, name) for code, (lat, lon, name) in settings()["stations"].items())
    for apart, code, name in near[:2]:
        if apart > rule["near_km"]:
            break
        try:
            reading = await client.fetch("metar-station", path=f"/{code}.TXT")
            observed, value = report(reading.body.decode("ascii", "replace"))
        except SourceDown:
            continue
        if now - observed <= dt.timedelta(minutes=rule["max_age_min"]):
            return {"id": code, "name": name, "temperature": value, "observed": observed, "distance_km": round(apart)}, reading
    return None


async def station(client, place):
    """The nearest station with a fresh temperature: ({id, name, temperature, observed, distance_km}, reading)."""
    if held := await listed_station(client, place):
        return held
    rule, now = settings()["station"], client.now().timestamp()
    for box in rule["box_deg"]:
        wide = min(box / max(math.cos(math.radians(place.lat)), 0.1), 20)
        corners = (max(place.lat - box, -90), max(place.lon - wide, -180), min(place.lat + box, 90), min(place.lon + wide, 180))
        try:
            reading = await client.fetch("metar", params={"bbox": ",".join(f"{c:.2f}" for c in corners), "format": "json"})
            rows = reading.json()
        except SourceDown:  # an empty box is answered with 204
            continue
        fresh = [row for row in rows if row.get("temp") is not None and now - row["obsTime"] <= rule["max_age_min"] * 60]
        if fresh:
            row = min(fresh, key=lambda r: (distance_km(place.lat, place.lon, r["lat"], r["lon"]), r["icaoId"]))
            return {"id": row["icaoId"], "name": (row.get("name") or row["icaoId"]).split(",")[0], "temperature": row["temp"],
                    "observed": dt.datetime.fromtimestamp(row["obsTime"], dt.UTC), "distance_km": round(distance_km(place.lat, place.lon, row["lat"], row["lon"]))}, reading
    raise SourceDown("no weather station near the place reported in the last hours")
