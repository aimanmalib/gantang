"""Company profile from Wikidata: domain, employees with the date of the count, industry and headquarters. A field Wikidata does not hold stays empty."""

import re
from urllib.parse import urlparse

from teras import sebutan, syarikat
from teras.balasan import missing, reply
from teras.klien import SourceDown

VERSION = "1.0.2"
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
RUN = re.compile(r"(?<![\w'’.-])[A-Z0-9][\w&'’.-]*(?:\s(?:(?:of|and|de|the|&)\s){0,2}[A-Z0-9][\w&'’.-]*)*")
MORE = re.compile(r"\b(more than|over|above|at least|at most|fewer than|less than|under|below)\s+"
                  r"(\d[\d,]*(?:\.\d+)?)\s?(k|thousand|million)?\s+(?:employees|people|staff|workers)\b", re.I)
IN_YEAR = re.compile(r"\b(?:in|during|at the end of|as of)\s+(?:[A-Z][a-z]+\s+)?((?:19|20)\d\d)\b")
STAFF = re.compile(r"\b(?:employ\w*|staff|headcount|people|workers|workforce|how (?:big|large)|size)\b", re.I)
IN_PLACE = re.compile(r"\b(?:in|within)\s+(?:the\s+)?([A-Z][A-Za-z]+(?:\s[A-Z][a-z]+){0,2})")
SEAT = re.compile(r"\b(?:headquarter\w*|head office|based|where|city|country)\b", re.I)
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
    if ask.get("company"):
        return ask.get("company").strip(), None
    dropped, names = set(rule["not_names"]) - {"of", "and"}, []
    text = sebutan.without_adjectives(text)
    for run in RUN.finditer(text):   # a comma or a word in small letters ends a name: "Acme Group, the Swiss maker" is Acme Group
        part, placed = [], bool(re.search(r"\b(?:in|from)\s+$", text[: run.start()]))
        for word in [*run.group().split(), ""]:
            if word and word.lower().strip("?.,'’") not in dropped:
                part.append(word)
                continue
            name = re.sub(r"(?:'s|’s)$", "", " ".join(part).strip(" ?.,")).strip()
            if name and name.lower() not in sebutan.countries():
                names.append((not placed, len(name), name))
            part = []
    if not names:  # a question names a company with a capital letter; "does it have" names none
        return "", None
    return max(names, key=lambda row: row[:2])[2], None


async def asked_of(client, **params):
    return await client.fetch("wikidata", params=params | {"format": "json"})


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


def compared(question, count):
    """"Yes. " or "No. " for "does it have more than 100,000 employees?", else nothing."""
    found = MORE.search(question)
    if not found or count is None:
        return ""
    limit = float(found[2].replace(",", "")) * {"k": 1e3, "thousand": 1e3, "million": 1e6}.get((found[3] or "").lower(), 1)
    word = found[1].lower()
    held = count >= limit if word == "at least" else count <= limit if word == "at most" else count > limit if word in ("more than", "over", "above") else count < limit
    return "Yes. " if held else "No. "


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
    found = await asked_of(client, action="wbsearchentities", search=name, language="en", type="item", format="json", limit=rule["candidates"])
    order = [row["id"] for row in body_of(found).get("search", [])]
    held = [found]
    entities = {}
    if order:
        detail = await asked_of(client, action="wbgetentities", ids="|".join(order), props="labels|claims", languages="en")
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
    labels, near = {}, await around(client, places, rule) if SEAT.search(ask.question) else {}   # one request more, so only when it is asked
    if places or trades:
        wanted = dict.fromkeys([*places, *trades, *(part for pair in near.values() for part in pair if part)])
        named = await asked_of(client, action="wbgetentities", ids="|".join(wanted), props="labels", languages="en")
        held.append(named)
        labels = {qid: row.get("labels", {}).get("en", {}).get("value") for qid, row in body_of(named).get("entities", {}).items()}
    label = item.get("labels", {}).get("en", {}).get("value", item["id"])
    sites = [host(value(claim)) for claim in best(claims.get("P856", []))]
    site = domain if domain else (sites[0] if sites else None)
    year_asked = next((found[1] for found in IN_YEAR.finditer(ask.question) if STAFF.search(ask.question)), None)
    of_year = [claim for claim in staff if (year_of(claim) or "").startswith(year_asked)] if year_asked else []
    staff = of_year or staff
    count = int(float(value(staff[0])["amount"])) if staff else None
    year = year_of(staff[0]) if staff else None
    industry = ", ".join(dict.fromkeys(filter(None, (labels.get(qid) for qid in trades)))) or None
    headquarters = seat(places, near, labels)
    partial = bool(year_asked and not of_year)
    lead = f"{label}{' (' + site + ')' if site else ''}: "
    if partial:
        lead = f"Cannot tell for {year_asked}: Wikidata holds no count of that year. {lead}"
    parts = [
        (f"{count:,} employees{' in ' + year if year else ' (no date given)'}" if count is not None else "no employee count in Wikidata")
    ]
    parts += [f"industry {industry}" if industry else "no industry listed", f"headquarters {headquarters}" if headquarters else "no headquarters listed"]
    if not STAFF.search(ask.question):   # the asked facts stand first, in the order of the question
        said = [None, re.search(r"\b(?:industry|sector)\b", ask.question, re.I), SEAT.search(ask.question)]
        if any(said):
            parts = [part for _, _, part in sorted((not found, found.start() if found else 0, part) for found, part in zip(said, parts, strict=True))]
    elif abroad := next((found[1] for found in IN_PLACE.finditer(ask.question) if found[1].lower() in sebutan.countries()), None):
        lead, partial = f"Cannot tell for {abroad} alone: Wikidata counts the whole company. {lead}", True
    lead = compared(ask.question, count) + lead if not partial else lead
    note = {
        "website": f" Matched because Wikidata lists {domain} as its official website.",
        "name": "",
        "closest": f" No item is labelled exactly {name}; this is Wikidata's closest organisation.",
    }[how]
    other = re.findall("|".join(rule["not_given"]), ask.question or "", re.I)
    if other:
        limits = [f"Asked for but not given by this service: {', '.join(dict.fromkeys(word.lower() for word in other))}.", *limits]
    return reply(
        lead + "; ".join(parts) + f", by Wikidata ({item['id']})." + note,
        verdict="found" if how != "closest" else "closest_match",
        method=METHOD,
        confidence="single" if how != "closest" and not other and not partial else "partial",
        fields={"company": label, "domain": site, "employee_count": count, "industry": industry, "headquarters": headquarters},
        employee_count_date=year,
        wikidata_id=item["id"],
        asked=asked,
        evidence=[reading.evidence() for reading in held],
        limitations=limits,
    )
