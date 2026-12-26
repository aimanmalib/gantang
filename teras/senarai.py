"""Public threat lists: which of them hold an address or a name. Shared by url-lists and threat-ip.

A list file is searched as bytes for the whole line, so a name inside a longer name never counts. A list that does not answer is reported as unread,
never as clean.
"""
import asyncio
import ipaddress
import json
import re
from dataclasses import dataclass, field, replace

import dns.edns
import dns.rcode

from teras import namadomain
from teras.klien import SourceDown

BLOCKED_CODES = {15, 16, 17}   # extended DNS errors Blocked, Censored, Filtered (RFC 8914)


@dataclass(frozen=True)
class Row:
    """What one list says. `threat` false = the list describes, it does not accuse (the Tor exit list)."""
    key: str
    name: str
    listed: bool
    detail: str = ""
    count: int = 0
    threat: bool = True
    evidence: list = field(default_factory=list)


def has_line(body, line):
    """True when `line` is a whole line of the file. No copy is made: a list can be 10 MB."""
    at = body.find(line)
    while at >= 0:
        end = at + len(line)
        if (at == 0 or body[at - 1:at] == b"\n") and (end == len(body) or body[end:end + 1] in (b"\n", b"\r")):
            return True
        at = body.find(line, at + 1)
    return False


async def feodo(client, address):
    reading = await client.fetch("feodo")
    return Row("feodo", "Feodo Tracker", has_line(reading.body, address.encode()), "a botnet control server", evidence=[reading.evidence()])


async def drop(client, address):
    reading = await client.fetch("spamhaus-drop" if ":" not in address else "spamhaus-drop-v6")
    ip, block = ipaddress.ip_address(address), None
    for line in reading.body.splitlines():
        if b'"cidr"' in line:
            row = json.loads(line)
            if ip in ipaddress.ip_network(row["cidr"]):
                block = row
                break
    return Row("spamhaus-drop", "Spamhaus DROP", block is not None, f"inside {block['cidr']}, {block['sblid']}" if block else "", evidence=[reading.evidence()])


async def tor(client, address):
    reading = await client.fetch("tor-exits")
    return Row("tor-exits", "the Tor exit list", has_line(reading.body, address.encode()), threat=False, evidence=[reading.evidence()])


async def attacks(client, address):
    reading = await client.fetch("blocklist-de", params={"ip": address, "format": "json"})
    try:
        count = int(reading.json()["attacks"])
    except (KeyError, TypeError, ValueError):
        raise SourceDown(f"{reading.label} returned something unreadable") from None
    return Row("blocklist-de", "blocklist.de", count > 0, f"{count:,} attack{'s' * (count != 1)} reported in the last 24 hours", count, evidence=[reading.evidence()])


async def ipsum(client, address):
    reading = await client.fetch("ipsum")
    found = re.search(rb"(?m)^" + re.escape(address.encode()) + rb"\t(\d+)\s*$", reading.body)
    count = int(found[1]) if found else 0
    return Row("ipsum", "IPsum", count > 0, f"on {count} of the public blocklists it merges", count, evidence=[reading.evidence()])


async def gathered(calls):
    """(rows, [names of the lists that did not answer])."""
    done = await asyncio.gather(*calls, return_exceptions=True)
    for item in done:
        if isinstance(item, Exception) and not isinstance(item, SourceDown):
            raise item
    return [item for item in done if isinstance(item, Row)], [str(item) for item in done if isinstance(item, SourceDown)]


async def address_rows(client, address):
    """Feodo, Tor and IPsum hold IPv4 addresses only."""
    kinds = (drop, attacks) if ":" in address else (feodo, drop, attacks, ipsum, tor)
    return await gathered([kind(client, address) for kind in kinds])


async def phishing(client, host):
    parts = await asyncio.gather(client.fetch("phishing-domains-1"), client.fetch("phishing-domains-2"))
    names = {host, host.removeprefix("www."), f"www.{host}"}
    listed = any(has_line(part.body, name.encode()) for part in parts for name in names)
    return Row("phishing-database", "Phishing.Database", listed, "an active phishing domain", evidence=[part.evidence() for part in parts])


def has_page(written):
    """True for a link to a page; the list of links adds nothing to a bare host, which the other lists judge."""
    return bool(re.search(r"^h(?:tt|xx)ps?://[^/\s]+/[^\s]", written, re.I))


async def link(client, written):
    """The exact link, with or without its last slash, under http or https."""
    reading = await client.fetch("phishing-links")
    bare = re.sub(r"^h(?:tt|xx)ps?://", "", written, flags=re.I).split("#")[0].rstrip("/")
    host, slash, rest = bare.partition("/")
    listed = bool(slash) and any(has_line(reading.body, f"{scheme}://{host.lower()}/{rest}{end}".encode()) for scheme in ("http", "https") for end in ("", "/"))
    return Row("phishing-links", "Phishing.Database links", listed, "this exact link is an active phishing page", evidence=[reading.evidence()])


def told_blocked(comments):
    return any(int(code) in BLOCKED_CODES for text in comments for code in re.findall(r"EDE\((\d+)\)", str(text)))


async def cloudflare(client, host):
    reading = await client.fetch("cloudflare-filter", params={"name": host, "type": "A"}, headers={"Accept": "application/dns-json"})
    body = reading.json()
    comment = body.get("Comment") or []
    zero = any(row.get("data") == "0.0.0.0" for row in body.get("Answer") or [])
    return Row("cloudflare-filter", "Cloudflare 1.1.1.2", zero or told_blocked(comment if isinstance(comment, list) else [comment]), "blocked as malware",
               evidence=[reading.evidence()])


async def quad9(client, host):
    message, evidence = await client.ask_resolver("quad9", host, "A")
    codes = {int(option.code) for option in message.options if option.otype == dns.edns.OptionType.EDE}
    return Row("quad9", "Quad9", message.rcode() == dns.rcode.NXDOMAIN and bool(codes & BLOCKED_CODES), "blocked as a threat", evidence=[evidence])


async def name_rows(client, host, written=""):
    """`written` = the whole link; without one only the name is looked up."""
    return await gathered([kind(client, host) for kind in (phishing, cloudflare, quad9)] + ([link(client, written)] if has_page(written) else []))


async def addresses_of(client, host):
    """The view of a name at a resolver that filters nothing: every address it has, IPv4 first. Inside addresses are kept; the caller judges them."""
    (four, _), (six, _) = await asyncio.gather(*(namadomain.resolver_view(client, "doh-cloudflare", host, kind) for kind in ("A", "AAAA")))
    return replace(four, records=[*four.records, *six.records])


def sentence(rows):
    """"Spamhaus DROP (inside 1.2.3.0/24, SBL1) and IPsum (on 4 of ...)" for the rows that list it."""
    parts = [row.name + (f" ({row.detail})" if row.detail else "") for row in rows if row.listed]
    return " and ".join([", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts)


def table(rows):
    return [{"list": row.name, "listed": row.listed} | ({"detail": row.detail} if row.listed and row.detail else {}) for row in rows]
