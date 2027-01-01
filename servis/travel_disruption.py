"""Disruption now at US airports (FAA) and on London's rail lines (TfL). The status of one flight is not published by either, and that is said."""
import asyncio
import datetime as dt
import re

from teras import hakterbang, hentibumi, jadualterbang, lalu, laporanlapangan, perjalanan
from teras.arah import led
from teras.balasan import missing, reply

VERSION = "1.4.0"
METHOD = ("Airports: the FAA's National Airspace System status, which lists ground stops, ground delay programs, arrival and departure delays of 15 minutes "
          "or more and closures; an airport it does not list has none of these. London lines: TfL's line status; anything other than good service is a "
          "disruption, and the most severe status is given first. disrupted = at least one of the airports or lines asked has one. A closure notice "
          "that concerns only some aircraft (private or military) is not counted. delay_minutes = the average the FAA gives, else the longest departure delay. A turnaround, "
          "updates or a log of notices given in the question are worked out from its own times.")
WHY_DISTINCT = "Reads the ground stops, delay programs and line statuses the operators themselves publish, and says so when a flight number cannot be checked."
EXAMPLE = "Are there delays at JFK airport right now? (or: Is the Victoria line running normally?)"
ROUTE = re.compile(r"\b([A-Z]{3})\s?[-–/>]+\s?([A-Z]{3})\b")
ALL_AIRPORTS = re.compile(r"\b(?:any|which|what|all|us|u\.s\.|american|busiest)\b[^.?!]{0,40}\bairports\b|"
                          r"\bairports\b[^.?!]{0,40}\b(?:us|u\.s\.|america|country|nationwide)\b", re.I)
LATER = re.compile(r"\b(?:tomorrow|tonight|next (?:week|month|\w+day)|this weekend|on (?:mon|tues|wednes|thurs|fri|satur|sun)day)\b", re.I)


