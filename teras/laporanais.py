"""AIS reports that stand in the question: rows of JSON, sentences of a log, or the whole numbers a transponder sends. Which one is asked, and what it says.

A question that brings its own reports is answered from them, not from a receiver. Nothing is filled in: a field the report does not give is said to be missing."""
import datetime as dt
import json
import re

from teras.cuaca import distance_km

STAMP = re.compile(r"(\d{4}-\d\d-\d\d)[T ]+(\d\d:\d\d(?::\d\d)?)")
ONLY_CLOCK = re.compile(r"(?<![\d:.-])(\d\d:\d\d(?::\d\d)?)(?![\d:])")
KEYS = {"time": ("time", "timestamp", "ts", "observed", "seen"), "mmsi": ("mmsi",), "name": ("name", "vessel", "ship"), "latitude": ("lat",), "longitude": ("lon", "lng"),
        "speed_knots": ("sog", "speed"), "course_deg": ("cog", "course"), "heading_deg": ("hdg", "heading"), "draft_m": ("draft", "draught"), "destination": ("dest",),
        "status": ("status", "nav"), "imo": ("imo",), "call_sign": ("call",), "eta": ("eta",)}
FIGURES = {"latitude", "longitude", "speed_knots", "course_deg", "heading_deg", "draft_m"}
UNKNOWN = {"", "n/r", "n/a", "na", "null", "none", "unknown", "-", "not reported"}
N = r"(-?\d+(?:\.\d+)?)"
SPOT = re.compile(rf"{N}\s*,\s*{N}(?=[,;)\s]|$)")
SPOKEN = {"speed_knots": re.compile(rf"\b(?:speed(?:\s+over\s+(?:the\s+)?ground)?|SOG)\b(?:\s*\(SOG\))?\s*(?:of|is|was|:|=)?\s*{N}\s*(?:kn|kt|knot)", re.I),
          "course_deg": re.compile(rf"\b(?:course(?:\s+over\s+(?:the\s+)?ground)?|COG)\b(?:\s*\(COG\))?\s*(?:of|is|was|:|=)?\s*{N}", re.I),
          "heading_deg": re.compile(rf"\b(?:true\s+)?heading\b\s*(?:of|is|was|:|=)?\s*{N}", re.I),
          "draft_m": re.compile(rf"\bdra(?:ft|ught)\b\s*(?:of|is|was|:|=)?\s*{N}\s*m", re.I),
          "destination": re.compile(r"\bdestination\b\s*(?:of|is|was|:|=)?\s*([A-Z][\w *'.>/-]*?)(?=\s*[,;.(]|$)"),
          "status": re.compile(r"(?:\bstatus|\bnav(?:igation(?:al)?)?\s?status)\b(?:\s*[:=]\s*\d{1,2}\s*(?=\())?\s*\(?\s*"
                               r"(?:of|is|was|:|=)?\s*([A-Za-z][\w '-]*?)(?=\s*[,;.)`]|$)", re.I),
          "imo": re.compile(r"\bIMO\s*:?\s*(\d{7})\b"), "call_sign": re.compile(r"\bcall\s?sign\s*:?\s*([A-Z0-9]{3,8})\b")}
LETTERED = re.compile(r"\b(\d{1,2}(?:\.\d+)?)\s*°?\s*([NS])\b\W{0,3}(\d{1,3}(?:\.\d+)?)\s*°?\s*([EW])\b", re.I)
LOG = re.compile(r"(?<![\d:])(\d\d:\d\d(?::\d\d)?)(?:\s*(?:UTC|Z|GMT))?\s*(?:at|[:,-])?\s*" + LETTERED.pattern + r"(?:[\s,]*(\d+(?:\.\d+)?)\s*(?:knots?|kn|kts?)\b)?"
                 r"(?:[\s,]*(?:course|COG)\s*[:=]?\s*(\d+(?:\.\d+)?)\s*(?:°|deg(?:rees)?)?)?", re.I)
DAY = re.compile(r"\b\d{4}-\d\d-\d\d\b")
MORE_THAN_ONE = re.compile(r"\b(?:average|mean|between|highest|lowest|maximum|max|minimum|fastest|slowest|top|peak|chang\w*|sp[eé]e?d(?:ing)?\s+up|sped|slow\w*|accelerat\w*|"
                           r"decelerat\w*|faster|slower|turn\w*|distance|how\s+far|travell?ed|covered|trend|implied|consistent|each|both|all)\b", re.I)
