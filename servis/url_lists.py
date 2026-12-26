"""Is a link safe: which public lists and filtering resolvers flag its host, and how old the domain is. The link itself is never opened."""
import asyncio
import ipaddress
import re
import socket
from urllib.parse import urlsplit

from teras import namadomain, senarai, tanda
from teras.arah import only_first
from teras.balasan import missing, refused, reply, unavailable
from teras.klien import SourceDown
from teras.pagar import Blocked, is_public
from teras.rdap import registered

VERSION = "2.1.0"
METHOD = ("The link itself is looked up in Phishing.Database (active phishing links), its host in the same project's phishing domains and in two filtering "
          "resolvers (Cloudflare 1.1.1.2 and Quad9); "
          "the address it resolves to is looked up in Spamhaus DROP and Feodo Tracker. detections = how many of them flag it. The registration date comes "
          "from the registry over RDAP. Verdict: Malicious from two detections, or one on Phishing.Database; Suspicious on one detection, a domain "
          "younger than the limit in the configuration, or a sign in the link (a brand's name on another domain, a name before an @, a program on a bare "
          "address); Safe when nothing flags it; Unknown when the name does not exist or has no address, "
          "and for a link shortener. A name that points to an address that is not public is refused. A scan result "
          "given in the question is read as given: Malicious from two detections, Suspicious on one, else Safe. "
          "The answer names the link, the verdict and the number of detections.")
WHY_DISTINCT = "Never opens the link: counts the named lists that flag the link, its host or its address, and gives the domain's age from the registry itself."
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


def as_address(host):
    """The IP address a host stands for, or None for a name. Browsers also read 127.1, 0x7f.0.0.1 and 2130706433 as addresses."""
    host = host.rstrip(".")
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        if not re.fullmatch(r"0x[0-9a-f]*|\d+", host.rsplit(".", 1)[-1], re.I):
            return None
    try:
        return ipaddress.ip_address(socket.inet_aton(host))
    except OSError:
        return None


async def address_hits(client, addresses):
    """(rows of the lists that hold addresses, unread). IPv6 is looked up only for a host without IPv4."""
    found = [address for address in addresses if ":" not in address] or addresses
    done = await asyncio.gather(*(senarai.gathered([senarai.drop(client, address), senarai.feodo(client, address)]) for address in found[:3]))
    best = {}
    for rows, _ in done:   # one row per list, a hit on any address first
        for row in rows:
            if row.key not in best or row.listed:
                best[row.key] = row
    return list(best.values()), list(dict.fromkeys(reason for _, unread in done for reason in unread))


async def age_of(client, host):
    """(domain, registration date, evidence) from the registry, or None when it does not say."""
    try:
        return await registered(client, host)
    except (SourceDown, Blocked):
        return None


def aged(days):
    return f"{days // 365} years ago" if days >= 730 else f"{days} day{'s' * (days != 1)} ago"


def named(written, host):
    """The link as the question wrote it, so that it is clear what was judged; the host alone for a very long one."""
    return written if len(written) <= 160 else f"the link on {host}"


def detections(count):
    return f"{count} detection{'s' * (count != 1)}"


def stated(written, host, count, engines):
    """The verdict on a scan result that the question gives."""
    verdict = "Malicious" if count > 1 else "Suspicious" if count else "Safe"
    by = f"{count} of {engines} engines flag it" if engines else f"{count} engine{'s' * (count != 1)} flag{'s' * (count == 1)} it"
    shown = named(written, host)
    text = f"{f'Yes, {shown} looks safe' if verdict == 'Safe' else f'No, {shown} is not safe'}. Verdict: {verdict}, {detections(count)}; {by}."
    return reply(text, verdict=verdict, method=METHOD, confidence="computed", host=host,
                 fields={"url": written, "detections": count, "summary": text, "safe": verdict == "Safe"},
                 limitations=["The number of detections is the one in the question; no list was asked.",
                              "Engines that agree often share a source, and a new page may not be flagged yet."])


