"""DNS records of mail that a question brings along: a DMARC record in a dated snapshot, the status of a captured lookup, or a sender whose checks passed beside others."""
import re
from typing import NamedTuple

from teras.kepalasurat import LOOKS, NAME, registered

RECORD = re.compile(r"v=DMARC1\s*;([^`'\"|\n]*)", re.I)
HELD = re.compile(r"\b(?:snapshot|table|captured|pinned|recorded|archived|supplied|given|lookup\s+(?:result|table)|answers?)\b", re.I)
STATUS = re.compile(r"\"Status\"\s*:\s*(\d{1,2})\b")
ANSWERS = re.compile(r"\"Answer\"\s*:\s*\[")
CODES = {0: "NOERROR", 1: "FORMERR", 2: "SERVFAIL", 3: "NXDOMAIN", 5: "REFUSED"}
SENDER = re.compile(rf"(?:[\"'“‘](?P<shown>[^\"'”’]{{2,40}})[\"'”’]\s*)?<\s*[^\s<>@]+@{NAME}\s*>", re.I)
CHECKS = r"(?:SPF|DKIM|DMARC)\b(?:\s*(?:,\s*and|,|/|and|&)\s*(?:SPF|DKIM|DMARC)\b){0,2}"
PASSED = re.compile(rf"\b{CHECKS}\s+(?:both\s+|all\s+|checks?\s+)*pass\w*(?:\s+for\s+{NAME})?"
                    rf"|(?<!not )(?<!n't )(?<!n’t )(?<!to )\bpass(?:ed|es|ing)?\s+(?:both\s+|all\s+|its\s+|the\s+)*{CHECKS}(?:\s+checks?)?(?:\s+for\s+{NAME})?", re.I)
LINK = re.compile(rf"\b(?:link|url|button|site|page)\b[^.?!<>]{{0,60}}?\b(?:to|at|is|domain)\b[^.?!<>]{{0,30}}?['\"“]?{NAME}", re.I)
FORGED = re.compile(r"\b(?:forged|fake|faked|spoofed|inconsistent|suspicious|broken)\s+(?:\w+\s+)?(?:Received|header|path|hop)\w*", re.I)


class Told(NamedTuple):
    text: str
    ok: bool | None
    verdict: str
    more: dict


def tags_of(record):
    return {key.strip().lower(): value.strip().lower() for key, _, value in (part.partition("=") for part in record.split(";")) if key.strip()}


def dmarc(question, domain):
    """What a DMARC record in a snapshot says: the policy, what covers the subdomains, and how strict the alignment is."""
    rows = RECORD.findall(question)
    if len(rows) != 1 or not HELD.search(question) or "p" not in (tags := tags_of(rows[0])):
        return None
    policy, sub = re.match(r"\w*", tags["p"])[0], tags.get("sp")
    if policy not in ("none", "quarantine", "reject"):
        return None
    ways = ["strict" if tags.get(key) == "s" else "relaxed" for key in ("adkim", "aspf")]
    text = f"The snapshot gives {domain} the DMARC policy p={policy}. "
    text += f"Subdomains have their own policy, sp={sub}. " if sub else f"Subdomains inherit p={policy}, because there is no sp= tag. "
    text += (f"Alignment is {ways[0]} for both DKIM (adkim={ways[0][0]}) and SPF (aspf={ways[1][0]})" if ways[0] == ways[1] else
             f"Alignment is {ways[0]} for DKIM (adkim={ways[0][0]}) and {ways[1]} for SPF (aspf={ways[1][0]})")
    text += "" if {"adkim", "aspf"} & set(tags) else ", the default without those tags"
    text += f". The policy covers {tags['pct']} % of the mail that fails." if tags.get("pct", "100") != "100" else "."
    return Told(text, True, "lookup_ok", {"dmarc": {"policy": policy, "subdomain_policy": sub, "adkim": ways[0], "aspf": ways[1], "pct": tags.get("pct", "100")}})


def captured(question, domain):
    """Whether a captured JSON reply of a resolver is a successful lookup."""
    found = set(STATUS.findall(question))
    if len(found) != 1:
        return None
    code = int(found.pop())
    name, ok = CODES.get(code, f"code {code}"), code == 0
    text = f"{'Yes' if ok else 'No'}, the captured lookup {'succeeded' if ok else 'failed'}: Status {code} is {name}."
    if ok and not ANSWERS.search(question):
        text += f" The excerpt shows no Answer part, so it does not say whether {domain} has a record of that type."
    elif code == 3:
        text += " The name does not exist."
    return Told(text, ok, "lookup_ok" if ok else "lookup_failed", {"status": name})


def weighed(question):
    """A message whose SPF and DKIM passed for the sender's own domain, beside a link elsewhere, a forged path or a shown name that the domain imitates."""
    sender, passed = SENDER.search(question), PASSED.search(question)
    if not sender or not passed:
        return None
    home = sender[2].lower()
    if next((g for g in passed.groups() if g), home).lower() != home:
        return None
    links = dict.fromkeys(m[1].lower().rstrip(".") for m in LINK.finditer(question))
    signs = [f"the link goes to {name}, not to {home}" for name in links if registered(name) != registered(home)]
    if FORGED.search(question):
        signs.append("the Received path is forged")
    first = registered(home).split(".")[0].translate(LOOKS)
    brand = next((word for word in re.findall(r"[a-z]{3,}", (sender["shown"] or "").lower()) if word in first and word != registered(home).split(".")[0]), None)
    if brand:
        signs.insert(0, f"{home} only holds the name {brand.upper() if len(brand) < 4 else brand.capitalize()}, which does not make it that company's domain")
    if not signs:
        return None
    return Told(f"Treat it as phishing. SPF and DKIM passing only proves that {home} sent it, and anybody can register such a domain and sign its mail correctly. Against it: "
                f"{'; '.join(signs)}. Do not open the link; look the matter up on the company's own site.", None, "phishing_likely", {"signs": signs})


def read(question, domain):
    return weighed(question) or captured(question, domain) or dmarc(question, domain)
