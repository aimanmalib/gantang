"""How busy a port is: ship calls of its last week against its own year, ships at anchor where AIS is heard, and the wait those two give."""

import datetime as dt
import re

from teras import kapal, pelabuhan
from teras.balasan import missing, reply
from teras.cuaca import distance_km
from teras.klien import SourceDown

VERSION = "1.0.0"
METHOD = (
    "Daily ship calls come from IMF PortWatch (satellite AIS). load = mean calls a day in the newest 7 days / the 95th percentile of all 7-day means of the past year at "
    "the same port; congestion_level follows fixed bands of it. Ships waiting are the figure in the question, else the ships at anchor near a port that Fintraffic's "
    "receivers hear. wait_hours = ships waiting as stated / calls a day x 24 (Little's law), 0 when no ship lies at anchor, and empty when nobody publishes how many wait. "
    "Eight hours or more of wait raise the level by the same fixed bands."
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


async def find(client, name, names):
    """(port, reading): a name the list writes otherwise, the name as given, then "Port X" and "Port of X" (Port Klang, Port of Spain)."""
    bare = re.sub(r"^(?:the\s+)?port\s+(?:of\s+)?", "", name, flags=re.I)
    for written in (names.get(bare.lower(), bare), f"Port {bare}", f"Port of {bare}"):
        port, reading = await pelabuhan.find(client, written)
        if port:
            break
    return port, reading


async def calls(client, port):
    """({day: ship calls} of the past year, newest first, reading)."""
    since = (client.now().date() - dt.timedelta(days=390)).isoformat()
    reading = await client.fetch(
        "portwatch-daily",
        params={
            "where": f"portid='{port['portid']}' AND date>=DATE'{since}'",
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


async def answer(ask, client):
    rule, name = ask.options, ask.get("port") or port_in(ask.question)
    if not name:
        return missing(["the port (its name, for example Rotterdam)"], EXAMPLE, METHOD)
    port, found = await find(client, name, rule["names"])
    if port is None:
        return missing([f"a port PortWatch knows ({name[:60]} is not in its list)"], EXAMPLE, METHOD)
    days, reading = await calls(client, port)
    rate, load, newest = load_of(days)
    evidence, notes, stated = [found.evidence(), reading.evidence()], [], WAITING.search(ask.question)
    waiting, wait = (int(stated[1]), round(int(stated[1]) / rate * 24, 1) if rate else None) if stated else (None, None)
    seen = client.now()
    if waiting is None and port["country"] in rule["ais_countries"]:
        try:
            count, heard, positions = await anchored(client, port, rule["anchor_km"])
            if heard >= rule["heard_min"]:
                waiting, wait = count, None if count else 0.0
                evidence.append(positions.evidence(ships_heard=heard))
        except SourceDown as reason:
            notes.append(f"Not read: {reason}.")
    step = max(band(load, rule["load"]), band(wait, rule["wait_h"]) if wait is not None else 0)
    level, label = STEPS[step], port["portname"]
    week = f"{rate:.1f} ship calls a day in the week to {newest.day} {newest:%B %Y}, {load:.0%} of its busiest weeks of the past year"
    ships = f"{waiting} vessel{'s' * (waiting != 1)}"
    if stated and wait is not None:
        text = f"Congestion at {label} is {level}: the average wait is about {wait:g} hours, from {ships} waiting and {week}."
        notes.append("Ships waiting: stated in the question. The wait assumes that ships leave the queue as fast as the port took calls that week.")
    elif waiting is not None:
        text = f"Congestion at {label} is {level}: {ships} at anchor within {rule['anchor_km']} km, and {week}."
        notes.append("A ship at anchor may wait for a berth, for orders or for the weather, so no waiting time is worked out from the count.")
    else:
        text = f"Congestion at {label} is {level}: {week}."
        notes.append("No public source counts the ships waiting here, so vessels_waiting and wait_hours are empty. State the number waiting to get the wait.")
    if (seen.date() - newest).days > 3:
        notes.append(f"PortWatch publishes with a delay: its newest day here is {newest.isoformat()}.")
    return reply(
        text,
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
