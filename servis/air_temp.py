"""Air temperature at a place now, from a weather model that is fed with measurements, with the nearest station's reading beside it."""
import asyncio
import datetime as dt
import re

from teras import arah, cuaca, cuacalalu, lalu, tarikh
from teras.balasan import missing, reply
from teras.klien import SourceDown

VERSION = "1.0.0"
METHOD = ("The place is looked up in GeoNames through Open-Meteo. The temperature is Open-Meteo's current value for those coordinates, 2 m above the ground: a weather model "
          "fed with measurements, renewed every 15 minutes. The latest METAR reading of the nearest station stands beside it. A past day or hour is read from the "
          "historical analysis.")
WHY_DISTINCT = ("Gives the value for the place itself rather than for an airport, and puts the nearest station's dated reading and its distance beside it, "
                "so the gap can be seen.")
EXAMPLE = "What is the current air temperature in London, in degrees Celsius?"
AHEAD = re.compile(r"\b(?:tomorrow|tonight|weekend|forecast|will|later today|next (?:week|month|hour|few|\d+)\w*|in \d+ (?:hours?|days?)|over the (?:next|coming))\b", re.I)
IN_F = re.compile(r"\bfahrenheit\b|°\s?F\b|(?<=\d)\s?F\b|\bdegrees F\b", re.I)
FREEZING = re.compile(r"\b(?:freezing|below zero)\b", re.I)


def warm(value):
    return round(value * 9 / 5 + 32, 1)


async def model(client, place):
    """(degrees Celsius, moment, reading) of the model's current value."""
    reading = await client.fetch("open-meteo-now", params={"latitude": round(place.lat, 3), "longitude": round(place.lon, 3), "current": "temperature_2m", "timezone": "UTC"})
    held = reading.json().get("current") or {}
    if held.get("temperature_2m") is None or not held.get("time"):
        raise SourceDown("Open-Meteo returned no current temperature")
    return held["temperature_2m"], cuaca.utc(held["time"]), reading


def facing(question, value, in_f):
    """"Yes, " or "No, " for a temperature held against a limit or against freezing; "" for any other question."""
    if not arah.STARTS.match(question):
        return ""
    if held := arah.compared(question, warm(value) if in_f else value):
        return f"{held}, "
    return ("Yes, " if value <= 0 else "No, ") if FREEZING.search(question) else ""


def where(place):
    """"in Oslo, Norway", or "at 61.99, -6.77" for coordinates."""
    return f"{'in' if place.name[-1].isalpha() or place.country else 'at'} {place.name}"


def clock(moment):
    return f"{moment:%H:%M} UTC on {moment.day} {moment:%B %Y}"


def ahead(place):
    return reply(f"Cannot tell: this service gives the air temperature {where(place)} now or in the past and makes no forecast.", verdict="not_covered", method=METHOD,
                 confidence="none", fields={"temperature_c": None}, location=place.name, limitations=["The service weather gives forecasts for up to 16 days."])


async def past(client, place, found, days, question, show, in_f):
    """The value of a past hour (local time), or the mean of a past day with its lowest and highest hour."""
    first, last, label, hour = days
    if first < dt.date(*cuaca.settings()["analysis_from"]):
        return missing([f"a day since {cuaca.settings()['analysis_from'][0]} (the analysis starts there)"], "What was the temperature in London on 1 December 2026?", METHOD)
    rows, reading = await cuacalalu.read(client, place, first, last)
    local = client.now().replace(tzinfo=None) + dt.timedelta(seconds=reading.json().get("utc_offset_seconds") or 0)
    if hour is not None and dt.datetime.combine(first, dt.time(hour)) > local:
        return ahead(place)
    if len(rows) < ((last - first).days + 1) * 24 * cuaca.settings()["coverage_min"]:
        raise SourceDown(f"the historical analysis has no full record of {place.name} {label}")
    heat = [row[0] for row in rows.values()]
    at = dt.datetime.combine(first, dt.time(hour)) if hour is not None else None
    value = rows[at][0] if at in rows else round(sum(heat) / len(heat), 1)
    lead = facing(question, value, in_f)
    what = f"air temperature {where(place)} at {hour:02d}:00 local time {label}" if at in rows else f"mean air temperature {where(place)} {label}"
    return reply(f"{lead}{'the' if lead else 'The'} {what} was {show(value)}. Lowest hour of the period {show(min(heat))}, highest {show(max(heat))}.", method=METHOD,
                 confidence="single", value=value, unit="degrees Celsius", fields={"temperature_c": value}, location=place.name, latitude=place.lat, longitude=place.lon,
                 temp_min_c=min(heat), temp_max_c=max(heat), evidence=[*([found.evidence()] if found else []), reading.evidence()],
                 limitations=["The values come from a weather model fed with the measurements of the time, for a grid cell of several kilometres; "
                              "a station can differ by a degree or two."])


