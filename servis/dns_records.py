"""DNS records: what the zone's own name servers say, compared with two public resolvers."""
import asyncio
import ipaddress
import re

from teras import arah, lalu, namadomain, rekodnama
from teras.balasan import missing, refused, reply, unavailable
from teras.klien import SourceDown
from teras.pagar import Blocked, is_public

VERSION = "1.1.1"
METHOD = ("The name is asked at the zone's own name servers and at two public resolvers. has_record is true when at least one record of the asked type comes back; "
          "the authoritative answer decides when they differ. A question for an SPF, DMARC or DKIM record counts only a text record of that kind. "
          "Only the records of now can be read, not those of a past day.")
WHY_DISTINCT = "Asks the authoritative servers directly and compares them with two resolvers, so a stale cache or a failed DNSSEC check is visible."
EXAMPLE = "Does example.com have an MX record?"
TYPES = ("AAAA", "CNAME", "MX", "NS", "TXT", "SOA", "CAA", "SRV", "PTR", "DS", "A")
WORDS = {"MX": r"mail (?:server|exchanger?|host|record)s?", "NS": r"name ?servers?", "TXT": r"spf|dmarc|dkim|text records?", "AAAA": r"ipv6",
         "CAA": r"certificat\w+ authorit\w+", "SOA": r"start of authority", "CNAME": r"canonical name|alias", "PTR": r"reverse (?:dns|lookup)",
         "DS": r"dnssec|delegation signer", "A": r"ipv4|ip address(?:es)?"}
IP = re.compile(r"(?<![\w.:])(?:\d{1,3}(?:\.\d{1,3}){3}|(?=[0-9a-f:]*:[0-9a-f]*:)[0-9a-f:]{3,39})(?![\w:]|\.\d)", re.I)
RESOLVER_BEFORE = re.compile(r"(?:using|via|from|through|resolver|@)\s*(?:\w+\s+)?$"
                             r"|\b(?:quer(?:y|ied|ying)|ask(?:ed|ing)?|lookup|request|using|via|through|resolver)\b"
                             r"(?:[^.?!]|\.(?=\w)){0,60}\b(?:Cloudflare|Google|Quad9|OpenDNS|resolver)\b[^.?!\w]{0,3}(?:at\s+)?$", re.I)
EXPECTS = re.compile(r"\b(?:to|contains?|includes?|equals?|matche?s?|is|be|as|with)\b[^?]*$", re.I)
SETS_SHOWN = 12   # records of all parties together that are still written out when the parties differ
ARTICLE = {"A": "an A", "AAAA": "an AAAA", "MX": "an MX", "NS": "an NS", "SOA": "an SOA", "SRV": "an SRV"}


def addresses(text):
    found = []
    for match in IP.finditer(text):
        try:
            found.append((match.start(), str(ipaddress.ip_address(match.group()))))
        except ValueError:
            continue
    return found


def understand(ask, max_names):
    """(names, types, expected values)."""
    text = ask.question
    asked = ask.get("record_type").upper()
    names = [(m.start(), m.group().rstrip(".")) for m in namadomain.DOMAIN.finditer(text)]
    rest = namadomain.DOMAIN.sub(lambda m: " " * len(m.group()), text)
    ips = [(at, ip) for at, ip in addresses(text) if not RESOLVER_BEFORE.search(text[:at])]
    types = rekodnama.types(asked, rest) if asked in TYPES else []
    if not types:
        upper = [(m.start(), m.group()) for m in re.finditer(rf"\b(?:{'|'.join(TYPES)})\b", rest)]
        lower = [(m.start(), m.group().upper()) for m in re.finditer(rf"\b(?:{'|'.join(TYPES[:-1])})\b", rest, re.I)]
        words = [(m.start(), kind) for kind, pattern in WORDS.items() for m in re.finditer(rf"\b(?:{pattern})\b", rest, re.I)]
        types = list(dict.fromkeys(kind for _, kind in sorted({*upper, *lower}))) or list(dict.fromkeys(kind for _, kind in sorted(words)))
    given = ask.get("name")
    if given:
        host = re.sub(r"^[a-z]+://", "", given, flags=re.I).split("/")[0].split("@")[-1]
        subjects = rekodnama.subjects(host, [name for _, name in names], text, asked)
        known = {host.lower().rstrip("."), *(name.lower() for name in subjects)}
        expected = [name for _, name in names if name.lower() not in known] if names and EXPECTS.search(text) else []
    elif names:
        subjects, expected = [names[0][1]], []
        for (before, previous), (at, name) in zip(names, names[1:], strict=False):
            (expected if expected or EXPECTS.search(text[before + len(previous):at]) else subjects).append(name)
    else:
        subjects, expected, ips = [ip for _, ip in ips[:1]], [], ips[1:]
    expected += [ip for _, ip in ips if ip not in subjects]
    expected += re.findall(r"[\"“']([^\"”']{3,})[\"”']", text) if "TXT" in types else []
    if re.search(r"\bdmarc\b", rest, re.I) and not asked and not given:
        subjects = [name if name.lower().startswith("_dmarc.") else f"_dmarc.{name}" for name in subjects]
    return list(dict.fromkeys(subjects))[:max_names], types, expected


