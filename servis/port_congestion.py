"""How busy a port is: ship calls of its last week against its own year, ships at anchor where AIS is heard, and the wait those two give."""

import datetime as dt
import re

from teras import kapal, lalu, nama_pelabuhan, ribut
from teras.balasan import missing, reply
from teras.cuaca import distance_km
from teras.klien import SourceDown

VERSION = "1.3.0"
METHOD = (
    "Daily ship calls come from IMF PortWatch (satellite AIS). load = mean calls a day in the 7 days to the day asked, or the newest 7, / the 95th percentile of all 7-day "
    "means of the year before at the same port; congestion_level follows fixed bands of it. Ships waiting are the figure in the question, else the ships at anchor near a "
    "port that Fintraffic's receivers hear. wait_hours = the wait stated, else ships waiting as stated / calls a day (stated or counted) x 24 (Little's law), 0 when no "
    "ship lies at anchor, and empty when no source read here counts the ships that wait. Eight hours or more of wait raise the level by "
    "the same fixed bands, or by limits that the question sets; an empty anchorage makes it low."
)
WHY_DISTINCT = "Measures the port against its own past year, works the wait out from ships waiting and calls a day, ranks ports named together."
EXAMPLE = "How congested is the port of Rotterdam right now?"
PORT = re.compile(
    r"\b[Pp]orts?\s+(?:of|at|in)\s+(?:the\s+)?([A-Z][\w.'’-]*(?:[ -](?:(?:de|la|of|al|el)\s+)?[A-Z][\w.'’-]*){0,3})"
    r"|\b([A-Z][\w.'’-]*(?:[ -][A-Z][\w.'’-]*){0,3})(?:'s|’s)?\s+(?:[Pp]ort|[Hh]arbou?r|[Aa]nchorage|[Tt]erminals?)\b"
    r"|\b(?:at|in|off|outside|near|for)\s+(?:the\s+)?([A-Z][\w.'’-]*(?:[ -][A-Z][\w.'’-]*){0,3})"
)
WAITING = re.compile(
    r"(?<![\w.,-])(\d{1,4})\s+(?:\w+\s+){0,2}?(?:ships?|vessels?|boats?|carriers?|tankers?|containerships?)\s+"
    r"(?:\w+\s+){0,2}?(?:a?wait(?:ing)?|anchored|at anchor|queu\w+|idling)\b",
    re.I,
)
HOURS = r"(\d{1,4}(?:\.\d+)?)\s*-?\s*(hours?|hrs?|h|days?)\b"
STATED_WAIT = re.compile(rf"\b(?:wait\w*|delay\w*|queu\w+)\b[^.?!;\d]{{0,40}}{HOURS}|{HOURS}\s+(?:\w+\s+){{0,2}}?(?:wait|delay|queue)\b", re.I)
RATE = re.compile(r"(?<![\w.,-])(\d{1,4}(?:\.\d+)?)\s+(?:\w+\s+)?(?:(?:ships?|vessels?|calls|arrivals|departures)\s*"
                  r"|(?=(?:are|is|get)\s+(?:serv|handl|berth|clear|dock|process)))"
                  r"(?:(?:(?:are|is|get|can)\s+)?(?:berth|handle|serve|dock|clear|process)(?:e?d)?\s+)?(?:a|per|each|every|/)\s*day\b", re.I)
