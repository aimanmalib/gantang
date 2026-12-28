"""Company profile from Wikidata: domain, employees with the date of the count, industry and headquarters. A field Wikidata does not hold stays empty."""

import re
from urllib.parse import urlparse

from teras import profil, syarikat
from teras.balasan import missing, reply
from teras.klien import SourceDown
from teras.wikidata import FACTS as ORGANISATION
from teras.wikidata import asked_of, body_of

VERSION = "1.0.3"
METHOD = (
    "The company is looked up in Wikidata by name (for a web domain, by the name in the domain, and the item must list that domain as its official "
    "website, P856). Only items that read as organisations (employees P1128, industry P452, headquarters P159 or website P856) are taken, and those that hold "
    "employees, industry or headquarters come before those with a website only (a product lists one too); an item whose label is the name asked comes first, "
    "then Wikidata's own order. employee_count is the statement of preferred rank, else the one with the latest "
    "'point in time' (P585), and that date is given. Nothing is estimated: a field Wikidata does not hold is left empty."
)
WHY_DISTINCT = "Gives the date of every employee count, proves a domain against the item's official website, and leaves unknown fields empty instead of guessing."
EXAMPLE = "How many employees does Stripe have?"


def host(url):
    name = (urlparse(url if "//" in url else f"https://{url}").hostname or "").lower()
    return name[4:] if name.startswith("www.") else name


async def around(client, places, rule):
    """{place: (its municipality or None, its country or None)} as item numbers; a city is its own municipality. Empty when it cannot be read: the place then stands alone."""
    try:
        held = await asked_of(client, action="wbgetentities", ids="|".join(places), props="claims") if places else None
        entities = body_of(held).get("entities", {}) if held else {}
    except SourceDown:
        return {}
    found = {}
    for place in places:
        claims = entities.get(place, {}).get("claims", {})
        kinds, inside, country = ([value(claim)["id"] for claim in best(claims.get(name, []))] for name in ("P31", "P131", "P17"))
        found[place] = (inside[0] if inside and kinds and not set(kinds) & set(rule["town_kinds"]) else None, country[0] if country else None)
    return found


def seat(places, near, labels):
    """"Vantaanlaakso, Vantaa, Finland"; a country that two places share is said once."""
    written = []
    for place in places:
        inside, country = near.get(place, (None, None))
        if name := ", ".join(dict.fromkeys(filter(None, (labels.get(place), labels.get(inside))))):
            written.append((name, labels.get(country)))
    if not any(country for _, country in written):
        return ", ".join(dict.fromkeys(name for name, _ in written)) or None
    if len({country for _, country in written}) == 1:
        return f"{' and '.join(dict.fromkeys(name for name, _ in written))}, {written[0][1]}"
    return " and ".join(f"{name}, {country}" if country else name for name, country in written)


def value(claim):
    return claim["mainsnak"].get("datavalue", {}).get("value")


def whole(held):
    """False for a count that is no whole number: "42.446" employees is 42,446 with a wrong separator, and it is not guessed at."""
    return not isinstance(held, dict) or "amount" not in held or float(held["amount"]).is_integer()


def best(claims):
    """Preferred rank first, then the latest point in time, undated last; deprecated statements never."""
    usable = [claim for claim in claims if claim.get("rank") != "deprecated" and value(claim) is not None and whole(value(claim))]

    def when(claim):
        found = next((item["datavalue"]["value"]["time"] for item in claim.get("qualifiers", {}).get("P585", []) if "datavalue" in item), "")
        return found[1:11] if found else ""

    return sorted(usable, key=lambda claim: (claim.get("rank") != "preferred", not when(claim), [-ord(c) for c in when(claim)]))


def year_of(claim):
    found = next((item["datavalue"]["value"] for item in claim.get("qualifiers", {}).get("P585", []) if "datavalue" in item), None)
    if not found:
        return None
    return found["time"][1:5] if found["precision"] <= 9 else found["time"][1:11].replace("-00", "")


def strength(item):
    """How many company facts an item holds (employees, industry, headquarters). A product or a service lists a website too, but rarely these."""
    return sum(bool(item.get("claims", {}).get(name)) for name in ORGANISATION[:3])


def chosen(order, entities, name, domain):
    """The item for the name or domain: items with company facts before those without (stable, so Wikidata's order decides ties)."""
    organisations = [entities[qid] for qid in order if qid in entities and any(entities[qid].get("claims", {}).get(p) for p in ORGANISATION)]
    organisations.sort(key=lambda item: not strength(item))
    if domain:
        return next(((item, "website") for item in organisations if any(host(value(c) or "") == domain for c in item["claims"].get("P856", []))), (None, None))
    key = syarikat.key(name)
    exact = [item for item in organisations if syarikat.key(item.get("labels", {}).get("en", {}).get("value", "")) == key and strength(item)]
    if exact:
        return exact[0], "name"
    return (organisations[0], "closest") if organisations else (None, None)