def one_form(view):
    """The view with its DS records in one spelling: key tag, algorithm, digest type, digest in capitals without spaces."""
    parts = [record.split() for record in view.records]
    view.records = sorted({" ".join([*part[:3], "".join(part[3:]).upper()]) for part in parts})
    return view


async def signer(client, name, asked, labels_max):
    """As `namadomain.look_up`, for DS records: the parent zone holds them, so its name servers are asked and not those of the name itself."""
    public = await asyncio.gather(*(namadomain.resolver_view(client, source, name, "DS") for source in namadomain.RESOLVERS), return_exceptions=True)
    zone, own, reason = None, [], ""
    try:
        zone, servers = await namadomain.zone_servers(client, name.split(".", 1)[-1], labels_max)
        own = await asyncio.gather(*(namadomain.nameserver_view(client, server, name, "DS") for server in servers[:asked]), return_exceptions=True)
    except SourceDown as failed:
        reason = str(failed)
    for item in (*public, *own):
        if isinstance(item, BaseException) and not isinstance(item, SourceDown | Blocked):
            raise item
    held = [one_form(item) for item in own if isinstance(item, namadomain.View)]
    answered = [item for item in public if not isinstance(item, BaseException)]
    return (zone, held, [one_form(view) for view, _ in answered], reason or ("" if held else str(own[0]) if own else "no server was asked"),
            bool(answered) and all(body.get("AD") for _, body in answered))


def reverse_name(address):
    if not is_public(address):
        raise ValueError(address)
    return ipaddress.ip_address(address).reverse_pointer


def describe(name, kind, own, public, reason, signed):
    """(has_record, records, agreement rule, sentences) for one name and type."""
    views = own + public
    lead = next((v for v in views if v.records), views[0])
    # An alias to another zone is all the zone's own server can say; the resolvers then follow it to the end.
    complete = [v for v in own if v.records or not v.alias]
    has = bool(complete[0].records) if complete else any(v.records for v in views)
    records = (complete[0].records if complete else []) or lead.records if has else []
    if has:
        said = f"{name} has {len(records)} {kind} record{'s' if len(records) != 1 else ''}: {'; '.join(records)}" + (f" (TTL {lead.ttl} s)" if lead.ttl is not None else "")
    elif all(v.status == "NXDOMAIN" for v in views):
        said = f"{name} has no {kind} record: the name does not exist (NXDOMAIN)"
    else:
        said = f"{name} has no {kind} record: the name exists but holds none of that type"
    alias = next((v.alias for v in views if v.alias), [])
    notes = [f"It is an alias: {' -> '.join([name, *alias])}."] if alias else []
    if kind == "MX" and records == ["0 ."]:
        notes.append("That is a null MX: the domain states that it accepts no mail.")
    if kind == "DS":
        notes.append("The parent zone lists a key for it, so the domain is signed with DNSSEC." if has else
                     "Without a DS record in the parent zone, resolvers treat the domain as unsigned.")
    if kind in ("A", "AAAA") and not all(is_public(ip) for ip in records):
        notes.append("The published address is not a public one. No connection was made to it.")
    failed = [v.who for v in public if v.status == "SERVFAIL"]
    differs = [v for v in views if v.status != "SERVFAIL" and bool(v.records) != has and not (v in own and v.alias)]
    sets = {tuple(v.records) for v in views if v.records}
    if failed and has:
        notes.append(f"{' and '.join(failed)} refused to answer (SERVFAIL) although the zone's own server has the record, which usually means the DNSSEC check fails.")
    if differs:
        notes.append("The parties disagree: " + ", ".join(f"{v.who} returns {len(v.records)} record(s)" for v in views) + ".")
    elif len(sets) > 1:
        told = dict.fromkeys(f"{v.who} {', '.join(v.records)}" + (f" (TTL {v.ttl} s)" if v.ttl is not None else "") for v in views if v.records)
        notes.append("Each party returned a different set, which is normal for names that rotate or answer by region"
                     + (f": {'; '.join(told)}." if sum(len(v.records) for v in views) <= SETS_SHOWN else "."))
    whose = f"The authoritative server{'s' if len(own) > 1 else ''} {' and '.join(v.who for v in own)}" if own else ""
    if own and not differs and not failed and len(sets) <= 1:
        notes.append(f"{whose} and the resolvers {' and '.join(v.who for v in public)} agree." if public else f"{whose} answered; the public resolvers did not.")
    elif own:
        notes.append(f"{whose} answered directly.")
    else:
        notes.append(f"No authoritative answer: {reason}.")
    if signed:
        notes.append("The resolvers validated the answer with DNSSEC.")
    rule = "differs" if differs or failed else "agreed" if own and public else "single"
    return has, records, rule, said, notes


