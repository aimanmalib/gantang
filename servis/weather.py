"""Weather forecast from two or three agencies side by side, and the current temperature as the nearest station measured it."""
import asyncio
import datetime as dt
import re
from collections import Counter

from teras import cuaca, cuacalalu, harian, jadualcuaca, julathari, ribut
from teras.balasan import missing, reply
from teras.klien import SourceDown

VERSION = "1.2.0"
METHOD = ("The place is looked up in GeoNames through Open-Meteo. High and low are the highest and lowest hourly temperature in the period asked, in local time, taken from "
          "each agency's own forecast; the figure given is the mean of the agencies and each one is shown. The current temperature is not a forecast: it is the latest METAR "
          "reading of the nearest reporting station. For past days: the highest, lowest and mean hourly temperature and the precipitation of those days "
          "in Open-Meteo's historical analysis. Wind and gusts are Open-Meteo's hourly values. A forecast table written in the question is read as it stands: "
          "its lowest and highest temperature, its total precipitation and its strongest wind over the hours asked.")
WHY_DISTINCT = "Shows two or three forecasting agencies side by side with their spread, and gives the current temperature as a dated station reading, not a model value."
EXAMPLE = "What is the weather forecast for London tomorrow?"
AHEAD = re.compile(r"\b(?:tomorrow|tonight|weekend|week|forecast|later|next|coming|following|will|high|highest|low|lowest|maximum|minimum"
                   r"|(?:mon|tues|wednes|thurs|fri|satur|sun)day|\d+[- ](?:hour|day)s?)\b", re.I)
FROM_NOW = re.compile(r"\b(?:from|starting|beginning)\s+(?:right\s+)?now\b(?:\s+on)?", re.I)
WARMTH = re.compile(r"\b(?:temperatures?|temp|warm|hot|cold|cool|chilly|degrees)\b", re.I)


def fahrenheit(value):
    return round(value * 9 / 5 + 32)


def rain_word(chance):
    rule = cuaca.settings()
    return "likely" if chance >= rule["rain_likely_pct"] else "possible" if chance >= rule["rain_possible_pct"] else "unlikely"


def condition(series, start, end, chance):
    """The most frequent weather code of the period; when rain is likely, the most frequent wet one."""
    held = [code for moment, code in series.code.items() if start <= moment < end]
    wet = [code for code in held if code >= 51]
    held = wet if wet and (chance or 0) >= cuaca.settings()["rain_likely_pct"] else held
    return cuaca.settings()["codes"].get(min(Counter(held).items(), key=lambda pair: (-pair[1], -pair[0]))[0]) if held else None


def asks(text, words):
    text = FROM_NOW.sub(" ", text) if words == "now_words" else text   # "72 hours from now" does not ask how it is now
    padded = f" {''.join(c if c.isalnum() else ' ' for c in text.lower())} "
    return next((word for word in cuaca.settings()[words] if f" {word} " in padded), "")


def mean(numbers):
    return round(sum(numbers) / len(numbers), 1)


def this_hour(agencies, now):
    """(mean temperature the agencies give for the hour nearest to now, their names), or None."""
    hour = (now + dt.timedelta(minutes=30)).replace(minute=0, second=0, microsecond=0)
    held = [(series.temperature[hour], series.agency) for series in agencies if series and hour in series.temperature]
    return (mean([value for value, _ in held]), [agency for _, agency in held]) if held else None


