"""Company profile from Wikidata: domain, employees with the date of the count, industry and headquarters. A field Wikidata does not hold stays empty."""

import re
from urllib.parse import urlparse

from teras import syarikat
from teras.balasan import missing, reply
from teras.klien import SourceDown

VERSION = "1.0.1"
METHOD = (
    "The company is looked up in Wikidata by name (for a web domain, by the name in the domain, and the item must list that domain as its official "
    "website, P856). Only items that read as organisations (employees P1128, industry P452, headquarters P159 or website P856) are taken, and those that hold "
    "employees, industry or headquarters come before those with a website only (a product lists one too); an item whose label is the name asked comes first, "
    "then Wikidata's own order. employee_count is the statement of preferred rank, else the one with the latest "
    "'point in time' (P585), and that date is given. Nothing is estimated: a field Wikidata does not hold is left empty."
)
WHY_DISTINCT = "Gives the date of every employee count, proves a domain against the item's official website, and leaves unknown fields empty instead of guessing."
EXAMPLE = "How many employees does Stripe have?"
DOMAIN = re.compile(r"(?<![\w@.-])(?:https?://)?(?:www\.)?((?:[a-z0-9-]+\.)+[a-z]{2,})(?:/\S*)?", re.I)
ORGANISATION = ("P1128", "P452", "P159", "P856")


def host(url):
    name = (urlparse(url if "//" in url else f"https://{url}").hostname or "").lower()
    return name[4:] if name.startswith("www.") else name


def subject(ask, rule):
    """(text to search, domain or None)."""
    text = ask.get("company") or ask.question
    domain = DOMAIN.search(text)
    if domain and "." in domain[1] and not domain[1][0].isdigit():
        return domain[1].lower().split(".")[-2], domain[1].lower().removeprefix("www.")
    words = [word for word in re.findall(r"[\w&'.-]+", text) if word.lower().strip("?.,'") not in rule["not_names"]]
    if ask.get("company"):
        return ask.get("company").strip(), None
    caps = re.findall(r"(?:[A-Z0-9][\w&'.-]*)(?:\s+(?:[A-Z0-9&][\w&'.-]*|of|and|de|&))*", " ".join(words))
    if not caps:  # a question names a company with a capital letter; "does it have" names none
        return "", None
    picked = max(caps, key=len)
    return re.sub(r"(?:'s|’s)$", "", picked.strip(" ?.,")).strip(), None


def body_of(reading):
    """Wikidata answers a refused or lagging request with HTTP 200 and an "error" member: that is a source that did not answer, not an empty result."""
    body = reading.json()
    if not isinstance(body, dict) or "error" in body:
        raise SourceDown("Wikidata refused the request")
    return body


def value(claim):
    return claim["mainsnak"].get("datavalue", {}).get("value")


def best(claims):
    """Preferred rank first, then the latest point in time, undated last; deprecated statements never."""
    usable = [claim for claim in claims if claim.get("rank") != "deprecated" and value(claim) is not None]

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


async def answer(ask, client):
    rule = ask.options
    name, domain = subject(ask, rule)
    if not name or not re.search(r"\w", name):
        return missing(["the company name or web domain"], EXAMPLE, METHOD)
    found = await client.fetch(
        "wikidata", params={"action": "wbsearchentities", "search": name, "language": "en", "type": "item", "format": "json", "limit": rule["candidates"]}
    )
    order = [row["id"] for row in body_of(found).get("search", [])]
    held = [found]
    entities = {}
    if order:
        detail = await client.fetch("wikidata", params={"action": "wbgetentities", "ids": "|".join(order), "props": "labels|claims", "languages": "en", "format": "json"})
        held.append(detail)
        entities = body_of(detail).get("entities", {})
    item, how = chosen(order, entities, name, domain)
    asked = domain or name
    limits = ["Wikidata is edited by volunteers; a count is as recent as its date.", "Employee counts are company-wide, not for one office or country."]
    if not item:
        why = f"no organisation in Wikidata lists {domain} as its official website" if domain else f"no organisation named {name} was found in Wikidata"
        return reply(
            f"Not found: {why}. Every field is left empty.",
            verdict="not_found",
            method=METHOD,
            confidence="single",
            fields={"company": None, "domain": domain, "employee_count": None, "industry": None, "headquarters": None},
            evidence=[reading.evidence() for reading in held],
            limitations=limits,
        )
    claims = item.get("claims", {})
    staff = best(claims.get("P1128", []))
    places = [value(claim)["id"] for claim in best(claims.get("P159", []))[:2]]
    trades = [value(claim)["id"] for claim in best(claims.get("P452", []))[: rule["max_industries"]]]
    labels = {}
    if places or trades:
        named = await client.fetch(
            "wikidata", params={"action": "wbgetentities", "ids": "|".join(dict.fromkeys(places + trades)), "props": "labels", "languages": "en", "format": "json"}
        )
        held.append(named)
        labels = {qid: row.get("labels", {}).get("en", {}).get("value") for qid, row in body_of(named).get("entities", {}).items()}
    label = item.get("labels", {}).get("en", {}).get("value", item["id"])
    sites = [host(value(claim)) for claim in best(claims.get("P856", []))]
    site = domain if domain else (sites[0] if sites else None)
    count = int(float(value(staff[0])["amount"])) if staff else None
    year = year_of(staff[0]) if staff else None
    industry = ", ".join(dict.fromkeys(filter(None, (labels.get(qid) for qid in trades)))) or None
    headquarters = ", ".join(dict.fromkeys(filter(None, (labels.get(qid) for qid in places)))) or None
    parts = [
        f"{label}{' (' + site + ')' if site else ''}: "
        + (f"{count:,} employees{' in ' + year if year else ' (no date given)'}" if count is not None else "no employee count in Wikidata")
    ]
    parts += [f"industry {industry}" if industry else "no industry listed", f"headquarters {headquarters}" if headquarters else "no headquarters listed"]
    note = {
        "website": f" Matched because Wikidata lists {domain} as its official website.",
        "name": "",
        "closest": f" No item is labelled exactly {name}; this is Wikidata's closest organisation.",
    }[how]
    other = re.findall("|".join(rule["not_given"]), ask.question or "", re.I)
    if other:
        limits = [f"Asked for but not given by this service: {', '.join(dict.fromkeys(word.lower() for word in other))}.", *limits]
    return reply(
        "; ".join(parts) + f", by Wikidata ({item['id']})." + note,
        verdict="found" if how != "closest" else "closest_match",
        method=METHOD,
        confidence="single" if how != "closest" and not other else "partial",
        fields={"company": label, "domain": site, "employee_count": count, "industry": industry, "headquarters": headquarters},
        employee_count_date=year,
        wikidata_id=item["id"],
        asked=asked,
        evidence=[reading.evidence() for reading in held],
        limitations=limits,
    )
