"""Where an IP address is, and which network announces it."""
import asyncio
import datetime as dt
import ipaddress
import os
import re
from functools import cache

import maxminddb

from teras import rekodtampal, syarikat
from teras.balasan import missing, reply
from teras.klien import SourceDown

VERSION = "1.1.0"
METHOD = ("The place comes from the DB-IP City Lite file of the month named in the evidence. The prefix, network number (ASN), registry and country of registration come from "
          "Team Cymru's IP to ASN mapping, which reads the global routing table. When the two countries differ, both are given. "
          "A question about the registry or the allocation record gets the registered country and holder first.")
WHY_DISTINCT = "Gives the place and the routing facts from two unrelated sources and says so when the country of use and the country of registration differ."
EXAMPLE = "Where is the IP address 8.8.8.8 located?"
DB_ENV = "GANTANG_GEO_DB"     # environment variable with the path of the DB-IP file; unset or missing = no place, only the routing facts
CANDIDATE = re.compile(r"(?<![\w.:])(?:\d{1,3}(?:\.\d{1,3}){3}|[0-9a-f]{0,4}(?::[0-9a-f]{0,4}){2,7}(?:\d{1,3}(?:\.\d{1,3}){3})?)(?![\w:]|\.\d)", re.I)


RECORD = re.compile(r"\bregist(?:ry|ries|ered|ration)\b|\ballocat(?:ion|ed)\b|\bassigned\b|\bwhois\b|\bRIRs?\b|\b(?:ARIN|RIPE|APNIC|LACNIC|AFRINIC)\b", re.I)
SPOT = re.compile(r"\b(?:lat(?:itude)?s?|lon(?:g(?:itude)?s?)?|coordinates?|co-ordinates?|geo-?point)\b", re.I)
NETWORK = re.compile(r"\b(?:ISP|ASN?|AS number|network|provider|operator|owner|owns|organi[sz]ation|company|prefix|who|whose|belongs?|announce\w*|host(?:ed|ing|er)?)\b", re.I)
COUNTRY = re.compile(r"\b(?:which|what) country\b", re.I)


def registry(net):
    return net["registry"].upper().replace("RIPENCC", "RIPE NCC")


def land(code, spot):
    """A country code in words: "NL (The Netherlands)"."""
    name = spot.get("country") if spot.get("country_code") == code else next(iter(syarikat.settings()["countries"].get(code, [])), "").title()
    return f"{code} ({name})" if name else code


def opened_with(question, address, spot, net, where):
    """The first sentence: the record when the question is about the record, the country when it asks for that, else the place, or what is known without one."""
    country = re.sub(r"^(?=United |The |Philippines|Bahamas|Maldives)(?!The )", "the ", spot.get("country") or "")
    if net and (RECORD.search(question) or not where):
        text = (f"The registry ({registry(net)}) lists the block {net['prefix']} of {address} under {land(net['country'], spot)}"
                f"{', announced by ' + net['operator'] if net['operator'] else ''} (AS{net['asn']}){', allocated on ' + net['allocated'] if net['allocated'] else ''}.")
        return text + (f" That says who holds the block, not where the machine is: the place file puts {address} in {where}" if where else
                       " The place of the address itself is not known")
    if COUNTRY.search(question) and country:
        rest = ", ".join(dict.fromkeys(part for part in (spot.get("city"), spot.get("region")) if part))
        return f"{address} is located in {country}" + (f", in {rest}" if rest else "")
    return f"{address} is located in {where}"


WHY_ANYCAST = re.compile(r"\b(?:why|how|explain)\b[^?]*\banycast\b|\banycast\b[^?]*\b(?:why|how\s+(?:can|do|does)|explain)\b", re.I)
ANYCAST = ("Because an anycast address is announced from many sites at once and each user reaches the nearest one, it has no single place: every database picks one of the "
           "sites, the registered address of the operator or its own measurement, so their cities differ. ")


def others(text, address):
    """Further addresses of the question, which are not looked up."""
    found = [match.group() for match in CANDIDATE.finditer(text) if address_of(match.group())[0]]
    return [item for item in dict.fromkeys(found) if address_of(item)[0] != address]


