"""How busy a port is: ship calls of its last week against its own year, ships at anchor where AIS is heard, and the wait those two give."""

import datetime as dt
import re

from teras import kapal, lalu, pelabuhan, ribut
from teras.balasan import missing, reply
from teras.cuaca import distance_km
from teras.klien import SourceDown

VERSION = "1.1.0"
METHOD = (
    "Daily ship calls come from IMF PortWatch (satellite AIS). load = mean calls a day in the 7 days to the day asked, or the newest 7, / the 95th percentile of all 7-day "
    "means of the year before at the same port; congestion_level follows fixed bands of it. Ships waiting are the figure in the question, else the ships at anchor near a "
    "port that Fintraffic's receivers hear. wait_hours = the wait stated, else ships waiting as stated / calls a day (stated or counted) x 24 (Little's law), 0 when no "
    "ship lies at anchor, and empty when nobody publishes how many wait. Eight hours or more of wait raise the level by the same fixed bands."
)
WHY_DISTINCT = "Measures the port against its own past year, works the wait out from ships waiting and calls a day, and says so when no public count of waiting ships exists."
EXAMPLE = "How congested is the port of Rotterdam right now?"
PORT = re.compile(
    r"\b[Pp]orts?\s+(?:of|at|in)\s+(?:the\s+)?([A-Z][\w.'’-]*(?:[ -](?:(?:de|la|of|al|el)\s+)?[A-Z][\w.'’-]*){0,3})"
    r"|\b([A-Z][\w.'’-]*(?:[ -][A-Z][\w.'’-]*){0,3})(?:'s|’s)?\s+(?:[Pp]ort|[Hh]arbou?r|[Aa]nchorage|[Tt]erminals?)\b"
    r"|\b(?:at|in|off|outside|near|for)\s+(?:the\s+)?([A-Z][\w.'’-]*(?:[ -][A-Z][\w.'’-]*){0,3})"
)
WAITING = re.compile(
    r"(?<![\w.,-])(\d{1,4})\s+(?:\w+\s+){0,2}?(?:ships?|vessels?|boats?|carriers?|tankers?|containerships?)\s+(?:\w+\s+){0,2}?(?:waiting|anchored|at anchor|queu\w+|idling)\b",
    re.I,
)
HOURS = r"(\d{1,4}(?:\.\d+)?)\s*-?\s*(hours?|hrs?|h|days?)\b"
STATED_WAIT = re.compile(rf"\b(?:wait\w*|delay\w*|queu\w+)\b[^.?!;\d]{{0,40}}{HOURS}|{HOURS}\s+(?:\w+\s+){{0,2}}?(?:wait|delay|queue)\b", re.I)
RATE = re.compile(r"(?<![\w.,-])(\d{1,4}(?:\.\d+)?)\s+(?:\w+\s+)?(?:ships?|vessels?|calls|arrivals|departures)\s*(?:a|per|each|every|/)\s*day\b", re.I)
ABOUT_WAIT = re.compile(r"\b(?:wait\w*|how long|queue\w*|delay\w*|hours)\b", re.I)
SKIP = {"Is", "Are", "What", "How", "The", "Port", "Ports", "Any", "Live", "Current", "Does", "Which", "UTC", "Congestion"}
STEPS = ["low", "moderate", "high", "severe"]


def port_in(question):
    at = 0
    while found := PORT.search(question, at):
        words = re.split(r"(?<=[a-z]{3})\.\s", found[1] or found[2] or found[3])[0].split()
        while words and words[0] in SKIP:
            words.pop(0)
        if words:
            return " ".join(words).rstrip(".")
        at = question.find(" ", found.start()) + 1 or len(question)  # "Is Port of Spain": read on from the next word
    return ""


