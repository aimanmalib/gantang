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
