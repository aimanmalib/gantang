"""Where a ship is and how fast it moves, from its newest AIS report as heard by the Finnish coastal receivers; a claimed speed is compared with it."""

import re

from teras import kapal
from teras.balasan import missing, reply

VERSION = "1.0.0"
METHOD = (
    "The ship is found by MMSI, by IMO number (its check digit is tested first) or by its whole name in the list of ships heard by Fintraffic's coastal AIS receivers. "
    "Speed over ground, course, position and time come from its newest report. A speed stated in the question is compared with the reported one. Ships outside the "
    "northern Baltic Sea are not heard, and that is said instead of a guess."
)
WHY_DISTINCT = (
    "Reads the ship's own AIS report with its time, tests the IMO check digit, and checks a claimed speed against the report instead of repeating it."
)
EXAMPLE = "What is the current speed of the vessel with MMSI 230992580?"
SPEED = re.compile(r"(?<![\w.])(\d{1,2}(?:\.\d+)?)\s*(?:knots?|kts?|kn)\b", re.I)
NAMED = re.compile(
    r"\b(?i:M/?V|M/?S|M/?T|S/?S|vessel|ship|tanker|ferry|carrier|boat|called|named|(?:speed|position|location|course|whereabouts)\s+of)(?:\s+the)?\s+"
    r"[\"“']?([A-Z0-9][\w.'&-]*(?:\s+[A-Z0-9][\w.'&-]*){0,4})"
)
STILL_KN = 0.5   # an anchored ship swings and its receiver drifts by a few tenths of a knot
YES_NO = re.compile(r"\W*(?:is|was|does|did|has|verify|confirm|check)\b", re.I)


def place(lat, lon):
    return f"{abs(lat):.4f}° {'N' if lat >= 0 else 'S'}, {abs(lon):.4f}° {'E' if lon >= 0 else 'W'}"


async def which(client, text, whole):
    """(ship record, mmsi, what is wrong or None, evidence). `whole` = the text is the ship itself, not a question about it."""
    mmsi, imo = kapal.MMSI.search(text), kapal.IMO.search(text) or (re.fullmatch(r"\s*(\d{7})\s*", text) if whole else None)
    if imo and not kapal.imo_holds(imo[1]):
        return None, None, f"a valid IMO number (the check digit of {imo[1]} does not hold)", []
    ships, reading = await kapal.register(client)
    evidence = [reading.evidence()]
    if mmsi:
        number = int(mmsi[1] or mmsi[2])
        return next((ship for ship in ships if ship["mmsi"] == number), None), number, None, evidence
    held = [ship for ship in ships if ship["imo"] == int(imo[1])] if imo else kapal.match(ships, text)
    if len({ship["mmsi"] for ship in held}) > 1:
        numbers = ", ".join(str(ship["mmsi"]) for ship in held[:5])
        return None, None, f"the MMSI, because {len(held)} ships are called {held[0]['name']} ({numbers})", evidence
    return (held[0], held[0]["mmsi"], None, evidence) if held else (None, None, None, evidence)


async def answer(ask, client):
    text = ask.get("vessel") or ask.question
    called = NAMED.search(text)
    if not (kapal.MMSI.search(text) or kapal.IMO.search(text) or ask.get("vessel") or called or re.search(r"\b[A-Z][A-Z0-9 -]{3,}\b", text)):
        return missing(["the vessel (name, MMSI or IMO number)"], EXAMPLE, METHOD)
    ship, mmsi, wrong, evidence = await which(client, text, bool(ask.get("vessel")))
    if wrong:
        return missing([wrong], EXAMPLE, METHOD)
    empty = dict.fromkeys(("speed_knots", "latitude", "longitude", "course_deg", "observed_at"))
    reports, reading = await kapal.positions(client, mmsi) if mmsi else ([], None)
    evidence += [reading.evidence()] if reading else []
    if not reports:
        subject = f"MMSI {mmsi}" if mmsi else ask.get("vessel") or (called[1].strip(" ?.\"'") if called else "This vessel")
        return reply(
            f"{subject[:60]} is not heard by the AIS receivers this service reads, which cover the northern Baltic Sea, so no speed or position is given.",
            verdict="not_in_range",
            method=METHOD,
            confidence="none",
            fields=empty | {"vessel": subject[:60]},
            evidence=evidence,
            limitations=["A ship elsewhere, or with its transmitter off, is not in this source."],
        )
    now, name = reports[0], (ship or {}).get("name", "").strip()
    who = f"{name} (MMSI {mmsi})" if name else f"The vessel with MMSI {mmsi}"
    age = round((client.now() - now.seen).total_seconds() / 60)
    when = f"at {now.seen:%H:%M} UTC on {now.seen.day} {now.seen:%B %Y}"
    if now.speed is None:
        move = "sent no speed"
    elif now.speed < STILL_KN:
        move = f"was stationary ({now.speed:g} knots)"
    else:
        move = f"was moving at {now.speed:g} knots" + (f" on course {now.course:g}°" if now.course is not None else "")
    claim = SPEED.search(ask.question)
    agrees = abs(float(claim[1]) - now.speed) <= ask.options["speed_close_kn"] if claim and now.speed is not None else None
    lead = "" if agrees is None or not YES_NO.match(ask.question) else "Yes, " if agrees else f"No, not {float(claim[1]):g} knots: "
    old = age > ask.options["fresh_min"]
    return reply(
        f"{lead}{who} {move} at {place(now.latitude, now.longitude)} {when}.",
        verdict="moving" if (now.speed or 0) >= STILL_KN else "stationary",
        method=METHOD,
        confidence="partial" if old or now.speed is None else "single",
        fields={
            "vessel": name or str(mmsi),
            "speed_knots": now.speed,
            "latitude": now.latitude,
            "longitude": now.longitude,
            "course_deg": now.course,
            "observed_at": now.seen.strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
        mmsi=mmsi,
        imo=(ship or {}).get("imo") or None,
        navigation_status=kapal.STATES.get(now.state, "not stated"),
        destination=(ship or {}).get("destination") or None,
        age_minutes=age,
        matches_claim=agrees,
        evidence=evidence,
        limitations=[
            *([f"The report is {age:,} minutes old; the ship may have moved since."] if old else []),
            "AIS is sent by the ship itself; its crew enters name, destination and status by hand.",
            "Source: Fintraffic / digitraffic.fi, licence CC BY 4.0.",
        ],
    )