EARLIEST = re.compile(r"\b(?:first|earliest|oldest)\b", re.I)
WHO = re.compile(r"\b([A-Z][\w.'&-]*(?:\s+[A-Z0-9][\w.'&-]*){0,4})\s*\(?\s*(?:MMSI|IMO)\b")
SCALED = re.compile(r"\bdivide\s+SOG,?\s*(?:and\s+)?COG\s+by\s+(\d+),?\s+and\s+LAT,?\s*(?:and\s+)?LON\s+by\s+([\d,]+)", re.I)
RAW = re.compile(r"(\d\d:\d\d(?::\d\d)?)\D{0,6}SOG\s*=\s*(-?\d+)\D+COG\s*=\s*(-?\d+)\D+LAT\s*=\s*(-?\d+)\D+LON\s*=\s*(-?\d+)", re.I)
MMSI = re.compile(r"\bMMSI\s*:?\s*(\d{9})\b|\b(\d{9})\b", re.I)
ASKS = [("name", r"which\s+(?:vessel|ship)|\bname\b"), ("imo", r"\bIMO\b(?!\s*:?\s*\d)"), ("call_sign", r"\bcall\s?sign\b"),
        ("speed_knots", r"\bspeed|\bSOG\b|how\s+fast|\bmoving\b"),
        ("position", r"\bposition|\bwhere\b|\bcoordinates?\b|\blatitude\b"), ("course_deg", r"\bcourse\b|\bCOG\b"), ("heading_deg", r"\bheading\b(?!\s+(?:to|for)\b)"),
        ("draft_m", r"\bdra(?:ft|ught)\b"), ("destination", r"\bdestination\b|\bwhere\b[^.?!]*\bheading\b|\bbound\s+for\b"),
        ("status", r"\b(?:navigational\s+)?status\b|\bnavstat\b|\boperational\s+(?:state|condition)\b"), ("time", r"\btime\b|\bwhen\b")]
SAME = re.compile(r"\b(?:match\w*|agree\w*|the\s+same|differ\w*|consistent)\b", re.I)
HOW_LONG = re.compile(r"\bhow\s+(?:long|far|many\s+hours)\b|\btime\s+to\s+(?:reach|arriv\w+)\b|\bETA\b", re.I)
CURRENT = re.compile(r"\b(?:current|fresh|stale|up[- ]to[- ]date|how\s+old|age)\b", re.I)
ASKED_AT = re.compile(r"\b(?:query|asked|checked|current|now)\s*(?:time|at)?\s*(?:is|:|=|at)?\s*(\d{4}-\d\d-\d\d)[T ]+(\d\d:\d\d(?::\d\d)?)", re.I)
CLOSE_DEG = 10   # heading and course of a ship under way differ by a few degrees of drift


def moment(day, clock):
    return dt.datetime.fromisoformat(f"{day} {clock}").replace(tzinfo=dt.UTC)


def from_rows(text):
    """(reports of the JSON in the text, the text without it)"""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        return [], text
    try:
        whole = json.loads(text[start:end + 1])
    except ValueError:
        return [], text
    found, stack = [], [whole]
    while stack:
        item = stack.pop()
        if isinstance(item, list):
            stack += reversed(item)
        elif isinstance(item, dict):
            keys = {key.lower(): value for key, value in item.items()}
            if any("mmsi" in key for key in keys):
                found.append(read_row(keys))
            else:
                stack += reversed(list(item.values()))
    return found, f"{text[:start]} {text[end + 1:]}"


def read_row(keys):
    row = {}
    for field, starts in KEYS.items():
        value = next((value for key, value in keys.items() if key.startswith(starts)), None)
        if value is None or str(value).strip().lower() in UNKNOWN:
            continue
        if field == "time":
            m = STAMP.search(str(value))
            value = moment(m[1], m[2]) if m else None
        elif field in FIGURES:
            value = float(value) if re.fullmatch(r"\s*-?\d+(?:\.\d+)?\s*", str(value)) else None
        if value is not None:
            row[field] = value if isinstance(value, float | dt.datetime) else str(value).strip()
    return row


def from_raw(text):
    """The reports of a transponder's whole numbers, with the divisors that the question states."""
    rule, rows = SCALED.search(text), RAW.findall(text)
    if not rule or not rows:
        return []
    small, large = int(rule[1]), int(rule[2].replace(",", ""))
    day, name, number = re.search(r"\b(\d{4}-\d\d-\d\d)\b", text), re.match(r"\W*([A-Z][A-Z0-9 .'-]{2,}?)\s+(?=[a-z])", text), MMSI.search(text)
    held = []
    for clock, sog, cog, lat, lon in rows:
        row = {"speed_knots": int(sog) / small, "course_deg": int(cog) / small, "latitude": round(int(lat) / large, 5), "longitude": round(int(lon) / large, 5)}
        held.append(row | ({"time": moment(day[1], clock)} if day else {}) | ({"name": name[1].strip()} if name else {})
                    | ({"mmsi": number[1] or number[2]} if number else {}))
    return held if day else []


