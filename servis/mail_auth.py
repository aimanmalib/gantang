"""Mail authentication of a domain: whether the DNS lookup asked succeeds, and what its SPF, DMARC, DKIM and MX records say."""
import asyncio
import ipaddress
import re

from teras import namadomain, surel
from teras.balasan import missing, refused, reply
from teras.pagar import is_public

VERSION = "1.0.0"
METHOD = ("The record asked is looked up at two public resolvers over HTTPS (Cloudflare and Google); lookup_ok is true when the DNS status is NOERROR "
          "(RFC 1035), whether or not records of that type exist. SPF is the domain's TXT record that starts v=spf1; its DNS-querying terms (include, a, "
          "mx, ptr, exists, redirect) are counted through every include against the limit of 10 (RFC 7208). DMARC is the TXT record at _dmarc.<domain> "
          "(RFC 7489). DKIM keys are looked for at the selectors listed in the configuration (RFC 6376); a selector that is not listed is not found.")
WHY_DISTINCT = "Counts SPF lookups through every include against the RFC limit, reads the DMARC policy tags and DKIM selectors, at two resolvers."
EXAMPLE = "Does example.com have a DMARC record?"
FOCUS = {"dmarc": r"\bdmarc\b", "spf": r"\bspf\b|sender policy", "dkim": r"\bdkim\b|domainkey", "mx": r"\bmx\b|mail (?:server|exchanger)s?"}
TYPES = ("TXT", "MX", "A", "AAAA", "NS", "CNAME", "SOA", "CAA")


def subject(ask):
    """(domain, focus) from the parameters or the question."""
    given = re.sub(r"^[a-z]+://|^.*@", "", ask.get("domain"), flags=re.I).split("/")[0]
    names = [m.group().rstrip(".") for m in namadomain.DOMAIN.finditer(ask.question)]
    literal = re.search(r"(?<![\w.:])(?:\d{1,3}(?:\.\d{1,3}){3}|[0-9a-f]*::[0-9a-f:]*)(?![\w.:])", ask.question, re.I)
    domain = given or next((name for name in names if "@" not in name), "") or (literal.group() if literal else "")
    domain = re.sub(r"^(?:_dmarc|[\w-]+\._domainkey)\.", "", domain, flags=re.I)
    focus = [key for key, pattern in FOCUS.items() if re.search(pattern, ask.question, re.I)]
    return domain, focus


def lookup_name(domain, focus, asked_type, selector):
    if asked_type and asked_type != "TXT":
        return domain, asked_type
    if focus[:1] == ["dmarc"]:
        return f"_dmarc.{domain}", "TXT"
    if focus[:1] == ["dkim"] and selector:
        return f"{selector}._domainkey.{domain}", "TXT"
    if focus[:1] == ["mx"] and not asked_type:
        return domain, "MX"
    return domain, "TXT"


async def views(client, name, kind):
    found = await asyncio.gather(*(namadomain.resolver_view(client, source, name, kind) for source in namadomain.RESOLVERS))
    return [view for view, _ in found]


