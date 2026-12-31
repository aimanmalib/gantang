"""Storm risk for a place and a window: forecast gusts, rain and thunder turned into one score by a fixed table, raised by an official US warning in force."""

import datetime as dt
import re

from teras import amaran, cuaca, julathari, kawasan, ribut, ributsalji
from teras.balasan import missing, reply
from teras.klien import SourceDown

VERSION = "1.3.0"
METHOD = (
    "The place is a town in GeoNames, or a forecast zone, county or sea area of the US National Weather Service. For the window, past or ahead, Open-Meteo gives the "
    "strongest gust, the total precipitation and thunder in the weather code. Each is turned into a score from 0 to 1 by a fixed table (gusts by the Beaufort and "
    "Saffir-Simpson limits, rain per 24 hours), and risk_score is the highest of them. In the United States a storm, wind, flood or tornado warning that is or was in force "
    "sets a floor. Gusts, rain, snow depth, visibility and warnings that the question states are used as stated, with a table for snow and the limits of the US National "
    "Weather Service for a blizzard; the hours of a warning are held against the time asked. "
    "LOW, MODERATE, HIGH and SEVERE are fixed bands of the score."
)
WHY_DISTINCT = (
    "Gives the storm risk as a score from a published table of gust and rain limits, names the figure that decided it, and lets an official warning raise it."
)
EXAMPLE = "What is the storm risk in Miami over the next 48 hours?"
HOURLY = "wind_gusts_10m,precipitation,weather_code"
FIGURES = re.compile(r"\b(?:peak|strongest|maximum|max|highest)\s+(?:wind\s+)?gusts?\b[^?;]{0,60}\b(?:rain\w*|precipitation)\b", re.I)


def on_table(value, table):
    """The score of a value: straight lines between the points [[value, score], ...]."""
    if value <= table[0][0]:
        return table[0][1]
    for (low, bottom), (high, top) in zip(table, table[1:], strict=False):
        if value <= high:
            return bottom + (top - bottom) * (value - low) / (high - low)
    return table[-1][1]


async def series(client, place, source="open-meteo", days=None):
    """({hour in UTC: (gust km/h, precipitation mm, weather code)}, UTC offset in seconds, reading). Each row covers the hour before its time."""
    params = {"latitude": round(place.lat, 3), "longitude": round(place.lon, 3), "timezone": "auto", **(days or {"forecast_days": 16}), "hourly": HOURLY}
    reading = await client.fetch(source, params=params)
    body = reading.json()
    hourly, offset = body.get("hourly") or {}, body.get("utc_offset_seconds")
    if not hourly.get("time") or offset is None:
        raise SourceDown("Open-Meteo returned no hourly values")
    zone, rows = dt.timezone(dt.timedelta(seconds=offset)), {}
    for moment, gust, wet, code in zip(hourly["time"], *(hourly[name] for name in HOURLY.split(",")), strict=True):
        if gust is not None and wet is not None:
            rows[dt.datetime.fromisoformat(moment).replace(tzinfo=zone).astimezone(dt.UTC)] = (gust, wet, code)
    return rows, offset, reading


async def quiet(call):
    try:
        return await call
    except SourceDown as reason:
        return [], [], True, str(reason)


def judged(gust, wet, hours, thunder, alerts, rule, winter=None):
    """(score, what decided it). A figure that is not known is None."""
    scores = [
        (on_table(gust or 0, rule["gust_kmh"]), "wind gusts"),
        (on_table((wet or 0) * 24 / max(hours, 24), rule["rain_mm_24h"]), "precipitation"),
        (thunder, "thunderstorms"),
    ]
    if winter and winter.snow_cm is not None:
        scores.append((on_table(winter.snow_cm * 24 / max(hours, 24), rule["snow_cm_24h"]), "snow"))
    if winter and ributsalji.blizzard(gust, winter.visibility_m, rule["blizzard"]):
        scores.append((rule["blizzard"]["score"], "blizzard conditions"))
    scores += [(ribut.floor(alert["event"], alert["severity"], rule), f"the {alert['event']} in force") for alert in alerts]
    score, why = max(scores, key=lambda pair: pair[0])
    return round(score, 2), why


def graded(score, rule):
    return next(label for label, upper in rule["levels"] if score < upper)


def opening(text, level, rule, gust=None):
    """The words before "the storm risk": yes or no to the question asked. A limit is answered from the gusts, a warning by `amaran.opening`."""
    limit = ribut.limit_asked(text) if gust is not None else None
    if limit:
        speed, stays_under = limit
        return f"{'Yes' if (gust < speed) == stays_under else 'No'}, the strongest gust is {gust:g} km/h: the"
    if re.match(rule["asks_yes_no"], text, re.I):
        return "No, the" if level == "LOW" else "Yes, the"
    return "The"


