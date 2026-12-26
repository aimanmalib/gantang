"""Airports and London lines: the places a question names, and what the FAA and TfL say about them now."""
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from teras.klien import SourceDown
from teras.tetapan import travel

FLIGHT = re.compile(r"(?<![\w-])((?:[A-Z]{2}|[A-Z]\d|\d[A-Z])\s?\d{2,4})(?![\w-])")
CODE = re.compile(r"(?<![\w-])[A-Z]{3}(?![\w-])")
NOT_CODES = {"FAA", "TFL", "USA", "THE", "NOW", "NYC", "EST", "PST", "UTC", "GMT", "DLR", "ETA", "ETD", "AND", "FOR", "ARE", "ANY"}


@dataclass(frozen=True)
class Place:
    name: str
    short: str
    disrupted: bool | None
    status: str
    sentence: str
    reason: str = ""
    minutes: int | None = None
    notes: list = field(default_factory=list)
    line: bool = False


def named(text, name):
    return re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text, re.I)


def airports_in(text):
    """Codes of the airports named: by code in capitals, else by the longest name ("New York JFK" is one airport, "New York" two)."""
    held = travel()["airports"]
    found, spans = {}, []
    for match in CODE.finditer(text):
        if match.group() in held:
            found.setdefault(match.group(), match.start())
    names = sorted(((name, code) for code, listed in held.items() for name in listed), key=lambda row: -len(row[0]))
    for name, code in names:
        match = named(text, name)
        if match and not any(start <= match.start() < end and (start, end) != match.span() for start, end in spans):
            spans.append(match.span())
            found.setdefault(code, match.start())
    exact = {match.group() for match in CODE.finditer(text) if match.group() in held}
    if exact:   # "New York (JFK)" names one airport of the city
        cities = {name for code in exact for name in held[code]}
        found = {code: at for code, at in found.items() if code in exact or not cities & {name for name in held[code] if named(text, name)}}
    return sorted(found, key=found.get)


def lines_in(text):
    rule, found = travel(), {}
    words = "|".join(rule["line_words"])
    for line, names in rule["lines"].items():
        for name in names:
            alone = line in rule["stands_alone"]
            pattern = rf"(?<![\w-]){re.escape(name)}" + ("(?![\\w-])" if alone else rf"(?:,? (?:and|&) [A-Z]\w+)?\s+(?:{words})\b")
            if match := re.search(pattern, text, re.I):
                found.setdefault(line, match.start())
    return sorted(found, key=found.get)


def networks_in(text):
    return [mode for mode, names in travel()["networks"].items() if any(named(text, name) for name in names)]


def flight_in(text):
    for match in FLIGHT.finditer(text):
        if not re.match(travel()["aircraft"], match[1]):
            return match[1].replace(" ", "")
    return None


def unknown_codes(text, known):
    return [code for code in dict.fromkeys(CODE.findall(text)) if code not in known and code not in NOT_CODES and code not in travel()["airports"]]


def minutes_of(text):
    """"1 hour and 33 minutes" -> 93."""
    parts = re.findall(r"(\d+)\s*(hour|minute)", text or "")
    return sum(int(value) * (60 if unit == "hour" else 1) for value, unit in parts) if parts else None


def why(reason):
    """The FAA's reason in words: "TM Initiatives:MIT:VOL" -> "spacing between aircraft, traffic volume"."""
    parts = [part.strip() for part in (reason or "").split(":")]
    if len(parts) == 1:
        return parts[0]
    told = [travel()["reasons"].get(part, part.lower()) for part in parts if part != "TM Initiatives"]
    return ", ".join(dict.fromkeys(told))