def rest_of(text):
    """The question without its names and addresses, whose figures are no dates."""
    return IP.sub(" ", namadomain.DOMAIN.sub(" ", text))


async def answer(ask, client):
    settings = ask.options
    names, types, expected = understand(ask, settings["max_names"])
    if ask.get("record_type") and ask.get("record_type").upper() not in TYPES:
        return missing([f"a supported record type ({', '.join(sorted(TYPES))})"], EXAMPLE, METHOD)
    if not names:
        return missing(["the domain name"], EXAMPLE, METHOD)
    jobs = []
    for name in names:
        if IP.fullmatch(name) and addresses(name):
            try:
                jobs.append((reverse_name(name), "PTR"))
            except ValueError:
                return refused(f"{name} is not a public address", METHOD)
            continue
        try:
            clean = namadomain.ascii_name(name)
        except namadomain.NotAName:
            return missing(["a valid domain name"], EXAMPLE, METHOD)
        jobs += [(clean, kind) for kind in types or ["A"]]
    results = await asyncio.gather(*(signer(client, name, settings["nameservers_asked"], settings["zone_labels_max"]) if kind == "DS" else
                                       namadomain.look_up(client, name, kind, settings["nameservers_asked"], settings["zone_labels_max"]) for name, kind in jobs))
    rows, sentences, notes, evidence, rules = [], [], [], [], []
    for (name, kind), (zone, own, public, reason, signed) in zip(jobs, results, strict=True):
        usable = [v for v in public if v.status in ("NOERROR", "NXDOMAIN")]
        if not own and not usable:
            if len(jobs) == 1:
                return unavailable(f"neither the name servers of {name} nor the public resolvers gave a usable answer", METHOD)
            sentences.append(f"{name} {kind} could not be read")
            rules.append("partial")
            continue
        has, records, rule, said, more = describe(name, kind, own, public, reason, signed)
        if kind == "TXT" and (sought := rekodnama.sought(name, ask.question)) and has:
            has, said = rekodnama.picked(sought, name, records, ask.question)
        if kind == "MX" and has and len(records) > 1 and rekodnama.FIRST.search(ask.question):
            more.insert(0, rekodnama.tried_first(records))
        sentences.append(said)
        notes += [f"{kind}: {note}" for note in more] if len(jobs) > 1 else more
        rules.append(rule)
        evidence += [v.evidence for v in own + public]
        rows.append({"name": name, "type": kind, "has_record": has, "records": records, "zone": zone,
                     "views": [{"who": v.who, "status": v.status, "records": v.records} for v in own + public]})
    if not rows:
        return unavailable("none of the names could be read", METHOD)
    first = rows[0]
    verdict, matches, head = ("record_found" if first["has_record"] else "no_record"), None, ("Yes. " if first["has_record"] else "No. ")
    if expected:
        held = " ".join(record for row in rows for record in [*row["records"], *next((v.alias for v in results[0][1] + results[0][2] if v.alias), [])]).lower()
        words = held.split()
        absent = [value for value in expected if value.lower().rstrip(".") not in (held if re.search(r"[ =:]", value) and value not in words else words)]
        matches = not absent
        verdict = "matches" if matches else "does_not_match"
        head = "Yes, it matches. " if matches else f"No, {' and '.join(absent)} is not in the answer. "
    elif len(rows) > 1 and len({row["has_record"] for row in rows}) > 1:
        head = ""
    if first["has_record"] and not expected and rekodnama.SHOWS.match(arah.asked(ask.question) or ask.question):
        head = ""   # "what are", "list": there is nothing to say yes to
    limitations = ["A reading at one moment from one location; names that answer by region can differ elsewhere."]
    past = lalu.asked(rest_of(ask.question), client.now())
    if past and past.moment:
        day = f"{past.moment:%-d %B %Y}"
        old = (client.now() - past.moment).days > settings["recent_days"]
        head = "" if old else head
        if old:
            notes.append(f"Read on {client.now():%-d %B %Y}; DNS keeps no history, so those of {day} cannot be read.")
            rules.append("partial")
        else:
            sentences[-1] += f", as read on {client.now():%-d %B %Y}"
            limitations.append(f"Only the records of now can be read; those of {day}, which the question names, may have been others.")
    text = head + ". ".join(sentences) + ". " + " ".join(dict.fromkeys(notes))
    rule = min(rules, key=["partial", "single", "differs", "agreed"].index)
    extra = {} if matches is None else {"matches": matches, "expected": expected}
    return reply(text, method=METHOD, confidence=rule, verdict=verdict, fields={"has_record": first["has_record"]}, name=first["name"], record_type=first["type"],
                 records=first["records"], lookups=rows, evidence=evidence, limitations=limitations, **extra)