def joined(parts):
    return " and ".join([", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts)


def from_case(ask, told):
    """The reply for a flight whose times stand in the question (teras/jadualterbang.py)."""
    return reply(told.text, verdict="unknown" if told.disrupted is None else "disrupted" if told.disrupted else "normal", method=METHOD,
                 confidence="unplaced" if told.disrupted is None else "computed",
                 fields={"route_or_flight": ask.get("route_or_flight") or perjalanan.flight_in(ask.question), "disrupted": told.disrupted,
                         "status": "worked out from the question", "delay_minutes": told.minutes, "reason": told.reason}, **told.more,
                 limitations=["Worked out from the times in the question; no live status was read."])


async def answer(ask, client):
    if told := jadualterbang.read(ask.question) or hentibumi.read(ask.question, ask.get("route_or_flight")) or laporanlapangan.read(ask.question):
        return from_case(ask, told)
    if claim := hakterbang.read(ask.question):
        return reply(claim.text, verdict="compensation_owed" if claim.owed else "no_compensation", method=METHOD, confidence="computed",
                     fields={"route_or_flight": ask.get("route_or_flight") or None, "disrupted": True, "status": "worked out from the "
                         r"question", "delay_minutes": None, "reason": None},
                     compensation_owed=claim.owed, limitations=["Worked out from the facts in the question and Regulation (EC) 261/2004; no live status was read.",
                                                                "The airline has to prove an extraordinary circumstance; a court can see it differently."])
    if hakterbang.concerns(ask.question):
        return missing(["one deciding fact of the claim (the delay at arrival or the days of notice, and one cause such as weather, a strike, a technical fault or crew)"],
                       "EU261: my flight arrived 4 hours late because of a technical fault. Is compensation owed?", METHOD)
    asked_text = ". ".join(part for part in (ask.get("route_or_flight"), ask.question) if part)
    asked_text = ROUTE.sub(r"\1 to \2", asked_text)   # "JFK-LAX"
    codes, lines, networks = perjalanan.airports_in(asked_text), perjalanan.lines_in(asked_text), perjalanan.networks_in(asked_text)
    everywhere = not (codes or lines or networks) and bool(ALL_AIRPORTS.search(asked_text))
    flight = perjalanan.flight_in(asked_text)
    unknown = perjalanan.unknown_codes(asked_text, codes)
    if not (codes or lines or networks or flight or unknown or everywhere):
        if not (place := ask.get("route_or_flight")[:80]):
            return missing(["the route, airport (US) or London line"], EXAMPLE, METHOD)
        return reply(f"No status is read here for {place}: only US airports (FAA) and London lines (TfL) are covered.", verdict="not_available", method=METHOD,
                     confidence="none", fields=dict.fromkeys(("disrupted", "status", "delay_minutes", "reason")) | {"route_or_flight": place},
                     limitations=["Other airports, railways and airlines publish their own status; none of it is used here."])
    if not (codes or lines or networks or unknown or everywhere):
        return reply(f"The status of flight {flight} cannot be checked here: neither the FAA nor TfL publishes single flights. Ask about its airports instead.",
                     verdict="not_available", method=METHOD, confidence="none", fields=dict.fromkeys(("disrupted", "status", "delay_minutes", "reason"))
                     | {"route_or_flight": flight}, limitations=["Airlines and airports publish the status of a flight; no open record of it is used here."])
    air, rail = await asyncio.gather(perjalanan.faa(client) if codes or unknown or everywhere else asyncio.sleep(0),
                                     perjalanan.tfl(client) if lines or networks else asyncio.sleep(0))
    seen = air[0] if air else {}
    codes += [code for code in unknown if code in seen]
    if not (codes or lines or networks or everywhere):
        return missing([f"an airport the FAA reports on or a London line ({', '.join(unknown)} is not one this service knows)"], EXAMPLE, METHOD)
    places = [perjalanan.airport(code, seen.get(code, [])) for code in codes]
    if everywhere and not places:
        places = [place for place in (perjalanan.airport(code, events) for code, events in seen.items()) if place.disrupted]
        places = places or [perjalanan.Place("any US airport", "US airports", False, "no delays reported", "")]
    if rail:
        held = rail[0]
        wanted = lines or [line for line, row in held.items() if row["mode"] in networks]
        places += [perjalanan.line(line, held.get(line)) for line in wanted]
    known = [place for place in places if place.disrupted is not None]
    bad = [place for place in known if place.disrupted]
    if not known:
        return reply(f"No status is published now for {joined([place.name for place in places])}.", verdict="unknown", method=METHOD, confidence="none",
                     fields=dict.fromkeys(("disrupted", "status", "delay_minutes", "reason")) | {"route_or_flight": joined([place.name for place in places])},
                     evidence=[rail[1]] if rail else [], limitations=["TfL lists no status for it at the moment."])
    if len(bad) > 4:
        counted = f"{len(bad)} of {len(known)} lines" if rail else f"{len(bad)} US airports"
        text = f"Yes, {counted} are disrupted: " + "; ".join(f"{place.short} ({place.status})" for place in bad) + "."
    elif bad:
        text = "Yes, " + "; ".join(place.sentence for place in bad) + "."
        good = [f"the {place.name}" if place.line else place.name for place in known if not place.disrupted]
        text += f" No disruption is reported for {joined(good)}." if good and len(good) < 5 else ""
    elif len(known) > 4:
        text = f"No, all {len(known)} lines have a good service or are closed for the night."
    else:
        clear = [place.name for place in known if not place.line]
        said = [f"the FAA reports no ground stop, delay or closure at {' or '.join(clear)}"] if clear else []
        text = "No, " + "; ".join(said + [place.sentence for place in known if place.line]) + "."
    later, gone = bool(LATER.search(asked_text)), lalu.asked(ask.question, client.now()) is not None
    text = f"Now: {text[0].lower() + text[1:]} No record of a past day is read here." if gone else text
    delays = [place.minutes for place in bad if place.minutes is not None]
    notes = [f"Flight {flight} itself was not checked: neither source publishes single flights."] if flight else []
    notes += ["This is the status now, not a forecast for a later day."] if later else []
    notes += [f"{', '.join(code for code in unknown if code not in seen)} is not an airport this service knows."] if set(unknown) - set(seen) else []
    notes += [note for place in places for note in place.notes]
    doubt = bool(flight or later or gone or set(unknown) - set(seen)) or len(known) < len(places)
    return reply(led(ask.question, text), verdict="disrupted" if bad else "normal", method=METHOD, confidence="partial" if doubt else "single",
                 fields={"route_or_flight": joined([place.name for place in places]) if len(places) < 5 else ", ".join(networks) or "US airports", "disrupted": bool(bad),
                         "status": "; ".join(dict.fromkeys(place.status for place in (bad or known)[:4])), "delay_minutes": max(delays) if delays else None,
                         "reason": "; ".join(place.reason for place in bad[:4] if place.reason) or None},
                 places=[{"name": place.name, "disrupted": place.disrupted, "status": place.status} for place in places],
                 as_of=dt.datetime.fromisoformat((air or rail)[1]["retrieved_at"].replace("Z", "+00:00")).isoformat(),
                 evidence=[reading[1] for reading in (air, rail) if reading],
                 limitations=[*notes, *(["The FAA lists delays of 15 minutes or more; a shorter one, or one flight's own delay, does not show."] if air else []),
                              *(["Powered by TfL Open Data."] if rail else [])])
