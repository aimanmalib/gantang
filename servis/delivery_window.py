"""Transit time of a parcel service as the carrier publishes it, for the route asked; with a ship date, the delivery dates after weekends and public holidays."""
import datetime as dt
import re
from dataclasses import replace

from teras import lalu, tarikh
from teras.balasan import missing, reply

VERSION = "1.2.0"
METHOD = ("The carrier and service level are found by their listed names. The transit range is the one the carrier publishes for that service, quoted "
          "with its address and the date it was read (config/servis.yaml); a route to a place the service names separately (Alaska, Hawaii) takes that "
          "range. With a ship date, days are counted after it as the carrier counts them (business days, or days without Sundays, or every day), "
          "skipping the country's public holidays (Nager.Date). A window the question itself states is used as stated: with the day shipped and the day delivered, "
          "the days between them are counted and compared with it.")
WHY_DISTINCT = "Quotes the carrier's own published range with its source and date, says whether it is guaranteed, and turns it into dates with public holidays."
EXAMPLE = "How long does UPS Ground take from Texas to Ohio?"


STATED = re.compile(
    r"(?<![\w.,$-])(?:(\d{1,2})\s*(?:-|–|to|and)\s*)?(\d{1,2})[\s-]+((?:business|working|calendar|week)[\s-]*)?days?\b(?!\s+(?:ago|late|later|early|after|before|since))",
    re.I)


def stated(question):
    """(fewest days or None, most days, whether only weekdays count) of the one delivery window the question gives, or None."""
    found = {(int(low) if low else None, int(high), bool(re.match(r"business|working|week", kind or "", re.I))) for low, high, kind in STATED.findall(question)}
    if len(found) != 1 or not re.search(r"\b(?:deliver\w*|transit|ship\w*|arriv\w*|window|estimate\w*)\b", question, re.I):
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
        if len(days) > 1 and days[1] >= days[0]:
            took = counted(days[0], days[1], weekdays)
            window |= {"delivered": days[1], "days_taken": took}
            text = (f"{'Yes' if took <= high else 'No'}, it took {took} {kind if took != 1 else kind[:-1]}, "
                    f"{'within' if took <= high else 'longer than'} the window of {span}; the last day was {window['latest'].isoformat()}.")
    return reply(text, value=high, unit=kind, method=METHOD, confidence="computed" if window else "partial",
                 fields={"carrier": ask.get("carrier") or None, "transit_days_max": high, "transit_days_min": low, "route": ask.get("route") or None, "is_estimate": True},
                 delivery_window=window or None, days_taken=window.get("days_taken"),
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


def of_carrier(text, ask, services):
    """The reply when only a carrier is named: the ranges of its services, or that none is held; None when no carrier is named."""
    names = sorted({entry["carrier"] for entry in services.values()})
    carrier = next((name for name in names if re.search(rf"\b{re.escape(name)}\b", text, re.I)), None)
    if carrier is None:
        if not ask.get("carrier"):
            return None
        given = ask.get("carrier")[:60]
        return reply(f"No published delivery window of {given} is held here, so none is given.", verdict="not_listed", method=METHOD, confidence="none",
                     fields={"carrier": given, "transit_days_max": None, "transit_days_min": None, "route": ask.get("route") or None, "is_estimate": None},
                     limitations=[f"Carriers whose own pages were read: {', '.join(names)}. A window stated in the question is counted for any carrier."])
    own = [entry for entry in services.values() if entry["carrier"] == carrier]
    low, high = min(entry["min"] for entry in own), max(entry["max"] for entry in own)
    each = "; ".join(f"{entry['label'].removeprefix(carrier).strip()} {entry['min']}" + (f" to {entry['max']}" if entry["max"] > entry["min"] else "") for entry in own)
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
    if not services and (whole := of_carrier(carrier_text, ask, rule["services"])):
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
    notes = [] if named else [f"No place of the route was recognised, so the range for {service['scope']} is given."]
    kind = service["day_kind"].split(" (")[0]
    span = f"{low} {kind.rstrip('s')}" if low == high == 1 else f"{low} {kind}" if low == high else f"{low} to {high} {kind}"
    where = f" ({ask.get('route')})" if ask.get("route") else ""
    text = f"{service['label']}{where} takes {span}" + ("" if service["guaranteed"] else ", as an estimate") + "."
    evidence = [{"source": service["carrier"], "url": service["url"], "retrieved_at": service["read"], "quote": service["quote"]}]
    window = {}
    shipped = tarikh.dates(route, client.now().date())
    if shipped:
        start = shipped[0][1]
        days, readings = await holidays_for(client, service["country"], {start.year, start.year + 1})
        skipped = set(rule["day_kinds"][service["day_kind"]])
        window = {"shipped": start, "earliest": add_days(start, low, days, skipped), "latest": add_days(start, high, days, skipped)}
        dates = (f"on {window['latest'].isoformat()}" if window["earliest"] == window["latest"]
                 else f"between {window['earliest'].isoformat()} and {window['latest'].isoformat()}")
        text += f" Shipped on {start.isoformat()}, it arrives {dates}."
        evidence += [reading.evidence() for reading in readings]
    return reply(text, value=high, unit=kind, method=METHOD, confidence="partial" if notes else "single",
                 fields={"carrier": service["label"], "transit_days_max": high, "transit_days_min": low, "route": ask.get("route") or (", ".join(
                     name for names in named.values() for name in names) or None), "is_estimate": not service["guaranteed"]},
                 service_key=key, delivery_window=window or None, evidence=evidence,
                 limitations=[*notes, f"Counted as the carrier counts them ({service['day_kind']}), from the day after the parcel is accepted; "
                              "cut-off times are not known here.",
                              "A published range is the carrier's own; weather and peak seasons can make a parcel later."])
