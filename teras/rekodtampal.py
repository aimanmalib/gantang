"""A place record that a question brings along (the JSON of a geolocation service): it is what the question asks to be read."""
import json
import re
from typing import NamedTuple

NAMES = {"country": ("country", "country_name", "countryName"), "city": ("city", "cityName"), "region": ("regionName", "region_name", "region"),
         "latitude": ("lat", "latitude"), "longitude": ("lon", "lng", "longitude"), "isp": ("isp", "org", "organization")}
OWN = ("query", "ip", "ipAddress", "ip_address")
SITE = re.compile(r"\b((?:[a-z0-9-]+\.)+(?:com|io|net|org|co|app|info))\b", re.I)
DAY = re.compile(r"\b20\d\d-\d\d-\d\d\b")


class Record(NamedTuple):
    held: dict
    source: str
    day: str | None


def read(question, address):
    """The Record of the one JSON object in the question that names this address (or none) with a country and a city, else None."""
    found = []
    for m in re.finditer(r"\{[^{}]{10,2000}\}", question):
        try:
            row = json.loads(m[0])
        except ValueError:
            continue
        own = next((str(row[key]) for key in OWN if key in row), None)
        held = {name: next((row[key] for key in keys if row.get(key) not in (None, "")), None) for name, keys in NAMES.items()}
        if own in (None, address) and isinstance(held["country"], str) and isinstance(held["city"], str):
            before = question[max(0, m.start() - 120):m.start()]
            days, sites = DAY.findall(before), SITE.findall(before)
            found.append(Record(held, sites[-1] if sites else "record", days[-1] if days else None))
    return found[0] if len(found) == 1 else None


def told(record, address):
    """The opening sentence: where the record puts the address."""
    held = record.held
    where = ", ".join(dict.fromkeys(str(held[key]) for key in ("city", "region", "country") if held[key]))
    spot = f" (latitude {held['latitude']}, longitude {held['longitude']})" if held["latitude"] is not None and held["longitude"] is not None else ""
    source = f"the {record.source} record" if record.source != "record" else "the record"
    return f"{address} is located in {where}{spot}, by {source}{f' of {record.day}' if record.day else ''} in the question."
