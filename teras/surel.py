"""Mail authentication records read from DNS: SPF (RFC 7208, with its count of DNS-querying terms), DMARC (RFC 7489) and DKIM keys (RFC 6376)."""
import asyncio
import re

from teras import lalu, namadomain
from teras.klien import SourceDown

SPF_COUNTED = re.compile(r"^[+~?-]?(include|a|mx|ptr|exists)(?=$|[:/])|^(redirect)=", re.I)
DKIM_KEY = re.compile(r"(?:^|;)\s*p=\s*[^;\s]", re.I)   # an empty p= is a revoked key (RFC 6376 section 3.6.1)
SPF_LIMIT = 10   # RFC 7208 section 4.6.4


async def txt(client, name):
    """(status, TXT strings) from the first resolver."""
    view, _ = await namadomain.resolver_view(client, "doh-cloudflare", name, "TXT")
    return view.status, view.records


def spf_of(records):
    found = [record for record in records if record.lower().startswith("v=spf1")]
    return found


async def spf_count(client, record, seen=None, depth=0):
    """(DNS-querying terms counted through includes and redirect, problems). Stops once the RFC limit is passed."""
    seen = seen if seen is not None else set()
    count, problems = 0, []
    for term in record.split()[1:]:
        m = SPF_COUNTED.match(term)
        if not m:
            continue
        count += 1
        kind = (m[1] or m[2]).lower()
        if kind not in ("include", "redirect"):
            continue
        target = term.split(":" if kind == "include" else "=", 1)[1].strip().lower() if (":" in term or "=" in term) else ""
        if not target or target in seen or depth >= SPF_LIMIT or count > SPF_LIMIT:
            problems += [f"{kind} {target} was already followed"] if target in seen else []
            continue
        seen.add(target)
        status, records = await txt(client, target)
        inner = spf_of(records)
        if len(inner) != 1:
            problems.append(f"{kind}:{target} has {len(inner)} SPF records ({status})")
            continue
        more, deeper = await spf_count(client, inner[0], seen, depth + 1)
        count += more
        problems += deeper
    return count, problems


def spf_all(record):
    """The qualifier of the final all term: -all, ~all, ?all, +all, or None."""
    m = re.search(r"(?:^|\s)([+~?-]?)all(?:\s|$)", record, re.I)
    return None if not m else (m[1] or "+") + "all"


OLD = re.compile(r"\b(?:(?:last|previous) (?:week|month|year|quarter|spring|summer|autumn|fall|winter)|in the past|used to|previously|formerly|years? ago|"
                 r"(?:since|before|until|prior to|as of|back in|early in|late in|mid-?) ?(?:the )?(?:end of |start of )?(?:[a-z]{3,9}\.? )?(?:19|20)\d\d)\b", re.I)
