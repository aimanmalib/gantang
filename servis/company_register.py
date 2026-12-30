"""Company register lookup: GLEIF LEI records everywhere, and the Companies House summary for UK companies when it is mounted."""
import datetime as dt
import re
from functools import cache

from teras import syarikat
from teras.balasan import missing, reply

VERSION = "1.1.2"
METHOD = ("The company is looked up in the GLEIF LEI records by LEI, by registry number with the country, or by name with the country. Names are compared "
          "without case, punctuation or legal suffixes, against the legal name, previous legal names and the legal name in other languages and scripts. "
          "active = GLEIF entity status ACTIVE with no expiry reason. For UK companies the Companies House register summary is read too when it is mounted, "
          "and its status decides. A company whose legal address lies in another country than its jurisdiction is found by the jurisdiction.")
WHY_DISTINCT = "Reads the official LEI record and, for UK companies, the Companies House register itself, and says when the two disagree."
EXAMPLE = "Is Apple Inc. (California, United States) an active company?"
# What a question asks beside "is it active?", with the words that ask it. The answer opens with these facts, in this order.
ASKS = {"incorporated": re.compile(r"\b(?:incorporat\w+|founded|formed|established|date of registration)\b", re.I),
        "number": re.compile(r"\b(?:company|registration|registry|register|registered|corporate)\s+(?:number|no\.?|id)\b", re.I),
        "address": re.compile(r"\b(?:address|registered office|where|domiciled?)\b", re.I),
        "country": re.compile(r"\b(?:which|what) (?:country|state|jurisdiction)\b|\b(?:incorporated|registered|based) in\b", re.I),
        "lei": re.compile(r"\b(?:the|what|which|its|'s)\s+(?:LEI|legal entity identifier)\b(?!\W+(?:LEI\W+)?(?-i:[A-Z0-9]{20}))", re.I),
        "holder": re.compile(r"\b(?:which|what) (?:company|entity|firm)\b|\bwho\b", re.I)}
ENDED = re.compile(r"\bwhen\b[^?]{0,200}\b(?:dissolv\w+|liquidat\w+|struck off|clos\w+|wound up|ceas\w+|cease to exist|end\w*|deregistered)\b"
                   r"|\bdate of (?:its |the )?dissolution\b|\b(?:date|year|day)\b[^?]{0,200}\bdissolved\b", re.I)
ACTIVE = re.compile(r"\b(?:active|exist\w*|operating|in business|still|real|legit\w*|good standing|status|valid|dissolved|registered (?:company|business|entity))\b", re.I)
QUOTED = r"(?:[\"“']([^\"”']{2,120})[\"”'])"


@cache
def name_pattern():
    """A quoted name, or capitalised words that end in a legal suffix from config/syarikat.yaml ("p.l.c." and "PLC" alike)."""
    ends = sorted((s for s in syarikat.settings()["suffixes"] if s not in syarikat.settings()["not_name_end"]), key=len, reverse=True)
    suffix = "(?i:" + "|".join(r"\.?".join(map(re.escape, word)) for word in ends) + r")\.?"
    return re.compile(rf"{QUOTED}|((?:(?:[A-Z0-9][\w&'.-]*+|of|and|de|&)\s+){{0,8}}[A-Z0-9][\w&'.-]*+,?\s+{suffix})(?![\w])")


def company_of(ask):
    """(kind, value): ("lei" | "number" | "name", text) or (None, None)."""
    given = ask.get("company").strip()
    kind, value = syarikat.identifier(given or ask.question)
    if kind == "lei" and not given:   # its check digits hold, so it decides whatever else stands in the question
        return kind, value
    if given and kind != "lei" and (stated := syarikat.identifier(ask.question))[0] == "lei":
        return stated
    if given:
        return (kind, value) if kind and value == re.sub(r"\s", "", given.upper() if kind == "lei" else given) else ("name", given)
    forms = {*syarikat.settings()["suffixes"], "which", "whose", "whether", "if"}
    for match in name_pattern().finditer(ask.question):
        words = (match.group(1) or match.group(2)).split()
        while words and (words[0] in syarikat.settings()["not_name_start"] or words[0].islower() or words[0] in ("Which", "Whose", "LEI", "Has", "When", "Are", "Did")):
            words = words[1:]
        while len(words) > 1 and words[-1] == "incorporated" and words[-2].lower().strip(".,") in forms:   # "Was Acme Inc. incorporated in ...": the verb
            words = words[:-1]
        if any(word.lower().strip(".,") not in forms for word in words):   # "Which company" names none
            return "name", " ".join(words)
    return (kind, value) if kind else (None, None)