async def answer(ask, client):
    rule = ask.options
    domain, focus = subject(ask)
    if not domain:
        return missing(["the email domain"], EXAMPLE, METHOD)
    try:
        address = str(ipaddress.ip_address(domain.strip("[]")))
    except ValueError:
        address = None
    if address:
        if not is_public(address):
            return refused(f"{address} is not a public address", METHOD)
        return missing([f"an email domain name ({address} is an address)"], EXAMPLE, METHOD)
    if "." not in domain.strip(".") or domain.strip(".").rsplit(".", 1)[-1].lower() in rule["inside_suffixes"]:
        return refused(f"{domain} is not a public internet name", METHOD)
    try:
        domain = namadomain.ascii_name(domain)
    except namadomain.NotAName:
        return missing([f"a valid domain name ({domain} is not one)"], EXAMPLE, METHOD)
    asked_type = ask.get("record_type").upper()
    if asked_type and asked_type not in TYPES:
        return missing([f"a record type this service reads ({', '.join(TYPES)}); {asked_type} is not one"], EXAMPLE, METHOD)
    selector = next((m[1] for m in re.finditer(r"\bselector\s+[\"']?([\w-]+)", ask.question, re.I)), None)
    name, kind = lookup_name(domain, focus, asked_type, selector)
    seen = await views(client, name, kind)
    status = seen[0].status
    ok = status == "NOERROR"
    notes = [] if len({view.status for view in seen}) == 1 else [f"The resolvers differ: {', '.join(f'{v.who} {v.status}' for v in seen)}."]
    records = seen[0].records
    found = {"lookup": {"name": name, "type": kind, "status": status, "records": records}}
    parts = [f"The {kind} lookup for {name} {'succeeded' if ok else 'failed'} ({status})" + (f" with {len(records)} record{'s' * (len(records) != 1)}."
                                                                                           if ok else ".")]
    wanted = focus or (["spf", "dmarc", "mx"] if not asked_type else [])
    if ok or name != domain:
        if "spf" in wanted:
            spf = surel.spf_of((await surel.txt(client, domain))[1])
            if len(spf) == 1:
                count, problems = await surel.spf_count(client, spf[0])
                ending = surel.spf_all(spf[0])
                found["spf"] = {"record": spf[0], "all": ending, "dns_lookups": count, "within_limit": count <= surel.SPF_LIMIT, "problems": problems}
                parts.append(f"SPF ends {ending or 'without an all term'} and needs {count} of the {surel.SPF_LIMIT} DNS lookups allowed"
                             + ("." if count <= surel.SPF_LIMIT else ", over the limit, so receivers return permerror."))
            else:
                found["spf"] = {"records": spf}
                parts.append("No SPF record is published." if not spf else f"{len(spf)} SPF records are published; RFC 7208 allows one (permerror).")
        if "dmarc" in wanted:
            dmarc = [r for r in (await surel.txt(client, f"_dmarc.{domain}"))[1] if r.lower().startswith("v=dmarc1")]
            tags = surel.dmarc_tags(dmarc[0]) if len(dmarc) == 1 else {}
            found["dmarc"] = {"record": dmarc[0] if dmarc else None, "policy": tags.get("p"), "subdomain_policy": tags.get("sp"),
                              "pct": tags.get("pct", "100"), "reports_to": tags.get("rua")}
            parts.append(f"DMARC policy is p={tags['p']}" + (f" at pct={tags['pct']}." if tags.get("pct", "100") != "100" else ".") if tags.get("p")
                         else "No DMARC record is published." if not dmarc
                         else f"{len(dmarc)} DMARC records are published, so receivers apply none (RFC 7489)." if len(dmarc) > 1
                         else "The DMARC record has no p= tag, so it is not valid.")
        if "dkim" in wanted:
            keys = await surel.dkim(client, domain, [selector] if selector else rule["dkim_selectors"])
            found["dkim"] = {"selectors_found": sorted(keys), "selectors_tried": [selector] if selector else rule["dkim_selectors"]}
            parts.append(f"DKIM keys are published for selector {', '.join(sorted(keys))}." if keys
                         else "No DKIM key was found at the selectors tried; a domain can use a selector not listed here.")
        if "mx" in wanted:
            mx = records if kind == "MX" else (await views(client, domain, "MX"))[0].records
            found["mx"] = mx
            hosts = [record.split()[-1] for record in mx]
            parts.append("A null MX record says the domain takes no mail (RFC 7505)." if hosts == ["."]
                         else f"Mail goes to {', '.join(hosts[:3])}." if mx else "No MX record is published.")
    return reply(" ".join(parts), verdict="lookup_ok" if ok else "lookup_failed", method=METHOD,
                 confidence="differs" if notes else "agreed", fields={"lookup_ok": ok}, domain=domain, record_type=kind, status=status, **found,
                 evidence=[view.evidence for view in seen if view.evidence],
                 limitations=[*notes, "NOERROR means the name exists; it can still have no record of the type asked (an empty answer)."])