MANY = re.compile(r"\bhow many\b[^?]{0,20}\b(?:mx|mail (?:servers?|exchangers?|hosts?))\b", re.I)
WHICH = re.compile(r"\b(?:which|what|who|list|name|show|give|tell|where)\b", re.I)
PLAIN_USE = re.compile(r"\W*which mail servers does \S+ use\W*$", re.I)   # keeps the opening of a plain lookup, which the tests fix
SEVERAL = re.compile(r"\b(?:servers|exchangers|hosts|records|priorities|preferences|all)\b", re.I)
ONE = re.compile(r"\b(?:first|preferred|primary|main|lowest|highest|top|provider)\b", re.I)
WHOLE = re.compile(r"\b(?:what|which|show|give|full|text|exact|whole|print|read)\b[^?]{0,40}\brecords?\b", re.I)
THERE = re.compile(r"\b(?:publish\w*|set ?up|configured|protected|in place|enabled)\b", re.I)
SPOOF = re.compile(r"\bspoof\w*|\bforg(?:e|es|ed|ing)\b", re.I)
SAFE = re.compile(r"\b(?:protect\w*|safe|secure\w*|prevent\w*|stop\w*|block\w*|against)\b", re.I)
TAKES = re.compile(r"\bcan\b[^?]*\b(?:receive|accept|get|take)\b", re.I)
SHOWN = 8        # mail servers named in the first sentence
COUNT = re.compile(r"\blook-?\s?ups?\b|\bpermerror\b", re.I)
SOFT = re.compile(r"\b(?:hard|soft)[- ]?fail\w*|[-~]all\b", re.I)
POLICY = re.compile(r"\b(?:polic(?:y|ies)|reject\w*|quarantin\w*|enforc\w*|p=\w+)", re.I)
REPORTS = re.compile(r"\breports?\b|\brua\b", re.I)
FIRST = re.compile(r"\b(?:first|preferred|primary|main|lowest|highest|priority|preference|provider|handles?|top)\b", re.I)
KEY = re.compile(r"\b(?:publish\w*|keys?|sign(?:s|ed|ing)?)\b", re.I)
YES_NO = re.compile(r"\W*(?:is|are|does|do|has|have|will|would|can|\w+n['’]t)\b", re.I)
ENDINGS = {"-all": "a hard fail", "~all": "a soft fail", "?all": "neutral", "+all": "every sender passes"}


def spf_first(question, domain, held, yes_no):
    """The sentence for a question about the number of look-ups or the last term of the SPF record; "" for any other."""
    if "all" not in held:
        return ""
    if COUNT.search(question):
        within, over = held["within_limit"], bool(re.search(r"\b(?:over|exceed\w*|more than|above|too many|permerror)\b", question, re.I))
        lead = ("Yes, the" if within != over else "No, the") if yes_no else "The"
        return (f"{lead} SPF record of {domain} needs {held['dns_lookups'] if within else f'more than {SPF_LIMIT}'} DNS lookup{'s' * (held['dns_lookups'] != 1)}, "
                f"{'within' if within else 'over'} the limit of {SPF_LIMIT}.")
    if SOFT.search(question):
        asked = "~all" if re.search(r"\bsoft|~all", question, re.I) else "-all"
        lead = ("Yes, the" if held["all"] == asked else "No, the") if yes_no else "The"
        return f"{lead} SPF record of {domain} ends {held['all'] + ' (' + ENDINGS[held['all']] + ')' if held['all'] else 'without an all term'}."
    if WHOLE.search(question) and not yes_no:
        return f'The SPF record of {domain} is "{held["record"]}".'
    return f"Yes, {domain} publishes an SPF record." if yes_no and THERE.search(question) else ""


def dmarc_first(question, domain, held, yes_no):
    """The sentence for a question about the DMARC policy or its reports; "" for any other."""
    policy, above = held["policy"], ""
    if REPORTS.search(question) and held["record"]:
        to = held["reports_to"]
        return f"{('Yes, ' if to else 'No, ') if yes_no else ''}{domain} asks for DMARC aggregate reports {f'at {to}' if to else 'nowhere: its record has no rua tag'}."
    if SPOOF.search(question):
        return spoofed(domain, held, ("Yes, the", "No, forged") if yes_no and SAFE.search(question) else ("Not easily: the", "Yes, forged") if yes_no else ("The", "Forged"))
    if WHOLE.search(question) and not yes_no and held["record"] and not re.search(r"\bpolic", question, re.I):
        return f'The DMARC record of {domain} is "{held["record"]}".'
    if not POLICY.search(question):
        return f"{'Yes' if held['record'] else 'No'}, {domain} publishes {'a' if held['record'] else 'no'} DMARC record." if yes_no and THERE.search(question) else ""
    if held.get("inherited"):
        policy, above = held["inherited"]["policy"], f", taken from {held['inherited']['domain']} because it has no DMARC record of its own"
    if not policy:
        return f"{'No, ' if yes_no else ''}{domain} has no {'valid ' if held['record'] else ''}DMARC policy."
    wanted = {word for word, form in (("reject", r"\breject"), ("quarantine", r"\bquarantin"), ("none", r"\bp=none\b")) if re.search(form, question, re.I)}
    if not wanted and re.search(r"\benforc", question, re.I):
        wanted = {"reject", "quarantine"}
    lead = ("Yes, the" if policy.lower() in wanted else "No, the") if yes_no and wanted else "The"
    share = f" at pct={held['pct']}, so for that share of the mail only" if held["pct"] != "100" else ""
    return f"{lead} DMARC policy of {domain} is p={policy}{above}{share}."