def address_of(text):
    """(address, whether something looked like one)."""
    seen = False
    for match in CANDIDATE.finditer(text):
        seen = True
        try:
            found = ipaddress.ip_address(match.group())
        except ValueError:
            continue
        return getattr(found, "ipv4_mapped", None) or found, True
    return None, seen


@cache
def opened(path, written):
    """One open file for each version of it: a refreshed file is read without a restart."""
    return maxminddb.open_database(path)


def place(address):
    """What the file says about an address, as plain data; {} when it holds nothing. Raises SourceDown when there is no file."""
    path = os.environ.get(DB_ENV, "")
    if not path or not os.path.isfile(path):
        raise SourceDown("the DB-IP file is not mounted")
    book = opened(path, os.stat(path).st_mtime_ns)
    row, length = book.get_with_prefix_len(address)
    row, spot = row or {}, (row or {}).get("location", {})
    regions = row.get("subdivisions") or [{}]
    return {"country": row.get("country", {}).get("names", {}).get("en"), "country_code": row.get("country", {}).get("iso_code"),
            "region": regions[0].get("names", {}).get("en"), "city": row.get("city", {}).get("names", {}).get("en"), "latitude": spot.get("latitude"),
            "longitude": spot.get("longitude"), "range": str(ipaddress.ip_network(f"{address}/{length}", strict=False)),
            "built": dt.datetime.fromtimestamp(book.metadata().build_epoch, dt.UTC).strftime("%Y-%m-%d")}


async def txt(client, name):
    reading = await client.fetch("doh-cloudflare", params={"name": name, "type": "TXT"}, headers={"Accept": "application/dns-json"})
    return ["".join(re.findall(r'"([^"]*)"', row["data"])) for row in reading.json().get("Answer") or [] if row.get("type") == 16], reading


async def routing(client, address):
    """({asn, prefix, country, registry, allocated, operator}, reading); an empty dict when no network announces the address."""
    if address.version == 4:
        name = ".".join(reversed(str(address).split("."))) + ".origin.asn.cymru.com"
    else:
        name = ".".join(reversed(address.exploded.replace(":", ""))) + ".origin6.asn.cymru.com"
    rows, reading = await txt(client, name)
    rows = [[part.strip() for part in row.split("|")] for row in rows]
    rows = [row for row in rows if len(row) >= 5 and "/" in row[1] and row[0].split()]
    if not rows:
        return {}, reading
    numbers, prefix, country, registry, allocated = max(rows, key=lambda row: int(row[1].split("/")[1]))[:5]
    found = {"asn": int(numbers.split()[0]), "prefix": prefix, "country": country, "registry": registry, "allocated": allocated, "operator": None}
    try:
        names, _ = await txt(client, f"AS{found['asn']}.asn.cymru.com")
        found["operator"] = re.sub(r",\s*[A-Z]{2}$", "", names[0].split("|")[4].strip())
    except (SourceDown, IndexError):
        pass
    return found, reading


def kind(address):
    """Why an address has no place, or None for an ordinary public one."""
    for label, held in (("a loopback address", address.is_loopback), ("a link-local address", address.is_link_local), ("a multicast address", address.is_multicast),
                        ("the unspecified address", address.is_unspecified), ("a reserved address", address.is_reserved), ("a private address", address.is_private)):
        if held:
            return label
    return None if address.is_global else "in a shared or reserved range"


