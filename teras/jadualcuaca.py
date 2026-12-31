"""A forecast written out in the question, hour by hour: the lowest and highest temperature, the rain added up and the strongest wind of the hours asked."""
import datetime as dt
import re

from teras import cuaca

STAMP = r"(?:(?:\d{4}-)?\d{2}-\d{2}[T ])?\d{2}:\d{2}(?::\d{2})?(?:\s?(?:Z|UTC))?"
FIGURE = r"-?\d+(?:\.\d+)?"
SEP = r"[\s,;|]+"
HEAD = re.compile(r"\b(?:hour|time|valid|date)\w*(?:[ _/]?(?:utc|local))?((?:[\s,;|]+[A-Za-z][\w%°/()]*){1,8})[\s,;|:-]*$", re.I)
KINDS = {"temperature": re.compile(r"^t(?:emp\w*|2m)?_?", re.I), "rain": re.compile(r"^(?:precip|rain)(?!\w*(?:prob|pct|chance|%))", re.I),
         "chance": re.compile(r"^(?:pop(?![a-z])|(?:precip|rain)\w*(?:prob|pct|chance|%)|prob|chance)", re.I),
         "gust": re.compile(r"^(?:wind_?)?gust", re.I), "wind": re.compile(r"^wind(?!_?(?:dir|gust))", re.I)}
RANGE = re.compile(rf"\b({STAMP})\s*(?:to|until|through|-|–)\s*({STAMP})", re.I)
FIRST = re.compile(r"\b(?:first|next|opening)\s+(\d{1,3})\s*(?:h\b|hours?)", re.I)
SPEEDS = {"kmh": "km/h", "kph": "km/h", "km/h": "km/h", "ms": "m/s", "m/s": "m/s", "mps": "m/s", "mph": "mph", "kt": "kt", "kn": "kt", "knots": "kt"}


def unit(name, kind):
    tail = re.sub(r"[()°]", "_", name.lower()).strip("_").split("_")[-1]
    if kind in ("wind", "gust"):
        return SPEEDS.get(tail)
    if kind == "temperature":
        return "°F" if tail in ("f", "fahrenheit") else "°C"
    return "in" if tail in ("in", "inch", "inches") else "mm"


def moment(text, year):
    """A stamp as a date and time; without a date the hours of one day."""
    found = re.match(r"(?:(?:(\d{4})-)?(\d{2})-(\d{2})[T ])?(\d{2}):(\d{2})", text)
    try:
        return dt.datetime(int(found[1] or year), int(found[2] or 1), int(found[3] or 1), int(found[4]) % 24, int(found[5]))
    except ValueError:
        return None


def rows_in(text):
    """([names of the columns], [(time, figures)]) of the one table in the text, or None."""
    year = re.search(r"\b(20\d{2})-\d{2}-\d{2}", text)
    year = int(year[1]) if year else 2000
    start = next((m for m in re.finditer(rf"(?<![\d:.-])({STAMP}){SEP}{FIGURE}(?![\d:-])", text) if HEAD.search(text[max(0, m.start() - 160):m.start()])), None)
    if not start:
        return None
    names = HEAD.search(text[max(0, start.start() - 160):start.start()])[1]
    names = [name for name in re.split(SEP, names) if name]
    row = re.compile(rf"[\s,;|]*({STAMP})((?:{SEP}{FIGURE}(?![\d:-])){{{len(names)}}})(?=[\s,;|.]|$)")
    rows, at = [], start.start()
    while match := row.match(text, at):
        when = moment(match[1], year)
        if when is None:
            return None
        while rows and when < rows[-1][0]:   # the table runs past midnight or past the new year
            when += dt.timedelta(days=1) if not re.search(r"\d-\d", match[1]) else dt.timedelta(days=365)
        rows.append((when, [float(value) for value in re.findall(FIGURE, match[2])]))
        at = match.end()
    left = re.match(rf"[\s,;|]*{STAMP}{SEP}{FIGURE}", text[at:])
    return (names, rows, text[:start.start()] + " " + text[at:], bool(re.search(r"\d-\d", start[1])), year) if len(rows) >= 3 and not left else None


def chosen(rows, rest, dated, year, hours):
    """(rows of the hours asked, whether the table holds all of them): a range of times, "the first N hours", else the whole table."""
    step = rows[1][0] - rows[0][0]
    for said in RANGE.finditer(rest):
        first, last = moment(said[1], year), moment(said[2], year)
        if first is None or last is None or bool(re.search(r"\d-\d", said[1])) != dated:
            continue
        held = [row for row in rows if first <= row[0] <= last]
        return held, first >= rows[0][0] - step and last <= rows[-1][0] + step
    first = FIRST.search(rest)
    if first or hours:
        many = int(first[1] if first else hours)
        end = rows[0][0] + dt.timedelta(hours=many)
        held = [row for row in rows if row[0] < end]
        return held, rows[-1][0] + step >= end or not first
    return rows, True