def spoofed(domain, held, opens):
    """What the DMARC policy does to mail with a forged sender; `opens` = the first words when it acts on such mail and when it does not.
    It works at receivers that check DMARC, and only for this exact name in the From line."""
    policy = ((held.get("inherited") or held)["policy"] or "").lower()
    does = {"reject": "tells receivers to refuse forged mail", "quarantine": "tells receivers to put forged mail in the spam folder"}.get(policy)
    if does:
        return f"{opens[0]} DMARC policy of {domain} is p={policy}, which {does}."
    why = "its DMARC policy is p=none, which only asks for reports" if policy == "none" else "it has no valid DMARC policy"
    return f"{opens[1]} mail from {domain} is not stopped by DMARC: {why}."


def inside(sentence):
    """A sentence placed behind "Today, " or a colon: its first word loses the capital, unless it is an abbreviation."""
    return sentence[:1].lower() + sentence[1:] if re.match(r"(?:The|A|No|Mail) ", sentence) else sentence


def at_provider(question, domain, records, hosts, yes_no):
    """The sentence for "does it use Google for email?" and "can it receive mail?", from the ends of the mail servers' names (`hosts`:
    {provider: endings}); "" when no listed provider is named."""
    asked = [name for name in hosts if re.search(rf"\b{name}\b", question.replace(domain, " "), re.I)]
    held = [record.split()[-1].lower() for record in records]
    if yes_no and TAKES.search(question) and not asked:
        if held == ["."]:
            return f"No, {domain} takes no mail: it publishes a null MX record."
        return (f"Yes, {domain} can receive mail: its MX records name {', '.join(held[:SHOWN])}." if held
                else f"{domain} has no MX record; senders then try its own address (RFC 5321), which is not tested here.")
    if not asked or not held or held == ["."]:
        return ""
    there = [name for name in asked if any(host == end or host.endswith("." + end) for host in held for end in hosts[name])]
    if not yes_no:
        return (f"The MX records of {domain} point to {there[0] if there else 'neither ' + ' nor '.join(asked) if len(asked) > 1 else 'servers outside ' + asked[0]}: "
                f"{', '.join(held[:SHOWN])}.")
    named = there[0] if there else " or ".join(asked)
    return f"{'Yes' if there else 'No'}, the MX records of {domain} {'' if there else 'do not '}point to {named}: {', '.join(held[:SHOWN])}."


def servers(question, domain, records):
    """The sentence that names the mail servers, or their number, for a question that asks for them; "" for any other."""
    held = [(record.split()[0], record.split()[-1]) for record in records if record.split()[-1] != "."]
    if len(held) != len(records) or PLAIN_USE.match(question) or not (WHICH.search(question) or MANY.search(question)):
        return ""
    if not held:
        return f"{domain} lists no mail server: it has no MX record."
    ranks = {rank for rank, _ in held}
    named = [host if len(ranks) == 1 else f"{host} (priority {rank})" for rank, host in held[:SHOWN]]
    listed = (", ".join(named[:-1]) + " and " + named[-1] if len(named) > 1 else named[0]) + (f" and {len(held) - SHOWN} more" if len(held) > SHOWN else "")
    even = f", {'all ' if len(held) > 1 else ''}at priority {held[0][0]}" if len(ranks) == 1 else ""
    plural = "s" * (len(held) != 1)
    if MANY.search(question):
        return f"{domain} has {len(held)} MX record{plural}: {listed}{even}."
    return f"The mail server{plural} of {domain} {'are' if plural else 'is'} {listed}{even}."


