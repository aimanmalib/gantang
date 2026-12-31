"""Reputation of an IP address or domain: which public threat lists hold it now, and how many attacks were reported from it."""
import ipaddress
import re

from teras import imbasport, namadomain, senarai, tarikh, telemetriip
from teras.arah import asked, led, only_first, plain_lead
from teras.balasan import missing, reply, unavailable
from teras.pagar import is_public
from teras.soalan import MONTH

VERSION = "1.1.0"
METHOD = ("An IP address is looked up in Feodo Tracker (botnet servers), Spamhaus DROP (hijacked and criminal networks, by CIDR block), blocklist.de "
          "(attacks reported in the last 24 hours), IPsum (how many public blocklists hold it) and the Tor exit list. A domain is looked up in "
          "Phishing.Database and in two filtering resolvers (Cloudflare 1.1.1.2 and Quad9). malicious = at least one threat list holds it. The Tor "
          "exit list alone does not make an address malicious: many people share an exit. Evidence that the question gives itself (an abuse confidence, attack "
          "counts, the return code of a DNS blocklist, a "
          "published indicator with a conclusion) is weighed first, in the verdict words the question offers.")
WHY_DISTINCT = "Names the lists that hold the address, the CIDR block and the number of attack reports, and keeps a Tor exit apart from a threat."
EXAMPLE = "Is 185.220.101.4 a malicious IP address?"
ADDRESS = re.compile(r"(?<![\w.:])(?:\d{1,3}(?:\.\d{1,3}){3}(?!\w|\.\d)|(?=[0-9a-f:]*:[0-9a-f:]*:)[0-9a-f:]{3,39}(?![\w:]|\.\d))", re.I)
OTHER = re.compile(r"\b(?:CVE-\d{4}-\d{4,}|[0-9a-f]{32}|[0-9a-f]{40}|[0-9a-f]{64})\b", re.I)
WAS = re.compile(r"\b(?:was|were|did|had|been|held|as of)\b", re.I)
IS = re.compile(r"\W*(?:is|are|does|do|can|should)\b", re.I)
WHEN = re.compile(rf"(?:\b(?:on|in|during|as of|since|before|by|around)\s+)?(?:{tarikh.DATE.pattern}|\b{MONTH}\.?\s+20\d\d\b"
                  r"|(?:(?<=in )|(?<=during )|(?<=since ))20\d\d\b|\byesterday\b|\blast\s+(?:week|month|year|spring|summer|autumn|fall|winter|\w{3,6}day)\b"
                  r"|\b(?:a|one|two|three|\d{1,3})\s+(?:day|week|month|year)s?\s+ago\b)", re.I)
TOR = re.compile(r"\bTor\b", re.I)
THREAT = re.compile(r"\b(?:malicious|threat\w*|safe|bad|dangerous|reputation|abus\w*|attack\w*|block\s?list\w*|blacklist\w*)\b", re.I)
HOSTED = re.compile(r"\b(?:malware|botnet|c2|phishing|ransomware|scanner|spam\w*)\b", re.I)
EVER = re.compile(r"\bever\b|\bin the past\b|\bpreviously\b", re.I)
ANY = re.compile(r"\b(?:any|other|elsewhere|all)\b", re.I)
FOR_ADDRESSES, FOR_NAMES = ("feodo", "spamhaus-drop", "blocklist-de", "ipsum"), ("phishing-database", "cloudflare-filter", "quad9")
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


def past_day(question, today):
    """The past day or period a question asks about ("on 14 March 2025"), or None when it asks about now. A date in another sentence is only told."""
    put = asked(question) or question
    found = WHEN.search(put)
    if not found or not WAS.search(put) or (IS.match(put) and not re.search(r"\bas of\b", put, re.I)):
        return None
    if any(day == today for _, day in tarikh.dates(found.group(), today)):
        return None
    return found.group().strip()


def list_not_read(question, names):
    """The list or database a question asks for by name that this service does not read, or None."""
    put = asked(question) or question
    written = {name: re.escape(name).replace("Spamhaus", "(?:Spamhaus)?").replace("\\ ", " ?") for name in names or ()}
    return next((name for name, words in written.items() if re.search(rf"(?<!\w){words}(?!\w)", put, re.I)), None)


