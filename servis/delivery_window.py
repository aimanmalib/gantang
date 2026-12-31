"""Transit time of a parcel service as the carrier publishes it, for the route asked; with a ship date, the delivery dates after weekends and public holidays."""
import datetime as dt
import re
from dataclasses import replace

from teras import arah, janjihantar, lalu, tandatangan, tarikh, zonkanada
from teras.balasan import missing, reply

VERSION = "1.2.2"
METHOD = ("The carrier and service level are found by their listed names. The transit range is the one the carrier publishes for that service, quoted "
          "with its address and the date it was read (config/servis.yaml); a route to a place the service names separately (Alaska, Hawaii) takes that "
          "range. With a ship date, days are counted after it as the carrier counts them (business days, or days without Sundays, or every day), "
          "skipping the country's public holidays (Nager.Date). A window the question itself states is used as stated: with the day shipped and the day delivered, "
          "the days between them are counted and compared with it.")
WHY_DISTINCT = "Quotes the carrier's own published range with its source and date, says whether it is guaranteed, and turns it into dates with public holidays."
EXAMPLE = "How long does FedEx Ground take from Texas to Ohio?"
WHEN = re.compile(r"\b(?:when|(?:what|which)\s+(?:is\s+the\s+)?(?:\w+\s+)?(?:date|day)|(?:earliest|latest|soonest))\b", re.I)
EARLIEST = re.compile(r"\b(?:earliest|soonest|at\s+(?:the\s+)?least|fastest|minimum|shortest)\b", re.I)
LATEST = re.compile(r"\bby\s+(?:when|what|which)\b|\b(?:latest|at\s+(?:the\s+)?most|maximum|longest)\b", re.I)
HOW_MANY = re.compile(r"\b(?:how\s+(?:many|long)|(?:longest|maximum|minimum|shortest))\b", re.I)
ARRIVED = re.compile(r"\b(?:arrived|came|(?:was|were|been)\s+delivered|delivered\s+on)\b", re.I)
DUE = re.compile(r"\b(?:by|before|until)\s+(?:\w+day,?\s+)?$", re.I)   # "arrive by 12 January": the day it must be there, not the day it left
NO_SERVICE = re.compile(r"(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|from|to|what|when|how)", re.I)
ZONES = {"local": "Local: origin and destination are the same town.",
         "regional": "Regional: origin and destination lie in the same region of Canada Post (Atlantic, Central or Western).",
         "national": "National: origin and destination lie in different regions of Canada Post (Atlantic, Central, Western)."}


STATED = re.compile(
    r"(?<![\w.,$-])(?:(\d{1,2})\s*(?:-|–|to|and)\s*)?(\d{1,2})[\s-]+((?:business|working|calendar|week)[\s-]*)?days?\b(?!\s+(?:ago|late|later|early|after|before|since))",
    re.I)


def stated(question):
    """(fewest days or None, most days, whether only weekdays count) of the one delivery window the question gives, or None."""
    found = {(int(low) if low else None, int(high), bool(re.match(r"business|working|week", kind or "", re.I))) for low, high, kind in STATED.findall(question)}
    if len(found) != 1 or not re.search(r"\b(?:deliver\w*|transit|ship\w*|arriv\w*|window|estimate\w*|collected|cut-?off)\b", question, re.I):
        return None
    low, high, weekdays = found.pop()
    return (low, high, weekdays) if (low or 0) <= high else None


def counted(start, end, weekdays):
    """The days after `start` up to and with `end`, Saturdays and Sundays left out when only weekdays count."""
    return sum(1 for n in range(1, (end - start).days + 1) if not weekdays or (start + dt.timedelta(days=n)).weekday() < 5)