async def located(client, name, text, rule):
    """(Areas, reading of the gazetteer or None). A list, a county and a sea area come from the zones; any other name is a town first and a zone when no town has it."""
    spot = (kawasan.read(name, sure=True) or kawasan.whole_state(name, rule["city_states"])) if name else kawasan.in_text(text)
    if spot:
        return spot, None
    if not name:
        name = coords.group() if (coords := cuaca.pair_in(text)) else cuaca.place_name(re.sub(rule["storm_words"], " ", text))
        if name and (spot := kawasan.whole_state(name, rule["city_states"])):
            return spot, None
    if not name:
        return None, None
    place, found = await cuaca.find(client, name)
    zone = kawasan.read(name)
    if zone and zone.place and (place is None or cuaca.fold(place.name.split(",")[0]) != cuaca.fold(name.split(",")[0])):
        return zone, None
    return kawasan.Areas(place) if place else None, found


def from_question(text, given, winter, hours, label, rule):
    """The answer from figures the question states; nothing is read."""
    span = hours or 24
    warning = given.warning or winter.warning
    alerts = [{"event": warning, "severity": None}] if warning else []
    score, why = judged(given.gust_kmh, given.rain_mm, span, 0, alerts, rule, winter)
    level = graded(score, rule)
    figures = [f"gusts of {given.gust_kmh:g} km/h" if given.gust_kmh is not None else "", f"{given.rain_mm:g} mm of precipitation" if given.rain_mm is not None else "",
               f"{winter.snow_cm:g} cm of snow" if winter.snow_cm is not None else "", f"visibility of {winter.visibility_m:,} m" if winter.visibility_m is not None else ""]
    figures = [part for part in figures if part]
    told = " and ".join([", ".join(figures[:-1]), figures[-1]] if len(figures) > 1 else figures) + (f", with the {warning} in force" if warning else "")
    if cold := ributsalji.blizzard(given.gust_kmh, winter.visibility_m, rule["blizzard"]):
        told += ". These are blizzard conditions"
    return reply(
        f"{opening(text, level, rule)} storm risk{f' in {label}' if label else ''} is {level} (score {score:g} of 1) with the figures given: {told}.",
        verdict=level, method=METHOD, confidence="single",
        fields={"location": label or None, "risk_score": score, "risk_level": level, "peak_gust_kmh": given.gust_kmh, "precipitation_mm": given.rain_mm,
                "window": f"{span} hours"}, snow_cm=winter.snow_cm, visibility_m=winter.visibility_m, blizzard_conditions=cold,
        decided_by=why, alerts=alerts, evidence=[],
        limitations=["The figures of the question were used as stated; no forecast was read.",
                     *([] if given.rain_mm is None or hours else ["The rain was read as the total of 24 hours."])],
    )


