"""Mail authentication records read from DNS: SPF (RFC 7208, with its count of DNS-querying terms), DMARC (RFC 7489) and DKIM keys (RFC 6376)."""
import asyncio
import re

from teras import namadomain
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


COUNT = re.compile(r"\blook-?\s?ups?\b|\bpermerror\b", re.I)
SOFT = re.compile(r"\b(?:hard|soft)[- ]?fail\w*|[-~]all\b", re.I)
POLICY = re.compile(r"\b(?:polic(?:y|ies)|reject\w*|quarantin\w*|enforc\w*|p=\w+)", re.I)
REPORTS = re.compile(r"\breports?\b|\brua\b", re.I)
FIRST = re.compile(r"\b(?:first|preferred|primary|main|lowest|highest|priority|preference|provider|handles?|top)\b", re.I)
KEY = re.compile(r"\b(?:publish\w*|keys?)\b", re.I)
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
    return ""


def dmarc_first(question, domain, held, yes_no):
    """The sentence for a question about the DMARC policy or its reports; "" for any other."""
    policy, above = held["policy"], ""
    if REPORTS.search(question) and held["record"]:
        to = held["reports_to"]
        return f"{('Yes, ' if to else 'No, ') if yes_no else ''}{domain} asks for DMARC aggregate reports {f'at {to}' if to else 'nowhere: its record has no rua tag'}."
    if not POLICY.search(question):
        return ""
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


def mx_first(question, domain, records):
    """The sentence for a question about the first choice among the mail servers; "" for any other."""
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


def first(question, domain, found, focus):
    """The fact asked, as the opening sentence, or "" when the question asks for no single one of them."""
    yes_no = bool(YES_NO.match(question))
    said = {"spf": lambda held: spf_first(question, domain, held, yes_no), "dmarc": lambda held: dmarc_first(question, domain, held, yes_no),
            "mx": lambda held: mx_first(question, domain, held), "dkim": lambda held: dkim_first(question, domain, held, yes_no)}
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