def from_window(own, ask, today):
    """The reply for a question that states the window: how long the parcel took against it, or the days it is due."""
    low, high, weekdays = own
    who, kind = ask.get("carrier") or "The parcel", "business days" if weekdays else "days"
    span = f"{low} to {high} {kind}" if low and low != high else f"{high} {kind if high != 1 else kind[:-1]}"
    days = [day for _, day in tarikh.dates(ask.question, today)]
    window, text = {}, f"{who} takes {span} as the question states it; no published window of this service is held here."
    if days:
        skipped = {5, 6} if weekdays else set()
        window = {"shipped": days[0], "latest": add_days(days[0], high, set(), skipped)}
        if low:
            window["earliest"] = add_days(days[0], low, set(), skipped)
        text = f"Shipped on {days[0].isoformat()}, a parcel with a window of {span} is due by {window['latest'].isoformat()}."
        if both := janjihantar.read(ask.question, own, days):
            text, window = both
        elif len(days) > 1 and days[1] >= days[0]:
            took = counted(days[0], days[1], weekdays)
            window |= {"delivered": days[1], "days_taken": took}
            text = (f"{'Yes' if took <= high else 'No'}, it took {took} {kind if took != 1 else kind[:-1]}, "
                    f"{'within' if took <= high else 'longer than'} the window of {span}; the last day was {window['latest'].isoformat()}.")
    return reply(text, value=high, unit=kind, method=METHOD, confidence="computed" if window else "partial",
                 fields={"carrier": ask.get("carrier") or None, "transit_days_max": high, "transit_days_min": low, "route": ask.get("route") or None, "is_estimate": True},
                 signature_required=tandatangan.read(ask.question), delivery_window=window or None, days_taken=window.get("days_taken"),
                 limitations=["The window is taken as the question states it; it was not checked with the carrier.",
                              *(["Weekends are left out of the count; public holidays are not, because the country's calendar was not read."] if weekdays and window else [])])


def found_names(text, table):
    """[(key, entry)] of the table whose longest listed name appears in the text, best first."""
    hits = []
    for key, entry in table.items():
        for name in entry["names"]:
            if m := re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text, re.I):
                hits.append((-len(name), m.start(), key))
    return [(key, table[key]) for _, _, key in sorted(hits)]


def places(text, rule):
    """{region: [place names]} of every listed place the text names."""
    out = {}
    for region, names in rule["places"].items():
        for name in names:
            if re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text, re.I if len(name) > 2 else 0):
                out.setdefault(region, []).append(name)
    return out


def add_days(start, count, holidays, skipped):
    """The day `count` counted days after `start`: weekdays in `skipped` and public holidays are not counted."""
    day = start
    while count > 0:
        day += dt.timedelta(days=1)
        if day.weekday() not in skipped and day not in holidays:
            count -= 1
    return day


async def holidays_for(client, country, years):
    days, readings = set(), []
    for year in sorted(years):
        held = await client.fetch("nager", path=f"/{year}/{country}")
        days |= {dt.date.fromisoformat(row["date"]) for row in held.json() if row.get("global", True)}
        readings.append(held)
    return days, readings


def service_named(carrier, texts, rule):
    """The service level written right after the carrier's name ("FedEx SameDay"), or ""."""
    for text in texts:
        m = re.search(rf"(?i:\b{re.escape(carrier)})(?:['’]s)?\s+((?:[A-Z0-9][\w-]*(?:\s+|(?=\W|$))){{1,3}})", text)
        if m and not NO_SERVICE.match(m[1]) and not places(m[1], rule):
            return m[1].strip()
    return ""


def not_held(name, ask, held, verdict="not_listed"):
    return reply(f"No published delivery window of {name} is held here, so none is given. {held}", verdict=verdict, method=METHOD, confidence="none",
                 fields={"carrier": name, "transit_days_max": None, "transit_days_min": None, "route": ask.get("route") or None, "is_estimate": None},
                 limitations=["Only services whose own pages were read are answered; none is guessed. A window stated in the question is counted for any carrier."])


