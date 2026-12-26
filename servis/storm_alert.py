"""Storm risk for a place and a window: forecast gusts, rain and thunder turned into one score by a fixed table, raised by an official US warning in force."""

import datetime as dt
import re

from teras import cuaca
from teras.balasan import missing, reply
from teras.klien import SourceDown

VERSION = "1.0.0"
METHOD = (
    "The place is looked up in GeoNames through Open-Meteo. From the hourly forecast of the window: the strongest gust, the total precipitation and thunder in the weather "
    "code. Each is turned into a score from 0 to 1 by a fixed table (gusts by the Beaufort and Saffir-Simpson limits, rain per 24 hours), and risk_score is the highest of "
    "them. In the United States an active National Weather Service storm, wind, flood or tornado warning sets a floor. LOW, MODERATE, HIGH and SEVERE are fixed bands of "
    "the score."
)
WHY_DISTINCT = (
    "Gives the storm risk as a score from a published table of gust and rain limits, names the figure that decided it, and lets an official warning raise it."
)
EXAMPLE = "What is the storm risk in Miami over the next 48 hours?"


def on_table(value, table):
    """The score of a value: straight lines between the points [[value, score], ...]."""
    if value <= table[0][0]:
        return table[0][1]
    for (low, bottom), (high, top) in zip(table, table[1:], strict=False):
        if value <= high:
            return bottom + (top - bottom) * (value - low) / (high - low)
    return table[-1][1]


async def forecast(client, place):
    """({hour in UTC: (gust km/h, precipitation mm, weather code)}, UTC offset in seconds, reading). Each row covers the hour before its time."""
    reading = await client.fetch(
        "open-meteo",
        params={
            "latitude": round(place.lat, 3),
            "longitude": round(place.lon, 3),
            "timezone": "auto",
            "forecast_days": 16,
            "hourly": "wind_gusts_10m,precipitation,weather_code",
        },
    )
    body = reading.json()
    hourly, offset = body.get("hourly") or {}, body.get("utc_offset_seconds")
    if not hourly.get("time") or offset is None:
        raise SourceDown("Open-Meteo returned no hourly forecast")
    zone, rows = dt.timezone(dt.timedelta(seconds=offset)), {}
    for moment, gust, wet, code in zip(hourly["time"], hourly["wind_gusts_10m"], hourly["precipitation"], hourly["weather_code"], strict=True):
        if gust is not None and wet is not None:
            rows[dt.datetime.fromisoformat(moment).replace(tzinfo=zone).astimezone(dt.UTC)] = (gust, wet, code)
    return rows, offset, reading


async def warnings(client, place, start, end, rule):
    """([{event, severity}] of the storm kind in force during the window, reading) from the US National Weather Service."""
    reading = await client.fetch("nws", path=f"/alerts/active?point={round(place.lat, 4)},{round(place.lon, 4)}")
    found = []
    for row in reading.json().get("features") or []:
        about = row["properties"]
        begins, ends = cuaca.utc(about.get("onset") or about["effective"]), cuaca.utc(about.get("ends") or about["expires"])
        if begins < end and ends > start and re.search("|".join(rule["alert_words"]), about["event"], re.I):
            found.append({"event": about["event"], "severity": about["severity"]})
    return found, reading


async def quiet(call):
    try:
        return await call
    except SourceDown as reason:
        return [], None, str(reason)


def judged(rows, hours, alerts, rule):
    """(score, what decided it, strongest gust, total precipitation, thunder)."""
    gust, wet = max(row[0] for row in rows), sum(row[1] for row in rows)
    thunder = max((rule["thunder"].get(row[2], 0) for row in rows), default=0)
    scores = [
        (on_table(gust, rule["gust_kmh"]), "wind gusts"),
        (on_table(wet * 24 / max(hours, 24), rule["rain_mm_24h"]), "precipitation"),
        (thunder, "thunderstorms"),
    ]
    scores += [(rule["alert_floor"].get(alert["severity"], 0), f"the {alert['event']} in force") for alert in alerts]
    score, why = max(scores, key=lambda pair: pair[0])
    return round(score, 2), why, round(gust, 1), round(wet, 1), thunder > 0