BANDS = re.compile(rf"\b(low|medium|moderate|high|severe)\b\W{{0,3}}(?:is\s+|means\s+)?(?:from|above|over|at\s+least|[>≥]=?)\s*{HOURS}", re.I)
RANGE = re.compile(rf"\b(low|medium|moderate|high|severe)\b\W{{0,3}}(?:from\s+)?(\d{{1,4}})\s*(?:-|–|to)\s*{HOURS}", re.I)
NUMBERS = dict(zip("zero one two three four five six seven eight nine ten eleven twelve".split(), range(13), strict=True))
SPELT = re.compile(rf"\b({'|'.join(NUMBERS)})\b(?=\s+(?:\w+\s+)?(?:ships?|vessels?|tankers?|carriers?|days?|hours?)\b|\s+(?:a|per)\s+day\b)", re.I)
NONE_WAIT = re.compile(r"\b(?:no|0)\s+(?:\w+\s+)?(?:ships?|vessels?)\s+(?:(?:are|is|were)\s+)?(?:(?:now|currently)\s+)?(?:waiting|at\s+anchor|anchored|queu\w+)\b", re.I)
QUEUE = re.compile(r"\b(?:queue|backlog)\s+(?:is|of|at|stands\s+at)\s+(\d{1,4})\s+(?:\w+\s+)?(?:ships?|vessels?)\b", re.I)
PACE = re.compile(r"\b(?:clear|handl|serv|berth|process)\w*\s+(\d{1,4}(?:\.\d+)?)\s+(?:a|per|each)\s+day\b", re.I)
SIGN = re.compile(r"(?:\b(?:from|up\s+to|until)|[<>≥≤]=?)\s*$", re.I)
PROOF = re.compile(r"\b(?:certif(?:y|ies)|guarantees?|prov(?:e|es)|rules?\s+out)\b", re.I)
YARD = re.compile(r"\b(?:dwell|yard|turnaround|occupancy|berth\s+productivity)\b", re.I)
DWELL = re.compile(rf"\bdwell\w*\b[^.?!;\d]{{0,30}}{HOURS}", re.I)
ABOUT_WAIT = re.compile(r"\b(?:a?wait\w*|how long|queue\w*|delay\w*|hours)\b", re.I)
SKIP = {"Is", "Are", "What", "How", "The", "Port", "Ports", "Any", "Live", "Current", "Does", "Which", "UTC", "Congestion"}
AHEAD = re.compile(r"\b(?:next\s+(?:week|month|year|quarter|few\s+days)|tomorrow|forecast\w*|predict\w*|will\s+(?:the|there|it|be)|coming\s+(?:days|weeks?))\b", re.I)
EVENT = re.compile(r"\b(?:strikes?|clos(?:ed|ure)|shut(?:down)?|walk-?out|blockades?|accident)\b", re.I)
SINCE = re.compile(r"\b(?:than|from|since|to|versus|vs)\s+(?:the\s+)?(?:last|previous|a)\s+(week|month)(?:\s+(?:ago|earlier|before))?\b", re.I)
ASKED = re.compile(r"^\W*(?:is|are|was|were)\b[^.?!]*?\b(severe|high|moderate|low)(?:ly)?\b", re.I)
BUSY = re.compile(r"^\W*(?:is|are|was|were)\b[^.?!]*?\b(?:congested|busy|congestion)\b", re.I)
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
        value, unit = [part for part in held.groups() if part]
        if SIGN.search(held[0][:held[0].index(value)]) or re.search(r"\b(?:threshold|limit)\b[^.?!]*$", text[:held.start()], re.I):
            continue   # "high from 30 hours" and "the threshold is a 2 day wait" set a limit
        if not (ribut.LIMIT.search(held[0]) and ribut.is_question(text, held.start())):
            return round(float(value) * (24 if unit.lower().startswith("d") else 1), 1)
    return None


def own_bands(text):
    """{level: hours from which it holds} where the question sets its own limits."""
    found = [(held[1], held[2], held[3]) for held in BANDS.finditer(text)] + [(held[1], held[2], held[4]) for held in RANGE.finditer(text)]
    return {name.lower().replace("medium", "moderate"): float(hours) * (24 if unit.lower().startswith("d") else 1) for name, hours, unit in found}


def told_figures(text):
    """(ships waiting, ships served a day, hours of waiting) as the text states them, None for each that it does not. Numbers up to twelve may be words."""
    text = SPELT.sub(lambda held: str(NUMBERS[held[1].lower()]), text)
    queue, pace, none = WAITING.search(text) or QUEUE.search(text), RATE.search(text) or PACE.search(text), NONE_WAIT.search(text)
    waiting = 0 if none and not ribut.is_question(text, none.start()) else int(queue[1]) if queue else None
    return waiting, float(pace[1]) if pace and float(pace[1]) else None, stated_wait(text)


def limit_asked(text):
    """(hours, whether the question is if the wait stays under them) of "Is the wait above 24 hours?", or None."""
    for held in STATED_WAIT.finditer(text):
        if (about := ribut.LIMIT.search(held[0])) and ribut.is_question(text, held.start()):
            value, unit = [part for part in held.groups() if part]
            return float(value) * (24 if unit.lower().startswith("d") else 1), bool(re.match(r"below|under|less", about[0], re.I))
    return None


def yes_no(text, step):
    """"Yes: " or "No: " for "Is X congested?" and "Is the congestion at X severe?". A moderate load is neither yes nor no to "congested"."""
    if nama_pelabuhan.TWO.search(text.replace("yes or no", "")) or re.search(r"\bthan\b", text, re.I) or AHEAD.search(text):
        return ""
    if held := ASKED.search(text):
        return "Yes: " if STEPS[step] == held[1].lower() else "No: "
    return {0: "No: ", 1: ""}.get(step, "Yes: ") if BUSY.search(text) else ""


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
    return weeks[0] / 7, weeks[0] / top if top else 0.0, max(days), [week / 7 for week in weeks]


