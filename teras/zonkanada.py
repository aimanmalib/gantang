"""Zone of a parcel inside Canada (local, regional or national) from the places named, by the carrier's own regions: Atlantic, Central, Western."""
import re


def spots(text, regions):
    """{(region, province, town or "")} of every listed place in the text. Codes of two letters are read in capitals only."""
    out = set()
    for region, provinces in regions.items():
        for province, names in provinces.items():
            for name in (province, *names):
                if re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text, re.I if len(name) > 2 else 0):
                    out.add((region, province, name if name != province and len(name) > 2 else ""))
    return out


def zone(text, regions):
    """"national", "regional" or "local" when the places show origin and destination, else ""."""
    text = re.sub(r"(?i)\bQuebec City\b", "Quebec-City", text)
    found = spots(text, regions)
    towns = {(province, town) for _, province, town in found if town}
    if len({region for region, _, _ in found}) > 1:
        return "national"
    if len({province for _, province, _ in found}) > 1 or len(towns) > 1:
        return "regional"
    for _, town in towns:
        name = re.escape(town)
        if re.search(rf"(?i)\b(?:within|inside|across)\s+{name}\b|\b{name}\b[^.?!]{{0,20}}\bto\s+{name}\b|\b{name}\b[^?!]{{0,60}}\b(?:same (?:city|town)|locally)\b"
                     rf"|\b(?:locally|local|another address)\b[^?!]{{0,40}}\b{name}\b", text):
            return "local"
    return ""


def spread(zones):
    """"1 day local, 1 day regional, 2 days national" of a service."""
    return ", ".join(f"{low} {'day' if high == 1 else 'days'} {name}" if low == high else f"{low} to {high} days {name}" for name, (low, high) in zones.items())
