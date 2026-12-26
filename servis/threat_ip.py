"""Reputation of an IP address or domain: which public threat lists hold it now, and how many attacks were reported from it."""
import ipaddress
import re

from teras import namadomain, senarai
from teras.arah import led, only_first
from teras.balasan import missing, reply, unavailable
from teras.pagar import is_public

VERSION = "1.0.0"
METHOD = ("An IP address is looked up in Feodo Tracker (botnet servers), Spamhaus DROP (hijacked and criminal networks, by CIDR block), blocklist.de "
          "(attacks reported in the last 24 hours), IPsum (how many public blocklists hold it) and the Tor exit list. A domain is looked up in "
          "Phishing.Database and in two filtering resolvers (Cloudflare 1.1.1.2 and Quad9). malicious = at least one threat list holds it. The Tor "
          "exit list alone does not make an address malicious: many people share an exit.")
WHY_DISTINCT = "Names the lists that hold the address, the CIDR block and the number of attack reports, and keeps a Tor exit apart from a threat."
EXAMPLE = "Is 185.220.101.4 a malicious IP address?"
ADDRESS = re.compile(r"(?<![\w.:])(?:\d{1,3}(?:\.\d{1,3}){3}|(?=[0-9a-f:]*:[0-9a-f:]*:)[0-9a-f:]{3,39})(?![\w:]|\.\d)", re.I)
OTHER = re.compile(r"\b(?:CVE-\d{4}-\d{4,}|[0-9a-f]{32}|[0-9a-f]{40}|[0-9a-f]{64})\b", re.I)
NO_LIST = "Lists cover part of the internet's bad hosts: not being listed is not proof of safety."


def refanged(text):
    """"185[.]220[.]101[.]4" and "hxxp://" are the usual ways to write an indicator so that nobody opens it by mistake."""
    return re.sub(r"\bhxxp", "http", re.sub(r"\[(?:\.|dot)\]|\(\.\)", ".", text, flags=re.I), flags=re.I)


def subject(ask):
    """("ip" | "domain", value) or (None, what was written that is neither)."""
    text = refanged(ask.get("indicator") or ask.question)
    for found in ADDRESS.finditer(text):
        try:
            return "ip", str(ipaddress.ip_address(found.group()))
        except ValueError:
            return None, found.group()
    if name := namadomain.DOMAIN.search(text):
        return "domain", name.group()
    other = OTHER.search(text)
    return None, other.group() if other else ask.get("indicator")


def others(text, checked):
    """The other addresses a question names."""
    found = []
    for match in ADDRESS.finditer(refanged(text)):
        try:
            found.append(str(ipaddress.ip_address(match.group())))
        except ValueError:
            continue
    return [value for value in dict.fromkeys(found) if value != checked]


def report(question, what, rows, unread, notes):
    """The reply for an address or a name whose lists were read."""
    threats = [row for row in rows if row.threat]
    hits, exit_node = [row for row in threats if row.listed], any(row.listed for row in rows if not row.threat)
    if hits:
        text = f"Yes, {what} is reported as malicious: it is listed by {senarai.sentence(hits)}."
    else:
        text = f"No, {what} is not reported as malicious: none of the {len(threats)} threat lists read holds it."
    if exit_node:
        text += " It is also a Tor exit node." if hits else " It is a Tor exit node, an address that many anonymous users share."
    left = others(question, what)
    notes = [*only_first(what, left), *(f"Not read: {reason}." for reason in unread), *notes]
    return reply(led(question, text), verdict="listed" if hits else "tor_exit" if exit_node else "not_listed", method=METHOD,
                 confidence="partial" if left or (unread and not hits) else "agreed" if len(hits) > 1 or not hits else "single",
                 fields={"malicious": bool(hits)}, indicator=what, lists_flagging=len(hits), lists_read=len(threats), tor_exit=exit_node,
                 lists=senarai.table(rows), evidence=[item for row in rows for item in row.evidence], limitations=[*notes, NO_LIST])


async def answer(ask, client):
    kind, value = subject(ask)
    if kind is None:
        return missing([f"an IP address or a domain ({value} is neither)" if value else "the IP address or domain"], EXAMPLE, METHOD)
    if kind == "ip":
        if not is_public(value):
            return reply(f"{value} is not a public address, so no public threat list covers it.", verdict="not_public", method=METHOD, confidence="computed",
                         fields={"malicious": None}, indicator=value, limitations=["Private and reserved ranges are used again in every network (RFC 6890)."])
        rows, unread = await senarai.address_rows(client, value)
        notes = ["Feodo Tracker, IPsum and the Tor exit list hold IPv4 addresses only and were not asked."] if ":" in value else []
    else:
        try:
            value = namadomain.ascii_name(value)
        except namadomain.NotAName:
            return missing([f"a valid domain name ({value} is not one)"], EXAMPLE, METHOD)
        rows, unread = await senarai.name_rows(client, value)
        notes = ["A resolver's filter says that the name is blocked, not why."]
    if not any(row.threat for row in rows):
        return unavailable("none of the threat lists answered", METHOD)
    return report(ask.question, value, rows, unread, notes)