async def ranked(client, ports, until, rule, found, lost):
    """Two to four ports in one question: the load of each, the highest first. Waiting ships are not compared, because few ports have a count."""
    rows = []
    for port, _ in ports[:4]:
        days, reading = await calls(client, port, until)
        rate, load, newest, _ = load_of(days)
        rows.append((load, port["portname"], rate, newest, reading))
    rows.sort(key=lambda row: (-row[0], row[1]))
    told = "; ".join(f"{name} {STEPS[band(load, rule['load'])]} ({about(rate)} ship calls a day, {load:.0%} of its busiest weeks)" for load, name, rate, _, _ in rows)
    top, newest, level = rows[0], min(row[3] for row in rows), STEPS[band(rows[0][0], rule["load"])]
    return reply(
        f"{top[1]} {'was' if until else 'is'} the most congested of the {len(rows)} by this measure: {told}, in the week to {newest.day} {newest:%B %Y}.",
        verdict=level,
        method=METHOD,
        confidence="partial",
        fields={"port": top[1], "vessels_waiting": None, "wait_hours": None, "congestion_level": level, "as_of": f"{newest.isoformat()}T00:00:00Z"},
        ports=[{"port": name, "calls_per_day": round(rate, 2), "load": round(load, 3)} for load, name, rate, _, _ in rows],
        evidence=[found.evidence(), *(row[4].evidence() for row in rows)],
        limitations=["Each port is measured against its own past year. No source read here counts the ships waiting at each of them, so hours are not compared.",
                     *([f"Not read: {', '.join(row[0]['portname'] for row in ports[4:])}."] if ports[4:] else []),
                     *([f"Not in the list of ports: {', '.join(lost)}."] if lost else []), "Source: IMF PortWatch; calls are counted from satellite AIS and revised later."],
    )


def band(value, table):
    """The highest step whose lower limit the value reaches."""
    return max((step for step, lower in enumerate(table, 1) if value >= lower), default=0)


async def anchored(client, port, radius):
    """(ships at anchor within the radius, reading), or (None, None) where fewer ships are heard than a covered port has."""
    reports, reading = await kapal.positions(client)
    near = [row for row in reports if distance_km(port["lat"], port["lon"], row.latitude, row.longitude) <= radius]
    return sum(row.state == kapal.AT_ANCHOR for row in near), len(near), reading


def about(value):
    """A figure for a sentence: whole from ten upwards, one decimal below. The fields carry the exact one."""
    return f"{value:.0f}" if value >= 10 else f"{value:.1f}"