def also_named(found, item, name):
    """True when Wikidata found the item by another name it lists for it ("Infineon" of Infineon Technologies)."""
    row = next((row for row in body_of(found).get("search", []) if row["id"] == item["id"]), {}).get("match", {})
    return row.get("type") == "alias" and syarikat.key(row.get("text", "")) == syarikat.key(name)


def namesake(found, entities, item, name, how):
    """Another organisation that the name may well mean, or None: one that Wikidata puts before the item and whose label only adds to the name ("ABB Group" before a Czech
    "ABB"), or, when no label is the name itself, one of which more is known ("Koninklijke Philips" beside Philips Records)."""
    rows, key = body_of(found).get("search", []), syarikat.key(name) + " "
    before = next(at for at, row in enumerate(rows) if row["id"] == item["id"])
    for row in rows[:before] if how == "name" else rows[before + 1:]:
        other = entities.get(row["id"], {})
        names = (other.get("labels", {}).get("en", {}).get("value", ""), row.get("match", {}).get("text", ""))
        if strength(other) > (0 if how == "name" else strength(item)) and any(f"{syarikat.key(text)} ".startswith(key) for text in names):
            return other
    return None


async def search(client, name, rule):
    """(reading, [item number, ...]) in Wikidata's order."""
    found = await asked_of(client, action="wbsearchentities", search=name, language="en", type="item", format="json", limit=rule["candidates"])
    return found, [row["id"] for row in body_of(found).get("search", [])]


async def looked_up(client, names, domain, rule):
    """([(name, item or None, how it was matched)], [readings]): one search for each name, then the items of all of them at once."""
    held, orders, entities = [], [], {}
    for name in names:   # one after the other, as Wikidata asks
        found, order = await search(client, name, rule)
        held.append(found)
        orders.append(order)
    if wanted := dict.fromkeys(qid for order in orders for qid in order):
        detail = await asked_of(client, action="wbgetentities", ids="|".join(wanted), props="labels|claims", languages="en")
        entities = body_of(detail).get("entities", {})
    rows = []
    for name, found, order in zip(names, held, orders, strict=True):
        item, how = chosen(order, entities, name, domain)
        how = "alias" if how == "closest" and also_named(found, item, name) else how
        rows.append((name, item, how))
        if how in ("name", "closest") and len(names) == 1 and (other := namesake(found, entities, item, name, how)):
            rows.append((name, other, "namesake"))
    return rows, [*held, *([detail] if wanted else [])]


def facts(item, domain, labels, near, rule):
    """What the item holds, as the fields of the reply and the counts by year."""
    claims = item.get("claims", {})
    staff = best(claims.get("P1128", []))
    sites = [host(value(claim)) for claim in best(claims.get("P856", []))]
    trades = [value(claim)["id"] for claim in best(claims.get("P452", []))[: rule["max_industries"]]]
    counts = [(int(float(value(claim)["amount"])), year_of(claim)) for claim in staff]
    return {"company": item.get("labels", {}).get("en", {}).get("value", item["id"]), "domain": domain or (sites[0] if sites else None),
            "industry": ", ".join(dict.fromkeys(filter(None, (labels.get(qid) for qid in trades)))) or None,
            "headquarters": seat([value(claim)["id"] for claim in best(claims.get("P159", []))[:2]], near, labels), "counts": counts}


