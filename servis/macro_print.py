"""Macroeconomic indicators of the World Bank: the value for a country and year, or the latest one published, with the date of the release."""

import asyncio
import re

from teras import arah, bentukekonomi, ekonomi, hargahicp, statistikas, tempatdalam
from teras.balasan import missing, reply
from teras.klien import SourceDown
from teras.tetapan import limits

VERSION = "1.1.0"
METHOD = (
    "The country is found in the World Bank's own country list (name, ISO code, or a common name listed in the configuration); the indicator by its World "
    "Bank code or a listed name; the series is read from the World Bank Indicators API. Without a year the newest year that has a value is reported. "
    "rate_pct is the World Bank's figure as published, in percent; a level, such as GDP in US dollars or a population, stands in value with its unit. Two "
    "countries or two years are read one by one and compared. A month of a US series comes from the "
    "Bureau of Labor Statistics, the US public debt from the Treasury's Debt to the Penny, "
    "and a month of inflation in the euro area or an EU country from Eurostat (HICP). Nothing is estimated or filled in."
)
WHY_DISTINCT = "Reports the year and release date with the figure, names the World Bank code and its estimate method, and never fills in a missing year."
EXAMPLE = "What was the unemployment rate in Malaysia in 2023?"


def indicators_of(ask, rule):
    """[(code, name)], the one of the parameter first; the default indicator only when neither parameter nor question is sent; [] when none is known."""
    given, asked = ekonomi.indicators(ask.get("indicator"), rule), ekonomi.indicators(ask.question, rule)
    if given or asked:
        return list(dict.fromkeys(given + asked))
    if ask.get("indicator") or ask.question:  # a question that names no listed indicator may ask for another one: it is not given the default
        return []
    return [(rule["indicators"][rule["default_indicator"]], rule["default_indicator"])]


PUBLISHER = re.compile(r"\b(?:the\s+)?World Bank(?: Group)?(?:['’]s)?", re.I)   # who publishes, not the country "World"
PART = re.compile(r"(?:north(?:ern)?|south(?:ern)?|east(?:ern)?|west(?:ern)?|new|latin|central|inner|outer|upper|lower)\s+$", re.I)
NAMED = re.compile(r"\b(?:in|for|of)\s+(?:the\s+)?([A-Z][\w'’.-]+(?:\s+(?:and\s+|of\s+)?[A-Z][\w'’.-]+){0,3})")


def unlisted(text, countries, rule):
    """A place the question names that the World Bank has no figures for: one of the listed ones, or a name after "in", "for" or "of" that is in no list."""
    if held := next((name for name in rule["not_held"] if re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text, re.I)), None):
        return held
    return next((name for found in NAMED.finditer(text) if not country_of(name := found[1], countries, rule["country_aliases"]) and not named_indicator(name, rule)), None)


def named_indicator(name, rule):
    return any(re.search(rf"(?<!\w)(?:{word})(?!\w)", name, re.I) for words in rule["indicator_words"].values() for word in words)


def country_of(text, countries, aliases):
    """The country whose name, alias or ISO code appears in the text, the longest name first. ISO codes count only in capitals."""
    names = {row["name"].lower(): row for row in countries}
    names |= {alias: names[target.lower()] for alias, target in aliases.items() if target.lower() in names}
    low = text.lower()
    for name in sorted(names, key=len, reverse=True):
        for found in re.finditer(rf"(?<![\w-]){re.escape(name)}(?![\w-])", low):
            if not PART.search(low[max(0, found.start() - 12):found.start()]):   # "Northern Ireland" and "New Mexico" are other places
                return names[name]
    codes = {row["id"]: row for row in countries} | {row["iso2Code"]: row for row in countries}
    return next((codes[code] for code in re.findall(r"\b[A-Z]{2,3}\b", text) if code in codes), None)


def other_countries(text, chosen, countries, aliases):
    """The other countries a question names; at most three, each taken out of the text before the next is read. "not North Korea" asks for nothing."""
    names = {row["name"].lower(): row for row in countries}
    names |= {alias: names[target.lower()] for alias, target in aliases.items() if target.lower() in names}
    low, found = text.lower(), []
    for name in sorted(names, key=len, reverse=True):
        at = re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", low)
        if not at:
            continue
        before, low = low[max(0, at.start() - 12):at.start()], low.replace(name, " ")
        if names[name]["id"] != chosen["id"] and names[name]["name"] not in found and not re.search(r"\bnot\s+$", before) and not PART.search(before):
            found.append(names[name])
    return found


