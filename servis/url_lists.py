"""Is a link safe: which public lists and filtering resolvers flag its host, and how old the domain is. The link itself is never opened."""
import asyncio
import ipaddress
import re
from urllib.parse import urlsplit

from teras import namadomain, senarai
from teras.arah import only_first
from teras.balasan import missing, refused, reply, unavailable
from teras.klien import SourceDown
from teras.pagar import Blocked, is_public
from teras.rdap import registered

VERSION = "1.0.0"
METHOD = ("The host of the link is looked up in Phishing.Database (active phishing domains) and in two filtering resolvers (Cloudflare 1.1.1.2 and Quad9); "
          "the address it resolves to is looked up in Spamhaus DROP and Feodo Tracker. detections = how many of them flag it. The registration date comes "
          "from the registry over RDAP. Verdict: Malicious from two detections, or one on Phishing.Database; Suspicious on one detection or a domain "
          "younger than the limit in the configuration; Safe when nothing flags it; Unknown when the name does not exist.")
WHY_DISTINCT = "Never opens the link: counts the named lists that flag its host or address, and gives the domain's age from the registry itself."
EXAMPLE = "Is https://example.com/ safe to visit?"
URL = re.compile(r"\bh(?:tt|xx)ps?://[^\s<>\"'`]+", re.I)
LITERAL = re.compile(r"(?<![\w.:])\d{1,3}(?:\.\d{1,3}){3}(?![\w]|\.\d)")


def others(text, host):
    """The other hosts a question names; what stands inside a link is part of that link."""
    found = []
    for match in URL.finditer(text):
        try:
            found.append(urlsplit(re.sub(r"^hxxp", "http", match.group(), flags=re.I)).hostname or "")
        except ValueError:
            continue
    rest = URL.sub(" ", text)
    found += [match.group().rstrip(".").lower() for match in (*namadomain.DOMAIN.finditer(rest), *LITERAL.finditer(rest))]
    return [name for name in dict.fromkeys(found) if name and name != host.lower()]


def link(ask):
    """(the link as written, its host) or ("", "")."""
    text = re.sub(r"\[(?:\.|dot)\]", ".", ask.get("url") or ask.question, flags=re.I)
    found = URL.search(text)
    if found:
        written = found.group().rstrip(".,;:!?)]}")
        try:
            return written, urlsplit(re.sub(r"^hxxp", "http", written, flags=re.I)).hostname or ""
        except ValueError:
            return written, ""
    name = namadomain.DOMAIN.search(text) or LITERAL.search(text) or re.search(r"\blocalhost\b", text, re.I)
    return (name.group(), name.group().rstrip(".")) if name else ("", "")


async def address_hits(client, host):
    """(DNS view or None, rows of the lists that hold addresses, unread)."""
    try:
        literal = str(ipaddress.ip_address(host))
        view, found = None, [literal]
    except ValueError:
        view = await senarai.addresses_of(client, host)
        found = [address for address in view.records if is_public(address)]
    if not found:
        return view, [], []
    done = await asyncio.gather(*(senarai.gathered([senarai.drop(client, address), senarai.feodo(client, address)]) for address in found[:3]))
    best = {}
    for rows, _ in done:   # one row per list, a hit on any address first
        for row in rows:
            if row.key not in best or row.listed:
                best[row.key] = row
    return view, list(best.values()), list(dict.fromkeys(reason for _, unread in done for reason in unread))


async def age_of(client, host):
    """(domain, registration date, evidence) from the registry, or None when it does not say."""
    try:
        return await registered(client, host)
    except (SourceDown, Blocked):
        return None


def aged(days):
    return f"{days // 365} years ago" if days >= 730 else f"{days} day{'s' * (days != 1)} ago"


async def answer(ask, client):
    written, host = link(ask)
    if not host:
        return missing(["the link (URL)"], EXAMPLE, METHOD)
    literal, written_host = None, host
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        if "." not in host or host.rsplit(".", 1)[-1].lower() in ask.options["inside_suffixes"]:
            return refused(f"{host} is not a public internet name", METHOD)
        try:
            host = namadomain.ascii_name(host)
        except namadomain.NotAName:
            return missing([f"a link with a valid host name ({host} is not one)"], EXAMPLE, METHOD)
    if literal and not is_public(str(literal)):
        return refused(f"{host} is not a public address", METHOD)
    names = senarai.gathered([]) if literal else senarai.name_rows(client, host)
    (rows, unread), (view, more, missed), birth = await asyncio.gather(
        names, address_hits(client, host), age_of(client, host) if not literal else asyncio.sleep(0))
    rows, unread = rows + more, unread + missed
    if not rows:
        return unavailable("none of the lists answered", METHOD)
    hits = [row for row in rows if row.listed]
    days = (client.now().date() - birth[1]).days if birth else None
    exists = view is None or view.status != "NXDOMAIN"
    short = host.removeprefix("www.") in ask.options["shorteners"]
    young = days is not None and days < ask.options["young_days"]
    if len(hits) > 1 or any(row.key == "phishing-database" for row in hits):
        verdict = "Malicious"
    elif hits or young:
        verdict = "Suspicious"
    else:
        verdict = "Safe" if exists and not short else "Unknown"
    born = f"{birth[0]} was registered on {birth[1].day} {birth[1]:%B %Y}, {aged(days)}" if birth else ""
    if hits:
        text = f"No, {host} is not safe to visit: {len(hits)} of {len(rows)} lists flag it, {senarai.sentence(hits)}."
    elif not exists:
        text = f"Unknown: {host} does not exist in DNS, and 0 of {len(rows)} lists flag it."
    elif short:
        text = f"Unknown: {host} shortens links and this one was not opened, so where it leads is not known. 0 of {len(rows)} lists flag {host} itself."
    elif young:
        text = f"Be careful with {host}: 0 of {len(rows)} lists flag it, but {born}, and new domains are often used for phishing."
    else:
        text = f"Yes, {host} looks safe to visit: 0 of {len(rows)} lists flag it for phishing or malware" + (f", and {born}." if born else ".")
    left = others(re.sub(r"\[(?:\.|dot)\]", ".", ask.question, flags=re.I), written_host)
    notes = [*only_first(host, left), *(f"Not read: {reason}." for reason in unread), "The lists judge the host, not this page of it; the link was not opened.",
             *([] if birth else ["The registry gave no registration date, so the age of the domain is not known."])]
    if left or ((unread or short) and not hits):
        rule = "partial"
    else:
        rule = "single" if len(hits) == 1 else "differs" if young and not hits else "agreed"
    return reply(text, verdict=verdict, method=METHOD, confidence=rule,
                 fields={"url": written, "detections": len(hits), "summary": text, "safe": None if verdict == "Unknown" else verdict == "Safe"},
                 host=host, lists_read=len(rows), lists=senarai.table(rows), registered=birth[1] if birth else None, domain_age_days=days,
                 evidence=[item for row in rows for item in row.evidence] + ([birth[2]] if birth else []), limitations=notes)

