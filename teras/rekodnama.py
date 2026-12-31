"""What a question about DNS records asks beyond the name and type sent with it: a name below it, more types, one kind of text record, a past day."""

import re

KINDS = r"(?:AAAA|CNAME|MX|NS|TXT|SOA|CAA|SRV|PTR|DS|A)"
NAMED = re.compile(rf"\b({KINDS})\b(?=(?:\s*(?:,|and|or|&|/)+\s*(?:and\s+)?{KINDS}\b)*\s+(?:resource\s+)?records?\b)")
TEXTS = {"SPF": (re.compile(r"\bspf\b|\bsender policy framework\b", re.I), re.compile(r"v=spf1\b", re.I)),
         "DMARC": (re.compile(r"\bdmarc\b", re.I), re.compile(r"v=dmarc1\b", re.I)),
         "DKIM": (re.compile(r"\bdkim\b", re.I), re.compile(r"v=dkim1\b|\b[kp]=", re.I))}
SELECTOR = re.compile(r"\bselectors?\s+(?:is\s+|named\s+|called\s+)?[\"'“‘`]?([a-z0-9][\w-]*)|[\"'“‘`]([a-z0-9][\w-]*)[\"'”’`]\s+selector", re.I)
SHOWS = re.compile(r"\W*(?:what|which|how|who|where|list|look\s*up|show|give|tell|find|retrieve|query|return|fetch|get|provide|state|report|enumerate)\b", re.I)
FIRST = re.compile(r"\b(?:priorit\w+|prefer\w+|primary|tried first|first)\b", re.I)


ADDRESS = re.compile(r"\bA\b(?!\s+[a-z]*(?:check|list|quick)\b)|\bIP\b|\bipv4\b|\baddress(?:es)?\b|\bresolves?\b", re.I)
OTHERWISE = {"NS": re.compile(r"\b(?:what|which|list|show|give|name|and|or|,)\s+(?:(?:are|the|its|authoritative|current|public)\s+)*name\s?servers\b|\bNS\b", re.I),
             "MX": re.compile(r"\bmail\s+(?:exchangers?|servers?|hosts?|records?)\b|\bMX\b", re.I), "CAA": re.compile(r"\bCAA\b", re.I),
             "TXT": re.compile(r"\bTXT\b|\bSPF\b"), "AAAA": re.compile(r"\bAAAA\b"), "CNAME": re.compile(r"\bCNAME\b"), "SOA": re.compile(r"\bSOA\b")}


def types(asked, text):
    """The type sent, then the others the question calls records ("the A and AAAA records"). A question that names other kinds and no address is not about the A
    record that was sent with it as the usual type."""
    plain = re.sub(r"\b[Aa]\b(?=\s+(?!(?:records?|and|or)\b)\w)", " ", text)
    if asked == "A" and not ADDRESS.search(plain) and (told := sorted((m.start(), kind) for kind, form in OTHERWISE.items() if (m := form.search(text)))):
        return [kind for _, kind in told]
    return list(dict.fromkeys([asked, *NAMED.findall(text)]))


def subjects(host, names, text, asked):
    """The names to look up when a name was sent: one below it that the question writes out, or the place where a DMARC or DKIM record stands."""
    low = host.lower().rstrip(".")
    below = [name for name in dict.fromkeys(name.lower() for name in names) if name.endswith("." + low)]
    if special := [name for name in below if "_" in name]:
        return special
    if below and low not in {name.lower() for name in names}:
        return below
    if asked not in ("", "TXT") or low.startswith("_") or "._domainkey." in low:
        return [host]
    places = [host] if TEXTS["SPF"][0].search(text) else []
    if TEXTS["DMARC"][0].search(text):
        places.append(f"_dmarc.{host}")
    if TEXTS["DKIM"][0].search(text) and (found := SELECTOR.search(text)):
        places.append(f"{(found[1] or found[2]).lower()}._domainkey.{host}")
    return places or [host]


def sought(name, text):
    """The kind of text record a question is after at this name, or None for all of them."""
    if name.startswith("_dmarc."):
        return "DMARC"
    if "._domainkey." in name:
        return "DKIM"
    return "SPF" if TEXTS["SPF"][0].search(text) else None


def picked(kind, name, records, text):
    """(found, sentence) for one kind of text record among all of a name's."""
    held = [record for record in records if TEXTS[kind][1].search(record)]
    if not held:
        among = f"none of its {len(records)} TXT records is one" if records else "it has no TXT record"
        return False, f"{name} has no {kind} record: {among}"
    said = f"{name} has {'this' if len(held) == 1 else str(len(held))} {kind} record{'s' if len(held) > 1 else ''}: {'; '.join(held)}"
    policy = re.search(r"(?:^|;)\s*p=(\w+)", held[0])
    if kind == "DMARC" and policy:
        said += f". Its policy is p={policy[1]}"
    if kind == "SPF" and re.search(r"\binclud\w*", text, re.I):
        count = len(re.findall(r"\binclude:", held[0], re.I))
        said += f". It has {count} include mechanism{'' if count == 1 else 's'}"
    return True, said


def tried_first(records):
    """The mail servers with the lowest preference number, which are tried first."""
    pairs = [record.split() for record in records]
    low = min(int(number) for number, _ in pairs)
    return f"Tried first: {' and '.join(host for number, host in pairs if int(number) == low)} (preference {low}, the lowest number)."