def as_written(rows, text, aliases):
    """The countries in the order the question names them."""
    low = text.lower()

    def first(row):
        spelled = [row["name"].lower(), *(alias for alias, target in aliases.items() if target == row["name"])]
        return min((low.find(name) for name in spelled if name in low), default=len(low))
    return sorted(rows, key=first)


async def several(client, chosen, countries, years, rule, listed):
    """One reply for a question that names more than one country, year or indicator: every figure is read, and two of a kind are compared."""
    wanted = [(code, label, country, year) for code, label in chosen for country in countries for year in years or [""]]
    wanted, left = wanted[:rule["max_figures"]], wanted[rule["max_figures"]:]
    series = list(dict.fromkeys((country["id"], code) for code, _, country, _ in wanted))
    held = await asyncio.gather(*(client.fetch("worldbank", path=f"/{place}/indicator/{code}", params={"format": "json", "per_page": 100}) for place, code in series))
    bodies = {key: reading.json() for key, reading in zip(series, held, strict=True)}
    found, said, titles, missed = [], [], {}, False
    for code, label, country, year in wanted:
        body = bodies[country["id"], code]
        rows = [row for row in (body[1] if isinstance(body, list) and len(body) > 1 else None) or [] if row.get("value") is not None]
        row = next((item for item in rows if item["date"] == str(year)), None) if year else next(iter(rows), None)
        where = f"the {country['name']}" if country["name"] in rule["with_the"] else country["name"]
        if not row:
            said.append(f"no value of the {label} in {where}{f' in {year}' if year else ''} is published")
            missed = True
            continue
        titles[code] = row["indicator"]["value"]
        unit = ekonomi.unit_of(titles[code], code, rule)
        found.append({"indicator": code, "country": country["id"], "where": where, "year": int(row["date"]), "value": row["value"], "unit": unit})
        said.append(f"the {label} in {where} was {ekonomi.written(row['value'], unit)} in {row['date']}")
    lead = compared(found, dict(chosen)) if len(wanted) == len(found) == 2 else ""
    text = "; ".join(said)
    text = f"{lead}{text[0].upper()}{text[1:]}. By the World Bank ({'; '.join(f'{title}, {code}' for code, title in titles.items()) or 'no series'})."
    if left:
        text += f" Not looked up: {'; '.join(f'{label}, {country['name']} {year}'.strip() for _, label, country, year in left)}."
    head = found[0] if found else {"value": None, "unit": ""}
    share = head["unit"].startswith("%")
    return reply(text, verdict="no_data" if not found else None, value=head["value"], unit="percent" if share else head["unit"] or "value",
                 method=METHOD, confidence="partial" if left or missed else "single", fields={"rate_pct": head["value"] if share else None},
                 indicator=chosen[0][0], country=countries[0]["id"], figures=found, evidence=[listed, *(reading.evidence() for reading in held)],
                 limitations=["Figures are annual and are revised when the World Bank updates the series."])


def compared(found, labels):
    """The first sentence for two figures of one indicator: the rise or fall between two years, or which country is higher."""
    one, two = found
    if one["indicator"] != two["indicator"]:
        return ""
    label, (gap, size) = labels[one["indicator"]], ekonomi.change(one["value"], two["value"], one["unit"])
    if one["country"] == two["country"]:
        moved = f"{'rose' if gap > 0 else 'fell'} by {size}" if gap else "did not change"
        return f"The {label} in {one['where']} {moved} between {one['year']} and {two['year']}. "
    if one["year"] != two["year"] or not gap:
        return ""
    high, low = (two, one) if gap > 0 else (one, two)
    return f"The {label} was higher in {high['where']} than in {low['where']}{f' by {size}' if one['unit'].startswith('%') else ''}. "