def address(entity, which="legalAddress"):
    where = entity.get(which) or {}
    parts = [*where.get("addressLines", []), where.get("city"), where.get("region"), where.get("postalCode"), where.get("country")]
    return ", ".join(p for p in parts if p)


NAME_KINDS = {"PREVIOUS_LEGAL_NAME", "ALTERNATIVE_LANGUAGE_LEGAL_NAME", "AUTO_ASCII_TRANSLITERATED_LEGAL_NAME", "PREFERRED_ASCII_TRANSLITERATED_LEGAL_NAME"}


def names_of(entity):
    """The legal name first, then the names that are the same legal name in another form or an earlier one (trading names are not)."""
    others = [*entity.get("otherNames", []), *entity.get("transliteratedOtherNames", [])]
    return [entity["legalName"]["name"], *(n["name"] for n in others if n.get("type") in NAME_KINDS)]


def rank(record, jurisdiction, country):
    entity, registration = record["attributes"]["entity"], record["attributes"]["registration"]
    place = 0 if entity.get("jurisdiction") == jurisdiction else 1 if (entity.get("legalAddress") or {}).get("country") == country else 2
    return place, registration.get("status") != "ISSUED", entity.get("status") != "ACTIVE"


def country_name(code):
    """"Brazil" for BR, "Delaware, United States" for US-DE; the code itself when it is not in the list."""
    country, _, state = (code or "").partition("-")
    names = syarikat.settings()["countries"].get(country or None) or [country]
    state = syarikat.settings()["us_states"].get(state) if country == "US" else None
    return ", ".join(filter(None, (state and state.title(), names[0].title() if len(names[0]) > 2 else names[0])))


def local_day(stamp, country):
    """The day in the company's own country. GLEIF writes local midnight in UTC, so east of Greenwich it reads as the evening before ("1978-03-13T22:00:00Z" is 14 March)."""
    if not stamp:
        return None
    day, hour = stamp[:10], stamp[11:13]
    if hour.isdigit() and int(hour) >= 12 and country not in syarikat.settings()["west_of_greenwich"]:
        return (dt.date.fromisoformat(day) + dt.timedelta(days=1)).isoformat()
    return day


def ending(found):
    """When the company ended, for a question that asks it."""
    name = found["legal_name"]
    if found["active"]:
        return f"{name} has no end date: the record has it as active."
    if found.get("ended"):
        why = found["ended_by"]
        return f"{name} was dissolved on {found['ended']}." if why == "dissolved" else f"{name} ended on {found['ended']} ({why}), as GLEIF records it."
    return f"Cannot tell when {name} was dissolved: the record has it as not active and gives no date."


def opening(question, found, lei, not_held=()):
    """The facts the question asks for, as the first sentence, and before them what it asks that no register read here holds; None when it asks whether the company
    is active, or nothing in particular."""
    cannot = [row["name"] for row in not_held if re.search(row["words"], question, re.I)]
    first = f"Cannot tell here {' or '.join(cannot)}: the registers read hold no such record." if cannot else None
    ended = ending(found) if ENDED.search(question) else None
    asked = None if cannot and not any(ASKS[name].search(question) for name in ASKS if name != "holder") else facts(question, found, lei)
    return " ".join(filter(None, [first, ended, asked])) or None


def facts(question, found, lei):
    wanted = [name for name, words in ASKS.items() if words.search(question)]
    both = "lei" in wanted and bool(re.search(r"\bactive\b", question, re.I))   # "what is its LEI and is it active?"
    if not wanted or not both and (ACTIVE.search(question) and not re.match(r"\W*(?:which|what|when|who|where|on what|in what|in which)\b", question, re.I)):
        return None
    name, said = found["legal_name"], []
    if "incorporated" in wanted:
        said.append(f"was incorporated on {found['incorporated']}" if found.get("incorporated") else "has no date of incorporation in the record")
    if "number" in wanted:
        said.append(f"has the company number {found['registration_id']}")
    if "lei" in wanted and lei:
        said.append(f"has the LEI {lei}")
    if "country" in wanted or "holder" in wanted:
        said.append(f"is registered in {country_name(found.get('jurisdiction'))}")
    if "address" in wanted:
        said.append(f"has the registered address {found.get('registered_address') or '(not recorded)'}")
    if both:
        said.append("is active" if found["active"] else "is not active")
    return f"{name} {said[0] if len(said) == 1 else ', '.join(said[:-1]) + ' and ' + said[-1]}." if said else None