def stated_wait(text):
    """Hours of waiting that the question gives as a fact, or None. A limit it asks about ("above 24 hours?") is no fact."""
    for held in STATED_WAIT.finditer(text):
        if not (ribut.LIMIT.search(held[0]) and ribut.is_question(text, held.start())):
            value, unit = [part for part in held.groups() if part]
            return round(float(value) * (24 if unit.lower().startswith("d") else 1), 1)
    return None


def limit_asked(text):
    """(hours, whether the question is if the wait stays under them) of "Is the wait above 24 hours?", or None."""
    for held in STATED_WAIT.finditer(text):
        if (about := ribut.LIMIT.search(held[0])) and ribut.is_question(text, held.start()):
            value, unit = [part for part in held.groups() if part]
            return float(value) * (24 if unit.lower().startswith("d") else 1), bool(re.match(r"below|under|less", about[0], re.I))
    return None


async def find(client, name, names):
    """(port, reading): a UN/LOCODE, a name the list writes otherwise, the name as given, then "Port X" and "Port of X" (Port Klang, Port of Spain)."""
    if re.fullmatch(r"[A-Z]{2} ?[A-Z2-9]{3}", name):
        port, reading = await pelabuhan.by_code(client, name)
        if port:
            return port, reading
    bare = re.sub(r"^(?:the\s+)?port\s+(?:of\s+)?", "", name, flags=re.I)
    for written in (names.get(bare.lower(), bare), f"Port {bare}", f"Port of {bare}"):
        port, reading = await pelabuhan.find(client, written)
        if port:
            break
    return port, reading


async def calls(client, port, until=None):
    """({day: ship calls} of the year to a past day or to now, newest first, reading)."""
    since = ((until or client.now().date()) - dt.timedelta(days=390)).isoformat()
    reading = await client.fetch(
        "portwatch-daily",
        params={
            "where": f"portid='{port['portid']}' AND date>=DATE'{since}'" + (f" AND date<=DATE'{until.isoformat()}'" if until else ""),
            "outFields": "date,portcalls",
            "orderByFields": "date DESC",
            "returnGeometry": "false",
            "f": "json",
        },
    )
    rows = [row["attributes"] for row in reading.json().get("features") or []]
    return {dt.date.fromisoformat(row["date"]): row["portcalls"] or 0 for row in rows}, reading


def load_of(days):
    """(mean calls a day in the newest 7 days, that figure / the 95th percentile of the year's 7-day means, newest day)."""
    held = [days[day] for day in sorted(days, reverse=True)][:365]
    if len(held) < 60:
        raise SourceDown("PortWatch holds too few days for this port")
    weeks = [sum(held[at : at + 7]) for at in range(len(held) - 6)]
    top = sorted(weeks)[int(0.95 * (len(weeks) - 1))]
    return weeks[0] / 7, weeks[0] / top if top else 0.0, max(days)


def band(value, table):
    """The highest step whose lower limit the value reaches."""
    return max((step for step, lower in enumerate(table, 1) if value >= lower), default=0)


async def anchored(client, port, radius):
    """(ships at anchor within the radius, reading), or (None, None) where fewer ships are heard than a covered port has."""
    reports, reading = await kapal.positions(client)
    near = [row for row in reports if distance_km(port["lat"], port["lon"], row.latitude, row.longitude) <= radius]
    return sum(row.state == kapal.AT_ANCHOR for row in near), len(near), reading


def from_figures(waiting, rate, name, table):
    """The wait from a queue and a daily rate that the question states both; nothing is read."""
    wait = round(waiting / rate * 24, 1)
    level = STEPS[band(wait, table)]
    return reply(
        f"The average wait{f' at {name}' if name else ''} is about {wait:g} hours: {waiting} ships waiting / {rate:g} ships a day x 24. Congestion is {level}.",
        verdict=level,
        method=METHOD,
        confidence="computed",
        fields={"port": name or None, "vessels_waiting": waiting, "wait_hours": wait, "congestion_level": level, "as_of": None},
        calls_per_day=rate,
        evidence=[],
        limitations=["Both figures were used as stated; no source was read. The wait assumes that ships leave the queue at that rate."],
    )