def mx_first(question, domain, records):
    """The sentence for a question about the first choice among the mail servers; "" for any other."""
    if SEVERAL.search(question) and not ONE.search(question):
        return ""
    if not FIRST.search(question) or not records or not records[0].split()[0].isdigit() or records[0].split()[-1] == ".":
        return ""
    lowest = records[0].split()[0]
    hosts = [record.split()[-1] for record in records if record.split()[0] == lowest]
    if len(hosts) > 1:
        return f"The first choice for mail to {domain} is shared by {', '.join(hosts[:-1])} and {hosts[-1]}, all at preference {lowest}."
    return f"The first-choice mail server of {domain} is {hosts[0]}, preference {lowest}."


def dkim_first(question, domain, held, yes_no):
    if not KEY.search(question) or not (held["selectors_found"] or len(held["selectors_tried"]) == 1):
        return ""   # without a selector named, a key that was not found can still exist
    names = ", ".join(held["selectors_found"] or held["selectors_tried"])
    there = bool(held["selectors_found"])
    return f"{('Yes, ' if there else 'No, ') if yes_no else ''}{domain} publishes {'a' if there else 'no'} DKIM key at selector {names}."


def past(question, now):
    """The past time a question asks about, as the reply names it ("1 March 2023", "January 2022", "last year"), or None for the present."""
    if (held := lalu.asked(question, now)) and held.moment:
        return f"{held.moment:{ {'month': '%B %Y', 'year': '%Y'}.get(held.vague, '%-d %B %Y') }}"
    return f'the past ("{m.group()}")' if (m := OLD.search(question)) else None


def first(question, domain, found, focus, hosts=None, then=False):
    """The fact asked, as the opening sentence, or "" when the question asks for no single one of them.
    `hosts`: the known mail providers when the MX records are what was looked up; `then`: the question is about the past."""
    yes_no = bool(YES_NO.match(question)) and not then   # today's record gives no yes or no about the past
    said = {"spf": lambda held: spf_first(question, domain, held, yes_no), "dmarc": lambda held: dmarc_first(question, domain, held, yes_no),
            "mx": lambda held: ("" if hosts is None else at_provider(question, domain, held, hosts, yes_no)) or mx_first(question, domain, held)
            or ("" if hosts is None else servers(question, domain, held)), "dkim": lambda held: dkim_first(question, domain, held, yes_no)}
    lines = [said[key](found[key]) for key in focus or ["mx"] if key in said and key in found]
    return " ".join(filter(None, lines))


async def inherited(client, domain):
    """{domain, policy} of the nearest parent domain whose DMARC record covers a name without one (its sp tag, else its p tag), or None."""
    above = domain
    while above.count(".") > 1:
        above = above.split(".", 1)[1]
        held = [record for record in (await txt(client, f"_dmarc.{above}"))[1] if record.lower().startswith("v=dmarc1")]
        if held:
            tags = dmarc_tags(held[0]) if len(held) == 1 else {}
            return {"domain": above, "policy": tags.get("sp") or tags["p"]} if tags.get("p") else None
    return None


def dmarc_tags(record):
    return {key.strip().lower(): value.strip() for key, _, value in (part.partition("=") for part in record.split(";")) if key.strip()}


async def dkim(client, domain, selectors):
    """{selector: key record} of the selectors that publish a DKIM key."""
    names = [f"{selector}._domainkey.{domain}" for selector in selectors]
    found = await asyncio.gather(*(txt(client, name) for name in names), return_exceptions=True)
    keys = {}
    for selector, item in zip(selectors, found, strict=True):
        if isinstance(item, SourceDown):
            continue
        if isinstance(item, BaseException):
            raise item
        hits = [record for record in item[1] if DKIM_KEY.search(record) and ("v=dkim1" in record.lower() or "k=" in record.lower() or record.startswith("p="))]
        if hits:
            keys[selector] = hits[0]
    return keys