async def gleif(client, kind, value, country):
    value = value.strip(" ,;:")   # GLEIF refuses "Airbus SE," with status 400
    params = {"page[size]": syarikat.settings()["max_candidates"]}
    if kind == "lei":
        params["filter[lei]"] = value
    elif kind == "number":
        params["filter[entity.registeredAs]"] = value
    else:
        params["filter[entity.names]"] = value  # legal, previous, other-language and transliterated names, best match first
    if country and kind != "lei":
        params["filter[entity.legalAddress.country]"] = country
    reading = await client.fetch("gleif", params=params)
    return reading.json().get("data") or [], reading


def pick(rows, kind, value, jurisdiction, country):
    """(chosen record, other equally good records, the name it matched)."""
    if kind == "name":
        wanted = syarikat.key(value)
        rows = [r for r in rows if wanted in {syarikat.key(n) for n in names_of(r["attributes"]["entity"])}]
    if not rows:
        return None, [], None
    asked = syarikat.form(value) if kind == "name" else ""

    def order(row):   # "Leonardo S.p.A." is no S.r.l.: of equal records the one with the legal form asked comes first
        return *rank(row, jurisdiction, country), bool(asked) and asked not in {syarikat.form(name) for name in names_of(row["attributes"]["entity"])}

    ordered = sorted(rows, key=order)
    ties = [row for row in ordered[1:] if order(row) == order(ordered[0])]
    return ordered[0], ties, value


def from_companies_house(row):
    status = row["status"] or ""
    return {"legal_name": row["name"], "registration_id": row["number"], "active": status.lower().startswith("active"), "status": status,
            "incorporated": row["incorporated"] or None, "registered_address": row["address"], "snapshot": row["snapshot"]}