async def answer(ask, client):
    rule, question = ask.options, ask.question
    names, domain = profil.subjects(ask, rule)
    if not names or not re.search(r"\w", names[0]):
        return missing(["the company name or web domain"], EXAMPLE, METHOD)
    other, nothing_else = profil.outside(question, rule, domain)
    beyond = ""
    if nothing_else:
        beyond = f"Cannot be told here: this service gives employees, industry, headquarters and website only{', not ' + ' or '.join(other) if other else ''}."
    limits = ["Wikidata is edited by volunteers; a count is as recent as its date.", "Employee counts are company-wide, not for one office or country."]
    empty = {"company": None, "domain": domain, "employee_count": None, "industry": None, "headquarters": None}
    names, unread = names[: rule["max_companies"]], names[rule["max_companies"]:]
    try:
        rows, held = await looked_up(client, names, domain, rule)
        if not rows[0][1] and len(names) == 1 and not domain and len(parts := profil.halves(names[0])) > 1:   # "Nokia and Ericsson" is no company
            names = parts
            rows, more = await looked_up(client, names, None, rule)
            held += more
        items = [item for _, item, _ in rows if item]
        places = [value(claim)["id"] for item in items for claim in best(item.get("claims", {}).get("P159", []))[:2]]
        trades = [value(claim)["id"] for item in items for claim in best(item.get("claims", {}).get("P452", []))[: rule["max_industries"]]]
        near = await around(client, places, rule) if profil.SEAT.search(question) else {}   # one request more, so only when it is asked
        labels = {}
        if (places or trades) and (len(names) == 1 or profil.SEAT.search(question) or profil.TRADE.search(question)):
            wanted = dict.fromkeys([*places, *trades, *(part for pair in near.values() for part in pair if part)])
            words = await asked_of(client, action="wbgetentities", ids="|".join(wanted), props="labels", languages="en")
            held.append(words)
            labels = {qid: row.get("labels", {}).get("en", {}).get("value") for qid, row in body_of(words).get("entities", {}).items()}
    except SourceDown:
        if not beyond:
            raise
        return reply(beyond, verdict="not_covered", method=METHOD, confidence="partial", fields=empty, limitations=limits)
    evidence = [reading.evidence() for reading in held]
    absent = [name for name, item, _ in rows if not item]
    if absent:
        why = f"no organisation in Wikidata lists {domain} as its official website" if domain else f"no organisation named {' or '.join(absent)} was found in Wikidata"
    if not items:
        return reply(f"{beyond} Not found: {why}. Every field is left empty.".lstrip(), verdict="not_covered" if beyond else "not_found", method=METHOD,
                     confidence="partial" if beyond else "single", fields=empty, evidence=evidence, limitations=limits)
    years, newest = profil.years(question, client.now().date())
    found = [facts(item, domain, labels, near, rule) for item in items]
    lead, lacks = found[0], False
    twins = rows[-1][2] == "namesake"
    if twins:
        told = [profil.one_company(row, question, years, newest)[0] for row in found]
        text, lacks = f"Two organisations fit the name {names[0]}. {'. '.join(told)}", True
    elif len(found) > 1:
        text, lead, lacks = profil.set_beside(found, question, years, newest)
    else:
        text, lacks = profil.one_company(lead, question, years, newest)
    spot = profil.place(question, [*names, *(row["company"] for row in found)])
    if spot and any(row["counts"] for row in found):
        text = f"Cannot tell for {spot} alone: Wikidata counts the whole company. {text.removeprefix('Yes. ').removeprefix('No. ')}"
    if absent:
        text = f"Not found: {why}. {text}"
    if unread:
        text = f"Not looked up: {', '.join(unread)} (at most {rule['max_companies']} companies a question). {text}"
    text = f"{beyond} {text}, by Wikidata ({', '.join(item['id'] for item in items)}).".lstrip()
    loose = [name for name, item, how in rows if how == "closest"]
    if domain:
        text += f" Matched because Wikidata lists {domain} as its official website."
    if also := [f"{name} is another name of {item['labels']['en']['value']}" for name, item, how in rows if how == "alias"]:
        text += f" In Wikidata {' and '.join(also)}."
    if loose:
        text += f" No item is labelled exactly {' or '.join(loose)}; this is Wikidata's closest organisation."
    if other:
        limits = [f"Asked for but not given by this service: {', '.join(other)}.", *limits]
        text += "" if beyond else f" Not given here: {', '.join(other)}."
    count = profil.staff_of(lead, years, newest)[1]
    gap = bool(beyond or lacks or spot or absent or unread)
    details = {"companies": [{"company": row["company"], "wikidata_id": item["id"], "employee_count": (held := profil.staff_of(row, years, newest)[1]) and held[0],
                              "employee_count_date": held and held[1]} for row, item in zip(found, items, strict=True)]} if len(found) > 1 else {}
    return reply(
        text,
        verdict="not_covered" if beyond else "partly_told" if gap else "closest_match" if loose else "found",
        method=METHOD,
        confidence="partial" if gap or loose or other else "single",
        fields={"company": lead["company"], "domain": lead["domain"], "employee_count": count[0] if count else None, "industry": lead["industry"],
                "headquarters": lead["headquarters"]},
        employee_count_date=count[1] if count else None,
        wikidata_id=items[found.index(lead)]["id"],
        asked=domain or ", ".join(names),
        evidence=evidence,
        limitations=limits,
        **details,
    )