def read(ask, name):
    """{"answer", "fields", "rows"} from the table in the question, or None when it holds none or the table does not cover the hours asked."""
    table = rows_in(ask.question)
    if not table:
        return None
    names, rows, rest, dated, year = table
    columns = {}
    for place, column in enumerate(names):
        kind = next((kind for kind, words in KINDS.items() if words.match(column)), None)
        if kind and kind not in columns:
            columns[kind] = (place, unit(column, kind))

    def clock(when):
        return f"{when:%H:%M}" + (f" on {when.day} {when:%B}" if dated else "")

    whole = f"{clock(rows[0][0])} to {clock(rows[-1][0])}"
    rows, full = chosen(rows, rest, dated, year, ask.get("window_hours") if (ask.get("window_hours") or "").isdigit() else None)
    if "temperature" not in columns or None in [what for _, what in columns.values()]:
        return None
    if not rows:
        return {"gap": f"a forecast for the hours asked (the table in the question runs from {whole})"}

    def of(kind):
        return [(row[1][columns[kind][0]], row[0]) for row in rows]

    heat, what = of("temperature"), columns["temperature"][1]
    zone = " UTC" if re.search(r"\bUTC\b|\bhour_utc\b", ask.question, re.I) else ""
    said = [f"temperature {min(heat)[0]:g} to {max(heat)[0]:g} {what}"]
    fields = {"temp_max_c": max(heat)[0], "temp_min_c": min(heat)[0]} if what == "°C" else {"temp_max_c": round((max(heat)[0] - 32) / 1.8, 1),
                                                                                         "temp_min_c": round((min(heat)[0] - 32) / 1.8, 1)}
    if "rain" in columns:
        total = round(sum(value for value, _ in of("rain")), 2)
        said.append(f"total precipitation {total:g} {columns['rain'][1]}" + (" (dry)" if not total else ""))
        fields["precipitation"] = total
    if "chance" in columns:
        fields["precipitation_probability_pct"] = max(of("chance"))[0]
        said.append(f"peak chance of precipitation {max(of('chance'))[0]:g} %")
    for kind, words in (("wind", "strongest wind"), ("gust", "strongest gust")):
        if kind in columns and (kind == "gust" or "gust" not in columns or re.search(r"\bwinds?\b(?!\s+gust)", rest, re.I)):
            value = max(speed for speed, _ in of(kind))
            when = next(when for speed, when in of(kind) if speed == value)
            said.append(f"{words} {value:g} {columns[kind][1]} at {clock(when)}{zone}")
            fields[f"{kind}_max"] = value
    span = f"{clock(rows[0][0])} to {clock(rows[-1][0])}{zone}"
    where = f"{name}, " if name else ""
    return {"answer": f"{where}{span}: {', '.join(said)}." + ("" if full else f" The table given covers only {whole}, not all the hours asked."),
            "full": full, "when": f"{span}, {len(rows)} rows of the forecast given", "fields": fields, "rows": len(rows)}


# Wind from a second request, so that a question without wind reads what it always read.
def wind_text(speeds, gusts, past):
    if not speeds:
        return ""
    said = f"Wind {'reached' if past else 'up to'} {max(speeds):.0f} km/h"
    return said + (f", gusts {'reached' if past else 'up to'} {max(gusts):.0f} km/h." if gusts else ".")


def blown(blows):
    """The strongest wind and gust as fields; {} when the wind was not read."""
    return {"wind_kmh": round(max(blows[0])), "gust_kmh": round(max(blows[1])) if blows[1] else None} if blows and blows[0] else {}


OTHER = re.compile(r"\b(?:temperatures?|warm\w*|cold\w*|cool\w*|hot|highs?|lows?|forecast|weather|outlook|conditions|rain\w*|snow\w*|precipitation)\b", re.I)


def joined(question, where, rest, blows):
    """The wind behind the rest, or in front of it when only the wind is asked."""
    if OTHER.search(question) or not blows.startswith("Wind"):
        return f"{rest} {blows}"
    rest = rest.removeprefix(f"{where}: ")
    return f"{where}: {blows[0].lower()}{blows[1:]} {rest[0].upper()}{rest[1:]}"


async def wind(client, place, start, end, source="open-meteo", more=None):
    """([speeds], [gusts], precipitation in mm, reading) of the local hours in [start, end), km/h."""
    params = {"latitude": round(place.lat, 3), "longitude": round(place.lon, 3), "timezone": "auto", "hourly": "wind_speed_10m,wind_gusts_10m,precipitation"}
    reading = await client.fetch(source, params=params | (more or {"forecast_days": 16}))
    hourly = reading.json()["hourly"]
    inside = [place for place, time in enumerate(hourly["time"]) if start <= dt.datetime.fromisoformat(time) < end]
    speeds, gusts, rain = ([hourly[key][at] for at in inside if hourly[key][at] is not None] for key in params["hourly"].split(","))
    if len(speeds) < len(inside) * cuaca.settings()["coverage_min"]:
        speeds = []
    return speeds, gusts, round(sum(rain), 1), reading