def one_list(question, what, rows, rule):
    """The first sentence for a question about one list ("Is it on blocklist.de?", "Is it a Tor exit?"), or None."""
    put, held = (asked(question) or question).replace(what, " "), {row.key: row for row in rows}
    if TOR.search(put) and not THREAT.search(put) and "." in what:
        exits = held.get("tor-exits")
        if exits is None:
            return f"It cannot be told whether {what} is a Tor exit node: the Tor exit list {'did not answer' if ADDRESS.fullmatch(what) else 'holds addresses, not names'}."
        if exits.listed:
            return f"Yes, {what} is a Tor exit node: it is on the Tor exit list."
        if re.search(r"\bexit", put, re.I):
            return f"No, {what} is not on the Tor exit list now."
        return f"{what} is not a Tor exit node; relays that are no exits are not on the list read."
    if TOR.search(put) and not THREAT.search(put):
        return f"It cannot be told whether {what} is a Tor exit node: the list read holds IPv4 addresses only."
    if name := list_not_read(question.replace(what, " "), rule.get("other_lists")):
        return f"It cannot be told whether {what} is on {name}: that list is not read here."
    if re.search(r"\bhow many\b[^?]{0,40}\blists?\b|\bhow many\b[^?]{0,40}lists?\b", put, re.I):
        threats = [row for row in rows if row.threat]
        count = sum(row.listed for row in threats)
        return f"{count} of the {len(threats)} threat lists read {'holds' if count == 1 else 'hold'} {what}."
    keys = FOR_ADDRESSES if ADDRESS.fullmatch(what) else FOR_NAMES
    key = next((key for key in keys if re.search(rule.get("own_lists", {}).get(key, r"(?!)"), put, re.I)), None)
    if key is None or ANY.search(put):
        return None
    if key not in held:
        return f"It cannot be told whether {what} is on that list: it could not be read."
    row = held[key]
    if row.listed:
        return f"Yes, {what} is listed by {senarai.sentence([row])}."
    if key == "spamhaus-drop" and not re.search(r"\bDROP\b", put, re.I):
        return f"{what} is not on Spamhaus DROP, the one Spamhaus list read here; its other lists are not read, so it cannot be told whether they hold it."
    return f"No, {what} is not listed by {row.name} now."


def report(question, what, rows, unread, notes, rule, today):
    """The reply for an address or a name whose lists were read."""
    threats = [row for row in rows if row.threat]
    hits, exit_node = [row for row in threats if row.listed], any(row.listed for row in rows if not row.threat)
    if hits:
        text = f"Yes, {what} is reported as malicious: it is listed by {senarai.sentence(hits)}."
    else:
        text = f"No, {what} is not reported as malicious: none of the {len(threats)} threat lists read holds it."
    if exit_node:
        text += " It is also a Tor exit node." if hits else " It is a Tor exit node, an address that many anonymous users share."
    when = past_day(question, today) or ("at an earlier time" if EVER.search(asked(question) or question) and not hits else None)
    if when:
        text = f"It cannot be told whether {what} was listed {when}: the lists are read as they stand now, and they hold no past days. Now: {plain_lead(text)}"
    elif first := one_list(question, what, rows, rule):
        text = f"{first} {plain_lead(text).removesuffix(' It is also a Tor exit node.') if TOR.search(first) else plain_lead(text)}"
    vague = "cannot be told" in text
    left = others(question, what)
    notes = [*only_first(what, left), *(f"Not read: {reason}." for reason in unread), *notes]
    return reply(led(question, text), verdict="past_not_held" if when else "listed" if hits else "tor_exit" if exit_node else "not_listed", method=METHOD,
                 confidence="partial" if left or vague or (unread and not hits) else "agreed" if len(hits) > 1 or not hits else "single",
                 fields={"malicious": None if when else bool(hits)}, indicator=what, lists_flagging=len(hits), lists_read=len(threats), tor_exit=exit_node,
                 lists=senarai.table(rows), evidence=[item for row in rows for item in row.evidence], limitations=[*notes, NO_LIST])


def given(value, told, kind):
    """The reply for a question that brings its own evidence."""
    text, bad = told
    return reply(text, verdict=kind, method=METHOD, confidence="partial", fields={"malicious": bad if kind != "conclusion" else None}, indicator=value,
                 **({"supported": bad} if kind == "conclusion" else {}), limitations=["Weighed from what the question states; the figures and quotations were not checked."])


async def answer(ask, client):
    if rows := imbasport.read(ask.question):
        text, worst = imbasport.told(rows)
        return reply(text, verdict=worst or "not_listed", method=METHOD, confidence="computed" if worst else "partial", fields={"malicious": None}, indicator=None,
                     services=[{"port": port, "runs": what, "weakness": row and row["cve"], "severity": row and row["severity"]} for port, what, row in rows],
                     limitations=["Read from the scan in the question; nothing was scanned.", "Only a short list of well-known weak versions is kept here."])
    kind, value = subject(ask)
    if kind is None:
        return missing([f"an IP address or a domain ({value} is neither)" if value else "the IP address or domain"], EXAMPLE, METHOD)
    if kind == "ip":
        if told := telemetriip.by_code(refanged(ask.question)):
            return given(next(iter(others(ask.question, value)), value) if telemetriip.CODE.fullmatch(value) else value, told, "return_code")
        if told := telemetriip.by_publication(ask.question, value):
            return given(value, told, "conclusion")
        if told := telemetriip.by_telemetry(ask.question, value):
            return given(value, told, "telemetry")
        if not is_public(value):
            inside = ipaddress.ip_address(value).is_private and (THREAT.search(ask.question) or HOSTED.search(ask.question))
            return reply(f"No (malicious: false): {value} is a private address, used again inside every local network, so it cannot be a botnet or malware host on the "
                f"internet and "
                         "no public threat list covers it. If it behaves badly, look at the device behind it." if inside else
                         f"{value} is not a public address, so no public threat list covers it.", verdict="not_public", method=METHOD, confidence="computed",
                         fields={"malicious": False if inside else None}, indicator=value, limitations=["Private and reserved ranges are used again in every network (RFC "
                             r"6890)."])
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
    return report(ask.question, value, rows, unread, notes, ask.options, client.now().date())