async def answer(ask, client):
    rule, text = ask.options, ask.question
    name = ask.get("location") or (coords.group() if (coords := cuaca.COORDS.search(text)) else cuaca.place_name(re.sub(rule["storm_words"], " ", text)))
    if not name:
        return missing(["the location (a city or place name)"], EXAMPLE, METHOD)
    hours = ask.get("window_hours")
    if hours and not (hours.isdigit() and 0 < int(hours) <= cuaca.settings()["max_hours"]):
        return missing([f"window_hours as a whole number from 1 to {cuaca.settings()['max_hours']}"], EXAMPLE, METHOD)
    place, found = await cuaca.find(client, name)
    if place is None:
        return missing([f"a location the gazetteer knows ({name[:60]} was not found)"], EXAMPLE, METHOD)
    table, offset, reading = await forecast(client, place)
    zone = dt.timezone(dt.timedelta(seconds=offset))
    window = cuaca.window(text, int(hours) if hours else None, client.now().astimezone(zone))
    start, end = window.start.replace(tzinfo=zone).astimezone(dt.UTC), window.end.replace(tzinfo=zone).astimezone(dt.UTC)
    span = max(1, round((end - start).total_seconds() / 3600))
    rows = [row for moment, row in table.items() if start < moment <= end]
    period = f"{window.start:%Y-%m-%d %H:%M} to {window.end:%Y-%m-%d %H:%M} local time"
    empty = dict.fromkeys(("risk_score", "risk_level", "peak_gust_kmh", "precipitation_mm"))
    evidence = ([found.evidence()] if found else []) + [reading.evidence()]
    if len(rows) < span * cuaca.settings()["coverage_min"]:
        return reply(
            f"No storm risk can be given for {place.name} {window.label}: the forecast runs from now to 16 days ahead.",
            verdict="not_covered",
            method=METHOD,
            confidence="none",
            fields=empty | {"location": place.name, "window": period},
            evidence=evidence,
            limitations=["The period asked is in the past or too far ahead."],
        )
    alerts, notice, *failed = await quiet(warnings(client, place, start, end, rule)) if place.country == "US" else ([], None)
    evidence += [notice.evidence()] if notice else []
    score, why, gust, wet, thunder = judged(rows, span, alerts, rule)
    level = next(label for label, upper in rule["levels"] if score < upper)
    lead = ("No, " if level == "LOW" else "Yes, ") if re.match(rule["asks_yes_no"], text, re.I) else ""
    start_word = "the" if lead else "The"
    told = f", with thunderstorms{' possible' if score < 0.5 else ''}" if thunder else ""
    named = f" {alerts[0]['event']} in force from the US National Weather Service." if alerts else ""
    notes = [f"Not read: {failed[0]}; an official warning may be in force."] if failed else []
    notes += [] if place.country == "US" else ["Official warnings are read for the United States only; elsewhere ask the national weather service."]
    return reply(
        f"{lead}{start_word} storm risk in {place.name} {window.label} is {level} (score {score:g} of 1): gusts up to {gust:g} km/h and "
        f"{wet:g} mm of precipitation are forecast{told}.{named}",
        verdict=level,
        method=METHOD,
        confidence="partial" if failed else "agreed" if alerts else "single",
        fields={"location": place.name, "risk_score": score, "risk_level": level, "peak_gust_kmh": gust, "precipitation_mm": wet, "window": period},
        decided_by=why,
        thunderstorm=thunder,
        alerts=alerts,
        latitude=place.lat,
        longitude=place.lon,
        evidence=evidence,
        limitations=[
            *notes,
            "A forecast model smooths local extremes: a tornado or a single thunderstorm cell can be stronger than the figure for the area.",
            "The track of a named storm more than a few days ahead is uncertain.",
        ],
    )
