"""Look a name up three ways: the zone's own name servers, and two public resolvers over HTTPS."""
import asyncio
import re
from dataclasses import dataclass, field

import dns.flags
import dns.rcode
import dns.rdatatype
import idna

from teras.klien import SourceDown
from teras.pagar import Blocked, is_public

RESOLVERS = {"doh-cloudflare": "Cloudflare", "doh-google": "Google"}
LABEL = r"[^\W_](?:[\w-]*[^\W_])?|_[\w-]*[^\W_]"
DOMAIN = re.compile(rf"(?<![\w.-])(?:(?:{LABEL})\.)+(?:[^\W\d_]{{2,63}}|xn--[a-z0-9-]+)\.?(?![\w-])", re.I)


class NotAName(Exception):
    """The text is not a valid host name."""


@dataclass
class View:
    """What one party answered for one name and type."""
    who: str
    status: str = "NOERROR"
    records: list = field(default_factory=list)   # records of the asked type, sorted
    alias: list = field(default_factory=list)     # CNAME targets met on the way
    ttl: int | None = None
    evidence: dict | None = None


def ascii_name(name):
    name = name.strip().rstrip(".").lower()
    try:
        labels = [part if part.isascii() else idna.encode(part, uts46=True).decode() for part in name.split(".")]
    except idna.IDNAError:
        raise NotAName(name) from None
    if not all(re.fullmatch(r"[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9_])?", label) for label in labels) or len(".".join(labels)) > 253:
        raise NotAName(name)
    return ".".join(labels)


def tidy(record_type, data):
    """One spelling per record, so views can be compared as sets."""
    if record_type == "TXT":
        parts = re.findall(r'"((?:[^"\\]|\\.)*)"', data)
        return "".join(parts) if parts else data
    data = " ".join(data.split())
    if record_type in ("CNAME", "NS", "PTR", "MX", "SRV", "SOA"):
        return " ".join(part.rstrip(".") if len(part) > 1 else part for part in data.lower().split(" "))
    return data.lower() if record_type in ("A", "AAAA") else data


def ordered(record_type, records):
    """Unique records; mail and service records by priority, the rest by text."""
    by_priority = record_type in ("MX", "SRV")
    return sorted(set(records), key=lambda r: (int(r.split()[0]) if by_priority and r.split()[0].isdigit() else 0, r))


async def resolver_view(client, source, name, record_type, unchecked=False):
    """`unchecked` turns DNSSEC checking off. It is used only to find name servers, never for the answer itself."""
    params = {"name": name, "type": record_type} | ({"cd": "1"} if unchecked else {})
    reading = await client.fetch(source, params=params, headers={"Accept": "application/dns-json"})
    reply = reading.json()
    if not isinstance(reply, dict) or "Status" not in reply:
        raise SourceDown(f"{reading.label} returned something unreadable")
    wanted, alias = dns.rdatatype.from_text(record_type), dns.rdatatype.CNAME
    rows = reply.get("Answer") or []
    hits = [row for row in rows if row["type"] == wanted]
    if record_type == "CNAME":  # only the alias of the name itself, not of names further along
        hits = [row for row in hits if row["name"].rstrip(".").lower() == name]
    return View(RESOLVERS[source], dns.rcode.to_text(reply["Status"]), ordered(record_type, (tidy(record_type, row["data"]) for row in hits)),
                [row["data"].rstrip(".").lower() for row in rows if row["type"] == alias and wanted != alias],
                min((row["TTL"] for row in hits), default=None), reading.evidence()), reply


async def zone_servers(client, name, labels_max):
    """(zone, [name server names]) from the closest parent that has NS records, up to the top-level domain."""
    labels = name.split(".")
    for cut in range(min(len(labels), labels_max)):
        zone = ".".join(labels[cut:])
        view, _ = await resolver_view(client, "doh-cloudflare", zone, "NS", unchecked=True)
        if view.records and not view.alias:
            return zone, view.records
    raise SourceDown(f"no name servers were found for {name}")


async def nameserver_view(client, server, name, record_type):
    view, _ = await resolver_view(client, "doh-cloudflare", server, "A", unchecked=True)
    if not view.records:
        raise SourceDown(f"name server {server} has no IPv4 address")
    if not all(is_public(address) for address in view.records):
        raise Blocked(f"name server {server} has an address that is not public")
    message, when = await client.ask_nameserver(view.records[0], name, record_type)
    wanted = dns.rdatatype.from_text(record_type)
    status = dns.rcode.to_text(message.rcode())
    if not message.flags & dns.flags.AA and not message.answer:
        raise SourceDown(f"name server {server} did not answer with authority")
    hits, alias, ttl = [], [], None
    for rrset in message.answer:
        if rrset.rdtype == wanted and (record_type != "CNAME" or rrset.name.to_text(True).lower() == name):
            hits += [tidy(record_type, item.to_text()) for item in rrset]
            ttl = rrset.ttl
        elif rrset.rdtype == dns.rdatatype.CNAME:
            alias += [item.to_text().rstrip(".").lower() for item in rrset]
    evidence = {"source": f"authoritative name server {server}", "url": f"dns://{view.records[0]}/{name}?type={record_type}", "retrieved_at": when}
    return View(server, status, ordered(record_type, hits), alias, ttl, evidence)


async def authority(client, name, record_type, asked, labels_max):
    """Views from the zone's own servers, and the reason when there is none."""
    try:
        zone, servers = await zone_servers(client, name, labels_max)
    except SourceDown as reason:
        return None, [], str(reason)
    done = await asyncio.gather(*(nameserver_view(client, server, name, record_type) for server in servers[:asked]), return_exceptions=True)
    for item in done:
        if isinstance(item, Exception) and not isinstance(item, SourceDown | Blocked):
            raise item
    views = [item for item in done if isinstance(item, View)]
    return zone, views, "" if views else str(done[0])


async def look_up(client, name, record_type, asked, labels_max):
    """(zone, authoritative views, resolver views, reason there is no authoritative view, DNSSEC-validated by the resolvers)."""
    own, *public = await asyncio.gather(authority(client, name, record_type, asked, labels_max),
                                        *(resolver_view(client, source, name, record_type) for source in RESOLVERS), return_exceptions=True)
    for item in (own, *public):
        if isinstance(item, Exception) and not isinstance(item, SourceDown):
            raise item
    answered = [item for item in public if not isinstance(item, Exception)]
    zone, views, reason = own
    return zone, views, [view for view, _ in answered], reason, bool(answered) and all(reply.get("AD") for _, reply in answered)