async def faa(client):
    """({code: [event]}, evidence). An event is {"kind", "reason", ...} as the FAA lists it."""
    reading = await client.fetch("faa-status")
    try:
        root = ET.fromstring(reading.body)
    except ET.ParseError:
        raise SourceDown(f"{reading.label} returned something unreadable") from None
    held = {}
    for tag, kind in (("Program", "ground stop"), ("Ground_Delay", "ground delay"), ("Delay", "delay"), ("Airport", "closure")):
        for item in root.iter(tag):
            code = item.findtext("ARPT")
            if not code:
                continue
            event = {"kind": kind, "reason": item.findtext("Reason") or "", "until": item.findtext("End_Time") or item.findtext("Reopen") or "",
                     "average": item.findtext("Avg"), "longest": item.findtext("Max")}
            if (part := item.find("Arrival_Departure")) is not None:
                event |= {"way": (part.get("Type") or "").lower(), "shortest": part.findtext("Min"), "longest": part.findtext("Max"),
                          "trend": (part.findtext("Trend") or "").lower()}
            held.setdefault(code, []).append(event)
    return held, reading.evidence(updated=root.findtext("Update_Time"))


def event_text(event):
    reason = f" ({why(event['reason'])})" if event["reason"] and event["kind"] != "closure" else ""
    if event["kind"] == "ground stop":
        return "a ground stop" + (f" until {event['until']}" if event["until"] else "") + reason
    if event["kind"] == "ground delay":
        return f"a ground delay program averaging {event['average']}" + (f", at most {event['longest']}" if event["longest"] else "") + reason
    if event["kind"] == "delay":
        return f"{event['way'] or 'general'} delays of {event['shortest']} to {event['longest']}" + (f", {event['trend']}" if event["trend"] else "") + reason
    return "closed" + (f" until {event['until'].rstrip('.')}" if event["until"] else "")


def airport(code, events):
    label = travel()["airports"].get(code, [""])[0]
    name = f"{label} ({code})" if label and code not in label else label or code
    partly = [event for event in events if event["kind"] == "closure" and re.search(travel()["restricted"], event["reason"])]
    counted = [event for event in events if event not in partly]
    notes = [f"A notice at {code} closes it to some aircraft only (private or military); airline flights are not affected."] if partly else []
    if not counted:
        return Place(name, code, False, "no delays reported", "", notes=notes)
    averages = [minutes_of(event["average"]) for event in counted if event["average"]]
    longest = [minutes_of(event["longest"]) for event in counted if event["kind"] == "delay" and event["longest"]]
    told = [event_text(event) for event in counted]
    listed = " and ".join([", ".join(told[:-1]), told[-1]] if len(told) > 1 else told)
    return Place(name, code, True, ", ".join(dict.fromkeys(event["kind"] for event in counted)), f"{name} is disrupted: {listed}",
                 "; ".join(dict.fromkeys(why(event["reason"]) for event in counted if event["kind"] != "closure")), max(averages or longest or [0]) or None, notes)


async def tfl(client):
    """({line id: {"name", "mode", "statuses": [(severity, words, reason)]}}, evidence)."""
    reading = await client.fetch("tfl-status")
    try:
        rows = {row["id"]: {"name": row["name"], "mode": row["modeName"],
                            "statuses": sorted((item["statusSeverity"], item["statusSeverityDescription"], " ".join((item.get("reason") or "").split()))
                                               for item in row["lineStatuses"])} for row in reading.json()}
    except (KeyError, TypeError):
        raise SourceDown(f"{reading.label} returned something unreadable") from None
    return rows, reading.evidence()


def line(line_id, row):
    label = travel()["lines"][line_id][0]
    name = label if label in ("DLR", "London Trams") else f"{label} line"
    if not row or not row["statuses"]:
        return Place(name, label, None, "not listed", "", line=True)
    rule = travel()
    bad = [item for item in row["statuses"] if item[0] not in (*rule["good_service"], *rule["closed_hours"])]
    if not bad:
        shut = any(item[0] in rule["closed_hours"] for item in row["statuses"])
        words = "closed outside its operating hours" if shut else "good service"
        return Place(name, label, False, words, f"the {name} {'is closed outside its operating hours' if shut else 'has a good service'}", line=True)
    words = ", ".join(dict.fromkeys(item[1].lower() for item in bad))
    reason = next((item[2] for item in bad if item[2]), "")
    reason = re.sub(r"^[^:]{0,40}:\s*", "", reason)
    first = re.split(r"(?<=[a-z\d)])\.\s", reason, maxsplit=1)[0].rstrip(".")
    return Place(name, label, True, words, f"the {name} is disrupted ({words})" + (f": {first}" if first else ""), first, line=True)