async def answer(ask, client):
    written, host = link(ask)
    if not host:
        return missing(["the link (URL)"], EXAMPLE, METHOD)
    literal, written_host = as_address(host), host
    if literal is None:
        if "." not in host or host.rsplit(".", 1)[-1].lower() in ask.options["inside_suffixes"]:
            return refused(f"{host} is not a public internet name", METHOD)
        try:
            host = namadomain.ascii_name(host)
        except namadomain.NotAName:
            return missing([f"a link with a valid host name ({host} is not one)"], EXAMPLE, METHOD)
    if literal and not is_public(str(literal)):
        return refused(f"{host} is not a public address", METHOD)
    view = None if literal else await senarai.addresses_of(client, host)
    addresses = [str(literal)] if literal else view.records
    if not all(is_public(address) for address in addresses):
        return refused(f"{host} points to an address that is not public", METHOD)
    if given := tanda.scanned(ask.question):
        return stated(written, host, *given)
    names = senarai.gathered([senarai.link(client, written)] if senarai.has_page(written) else []) if literal else senarai.name_rows(client, host, written)
    (rows, unread), (more, missed), birth = await asyncio.gather(
        names, address_hits(client, addresses), age_of(client, host) if not literal else asyncio.sleep(0))
    rows, unread = rows + more, unread + missed
    if not rows:
        return unavailable("none of the lists answered", METHOD)
    hits = [row for row in rows if row.listed]
    days = (client.now().date() - birth[1]).days if birth else None
    exists = view is None or view.status != "NXDOMAIN"
    reached = bool(addresses)
    short = host.removeprefix("www.") in ask.options["shorteners"]
    young = days is not None and days < ask.options["young_days"]
    odd = tanda.signs(written, host, literal, ask.options)
    if len(hits) > 1 or any(row.key in ("phishing-database", "phishing-links") for row in hits):
        verdict = "Malicious"
    elif hits or young or odd:
        verdict = "Suspicious"
    else:
        verdict = "Safe" if reached and not short else "Unknown"
    born = f"{birth[0]} was registered on {birth[1].day} {birth[1]:%B %Y}, {aged(days)}" if birth else ""
    shown = named(written, host)
    if hits:
        text = f"No, {shown} is not safe. Verdict: {verdict}, {detections(len(hits))} on {len(rows)} lists ({senarai.sentence(hits)})."
    elif odd:
        text = f"No, {shown} looks suspicious: {odd[0]}. Verdict: Suspicious, 0 detections on {len(rows)} lists."
    elif not exists:
        text = f"Unknown: {host} does not exist in DNS, and 0 of {len(rows)} lists flag it."
    elif not reached:
        text = f"Unknown: {host} has no address in DNS, so no site answers there, and 0 of {len(rows)} lists flag it."
    elif short:
        text = f"Unknown: {host} shortens links and this one was not opened, so where it leads is not known. 0 of {len(rows)} lists flag {host} itself."
    elif young:
        text = f"Be careful with {host}: 0 of {len(rows)} lists flag it, but {born}, and new domains are often used for phishing."
    else:
        text = f"Yes, {shown} looks safe. Verdict: Safe, 0 detections; none of the {len(rows)} phishing and malware lists read flags it."
    left = others(re.sub(r"\[(?:\.|dot)\]", ".", ask.question, flags=re.I), written_host)
    notes = [*only_first(host, left), *(f"Not read: {reason}." for reason in unread), "The lists judge the host, and one of them the exact link; the page was not opened.",
             *([f"{born}."] if birth else ["The registry gave no registration date, so the age of the domain is not known."])]
    open_to_all = tanda.on_shared(host, ask.options)
    notes += [f"Anybody can put a page on {host}; only a link that a list names is known to be bad."] if open_to_all and not hits else []
    if left or ((unread or short or (open_to_all and not odd)) and not hits):
        rule = "partial"
    else:
        rule = "single" if len(hits) == 1 else "differs" if (young or odd) and not hits else "agreed"
    return reply(text, verdict=verdict, method=METHOD, confidence=rule,
                 fields={"url": written, "detections": len(hits), "summary": text, "safe": None if verdict == "Unknown" else verdict == "Safe"},
                 host=host, lists_read=len(rows), lists=senarai.table(rows), registered=birth[1] if birth else None, domain_age_days=days,
                 evidence=[item for row in rows for item in row.evidence] + ([birth[2]] if birth else []), limitations=notes)