def dated(question, base, window, others):
    """The answer with a ship date: the date first when a date is asked, yes or no when the question names a day to hold against the window."""
    asked = arah.asked(question)
    start, low, high = (window[key].isoformat() for key in ("shipped", "earliest", "latest"))
    if others and arah.STARTS.match(asked):
        day = others[0].isoformat()
        if ARRIVED.search(question) and not re.match(r"\W*(?:will|would|can|could|should)\b", asked, re.I):
            lead = (f"Yes, {day} is within the published window, which ends on {high}" if day <= high else
                    f"No, {day} is later than the published window, which ended on {high}")
        else:
            lead = (f"Yes, it should arrive by {day}: the published window ends on {high}" if high <= day else
                    f"No, the earliest day is {low}, after {day}" if low > day else f"Not certain: the published window runs from {low} to {high}, and {day} lies inside it")
        return f"{lead}. {base} Shipped on {start}."
    dates = f"on {high}" if low == high else f"between {low} and {high}"
    if WHEN.search(asked):
        lead = f"The earliest day is {low}" if EARLIEST.search(asked) else f"It should arrive by {high}" if LATEST.search(asked) else f"It should arrive {dates}"
        return f"{lead}: {base[:-1]}, counted from the ship date {start}."
    return f"{base} Shipped on {start}, it arrives {dates}."


def of_carrier(text, ask, rule):
    """The reply when only a carrier is named: the ranges of its services, or that none is held; None when no carrier is named."""
    services = rule["services"]
    names = sorted({entry["carrier"] for entry in services.values()})
    carrier = next((name for name in names if re.search(rf"\b{re.escape(name)}\b", text, re.I)), None)
    if carrier is None:
        other = next((name for name in rule["other_carriers"] if re.search(rf"\b{re.escape(name)}\b", ask.question)), None)
        if other and not ask.get("carrier"):
            level = service_named(other, [ask.question], rule)
            return not_held(f"{other} {level}".strip(), ask, f"Carriers whose own pages were read: {', '.join(names)}.", "insufficient_input")
        if not ask.get("carrier"):
            return None
        given = ask.get("carrier")[:60]
        return reply(f"No published delivery window of {given} is held here, so none is given.", verdict="not_listed", method=METHOD, confidence="none",
                     fields={"carrier": given, "transit_days_max": None, "transit_days_min": None, "route": ask.get("route") or None, "is_estimate": None},
                     limitations=[f"Carriers whose own pages were read: {', '.join(names)}. A window stated in the question is counted for any carrier."])
    own = [entry for entry in services.values() if entry["carrier"] == carrier]
    low, high = min(entry["min"] for entry in own), max(entry["max"] for entry in own)
    each = "; ".join(f"{entry['label'].removeprefix(carrier).strip()} {entry['min']}" + (f" to {entry['max']}" if entry["max"] > entry["min"] else "") for entry in own)
    if level := service_named(carrier, [ask.get("carrier"), ask.question], rule):
        return not_held(f"{carrier} {level}", ask, f"Held for {carrier}, in days: {each}.")
    where = f" ({ask.get('route')})" if ask.get("route") else ""
    return reply(f"{carrier}{where} takes {low} to {high} days, depending on the service: {each}.", value=high, unit="days", method=METHOD, confidence="partial",
                 fields={"carrier": carrier, "transit_days_max": high, "transit_days_min": low, "route": ask.get("route") or None, "is_estimate": True},
                 evidence=[{"source": carrier, "url": url, "retrieved_at": own[0]["read"], "quote": quote} for url, quote in {e["url"]: e["quote"] for e in own}.items()],
                 limitations=["No service level was named, so the range over the services held here is given.",
                              "Days are counted as the carrier counts them for each service: business days for most."])


