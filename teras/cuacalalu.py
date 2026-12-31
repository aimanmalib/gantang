"""Weather of days that are over: high, low, mean and precipitation from the hourly values of a historical analysis."""

import datetime as dt
import re
from collections import Counter

from teras import cuaca, harian, jadualcuaca, julathari, lalu
from teras.balasan import missing, reply
from teras.klien import SourceDown

HOURLY = "temperature_2m,precipitation,weather_code"
SNOW = {71, 73, 75, 77, 85, 86}


def days_in(text, now, apart=False):
    """(first day, last day, label, hour of the day or None) of the past days a text names, or None. A clock time is read as local time. Days that do not follow
    each other count only with `apart`. A stretch that reaches today is left to the forecast."""
    if (named := julathari.read(text, now.date())) and (whole := julathari.whole(named)) | apart:
        if named[-1] < now.date():
            return named[0], named[-1], julathari.label(named), None
        if whole:
            return None
    past = lalu.asked(text, now)
    if past is None or past.moment is None:
        return None
    if past.vague:
        first, after, _ = lalu.stretch(text)
        return first, after - dt.timedelta(days=1), f"in {first:%B %Y}" if past.vague == "month" else f"in {first.year}", None
    day = past.moment.date()
    whole = not past.has_time or past.moment.time() == dt.time(23, 59, 59)  # "at the end of 2024"
    return day, day, f"on {day:%A} {day.day} {day:%B %Y}", None if whole else past.moment.hour


async def read(client, place, first, last):
    """(rows of (temperature, precipitation, code) by local hour, reading). The analysis lags a few days; the forecast model's own past covers those."""
    recent = (client.now().date() - last).days <= cuaca.settings()["analysis_lag_days"]
    if recent and (client.now().date() - first).days > cuaca.settings()["model_past_days"]:
        raise SourceDown("the analysis does not reach the last days of that period yet")
    reading = await client.fetch(
        "open-meteo" if recent else "open-meteo-archive",
        params={"latitude": round(place.lat, 3), "longitude": round(place.lon, 3), "timezone": "auto", "hourly": HOURLY,
                "start_date": first.isoformat(), "end_date": last.isoformat()},
    )
    hourly = reading.json().get("hourly") or {}
    rows = zip(hourly.get("time") or [], *(hourly.get(name) or [] for name in HOURLY.split(",")), strict=False)
    return {dt.datetime.fromisoformat(time): held for time, *held in rows if held[0] is not None}, reading


def fell(asked, total, snow, place, label):
    """The first words: the place and the days, with yes or no in front when the question is whether it rained or snowed."""
    if asked in ("snow", "snowing", "snowfall", "blizzard"):
        return f"{'Yes, it snowed' if snow else 'No, it did not snow'} in {place} {label}"
    return f"{'Yes, it rained' if total >= cuaca.settings()['wet_mm'] else 'No, it stayed dry'} in {place} {label}" if asked else f"{place} {label}"


def wet_asked(asks, text):
    """The word that asks whether it rains, or "". "Give the temperature and the precipitation probability" asks for a figure, not for yes or no."""
    word = asks(text, "rain_words")
    return "" if word == "precipitation" and not re.search(r"\b(?:will|is|was|did|does|any|expect\w*)\b[^?.!,]{0,40}\bprecipitation\b", text, re.I) else word


def by_day(rows):
    """[{date, high, low, precipitation}] of the hours, one row for each local day."""
    held = {}
    for moment, (heat, wet, *_) in rows.items():
        held.setdefault(moment.date(), []).append((heat, wet or 0))
    return [{"date": day.isoformat(), "temp_max_c": max(heat for heat, _ in part), "temp_min_c": min(heat for heat, _ in part),
             "precipitation_mm": round(sum(wet for _, wet in part), 1)}
            for day, part in sorted(held.items())]


async def reply_for(client, place, days, text, found, asks, method):
    first, last, label, hour = days
    if first < dt.date(*cuaca.settings()["analysis_from"]):
        return missing([f"a day since {cuaca.settings()['analysis_from'][0]} (the analysis starts there)"], "What was the high in London on 1 December 2026?", method)
    rows, reading = await read(client, place, first, last)
    if len(rows) < ((last - first).days + 1) * 24 * cuaca.settings()["coverage_min"]:
        raise SourceDown(f"the historical analysis has no full record of {place.name} {label}")
    if named := julathari.read(text, client.now().date()):
        rows = {moment: row for moment, row in rows.items() if moment.date() in named}
    in_f = place.country in cuaca.settings()["fahrenheit_countries"] or "fahrenheit" in text.lower()

    def show(value):
        return f"{value:g} °C" + (f" ({round(value * 9 / 5 + 32, 1):g} °F)" if in_f else "")

    heat = [row[0] for row in rows.values()]
    high, low, mean = max(heat), min(heat), round(sum(heat) / len(heat), 1)
    total = round(sum(row[1] or 0 for row in rows.values()), 1)
    codes = Counter(row[2] for row in rows.values() if row[2] is not None)
    each = by_day(rows) if 2 <= len({moment.date() for moment in rows}) <= harian.MOST and named else []
    sky = cuaca.settings()["codes"].get(max(codes, key=lambda code: (codes[code], code))) if codes and first == last else None
    lead = fell(wet_asked(asks, text), total, bool(SNOW & set(codes)), place.name, label)
    at = dt.datetime.combine(first, dt.time(hour)) if hour is not None else None
    if at in rows:
        lead += f", {hour:02d}:00 local time: {show(rows[at][0])}. The whole day"
    body = f": high {show(high)}, low {show(low)}, mean {show(mean)}, {total:g} mm of precipitation" + (f", mostly {sky}." if sky else ".")
    if each:
        body += f" Day by day: {harian.told(each, show)}"
    apart, blows = asks(text, "not_given_words"), None
    if asks(text, "wind_words"):
        recent = (client.now().date() - last).days <= cuaca.settings()["analysis_lag_days"]
        begin, end = dt.datetime.combine(first, dt.time()), dt.datetime.combine(last + dt.timedelta(days=1), dt.time())
        blows = await cuaca.quiet(jadualcuaca.wind(client, place, begin, end, "open-meteo" if recent else "open-meteo-archive",
                                                   {"start_date": first.isoformat(), "end_date": last.isoformat()}))
        told = jadualcuaca.wind_text(*blows[:2], True) if blows and blows[0] else "The wind could not be read just now."
        lead, body = "", jadualcuaca.joined(text, f"{place.name} {label}", lead + body, told)
    return reply(
        lead + body + (f" No figure for {apart} is given by this service." if apart else ""),
        verdict="recorded",
        method=method,
        confidence="partial" if apart else "single",
        fields={
            "location": place.name,
            "when": f"{label} ({first} to {last} local time)",
            "temp_max_c": high,
            "temp_min_c": low,
            "precipitation_probability_pct": None,
            "condition": sky,
        },
        temperature_c=rows[at][0] if at in rows else None,
        temp_mean_c=mean,
        precipitation_mm=total,
        **({"days": each} if each else {}),
        **jadualcuaca.blown(blows),
        latitude=place.lat,
        longitude=place.lon,
        evidence=[*([found.evidence()] if found else []), reading.evidence(agency="Open-Meteo"), *([blows[3].evidence(agency="Open-Meteo")] if blows else [])],
        limitations=[
            "The values come from a weather model fed with the measurements of the time, for a grid cell of several kilometres; a station can differ by a degree or two.",
            "Hourly values are used, so a brief peak between two hours is not seen.",
        ],
    )