async def from_agency(ask, client, rule):
    """(reply from the US agency that publishes the month or the debt asked, or None; whether the agency was asked and did not answer)."""
    try:
        found = await statistikas.read(client, ask.get("country"), ask.get("indicator"), ask.question, rule["us"], client.now().date())
    except SourceDown:   # the yearly series of the World Bank is read instead, and says its own year; its share of GDP is no amount of debt
        if bentukekonomi.dollars_of_debt(f"{ask.get('country')} {ask.get('indicator')}. {ask.question}"):
            raise
        return None, True
    if not found:
        return None, False
    told, reading = found
    share = told.unit == "percent"
    verdict = "no_data" if told.value is None else arah.compared(ask.question, told.value) if share and "earlier_value" not in told.fields else None
    text = f"{verdict}. {told.text}" if verdict in ("Yes", "No") else told.text
    return reply(text, verdict="no_data" if told.value is None else None, value=told.value, unit=told.unit, method=METHOD, confidence=told.sure,
                 fields={"rate_pct": told.value if share else None}, country="USA", **told.fields, evidence=[reading.evidence()],
                 limitations=["The agency may revise a figure after its first release.",
                              *(["BLS.gov cannot vouch for the data or analyses derived from these data after the data have been retrieved from BLS.gov."]
                                if "Labor Statistics" in told.text else [])]), False


def not_read(what, why, evidence=()):
    """The reply for a figure that is not read here: it is named, and the nearest one is not given for it."""
    return reply(f"Cannot tell: {what} is not read here, so no figure is given.", verdict="not_covered", method=METHOD, confidence="none", fields={"rate_pct": None},
                 evidence=evidence, limitations=[why])


def of_the_year(body, month, silent):
    """The reply of a yearly series to a question about one month or quarter: it says that the figure is the one of the whole year, and `silent` that the agency with the
    monthly figures did not answer."""
    told = body.get("rate_pct") is not None or body.get("value") is not None
    if body.get("verdict") in ("not_covered", "insufficient_input") or not (month and told or silent):
        return body
    why = f"no separate one for {month} is read here" if not silent else f"the US Bureau of Labor Statistics, which publishes the one for {month or 'a month'}, did not answer"
    tail = f"This is the yearly figure; {why}." if told else f"{why[0].upper()}{why[1:]}, so this says nothing about that figure."
    return body | {"answer": f"{body['answer']} {tail}", "confidence_rule": "partial", "confidence": min(body["confidence"], limits()["confidence"]["partial"])}


async def answer(ask, client):
    rule = ask.options
    official, silent = await from_agency(ask, client, rule)
    if official:
        return official
    whole = f"{ask.get('country')} {ask.get('indicator')}. {ask.question}"
    if bentukekonomi.dollars_of_debt(whole):
        return not_read("the US public debt for the time or in the form asked", "The Treasury's count is read for one day, month or quarter that is over; the yearly series "
                        "is a share of GDP and is not given in its place.")
    body = await hargahicp.monthly(client, ask.question, await yearly(ask, client, rule, whole), rule["eurostat_areas"], METHOD)
    return body if "series" in body else of_the_year(body, bentukekonomi.one_month(ask.question), silent)


