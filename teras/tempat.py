"""Where a weather question is about: coordinates in several forms, a listed weather station, a town with its state or country, or a landmark in a town."""

import re
from dataclasses import dataclass

from teras import julathari, syarikat

COORDS = re.compile(r"(?<![\d.])(-?\d{1,2}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)(?![\d.])")
SIDES = re.compile(r"(?<![\d.])(\d{1,2}(?:\.\d+)?)\s*\u00b0?\s*([NS])\b[\s,;/]*(\d{1,3}(?:\.\d+)?)\s*\u00b0?\s*([EW])\b", re.I)
LABELLED = re.compile(r"\blat(?:itude)?\b\s*[:=]?\s*(-?\d{1,2}(?:\.\d+)?)\s*\u00b0?[\s,;]*(?:and\s+)?"
                      r"\blon(?:g(?:itude)?)?\b\s*[:=]?\s*(-?\d{1,3}(?:\.\d+)?)", re.I)
STATION = re.compile(r"(?<![\w-])([A-Z]{4})(?![\w-])")
GENERIC = re.compile(r"\s+(?:(?:international|intl|regional|municipal)\s+)?(?:airport|arpt|(?:railway\s+|central\s+)?station|city\s+cent(?:re|er)|downtown|"
                     r"(?:metro(?:politan)?|bay|greater)?\s*area|metro|harbou?r|observatory)$", re.I)


@dataclass(frozen=True)
class Place:
    name: str
    lat: float
    lon: float
    country: str = ""


def pair_in(text):
    """The first bare "40.7, -74.0" in a sentence, or None. The days in "Tampa on 8, 9 and 10 October" are no place: two whole numbers up to 31 count as
    days when they stand in a row that touches a month or has three numbers or more."""
    rows = None
    for found in COORDS.finditer(text):
        if not all(part.isdigit() and 1 <= int(part) <= julathari.MOST for part in found.groups()):
            return found
        rows = julathari.rows_of_days(text) if rows is None else rows
        if not any(start <= found.start() < end for start, end in rows):
            return found
    return None


def by_figures(text, whole=True):
    """(latitude, longitude) written in the text ("51.5\u00b0 N, 0.12\u00b0 W", "lat 35.68, lon 139.69", "40.7,-74.0"), or None. `whole`: a bare pair must be all."""
    if found := SIDES.search(text):
        return float(found[1]) * (-1 if found[2].upper() == "S" else 1), float(found[3]) * (-1 if found[4].upper() == "W" else 1)
    if found := LABELLED.search(text) or (COORDS.fullmatch(text.strip()) if whole else COORDS.search(text)):
        return float(found[1]), float(found[2])
    return None


def by_station(text, stations):
    """The listed station whose four-letter code the text gives, or None."""
    for found in STATION.finditer(text):
        if held := stations.get(found[1]):
            return Place(f"{held[2]} ({found[1]})", held[0], held[1])
    return None


def state_in(parts):
    """The US state in "AZ" or "IL, USA": letters that are also a country's code (AZ, IL, CA, DE) mean the state first. None when no part is one."""
    states = syarikat.settings()["us_states"]
    for part in parts:
        if name := states.get(part.upper().replace(".", "")) if len(part) <= 4 else None:
            return name
        if part.lower() in states.values():
            return part.lower()
    return None


def shorter(city):
    """Names to try when the gazetteer does not hold "Denver International Airport" or "New York Central Park": the town that the landmark is in."""
    tried = []
    plain = GENERIC.sub("", city).strip()
    if plain and plain != city:
        tried.append(plain)
    words = plain.split() if all(word[0].isupper() for word in plain.split()) else []   # a name, not the rest of a sentence
    while len(words) > 2:
        words = words[:-1]
        tried.append(" ".join(words))
    return tried[:3]