async def answer(ask, client):
    ask = replace(ask, question=lalu.plain_dates(ask.question))   # 12/01/2026
    rule = ask.options
    carrier_text = " ".join(part for part in (ask.get("carrier"), ask.question) if part)
    services, own = found_names(carrier_text, rule["services"]), stated(ask.question)
    if own and (not services or len(tarikh.dates(ask.question, client.now().date())) > 1):  # "takes 2 days?" about a listed service is a claim to hold against its page
        return from_window(own, ask, client.now().date())
    if not services and (whole := of_carrier(carrier_text, ask, rule)):
        return whole
    if not services:
        return missing([f"the carrier and service level (one of: {', '.join(entry['label'] for entry in rule['services'].values())})"], EXAMPLE, METHOD)
    key, service = services[0]
    route = " ".join(part for part in (ask.get("route"), ask.question) if part)
    named = places(route, rule)
    foreign = [name for region, names in named.items() if region not in (service["region"], *service.get("far", {}).get("regions", [])) for name in names]
    if foreign:
        return reply(f"{service['label']} is published for {service['scope']}; {', '.join(foreign)} is outside it. No transit time is given.", verdict="not_covered",
                     method=METHOD, confidence="single", fields={"carrier": service["label"], "transit_days_max": None, "transit_days_min": None,
                                                                  "route": ask.get("route") or None, "is_estimate": None},
                     evidence=[{"source": service["carrier"], "url": service["url"], "retrieved_at": service["read"], "quote": service["quote"]}],
                     limitations=["Only the published range of the service named is used; no other service is offered instead."])
    far = service.get("far")
    remote = far and any(region in named for region in far["regions"])
    low, high = (far["min"], far["max"]) if remote else (service["min"], service["max"])
    zones, zone = service.get("zones"), ""
    if zones:
        zone = zonkanada.zone(ask.get("route") or ask.question, rule["ca_regions"]) or zonkanada.zone(ask.question, rule["ca_regions"])
        low, high = zones.get(zone, (low, high))
    notes = [] if named else [f"No place of the route was recognised, so the range for {service['scope']} is given."]
    kind = service["day_kind"].split(" (")[0]
    span = f"{low} {kind.rstrip('s')}" if low == high == 1 else f"{low} {kind}" if low == high else f"{low} to {high} {kind}"
    where = f" ({ask.get('route')})" if ask.get("route") else ""
    text = f"{service['label']}{where} takes {span}" + ("" if service["guaranteed"] else ", as an estimate") + "."
    if zones:
        text = text[:-1] + (f", the {zone} standard for {service['scope']}." if zone else f": {zonkanada.spread(zones)}.")
        notes += [ZONES[zone]] if zone else ["The route does not show whether the parcel stays in one town (local), in one region (Atlantic, Central, Western) or "
                                             "crosses regions (national), so the whole range is given."]
    evidence = [{"source": service["carrier"], "url": service["url"], "retrieved_at": service["read"], "quote": service["quote"]}]
    window, asked = {}, arah.asked(ask.question)
    days_named = tarikh.dates(route, client.now().date())
    if len(days_named) == 1 and DUE.search(route[:days_named[0][0]]):
        notes.append(f"{days_named[0][1].isoformat()} is read as the day it must arrive; no ship date was given, so no date is worked out.")
        days_named = []
    if not days_named and HOW_MANY.search(asked) and low != high and (LATEST.search(asked) or EARLIEST.search(asked)):
        end = ("least", low) if EARLIEST.search(asked) else ("most", high)
        text = f"At {end[0]} {end[1]} {kind if end[1] != 1 else kind.rstrip('s')}: {text}"
    if days_named:
        start, *others = sorted(day for _, day in days_named)
        days, readings = await holidays_for(client, service["country"], {start.year, start.year + 1})
        skipped = set(rule["day_kinds"][service["day_kind"]])
        window = {"shipped": start, "earliest": add_days(start, low, days, skipped), "latest": add_days(start, high, days, skipped)}
        text = dated(ask.question, text, window, others)
        evidence += [reading.evidence() for reading in readings]
    return reply(text, value=high, unit=kind, method=METHOD, confidence="partial" if notes and not zone else "single",
                 fields={"carrier": service["label"], "transit_days_max": high, "transit_days_min": low, "route": ask.get("route") or (", ".join(
                     name for names in named.values() for name in names) or None), "is_estimate": not service["guaranteed"]},
                 service_key=key, delivery_window=window or None, evidence=evidence,
                 limitations=[*notes, f"Counted as the carrier counts them ({service['day_kind']}), from the day after the parcel is accepted; "
                              "cut-off times are not known here.",
                              "A published range is the carrier's own; weather and peak seasons can make a parcel later."])