async def answer(ask, client):
    rule, text, name = ask.options, ask.question, ask.get("port") or port_in(ask.question)
    queue, pace, told = WAITING.search(text), RATE.search(text), stated_wait(text)
    if queue and pace and float(pace[1]):
        return from_figures(int(queue[1]), float(pace[1]), name[:60], rule["wait_h"])
    if not name:
        return missing(["the port (its name, for example Rotterdam)"], EXAMPLE, METHOD)
    port, found = await find(client, name, rule["names"])
    if port is None:
        return missing([f"a port PortWatch knows ({name[:60]} is not in its list)"], EXAMPLE, METHOD)
    past, seen = lalu.asked(text, client.now()), client.now()
    until = past.moment.date() if past and past.moment else None
    days, reading = await calls(client, port, until)
    rate, load, newest = load_of(days)
    evidence, notes = [found.evidence(), reading.evidence()], past.note() if past else []
    waiting, wait = (int(queue[1]), round(int(queue[1]) / rate * 24, 1) if rate else None) if queue else (None, None)
    wait = wait if told is None else told
    if waiting is None and told is None and until is None and port["country"] in rule["ais_countries"]:
        try:
            count, heard, positions = await anchored(client, port, rule["anchor_km"])
            if heard >= rule["heard_min"]:
                waiting, wait = count, None if count else 0.0
                evidence.append(positions.evidence(ships_heard=heard))
        except SourceDown as reason:
            notes.append(f"Not read: {reason}.")
    step = max(band(load, rule["load"]), band(wait, rule["wait_h"]) if wait is not None else 0)
    level, label, be = STEPS[step], port["portname"], "was" if until else "is"
    week = f"{rate:.1f} ship calls a day in the week to {newest.day} {newest:%B %Y}, {load:.0%} of its busiest weeks of the year before"
    ships, limit = f"{waiting} vessel{'s' * (waiting != 1)}", limit_asked(text)
    lead = f"{'Yes' if (wait < limit[0]) == limit[1] else 'No'}: congestion" if limit and wait is not None else "Congestion"
    if told is not None:
        sentence = f"{lead} at {label} {be} {level}: a wait of {wait:g} hours{f' with {ships} waiting' if queue else ''}, as stated, and {week}."
        notes.append("The wait is the one stated in the question.")
    elif queue and wait is not None:
        sentence = f"The average wait at {label} is about {wait:g} hours, from {ships} waiting and {week}; congestion is {level}."
        notes.append("Ships waiting: stated in the question. The wait assumes that ships leave the queue as fast as the port took calls that week.")
    elif waiting is not None:
        sentence = f"{lead} at {label} {be} {level}: {ships} at anchor within {rule['anchor_km']} km, and {week}."
        notes.append("A ship at anchor may wait for a berth, for orders or for the weather, so no waiting time is worked out from the count.")
    else:
        sentence = f"{lead} at {label} {be} {level}: {week}." + (" Nobody publishes the hours that ships wait there." if ABOUT_WAIT.search(text) else "")
        notes.append("No public source counts the ships waiting here, so vessels_waiting and wait_hours are empty. State the number waiting to get the wait.")
    if ((until or seen.date()) - newest).days > 3:
        notes.append(f"PortWatch publishes with a delay: its newest day here is {newest.isoformat()}.")
    return reply(
        sentence,
        verdict=level,
        method=METHOD,
        confidence="partial" if wait is None else "single",
        fields={"port": label, "vessels_waiting": waiting, "wait_hours": wait, "congestion_level": level, "as_of": f"{newest.isoformat()}T00:00:00Z"},
        calls_per_day=round(rate, 2),
        load=round(load, 3),
        country=port["country"],
        evidence=evidence,
        limitations=[*notes, "Source: IMF PortWatch; calls are counted from satellite AIS and revised later."],
    )