def from_figures(waiting, rate, name, table):
    """The wait from a queue and a daily rate that the question states both; nothing is read."""
    wait = round(waiting / rate * 24, 1)
    level = STEPS[band(wait, table)]
    return reply(
        f"With {waiting} ships waiting and {rate:g} ships a day, the average wait{f' at {name}' if name else ''} is about {wait:.0f} hours; congestion is {level}.",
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
    queue, pace, told = told_figures(text)
    if queue and pace:
        return from_figures(queue, pace, name[:60], rule["wait_h"])
    given = ask.get("port")
    ports, lost, found = await nama_pelabuhan.read(client, given or text, rule, loose=bool(given))
    if not ports:
        unknown = name or (lost[0] if lost else "")
        what = f"a port PortWatch knows ({unknown[:60]} is not in its list)" if unknown else "the port (its name, for example Rotterdam)"
        return missing([what], EXAMPLE, METHOD)
    past, seen = lalu.asked(text, client.now()), client.now()
    until = past.moment.date() if past and past.moment and not SINCE.search(text) else None
    if len(ports) > 1:
        return await ranked(client, ports, until, rule, found, lost)
    port, namesakes = ports[0]
    days, reading = await calls(client, port, until)
    rate, load, newest, weeks = load_of(days)
    evidence, notes = [found.evidence(), reading.evidence()], past.note() if past and until else []
    waiting, wait = (None, None) if queue is None else (queue, round(queue / rate * 24, 1) if rate else None)
    wait = wait if told is None else told
    if waiting is None and told is None and until is None and port["country"] in rule["ais_countries"]:
        try:
            count, heard, positions = await anchored(client, port, rule["anchor_km"])
            if heard >= rule["heard_min"]:
                waiting, wait = count, None if count else 0.0
                evidence.append(positions.evidence(ships_heard=heard))
        except SourceDown as reason:
            notes.append(f"Not read: {reason}.")
    empty, bands = waiting == 0 and wait == 0, own_bands(text)
    step = 0 if empty else max(band(load, rule["load"]), band(wait, rule["wait_h"]) if wait is not None else 0)
    if bands and wait is not None:
        step = max((STEPS.index(name) for name, hours in bands.items() if wait >= hours), default=0)
    level, label, be = STEPS[step], port["portname"] + (f" ({port['country']})" if namesakes else ""), "was" if until else "is"
    week = f"about {about(rate)} ship calls a day, {load:.0%} of its busiest weeks, in the week to {newest.day} {newest:%B %Y}"
    ships, limit = f"{waiting} vessel{'s' * (waiting != 1)}", limit_asked(text)
    lead = f"{'Yes' if (wait < limit[0]) == limit[1] else 'No'}: congestion" if limit and wait is not None else "Congestion"
    if lead == "Congestion" and (said := yes_no(text, step)):
        lead = f"{said}congestion"
    if told is not None:
        sentence = f"{lead} at {label} {be} {level}: a wait of {wait:g} hours{f' with {ships} waiting' if queue else ''}, as stated, and {week}."
        notes.append("The wait is the one stated in the question.")
    elif queue == 0:
        sentence = f"With no ships waiting at {label}, as stated, the wait is 0 hours and congestion is low."
    elif queue and wait is not None:
        sentence = f"With {ships} waiting and about {about(rate)} ship calls a day, the average wait at {label} is about {wait:.0f} hours; congestion is {level}."
        notes.append("Ships waiting: stated in the question. The wait assumes that ships leave the queue as fast as the port took calls that week.")
    elif empty:
        at_time = f"{seen:%H:%M} UTC on {seen.day} {seen:%B %Y}"
        sentence = f"No ships wait at anchor at {label}, so the average wait is 0 hours and congestion is low (read at {at_time})."
        notes.append(f"Counted: ships at anchor within {rule['anchor_km']} km. In the newest week of the port record it had {week}.")
    elif waiting is not None:
        sentence = f"{lead} at {label} {be} {level}: {ships} at anchor within {rule['anchor_km']} km, and {week}."
        notes.append("A ship at anchor may wait for a berth, for orders or for the weather, so no waiting time is worked out from the count.")
    else:
        sentence = f"{lead} at {label} {be} {level}, with {week}."
        if ABOUT_WAIT.search(text):
            sentence += " No source read here gives the number of ships waiting there or their hours."
        notes.append("No source read here counts the ships waiting at this port, so vessels_waiting and wait_hours are empty. State the number waiting to get the wait.")
    if (back := SINCE.search(text)) and until is None:
        before = weeks[{"week": 7, "month": 30}[back[1].lower()]]
        sentence += f" A {back[1].lower()} earlier it was {before:.1f} calls a day, so it is {'busier' if rate > before else 'less busy' if rate < before else 'as busy'} now."
    if bands:
        sentence += " The limits in the question were used." if wait is not None else (
            " The limits in the question need the hours of waiting, so the level here comes from ship calls.")
    if held := DWELL.search(text):
        sentence += f" A dwell of {held[1]} {held[2]} is stated as well."
    if PROOF.search(text):
        sentence = f"No, ship calls alone cannot prove that; they count arrivals, not containers or their dwell. {sentence}"
    elif YARD.search(text) and not held:
        sentence += " Ship calls do not show dwell or berth use."
    if AHEAD.search(text):
        sentence = f"No forecast is made here; the newest reading: {sentence[0].lower()}{sentence[1:]}"
    if EVENT.search(text):
        sentence += " These counts do not show whether the port is closed or why."
    if namesakes:
        notes.append(f"Other ports with this name: {', '.join(row['country'] for row in namesakes)}. Name the country to get one of them.")
    if lost and nama_pelabuhan.TWO.search(text):
        notes.append(f"Not in the list of ports: {', '.join(lost)}.")
    if ((until or seen.date()) - newest).days > 3:
        notes.append(f"PortWatch publishes with a delay: its newest day here is {newest.isoformat()}.")
    return reply(
        sentence,
        verdict=level,
        method=METHOD,
        confidence="partial" if wait is None else "single",
        fields={"port": port["portname"], "vessels_waiting": waiting, "wait_hours": wait, "congestion_level": level,
                "as_of": f"{seen:%Y-%m-%dT%H:%M:%SZ}" if empty and queue is None else f"{newest.isoformat()}T00:00:00Z"},
        calls_per_day=round(rate, 2),
        load=round(load, 3),
        country=port["country"],
        evidence=evidence,
        limitations=[*notes, "Source: IMF PortWatch; calls are counted from satellite AIS and revised later."],
    )