async def yearly(ask, client, rule, whole):
    """The reply from the yearly series of the World Bank."""
    chosen = indicators_of(ask, rule)
    if not chosen:
        listed = ", ".join(rule["indicators"])
        return missing([f"an indicator this service knows (one of: {listed}, or a World Bank code)"], EXAMPLE, METHOD)
    code, label = chosen[0]
    list_held = await client.fetch("worldbank-countries", params={"format": "json", "per_page": 400})
    countries = [row | {"name": row["name"].strip()} for row in list_held.json()[1]]   # "Sub-Saharan Africa " carries a space at the World Bank
    given, asked = ask.get("country"), PUBLISHER.sub(" ", ask.question)
    outside = unlisted(given or asked, countries, rule) if (given or asked).lower() not in rule["country_aliases"] else None
    country = (country_of(given.upper() if len(given) <= 3 else given, countries, rule["country_aliases"]) if given else None) or country_of(
        asked, countries, rule["country_aliases"]
    )
    if outside and (not country or outside in rule["not_held"]):
        return reply(
            f"Cannot tell: the World Bank's country list has no entry for {outside}, so it publishes no {label} for it. No figure is given.",
            verdict="insufficient_input", method=METHOD, confidence="partial",
            fields={"rate_pct": None},
            missing=["a country the World Bank lists"],
            indicator=code,
            evidence=[list_held.evidence()],
            limitations=["The figure of a larger country or region is not given in its place."],
        )
    if not country:
        return missing(["the country"], EXAMPLE, METHOD)
    known = {word for row in countries for word in re.findall(r"[a-z-]+", row["name"].lower())} | {word for name in rule["country_aliases"] for word in name.split()}
    place = bentukekonomi.part_of_america(whole, rule) if country["id"] == "USA" else ""
    form = bentukekonomi.other_form(f"{ask.get('indicator')}. {asked}", [name for _, name in chosen], rule, known)
    place = place or not form and tempatdalam.place_in(PUBLISHER.sub(" ", f"in {'' if len(given or '') < 4 else given}. {ask.get('indicator')}. {ask.question}"),
                                                            rule["us"], known)
    if form := place or form:
        return not_read(f'the {label} of {place}' if place else f'the figure asked as "{form}"',
                        f"Only the {label} of the whole country, for all items or people together, is read; it is another figure.", [list_held.evidence()])
    years = ekonomi.years(ask.get("year"), ask.question)
    others = other_countries(asked, country, countries, rule["country_aliases"])
    if len(chosen) * (1 + len(others)) * max(len(years), 1) > 1:
        places = [country, *others] if given else as_written([country, *others], asked, rule["country_aliases"])
        return await several(client, chosen, places, years, rule, list_held.evidence())
    year = next(iter(years), "")
    held = await client.fetch("worldbank", path=f"/{country['id']}/indicator/{code}", params={"format": "json", "per_page": 100})
    body = held.json()
    if not isinstance(body, list) or len(body) < 2 or body[1] is None:
        message = body[0].get("message", [{}])[0].get("value", "") if isinstance(body, list) and body and isinstance(body[0], dict) else ""
        if "message" in (body[0] if isinstance(body, list) and body else {}):
            return reply(
                f"The World Bank has no indicator {code}: {message or 'the code is not known'}. No figure is given.",
                verdict="not_found",
                method=METHOD,
                confidence="single",
                fields={"rate_pct": None},
                indicator=code,
                evidence=[held.evidence()],
                limitations=["Nothing was estimated."],
            )
        raise SourceDown("the World Bank returned no series")
    rows = [row for row in body[1] if row.get("value") is not None]
    title, where = body[1][0]["indicator"]["value"] if body[1] else code, country["name"]
    where = f"the {where}" if where in rule["with_the"] else where
    updated = body[0].get("lastupdated")
    evidence = [list_held.evidence(), held.evidence(last_updated=updated)]
    limits = ["Figures are annual and are revised when the World Bank updates the series.", "Modeled estimates are labelled so in the series name."]
    if not rows:
        return reply(
            f"The World Bank publishes no value of {title} for {where}. No figure is given.",
            verdict="no_data",
            method=METHOD,
            confidence="single",
            fields={"rate_pct": None},
            indicator=code,
            country=country["id"],
            evidence=evidence,
            limitations=limits,
        )
    latest = rows[0]
    row = next((item for item in rows if item["date"] == str(year)), None) if year else latest
    unit = ekonomi.unit_of(title, code, rule)
    if not row:
        return reply(
            f"The World Bank has no value of {title} for {where} in {year}; the latest is {ekonomi.written(latest['value'], unit)} in {latest['date']}. "
            f"No figure is given for {year}.",
            verdict="no_data",
            method=METHOD,
            confidence="single",
            fields={"rate_pct": None},
            indicator=code,
            country=country["id"],
            year=int(year),
            latest={"year": int(latest["date"]), "value": latest["value"]},
            evidence=evidence,
            limitations=limits,
        )
    value = row["value"]
    first = f"{label[0].upper()}{label[1:]} in {where} was {ekonomi.written(value, unit)} in {row['date']}"
    text = f"{first}{' (the latest year published)' if row is latest and not year else ''}, by the World Bank ({title}, {code}), last updated {updated}."
    verdict = arah.compared(ask.question, value) if unit.startswith("%") else None   # "was it above 12 %?"
    text = f"{verdict}. {text}" if verdict else text
    return reply(
        text,
        value=value,
        unit="percent" if unit.startswith("%") else unit or "value",
        method=METHOD,
        confidence="single",
        fields={"rate_pct": value if unit.startswith("%") else None},
        indicator=code,
        indicator_name=title,
        country=country["id"],
        country_name=country["name"],
        year=int(row["date"]),
        last_updated=updated,
        evidence=evidence,
        limitations=limits,
    )