def from_log(text):
    """The lines of a log under one date ("2026-11-02: 04:10 at 60.1 N, 20.2 E, 9 kn, course 80; 04:20 at ...") of one ship. Every position must be read."""
    lines, days, numbers = list(LOG.finditer(text)), set(DAY.findall(text)), {a or b for a, b in MMSI.findall(text)}
    if not lines or len(days) != 1 or len(numbers) != 1 or len(LETTERED.findall(text)) != len(lines):
        return []
    day, number, who = days.pop(), numbers.pop(), WHO.search(text)
    rows = []
    for m in lines:
        clock, lat, ns, lon, ew, speed, course = m.groups()
        rows.append({"time": moment(day, clock), "latitude": float(lat) * (1 if ns in "Nn" else -1), "longitude": float(lon) * (1 if ew in "Ee" else -1), "mmsi": number}
                    | ({"speed_knots": float(speed)} if speed else {}) | ({"course_deg": float(course)} if course else {}) | ({"name": who[1]} if who else {}))
    return rows if len({row["time"] for row in rows}) == len(rows) else []


def from_sentences(text):
    """The reports of a log in words: a part that holds a position and a speed or a course, with the ship and the time named in it."""
    found = []
    for part in re.split(r"(?<=[.;?])\s+(?=[A-Z\"])|\n+", ASKED_AT.sub(" ", text)):
        row = {field: m[1].strip() for field, form in SPOKEN.items() if (m := form.search(part))}
        row = {field: float(value) if field in FIGURES else value for field, value in row.items()}
        spot, stamp, who, number = SPOT.search(part), STAMP.search(part), WHO.search(part), MMSI.search(part)
        if not spot or not {"speed_knots", "course_deg", "heading_deg"} & set(row) or not (who or number):
            continue
        row |= {"latitude": float(spot[1]), "longitude": float(spot[2])}
        row |= ({"time": moment(stamp[1], stamp[2])} if stamp else {})
        row |= ({"name": re.sub(r"^(?:(?:UTC|GMT|AIS)\s+)+", "", who[1])} if who else {}) | ({"mmsi": number[1] or number[2]} if number else {})
        found.append(row)
    return found


def without_place(text):
    """The one report without a position ("AIS snapshot: MMSI 235000001, 12.4 knots, destination Leith"): the ship by its number and two facts or more."""
    numbers = {a or b for a, b in MMSI.findall(text)}
    stated = " ".join(part for part in re.split(r"(?<=[.;?])\s+", text) if not part.rstrip().endswith("?"))
    row = {field: m[1].strip() for field, form in SPOKEN.items() if (m := form.search(stated))}
    if len(numbers) != 1 or len(row) < 2 or not re.search(r"\b(?:AIS|snapshot|telemetry|report\w*)\b", stated, re.I):
        return []
    return [{field: float(value) if field in FIGURES else value for field, value in row.items()} | {"mmsi": numbers.pop()}]


def fold(name):
    return re.sub(r"[^A-Z0-9]+", " ", re.sub(r"^(?:M/?V|M/?S|M/?T|S/?S)\s+", "", (name or "").upper())).strip()


def chosen(rows, head, given):
    """The report that is asked: of the ship named by number or by name, at the time named, else the newest one. None when that ship has no report here."""
    numbers = {a or b for a, b in MMSI.findall(f"{head} {given}")}
    own = [row for row in rows if row.get("mmsi") in numbers] or [row for row in rows if fold(given) and fold(row.get("name")) == fold(given)]
    if not own and not re.search(r"[A-Za-z]{2}", MMSI.sub(" ", given)):   # a ship named in the field is the one asked: KESTREL is not KESTREL BAY
        own = [row for row in rows if row.get("name") and re.search(rf"(?<![\w-]){re.escape(row['name'])}(?![\w-]|\s+[A-Z][A-Z])", head)]
    if not own:
        return None
    times = {moment(day, clock) for day, clock in STAMP.findall(head)}
    timed = [row for row in own if row.get("time") in times]
    if times and not timed and len(own) > 1:
        return None
    held = timed or own
    return max(held, key=lambda row: row["time"]) if all("time" in row for row in held) else held[0] if len(held) == 1 else None


def told(field, row):
    if field == "position":
        lat, lon = row.get("latitude"), row.get("longitude")
        return None if lat is None or lon is None else f"position {abs(lat):g}° {'N' if lat >= 0 else 'S'}, {abs(lon):g}° {'E' if lon >= 0 else 'W'}"
    value = row.get(field)
    if value is None:
        return None
    form = {"name": "name {}", "imo": "IMO number {}", "call_sign": "call sign {}", "speed_knots": "speed {:g} knots", "course_deg": "course over ground {:g}°",
            "heading_deg": "heading {:g}°", "draft_m": "draught {:g} m", "destination": "destination {}", "status": "status {}"}[field]
    return form.format(value)