async def answer(ask, client):
    rule, text, hours = ask.options, ask.question, ask.get("window_hours")
    if hours and not (re.fullmatch(r"\d+(?:\.0+)?", hours) and 0 < int(float(hours)) <= cuaca.settings()["max_hours"]):
        return missing([f"window_hours as a whole number from 1 to {cuaca.settings()['max_hours']}"], EXAMPLE, METHOD)
    hours, given, name = ribut.asked_hours(text, int(float(hours)) if hours else None, cuaca.settings()["max_hours"]), ribut.stated(text), ask.get("location")
    winter = ributsalji.stated(text)
    if timed := ribut.in_effect(text):
        kept, sentence, warning = timed
        return reply(sentence, verdict="in_effect" if kept else "not_in_effect", method=METHOD, confidence="computed",
                     fields=dict.fromkeys(("risk_score", "risk_level", "peak_gust_kmh", "precipitation_mm")) | {"location": name[:80] or None, "window": None},
                     alerts=[{"event": warning, "severity": None}], evidence=[],
                     limitations=["Worked out from the times in the question; no warning was read, and one may have been extended or replaced."])
    if any(figure is not None for figure in (given.gust_kmh, given.rain_mm, winter.snow_cm)):
        return from_question(text, given, winter, hours or ribut.hours_in(text), name[:80] or cuaca.place_name(re.sub(rule["storm_words"], " ", text)), rule)
    spot, found = await located(client, name, text, rule)
    if spot is None:
        named = name or cuaca.place_name(re.sub(rule["storm_words"], " ", text))
        return missing([f"a location the gazetteer knows ({named[:60]} was not found)" if named else "the location (a city or place name)"], EXAMPLE, METHOD)
    if spot.place is None:
        return missing([f"the state of {name[:60] or 'that area'} (there is one in {', '.join(spot.choices)})"], EXAMPLE, METHOD)
    place, now, days = spot.place, client.now(), None
    if past := ribut.past_window(text, hours, now, dt.UTC):
        if past.end - past.start > dt.timedelta(days=rule["past_days_max"]):
            return missing(["a day or a month (a year is too long for one storm)"], EXAMPLE, METHOD)
        source, days = ribut.span(client, past.start - dt.timedelta(days=1), min(past.end, now.replace(tzinfo=None)) + dt.timedelta(days=1))
        table, offset, reading = await series(client, place, source, days)
    else:
        table, offset, reading = await series(client, place)
    zone = dt.timezone(dt.timedelta(seconds=offset))
    window = past and ribut.past_window(text, hours, now, zone) or cuaca.window(text, hours, now.astimezone(zone))
    start, end = window.start.replace(tzinfo=zone).astimezone(dt.UTC), window.end.replace(tzinfo=zone).astimezone(dt.UTC)
    span = max(1, round((end - start).total_seconds() / 3600))
    rows, over = [row for moment, row in table.items() if start < moment <= end], end <= now
    period = f"{window.start:%Y-%m-%d %H:%M} to {window.end:%Y-%m-%d %H:%M} local time"
    evidence = ([found.evidence()] if found else []) + [reading.evidence()]
    when = window.label if past else cuaca.spoken(text, window)
    where = place.name + (f" and {spot.others} more area{'s' if spot.others > 1 else ''}" if spot.others else "")
    if len(rows) < span * cuaca.settings()["coverage_min"]:
        return reply(
            f"No storm risk can be given for {where} {window.label}: the forecast runs from now to 16 days ahead.",
            verdict="not_covered", method=METHOD, confidence="none",
            fields=dict.fromkeys(("risk_score", "risk_level", "peak_gust_kmh", "precipitation_mm")) | {"location": place.name, "window": period},
            evidence=evidence, limitations=["The period asked is before the record starts or too far ahead."],
        )
    held, sources, landed, failed, wanted = [], [], True, [], amaran.asked(text)
    if place.country == "US":
        look = amaran.in_force_then if start < now - dt.timedelta(hours=1) else amaran.in_force
        held, sources, landed, *failed = await quiet(look(client, spot, start, end, rule))
    evidence += [source.evidence() for source in sources]
    alerts = [notice.shown() for notice in held if notice.storm]
    alerts += [{"event": given.warning, "severity": None}] if given.warning and given.warning not in {alert["event"] for alert in alerts} else []
    gust, wet = round(max(row[0] for row in rows), 1), round(sum(row[1] for row in rows), 1)
    thunder = max((rule["thunder"].get(row[2], 0) for row in rows), default=0)
    score, why = judged(gust, sum(row[1] for row in rows), span, thunder, alerts, rule)
    level = graded(score, rule)
    told = f", with thunderstorms{' possible' if score < 0.5 and not over else ''}" if thunder else ""
    warned = amaran.tail([notice for notice in held if notice.storm or wanted], None if over else now, rule)
    if given.warning and f"{given.warning}" not in warned:
        warned += f" Stated in the question: {given.warning}."
    fact = f"gusts reached {gust:g} km/h and {wet:g} mm of precipitation fell" if over else f"gusts up to {gust:g} km/h and {wet:g} mm of precipitation are forecast"
    lead = opening(text, level, rule, gust)
    if wanted and sources:
        plain = not hours and window.label == cuaca.window("", None, now.astimezone(zone)).label and not re.search(rule["ahead_words"], text, re.I)
        lead = amaran.opening(wanted, held, now if plain and not past else None, zone, over, rule, place.name)
    elif wanted:   # nothing was read, so neither yes nor no
        reason = "the warnings could not be read" if failed else "official warnings are read for the United States only"
        lead = f"Cannot tell whether {amaran.article(amaran.named(wanted.kinds))} {'was' if over else 'is'} in force in {place.name}: {reason}. The"
    if (named := julathari.read(text, now.date())) and not julathari.whole(named):
        named_only = " The question names days apart from each other; only the first is judged here."
    else:
        named_only = ""
    notes = [f"Not read: {failed[0]}; an official warning may be in force."] if failed else []
    notes += [] if landed or not sources else ["Whether the town's point lies in a sea zone could not be read; on a coast, warnings for the land may be missing."]
    notes += [] if place.country == "US" else ["Official warnings are read for the United States only; elsewhere ask the national weather service."]
    notes += [f"Gusts and rain are those of {place.name}; warnings are read for every area named."] if spot.others and not days else []
    notes += ["Gusts and rain are those of the middle of the state."] if spot.state else []
    notes += ["Values of the past come from a weather model fed with the measurements of the time; a station can differ."] if over else []
    sentence = f"{lead} storm risk in {where} {when} {'was' if over else 'is'} {level} (score {score:g} of 1): {fact}{told}."
    if lead == "The" and FIGURES.search(text):   # the figures are asked for, so they stand first, with the hours they cover
        sentence = (f"Peak gust {gust:g} km/h and total precipitation {wet:g} mm in {where} {when}: {window.start:%Y-%m-%d %H:%M} to {window.end:%Y-%m-%d %H:%M} local time. "
                    f"Storm risk {level} (score {score:g} of 1){told}.")
    return reply(
        f"{sentence}{named_only}{warned}",
        verdict=level,
        method=METHOD,
        confidence="partial" if failed or wanted and not (sources and landed) else "agreed" if alerts else "single",
        fields={"location": place.name, "risk_score": score, "risk_level": level, "peak_gust_kmh": gust, "precipitation_mm": wet, "window": period},
        decided_by=why,
        thunderstorm=thunder > 0,
        alerts=alerts,
        latitude=place.lat,
        longitude=place.lon,
        evidence=evidence,
        limitations=[
            *notes,
            "A forecast model smooths local extremes: a tornado or a single thunderstorm cell can be stronger than the figure for the area.",
            *([] if over else ["The track of a named storm more than a few days ahead is uncertain."]),
        ],
    )