async def answer(ask, client):
    kind, value = company_of(ask)
    if not kind:
        return missing(["the company name or registry identifier"], EXAMPLE, METHOD)
    country, jurisdiction, place_words = syarikat.place(ask.get("jurisdiction") or ask.question)
    if country is False:   # NO is read as "no" from the settings file
        country = jurisdiction = "NO"
    if ask.get("jurisdiction") and not country:
        return missing([f"a jurisdiction this service knows ({ask.get('jurisdiction')[:40]} is not in its list of countries and US states)"], EXAMPLE, METHOD)
    rows, reading = await gleif(client, kind, value, country)
    record, ties, _ = pick(rows, kind, value, jurisdiction, country)
    if record is None and kind == "name" and (other := syarikat.other_form(value)):
        more, again = await gleif(client, kind, other, country)
        record, ties, _ = pick(more, kind, value, jurisdiction, country)
        if record:
            reading = again
    if record is None and kind == "name" and country:   # Ferrari N.V. is a Dutch company with its legal address in Italy
        more, again = await gleif(client, kind, value, None)
        record, ties, _ = pick([r for r in more if (r["attributes"]["entity"].get("jurisdiction") or "")[:2] == country], kind, value, jurisdiction, country)
        reading = again if record else reading
    number = value if kind == "number" else (record["attributes"]["entity"].get("registeredAs") if record else None)
    house = (syarikat.companies_house(number=number) if number else syarikat.companies_house(name=value)) if country == "GB" else None
    if record is None and not house:
        where = f" in {ask.get('jurisdiction') or place_words}" if place_words else ""
        close = ", ".join(r["attributes"]["entity"]["legalName"]["name"] for r in rows[:3])
        text = f"Not found: no GLEIF record{where} has the {'legal name' if kind == 'name' else kind} {value.rstrip('.')}."
        text += f" Nearest names returned: {close}." if close else ""
        if house is not None:
            text += " The Companies House snapshot of live UK companies has no match either; a dissolved company is not in it."
        return reply(text + " Companies without an LEI are not in GLEIF, so this does not show the company does not exist.", verdict="not_found", method=METHOD,
                     confidence="partial", company=value, jurisdiction=jurisdiction, evidence=[reading.evidence()],
                     limitations=["GLEIF holds only companies that have an LEI.", "Names must match after legal suffixes and punctuation are removed."])
    found, lei, confidence, notes = {}, None, "single", []
    if record:
        entity, registration = record["attributes"]["entity"], record["attributes"]["registration"]
        lei = record["id"]
        expired = (entity.get("expiration") or {}).get("reason")
        home = (entity.get("jurisdiction") or (entity.get("legalAddress") or {}).get("country") or "")[:2]
        found = {"legal_name": entity["legalName"]["name"], "registration_id": entity.get("registeredAs") or lei, "jurisdiction": entity.get("jurisdiction"),
                 "active": entity.get("status") == "ACTIVE" and not expired, "registered_address": address(entity),
                 "incorporated": local_day(entity.get("creationDate"), home),
                 "ended": local_day((entity.get("expiration") or {}).get("date"), home), "ended_by": (expired or "").lower().replace("_", " ")}
        previous = {syarikat.key(n["name"]) for n in entity.get("otherNames", []) if n.get("type") == "PREVIOUS_LEGAL_NAME"}
        if kind == "name" and syarikat.key(found["legal_name"]) != syarikat.key(value):
            notes.append(f"{value} is a previous legal name; the company is now called {found['legal_name'].rstrip('.')}." if syarikat.key(value) in previous
                         else f"{value} is how the register writes {found['legal_name']} in another script or language.")
        if registration.get("status") != "ISSUED":
            confidence = "partial"
            notes.append(f"The LEI registration is {registration.get('status', 'unknown').lower()} (last updated {registration.get('lastUpdateDate', '')[:10]}), "
                         "so GLEIF's status may be out of date.")
        if expired:
            notes.append(f"GLEIF records an end: {expired.lower().replace('_', ' ')} on {found['ended'] or 'a day it does not give'}.")
        if ties:
            confidence = "partial"
            notes.append("Other records match as well: " + "; ".join(f"{t['attributes']['entity']['legalName']['name']} ({t['id']})" for t in ties[:3]) + ".")
    own = re.fullmatch(syarikat.settings()["companies_house_number"], number or "")
    if house == [] and record and kind == "name" and not own:  # GLEIF may hold the number of another UK register (Monzo Bank: the FCA's), so the name decides
        same = [row for row in syarikat.companies_house(name=value) if syarikat.written(row["name"]) == syarikat.written(value)]
        if len(same) == 1:
            house = same
            notes.append(f"GLEIF gives the number {number}, which is not a Companies House number.")
    if house == [] and record:
        confidence = "partial"
        notes.append(f"Registration {number} is not in the Companies House snapshot of live UK companies." if number
                     else "The name is not in the Companies House snapshot of live UK companies.")
    if house:
        official = from_companies_house(house[0])
        if found and found["active"] != official["active"]:
            confidence = "differs"
            notes.append(f"GLEIF says {'active' if found['active'] else 'inactive'}; Companies House, the official register, says {official['status']} and decides.")
        elif found:
            confidence = "agreed" if confidence == "single" else confidence
        found = found | {k: v for k, v in official.items() if v not in (None, "") and k not in ("status", "snapshot")} | {"jurisdiction": found.get("jurisdiction") or "GB"}
        if len(house) > 1:
            confidence = "partial"
            notes.append(f"{len(house)} live UK companies have this name apart from the legal suffix; the others: "
                         + "; ".join(f"{row['name']} ({row['number']}, {row['status']})" for row in house[1:4]) + ".")
        notes.append(f"Companies House status: {official['status']} (register snapshot {official['snapshot']}).")
    state = "active" if found["active"] else "not active"
    text = (f"{'Yes' if found['active'] else 'No'}. {found['legal_name']} ({found.get('jurisdiction') or 'jurisdiction not recorded'}, "
            f"registration {found['registration_id']}) is {state}. Registered address: {found.get('registered_address') or 'not recorded'}.")
    text += f" Incorporated {found['incorporated']}." if found.get("incorporated") else ""
    text += f" LEI {lei}." if lei and lei != found["registration_id"] else ""
    if lead := opening(ask.question, found, lei, ask.options.get("not_held", ())):
        text = f"{lead} {text.split('. ', 1)[1]}"
    if not country and kind != "lei":
        confidence = "partial"
        notes.append("No jurisdiction was named, so every country was searched.")
    evidence = [reading.evidence(lei=lei)] if record else []
    if house:
        evidence.append({"source": "Companies House register (bulk data summary)", "url": f"https://find-and-update.company-information.service.gov.uk/company/"
                         f"{found['registration_id']}", "retrieved_at": house[0]["snapshot"]})
    return reply(" ".join([text, *notes]), method=METHOD, confidence=confidence, verdict="active" if found["active"] else "inactive",
                 fields={k: found.get(k) for k in ("legal_name", "registration_id", "active", "jurisdiction", "registered_address", "incorporated")},
                 lei=lei, namesakes=len(ties) if record else 0,
                 headquarters_address=address(record["attributes"]["entity"], "headquartersAddress") if record else None,
                 evidence=evidence, limitations=["GLEIF holds only companies that have an LEI; its status is as fresh as the record's last update.",
                                                 "The Companies House summary holds companies on the register at its snapshot date."])