NAMES = {"name": "the name", "imo": "the IMO number", "call_sign": "the call sign", "speed_knots": "the speed", "position": "the position", "course_deg": "the course",
         "heading_deg": "the heading", "draft_m": "the draught", "destination": "the destination", "status": "the status", "time": "the time"}


def read(question, given="", fresh_min=60):
    """(sentence, the report, {figures worked out}) from the reports in the question, or None."""
    rows, head = from_rows(question)
    if not rows:
        rows, head = from_raw(question), question
        if not rows and (rows := from_log(question)):
            asking = [part for part in re.split(r"(?<=[.;?])\s+", question) if not LETTERED.search(part)]
            if MORE_THAN_ONE.search(" ".join(asking)):   # an average or a change needs more than one line
                return None
            rows = [min(rows, key=lambda row: row["time"])] if EARLIEST.search(" ".join(asking)) else rows
            clocks = {moment(f"{rows[0]['time']:%Y-%m-%d}", clock) for clock in ONLY_CLOCK.findall(" ".join(asking))}
            rows = [row for row in rows if row["time"] in clocks] if clocks else rows   # "at 10:00:00" asks for that line, "the latest" for the newest
            return described(rows, " ".join(asking), rows[0]["mmsi"], question, fresh_min) if rows else None
        rows = rows or from_sentences(question)
        if not rows and (rows := without_place(question)):
            question = " ".join(part for part in re.split(r"(?<=[.;?])\s+", question) if part.rstrip().endswith("?")) or question
            head, given = question, given or rows[0]["mmsi"]
        head = " ".join(part for part in re.split(r"(?<=[.;?])\s+(?=[A-Z\"])|\n+", question) if not SPOT.search(part) and not RAW.search(part)) if rows else question
    return described(rows, head, given, question, fresh_min)


def described(rows, head, given, question, fresh_min):
    row = chosen(rows, head if head.strip() else question, given) if rows else None
    if row is None:
        return None
    asks = [field for field, words in ASKS if re.search(words, head, re.I)]
    wanted = [field for field in asks if field != "time"] or ["speed_knots", "position", "course_deg"]
    if re.search(r"\boperational\s+(?:state|condition)\b", head, re.I):   # what the ship is doing: its status with its speed and course
        wanted = ["status", *(field for field in ("speed_knots", "course_deg", "draft_m") if field in row)]
    facts, absent = [text for field in wanted if (text := told(field, row))], [NAMES[field] for field in wanted if not told(field, row)]
    who = row.get("name") or f"MMSI {row.get('mmsi')}"
    who += f" (MMSI {row['mmsi']})" if row.get("name") and row.get("mmsi") else ""
    if "name" in wanted and row.get("name") and row.get("mmsi"):
        who, facts = f"MMSI {row['mmsi']} is {row['name']}", [text for text in facts if not text.startswith("name ")] or ["as its report gives it"]
    when = f" at {row['time']:%Y-%m-%d %H:%M:%S} UTC" if row.get("time") else ""
    more, figures = [], {}
    if SAME.search(head) and {"course_deg", "heading_deg"} <= set(row):
        apart = abs(row["course_deg"] - row["heading_deg"]) % 360
        apart = min(apart, 360 - apart)
        slow = row.get("speed_knots") is not None and row["speed_knots"] < 0.5
        more.append(f"They {'match' if apart <= CLOSE_DEG else 'do not match'}: {apart:g}° apart"
                    + (", which is normal for a ship that lies still" if slow and apart > CLOSE_DEG else ""))
        figures["heading_minus_course_deg"] = round(apart, 1)
    if CURRENT.search(head) and row.get("time") and (now := ASKED_AT.search(question)):
        age = round((moment(now[1], now[2]) - row["time"]).total_seconds() / 60)
        if age >= 0:
            more.append(f"The report is {age} minutes old at the time of the query, so it is {'current' if age <= fresh_min else 'not current'}")
            figures["age_minutes"] = age
    if HOW_LONG.search(head) and (spot := re.search(rf"\b(?:destination|to)\s+(?:is\s+)?([A-Z][\w' -]*?)\s*\(\s*{N}\s*,\s*{N}\s*\)", question)) \
            and row.get("speed_knots") and "latitude" in row:
        miles = distance_km(row["latitude"], row["longitude"], float(spot[2]), float(spot[3])) / 1.852
        more.append(f"{spot[1]} is {miles:,.0f} nautical miles away in a straight line, {miles / row['speed_knots']:.1f} hours at {row['speed_knots']:g} knots")
        figures |= {"distance_nm": round(miles, 1), "hours_to_go": round(miles / row["speed_knots"], 1)}
    if not facts and not more:
        return None
    sentence = f"{who}{when}: {', '.join(facts)}." if facts else f"{who}{when}."
    sentence += "".join(f" {part}." for part in more) + (f" The report does not give {' or '.join(absent)}." if absent else "")
    return sentence, row, figures