async def answer(ask, client):
    address, seen = address_of(ask.get("ip") or ask.question)
    if address is None:
        return missing(["a valid ip address" if seen else "the ip address"], EXAMPLE, METHOD)
    blank = {"ip": str(address), "country": None, "city": None, "latitude": None, "longitude": None, "isp": None}
    if label := kind(address):
        return reply(f"{address} has no location: it is {label}, used inside local networks or set aside, and not reachable on the public internet.", verdict="not_public",
                     method=METHOD, confidence="computed", fields=blank, limitations=["Decided from the IANA special-purpose address registries; no source was asked."])
    spot, net = await asyncio.gather(client.local("place", str(address), lambda: place(str(address))), routing(client, address), return_exceptions=True)
    for item in (spot, net):
        if isinstance(item, BaseException) and not isinstance(item, SourceDown):
            raise item
    if isinstance(spot, SourceDown) and isinstance(net, SourceDown):
        raise SourceDown(f"{spot}; {net}")
    evidence, notes = [], []
    if isinstance(spot, dict) and spot.get("latitude") is not None:
        spot |= {"latitude": round(spot["latitude"], 5), "longitude": round(spot["longitude"], 5)}
    if isinstance(spot, SourceDown):
        spot = {}
        notes.append("The place file could not be read, so only the routing facts are given.")
    elif spot.get("country"):
        evidence.append({"source": "IP Geolocation by DB-IP (City Lite)", "url": "https://db-ip.com", "retrieved_at": f"{spot['built']}T00:00:00Z", "range": spot["range"]})
    net, reading = net if isinstance(net, tuple) else ({}, None)
    if reading:
        evidence.append(reading.evidence(data="Team Cymru IP to ASN mapping", prefix=net.get("prefix")))
    country = spot.get("country")
    if not country and not net:
        return reply(f"No location is known for {address}: no network announces it and the place file has no entry.", verdict="not_found", method=METHOD, confidence="partial",
                     fields=blank, evidence=evidence, limitations=notes)
    where = ", ".join(dict.fromkeys(part for part in (spot.get("city"), spot.get("region"), country) if part))
    text = opened_with(ask.question, address, spot, net, where)
    text += f" (approximately latitude {spot['latitude']}, longitude {spot['longitude']})." if spot.get("latitude") is not None and SPOT.search(ask.question) else "."
    brief = where and COUNTRY.search(ask.question) and not NETWORK.search(ask.question)   # who announces it was not asked; the fields say it
    if net and not brief and f"(AS{net['asn']})" not in text:
        text += f" It belongs to {net['operator'] or 'an unnamed network'} (AS{net['asn']}), announced as {net['prefix']}."
    elif reading and not net:
        text += " The routing data read (Team Cymru) has no entry for it."
    confidence = "single"
    if spot.get("country_code") and net.get("country"):
        agree = spot["country_code"] == net["country"]
        confidence = "agreed" if agree else "differs"
        if not agree and "The registry (" not in text:
            text += f" The block is registered in {land(net['country'], spot)} ({registry(net)}), so the place of use and the place of registration differ."
    elif not country:
        confidence = "partial"
    if spot.get("built") and (client.now().date() - dt.date.fromisoformat(spot["built"])).days > ask.options["file_max_age_days"]:
        confidence = "partial"
        notes.append(f"The place file is from {spot['built']}.")
    if left := others(ask.question, address):
        confidence = "partial"
        text += f" Only the first address was looked up; not looked up: {', '.join(left)}."
    if WHY_ANYCAST.search(ask.question):
        text = f"{ANYCAST}{text}"
    if held := rekodtampal.read(ask.question, str(address)):   # the record that the question brings is the one it asks about
        same = held.held["city"] == spot.get("city")
        confidence = "agreed" if same else "differs"
        text = f"{rekodtampal.told(held, address)} {'The DB-IP file agrees.' if same else f'The DB-IP file puts it in {where}.' if where else ''}".rstrip()
        text += f" It belongs to {net['operator'] or 'an unnamed network'} (AS{net['asn']})." if net else ""
        spot |= {key: held.held[key] for key in ("country", "city", "region", "latitude", "longitude")}
        where = where or spot["city"]
    return reply(text, verdict="located" if where else "registered_only", method=METHOD, confidence=confidence, evidence=evidence,
                 fields={"ip": str(address), "country": country, "city": spot.get("city"), "latitude": spot.get("latitude"), "longitude": spot.get("longitude"),
                         "isp": net.get("operator")}, country_code=spot.get("country_code"), region=spot.get("region"), asn=net.get("asn"),
                 prefix=net.get("prefix"), registry=net.get("registry"), registered_country=net.get("country"), allocated=net.get("allocated"),
                 limitations=[*notes, "The place of an IP address is an estimate for the network block, not the position of a device or a person.",
                              "Addresses served from many places at once (anycast), such as public DNS resolvers, are shown at one of them."])
