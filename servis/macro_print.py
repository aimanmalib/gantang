"""Macroeconomic indicators of the World Bank: the value for a country and year, or the latest one published, with the date of the release."""

import re

from teras import arah
from teras.balasan import missing, reply
from teras.klien import SourceDown

VERSION = "1.0.1"
METHOD = (
    "The country is found in the World Bank's own country list (name, ISO code, or a common name listed in the configuration); the indicator by its World "
    "Bank code or a listed name; the series is read from the World Bank Indicators API. Without a year the newest year that has a value is reported. "
    "rate_pct is the World Bank's figure as published, in percent; nothing is estimated or filled in."
)
WHY_DISTINCT = "Reports the year and release date with the figure, names the World Bank code and its estimate method, and never fills in a missing year."
EXAMPLE = "What was the unemployment rate in Malaysia in 2023?"
YEAR = re.compile(r"\b(19[6-9]\d|20\d\d)\b")


def indicator_of(ask, rule):
    """(code, name) from the parameter or the question; the default indicator only when neither is sent (parameters alone); else None."""
    text = f"{ask.get('indicator')} {ask.question}".lower()
    code = re.search(r"\b[a-z]{2}(?:\.[a-z0-9]+){2,4}\b", text)
    if code:
        wanted = code[0].upper()
        return next(((wanted, name) for name, held in rule["indicators"].items() if held == wanted), (wanted, wanted))
    hits = [(text.find(word), name) for name, words in rule["indicator_words"].items() for word in words if re.search(rf"\b{re.escape(word)}\b", text)]
    if hits:
        name = min(hits)[1]
        return rule["indicators"][name], name
    if ask.get("indicator") or ask.question:  # a question that names no listed indicator may ask for another one: it is not given the default
        return None
    return rule["indicators"][rule["default_indicator"]], rule["default_indicator"]


PUBLISHER = re.compile(r"\b(?:the\s+)?World Bank(?: Group)?(?:['’]s)?", re.I)   # who publishes, not the country "World"
PART = re.compile(r"(?:north(?:ern)?|south(?:ern)?|east(?:ern)?|west(?:ern)?|new|latin|central|inner|outer|upper|lower)\s+$", re.I)
NAMED = re.compile(r"\b(?:in|for|of)\s+(?:the\s+)?([A-Z][\w'’.-]+(?:\s+(?:and\s+|of\s+)?[A-Z][\w'’.-]+){0,3})")


def unlisted(text, countries, rule):
    """A place the question names that the World Bank has no figures for: one of the listed ones, or a name after "in", "for" or "of" that is in no list."""
    if held := next((name for name in rule["not_held"] if re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text, re.I)), None):
        return held
    return next((name for found in NAMED.finditer(text) if not country_of(name := found[1], countries, rule["country_aliases"]) and not named_indicator(name, rule)), None)


def named_indicator(name, rule):
    return any(re.search(rf"\b{re.escape(word)}\b", name, re.I) for words in rule["indicator_words"].values() for word in words)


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
            found.append(names[name]["name"])
    return found[:3]


async def answer(ask, client):
    rule = ask.options
    chosen = indicator_of(ask, rule)
    if chosen is None:
        listed = ", ".join(rule["indicators"])
        return missing([f"an indicator this service knows (one of: {listed}, or a World Bank code)"], EXAMPLE, METHOD)
    code, label = chosen
    list_held = await client.fetch("worldbank-countries", params={"format": "json", "per_page": 400})
    countries = list_held.json()[1]
    given, asked = ask.get("country"), PUBLISHER.sub(" ", ask.question)
    outside = unlisted(given or asked, countries, rule) if (given or asked).lower() not in rule["country_aliases"] else None
    country = (country_of(given.upper() if len(given) <= 3 else given, countries, rule["country_aliases"]) if given else None) or country_of(
        asked, countries, rule["country_aliases"]
    )
    if outside and (not country or outside in rule["not_held"]):
        return reply(
            f"Cannot tell: the World Bank's country list has no entry for {outside}, so it publishes no {label} for it. No figure is given.",
            verdict="insufficient_input",
            method=METHOD,
            confidence="partial",
            fields={"rate_pct": None},
            missing=["a country the World Bank lists"],
            indicator=code,
            evidence=[list_held.evidence()],
            limitations=["The figure of a larger country or region is not given in its place."],
        )
    if not country:
        return missing(["the country"], EXAMPLE, METHOD)
    year = ask.get("year") or next(iter(YEAR.findall(ask.question)), "")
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
    if not row:
        return reply(
            f"The World Bank has no value of {title} for {where} in {year}; the latest is {latest['value']:g} % in {latest['date']}. No figure is given for {year}.",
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
    unit = "%" if "%" in title or code.endswith((".ZS", ".ZG")) else ""
    first = f"{label[0].upper()}{label[1:]} in {where} was {value:g}{' %' if unit else ''} in {row['date']}"
    text = f"{first}{' (the latest year published)' if row is latest and not year else ''}, by the World Bank ({title}, {code}), last updated {updated}."
    verdict = arah.compared(ask.question, value)   # "was it above 12 %?"
    text = f"{verdict}. {text}" if verdict else text
    others = other_countries(asked, country, countries, rule["country_aliases"])
    if others:
        text += f" Not looked up: {', '.join(others)}. Ask about one country at a time."
    return reply(
        text,
        value=value,
        unit="percent" if unit else "value",
        method=METHOD,
        confidence="partial" if others else "single",
        fields={"rate_pct": value},
        indicator=code,
        indicator_name=title,
        country=country["id"],
        country_name=country["name"],
        year=int(row["date"]),
        last_updated=updated,
        evidence=evidence,
        limitations=limits,
    )