async def answer(ask, client):
    question = ask.question
    name = ask.get("location") or (coords.group() if (coords := cuaca.COORDS.search(question)) else cuaca.place_name(question))
    if not name:
        return missing(["the location (a city or place name)"], EXAMPLE, METHOD)
    place, found = await cuaca.find(client, name)
    if place is None:
        return missing([f"a location the gazetteer knows ({name[:60]} was not found)"], EXAMPLE, METHOD)
    in_f = bool(IN_F.search(question))
    both = in_f or place.country in cuaca.settings()["fahrenheit_countries"]

    def show(value):
        return f"{warm(value):g} °F ({value:g} °C)" if in_f else f"{value:g} °C" + (f" ({warm(value):g} °F)" if both else "")

    today = client.now().date()
    days = cuacalalu.days_in(question, client.now())
    if hour := lalu.today_at(question):
        days = (today, today, f"on {today:%A} {today.day} {today:%B %Y}", hour.hour)
    if days:
        return await past(client, place, found, days, question, show, in_f)
    if AHEAD.search(question) or any(day > today + dt.timedelta(days=1) for _, day in tarikh.dates(question, today)):
        return ahead(place)
    wait = cuaca.settings()["station"]["wait_s"]
    held, seen = await asyncio.gather(cuaca.quiet(model(client, place)), cuaca.quiet(asyncio.wait_for(cuaca.station(client, place), wait)))
    if not held and not seen:
        raise SourceDown("neither the weather model nor a station near the place could be read")
    evidence, near = [found.evidence()] if found else [], None
    if seen:
        near, reading = seen
        evidence.append(reading.evidence(station=near["id"], observed_at=near["observed"].strftime("%Y-%m-%dT%H:%M:%SZ")))
    value, moment = (held[0], held[1]) if held else (near["temperature"], near["observed"])
    lead = facing(question, value, in_f)
    text = f"{lead}{'the' if lead else 'The'} current air temperature {where(place)} is {show(value)} "
    apart = None
    if held:
        evidence.insert(0, held[2].evidence(as_of=moment.strftime("%Y-%m-%dT%H:%M:%SZ")))
        text += f"(Open-Meteo, {clock(moment)})."
        if near:
            apart = round(abs(near["temperature"] - value), 1)
            text += f" The station {near['name']} ({near['id']}), {near['distance_km']} km away, measured {show(near['temperature'])} at {near['observed']:%H:%M} UTC."
    else:
        text += f"(measured at {clock(moment)} by the station {near['name']} ({near['id']}), {near['distance_km']} km away; the weather model could not be read)."
    padded = f" {re.sub(r'[^a-z]+', ' ', question.lower())} "
    left = next((what for words, what in ask.options["not_given"].items() if f" {words} " in padded), None)
    text += f" No figure for {left} is given by this service." if left else ""
    confidence = "partial" if left or not held else "single" if not near else "differs" if apart > ask.options["apart_c"] else "agreed"
    return reply(text, method=METHOD, confidence=confidence, value=value, unit="degrees Celsius", fields={"temperature_c": value}, location=place.name,
                 latitude=place.lat, longitude=place.lon, observed_at=moment.strftime("%Y-%m-%dT%H:%M:%SZ"), station=near, evidence=evidence,
                 limitations=["The model value stands for a grid cell of a few kilometres; a street, a roof or a hill inside it can be a degree or two warmer or colder.",
                              "The station is at an airport as a rule and reports whole degrees, once or twice an hour."])