async def answer(ask, client):
    text = ask.question
    name = ask.get("location") or (coords.group() if (coords := cuaca.COORDS.search(text)) else cuaca.place_name(text))
    if table := jadualcuaca.read(ask, ask.get("location") or ""):
        if "gap" in table:
            return missing([table["gap"]], EXAMPLE, METHOD)
        held = dict.fromkeys(("temp_max_c", "temp_min_c", "precipitation_probability_pct", "condition"))
        return reply(table["answer"], verdict="read_from_question", method=METHOD, confidence="computed" if table["full"] else "partial",
                     fields={"location": ask.get("location") or None, "when": table["when"]} | held | {key: table["fields"][key] for key in held if key in table["fields"]},
                     rows_read=table["rows"], **{key: value for key, value in table["fields"].items() if key not in held},
                     limitations=["Read from the forecast written in the question; no other forecast was looked up."])
    if not name:
        return missing(["the location (a city or place name)"], EXAMPLE, METHOD)
    hours = ask.get("window_hours")
    if hours.isdigit():
        hours = str(ribut.asked_hours(text, int(hours), cuaca.settings()["max_hours"]))   # "the next 5 days" with a 5 in the parameter for hours
    if hours and not (hours.isdigit() and 0 < int(hours) <= cuaca.settings()["max_hours"]):
        return missing([f"window_hours as a whole number from 1 to {cuaca.settings()['max_hours']}"], EXAMPLE, METHOD)
    place, found = await cuaca.find(client, name)
    if place is None:
        return missing([f"a location the gazetteer knows ({name[:60]} was not found)"], EXAMPLE, METHOD)
    if days := cuacalalu.days_in(text, client.now(), apart=True):
        return await cuacalalu.reply_for(client, place, days, text, found, asks, METHOD)
    main, offset, observed, *others = await gather(client, place)
    if main is None and observed is None:
        raise SourceDown("neither the forecast nor a weather station near the place could be read")
    evidence, notes = [found.evidence()] if found else [], []
    in_f = place.country in cuaca.settings()["fahrenheit_countries"] or "fahrenheit" in text.lower()

    def show(value):
        return f"{value:g} °C" + (f" ({fahrenheit(value)} °F)" if in_f else "")

    rainy, later = asks(text, "rain_words"), bool(hours or cuaca.date_in(text, client.now().date()) or AHEAD.search(text))
    now_text, forecast_text, fields = "", "", {"location": place.name, "when": None, "temp_max_c": None, "temp_min_c": None, "precipitation_probability_pct": None,
                                               "condition": None}
    measured = None
    if observed:
        seen, reading = observed
        measured = seen["temperature"]
        evidence.append(reading.evidence(station=seen["id"], observed_at=seen["observed"].strftime("%Y-%m-%dT%H:%M:%SZ")))
        now_text = (f"The air temperature in {place.name} is {show(seen['temperature'])} at the moment, measured at {seen['name']} "
                    f"at {seen['observed']:%H:%M} UTC.")
    agencies, blown = [], {}
    if main:
        zone = dt.timezone(dt.timedelta(seconds=offset))
        window = cuaca.window(text, int(hours) if hours else None, client.now().astimezone(zone))
        start, end = window.start.replace(tzinfo=zone), window.end.replace(tzinfo=zone)
        agencies = [(series, held) for series in (main, *others) if series and (held := series.inside(start, end))]
        period = cuaca.spoken(text, window)
        fields["when"] = f"{window.label} ({window.start:%Y-%m-%d %H:%M} to {window.end:%Y-%m-%d %H:%M} local time)"
        if agencies:
            evidence += [series.reading.evidence(agency=series.agency) for series, _ in agencies]
            high, low = mean([held[0] for _, held in agencies]), mean([held[1] for _, held in agencies])
            chances = [held[2] for _, held in agencies if held[2] is not None]
            chance = round(sum(chances) / len(chances)) if chances else None
            sky, wet = condition(main, start, end, chance), "rain" if low > cuaca.settings()["dry_snow_above_c"] else "rain or snow"
            fields |= {"temp_max_c": high, "temp_min_c": low, "precipitation_probability_pct": chance, "condition": sky}
            forecast_text = f"{place.name} {period}: high {show(high)}, low {show(low)}" + (f", {sky}" if sky else "")
            forecast_text += f", {wet} {rain_word(chance)} (peak chance {chance} %)." if chance is not None else "."
            if chance is not None and asks(text, "rain_words"):
                lead = {"likely": f"Yes, {wet} is likely", "possible": f"Possibly: {wet} could fall", "unlikely": f"No, {wet} is unlikely"}[rain_word(chance)]
                if asks(text, "snow_words") and wet == "rain":
                    lead = f"No, snow is unlikely: it stays above {cuaca.settings()['dry_snow_above_c']} °C. Rain is {rain_word(chance)}"
                forecast_text = f"{lead} in {place.name} {period} (peak chance {chance} %). High {show(high)}, low {show(low)}" + (f", {sky}." if sky else ".")
            if asks(text, "wind_words"):
                blows = await cuaca.quiet(jadualcuaca.wind(client, place, window.start, window.end))
                told = f"{jadualcuaca.wind_text(*blows[:2], False)}" if blows and blows[0] else "The wind could not be read just now."
                forecast_text = jadualcuaca.joined(text, f"{place.name} {period}", forecast_text, told)
                forecast_text += (f" Precipitation {blows[2]:g} mm." if blows and blows[0] else "")
                blown = jadualcuaca.blown(blows)
                evidence += [blows[3].evidence(agency="Open-Meteo")] if blows else []
            single = harian.EACH.search(text) or julathari.read(text, client.now().date())
            if single and len(days := harian.rows([series for series, _ in agencies], start, end, lambda *part: condition(main, *part))) > 1:
                forecast_text = f"{place.name}, day by day. {harian.told(days, show)}"
                blown |= {"days": days}
            elif len(agencies) > 1 and not (rainy and later):
                forecast_text += " High by agency: " + ", ".join(f"{series.agency} {round(held[0], 1):g} °C" for series, held in agencies) + "."
        else:
            forecast_text = f"No forecast covers {place.name} {period}; forecasts run from now to 16 days ahead."
            notes.append("The period asked is in the past or too far ahead.")
    if main and not observed and asks(text, "now_words") and (held := this_hour([main, *others], client.now())):
        measured = held[0]
        now_text = (f"The air temperature in {place.name} is about {show(held[0])}: the forecast value for this hour from "
                    f"{' and '.join(held[1])}, because no station near it could be read.")
    current = bool(now_text) and asks(text, "now_words") and not rainy
    parts = [now_text, forecast_text] if current else [forecast_text, now_text]
    confidence = ("partial" if current and not observed else "single" if current else "agreed" if len(agencies) > 1 else "single" if agencies else "partial")
    if apart := asks(text, "not_given_words"):
        forecast_text += f" No figure for {apart} is given by this service."
        parts, confidence = [now_text, forecast_text] if current else [forecast_text, now_text], "partial"
    elif current and not later and WARMTH.search(text) and not asks(text, "wind_words"):   # one figure asked: the other half stays in the fields
        parts = [now_text]
    elif agencies and later and not asks(text, "now_words"):
        parts = [forecast_text]
    return reply(" ".join(part for part in parts if part), method=METHOD, confidence=confidence,
                 verdict="observed" if current and observed else "forecast" if agencies else "partly_answered", fields=fields,
                 temperature_c=measured, latitude=place.lat, longitude=place.lon, station=observed[0] if observed else None, evidence=evidence,
                 **blown, agencies=[{"agency": series.agency, "temp_max_c": round(held[0], 1), "temp_min_c": round(held[1], 1), "precipitation_probability_pct": held[2]}
                           for series, held in agencies],
                 limitations=[*notes, "Hourly values are used, so a brief peak between two hours is not seen.",
                              "MET Norway publishes hourly values for about two and a half days and gives no rain probability here; the US National Weather Service covers "
                              "the United States only.", "The station is at an airport as a rule; the city centre can be warmer."])


async def gather(client, place):
    """(Open-Meteo series, UTC offset, station observation, MET Norway series, NWS series); None for each one that could not be read."""
    nearest = asyncio.wait_for(cuaca.station(client, place), cuaca.settings()["station"]["wait_s"])
    first, observed, norway, usa = await asyncio.gather(cuaca.quiet(cuaca.open_meteo(client, place)), cuaca.quiet(nearest), cuaca.quiet(cuaca.met_norway(client, place)),
                                                        cuaca.quiet(cuaca.nws(client, place)) if place.country == "US" else asyncio.sleep(0))
    main, offset = first or (None, None)
    return main, offset, observed, norway, usa
