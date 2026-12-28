"""Wikidata by two roads. Its API lets a client without contact details ask ten times a minute; when it refuses, the same facts are read from Wikidata's own
query service, which counts processing time, and are put into the shape of the API's reply."""
import json
from dataclasses import replace

from teras import syarikat
from teras.klien import SourceDown

FACTS = ("P1128", "P452", "P159", "P856")   # employees, industry, headquarters, website
AROUND = ("P31", "P131", "P17")   # kind, municipality, country of a place
ENTITY = "http://www.wikidata.org/entity/"


def body_of(reading):
    """Wikidata answers a refused or lagging request with HTTP 200 and an "error" member: that is a source that did not answer, not an empty result."""
    body = reading.json()
    if not isinstance(body, dict) or "error" in body:
        raise SourceDown("Wikidata refused the request")
    return body


async def asked_of(client, **params):
    try:
        reading = await client.fetch("wikidata", params=params | {"format": "json"})
        body_of(reading)
        return reading
    except SourceDown:
        if params["action"] == "wbsearchentities":
            return await _searched(client, params["search"], int(params["limit"]))
        wanted = params["props"].split("|")
        return await _entities(client, params["ids"].split("|"), "labels" in wanted, (() if "claims" not in wanted else FACTS if "labels" in wanted else AROUND))


async def _rows(client, query):
    reading = await client.fetch("wikidata-query", params={"format": "json", "query": " ".join(query.split())})
    try:
        return reading, [{key: held["value"] for key, held in row.items()} for row in body_of(reading)["results"]["bindings"]]
    except (KeyError, TypeError, AttributeError):
        raise SourceDown("Wikidata's query service sent another shape") from None


def _as_api(reading, body):
    return replace(reading, body=json.dumps(body).encode())


async def _searched(client, name, limit):
    """The items for a name in Wikidata's order, with the other name that matched it."""
    reading, rows = await _rows(client, f"""SELECT ?item ?at ?label ?other WHERE {{
      SERVICE wikibase:mwapi {{ bd:serviceParam wikibase:api "EntitySearch"; wikibase:endpoint "www.wikidata.org"; mwapi:search {json.dumps(name, ensure_ascii=False)};
        mwapi:language "en"; mwapi:limit "{limit}". ?item wikibase:apiOutputItem mwapi:item. ?at wikibase:apiOrdinal true. }}
      OPTIONAL {{ ?item rdfs:label ?label. FILTER(LANG(?label) = "en") }}
      OPTIONAL {{ ?item skos:altLabel ?other. FILTER(LANG(?other) = "en") }} }}""")
    found, key = {}, syarikat.key(name)
    for row in sorted(rows, key=lambda row: int(row["at"])):
        held = found.setdefault(row["item"].removeprefix(ENTITY), {"type": "label", "text": row.get("label", "")})
        if syarikat.key(held["text"]) != key and syarikat.key(row.get("other", "")) == key:
            held |= {"type": "alias", "text": row["other"]}
    return _as_api(reading, {"search": [{"id": item, "match": match} for item, match in list(found.items())[:limit]]})


def _claim(row):
    """One statement as the API writes it."""
    held, name = row["value"], row["prop"].rsplit("/", 1)[-1]
    value = {"amount": held} if name == "P1128" else held if name == "P856" else {"id": held.removeprefix(ENTITY)}
    claim = {"mainsnak": {"datavalue": {"value": value}}, "rank": row["rank"].rsplit("#", 1)[-1].removesuffix("Rank").lower()}
    if row.get("time"):
        claim["qualifiers"] = {"P585": [{"datavalue": {"value": {"time": f"+{row['time']}", "precision": int(row["precision"])}}}]}
    return name, claim


async def _entities(client, items, labels, names):
    chosen = " ".join(f"wd:{item}" for item in items)
    said = '{ ?item rdfs:label ?label. FILTER(LANG(?label) = "en") }' if labels else ""
    pairs = " ".join(f"(p:{name} ps:{name})" for name in names)
    stated = f"""{{ VALUES (?prop ?path) {{ {pairs} }} ?item ?prop ?statement. ?statement ?path ?value; wikibase:rank ?rank.
      OPTIONAL {{ ?statement pqv:P585 [ wikibase:timeValue ?time; wikibase:timePrecision ?precision ] }} }}""" if names else ""
    reading, rows = await _rows(client, f"SELECT * WHERE {{ VALUES ?item {{ {chosen} }} {' UNION '.join(filter(None, (said, stated)))} }}")
    found = {item: {"id": item, "labels": {}, "claims": {}} for item in items}
    for row in rows:
        held = found.get(row["item"].removeprefix(ENTITY))
        if held and "label" in row:
            held["labels"]["en"] = {"value": row["label"]}
        elif held and not row["value"].startswith("_:"):   # "unknown value" has no name
            name, claim = _claim(row)
            held["claims"].setdefault(name, []).append(claim)
    return _as_api(reading, {"entities": found})
