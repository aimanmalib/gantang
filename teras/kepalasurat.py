"""An e-mail whose headers and DNS records stand in the question: does it pass DMARC, and what does the policy do with it (RFC 7489)? Nothing is looked up."""
import re
from difflib import SequenceMatcher
from typing import NamedTuple

NAME = r"([a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9-]+)+)"
FROM = re.compile(rf"(?<![\w.-])(?:Header\s+)?From\s*:\s*(?:[^<>\n;,]{{0,60}}<)?[^\s<>@;,]+@{NAME}", re.I)
RETURN = re.compile(rf"\bReturn-Path\s*:\s*<?[^\s<>@;,]*@{NAME}|\b(?:smtp\.)?mailfrom\s*[=:]\s*(?:[^\s;@]+@)?{NAME}", re.I)
SPF = re.compile(r"\bspf\s*=\s*(pass|fail|softfail|neutral|none|temperror|permerror)\b", re.I)
DKIM = re.compile(r"\bdkim\s*=\s*(pass|fail|none|neutral|temperror|permerror)\b", re.I)
SIGNED = re.compile(rf"\bheader\.(?:d|i)\s*=\s*@?{NAME}|(?<![\w.])d\s*=\s*{NAME}", re.I)
DMARC = re.compile(r"v=DMARC1\s*;([^'\"\n]*)", re.I)
RESULT = re.compile(r"\bdmarc\s*=\s*(pass|fail)\b", re.I)
CALLED = re.compile(r"(?<![\w.-])From\s*:\s*[\"“']?([A-Za-z][\w &.-]{2,40}?)[\"”']?\s*<", re.I)
LOOKS = str.maketrans("0135", "oles")   # digits that stand for a letter: "paypa1"
SECOND = {"co", "com", "org", "net", "gov", "ac", "edu"}   # "example.co.uk": the name that is registered has three parts


class Judged(NamedTuple):
    text: str
    passed: bool
    domain: str
    policy: str | None


def registered(name):
    parts = name.lower().rstrip(".").split(".")
    return ".".join(parts[-3:] if len(parts) > 2 and len(parts[-1]) == 2 and parts[-2] in SECOND else parts[-2:])


def one(form, text):
    """The one name that the form finds, or None when there is none or two differ."""
    found = {next(part for part in m.groups() if part).lower() for m in form.finditer(text)}
    return found.pop() if len(found) == 1 else None


def aligned(name, home, strict):
    return name == home if strict else registered(name) == registered(home)


def lookalike(question, home):
    """The word of the sender's shown name that the domain imitates without holding it ("Paypal" beside paypa1-secure.com), or None."""
    parts = re.split(r"[-.]", home.lower())
    words = re.findall(r"[a-z]{4,}", called[1].lower()) if (called := CALLED.search(question)) else []
    return next((word for word in words if word not in home.lower() for part in parts
                 if part.translate(LOOKS) == word or len(part) > 4 and SequenceMatcher(None, part, word).ratio() >= 0.8), None)


def read(question):
    """The Judged of a message with a From line and an authentication result, or None."""
    home, spf, dkim = one(FROM, question), SPF.search(question), DKIM.search(question)
    if not home or not (spf or dkim):
        return None
    sent = {next(part for part in m.groups() if part).lower() for m in RETURN.finditer(question)}
    rows = DMARC.findall(question)
    if len(rows) > 1 or len({registered(name) for name in sent}) > 1:
        return None
    tags = {key.strip().lower(): re.match(r"[\w-]*", value.strip().lower())[0] for key, _, value in (part.partition("=") for part in (rows[0] if rows else "").split(";"))
            if key.strip()}
    signer, said, ways = one(SIGNED, question), [], []
    if spf:
        result, where = spf[1].lower(), next(iter(sorted(sent, key=len)), None)
        if result == "pass" and where:
            fine = all(aligned(name, home, tags.get("aspf") == "s") for name in sent)
            ways.append(fine)
            said.append(f"SPF passed for {where}, {'which matches' if fine else 'not for'} {home}" + ("" if fine else ", so it does not count"))
        elif result == "pass":
            return None   # passed for whom is not said
        else:
            said.append(f"SPF gave {result}")
    if dkim:
        result = dkim[1].lower()
        if result == "pass" and not signer:
            return None
        fine = result == "pass" and aligned(signer, home, tags.get("adkim") == "s")
        ways.append(fine)
        said.append(f"the DKIM signature of {signer} is valid and {'matches' if fine else 'does not match'} {home}" if result == "pass" else
                    "there is no DKIM signature" if result == "none" else f"DKIM gave {result}")
    passed, stated = any(ways), RESULT.search(question)
    if stated and (stated[1].lower() == "pass") != passed:
        return None   # the header and the parts of it do not agree
    policy = tags.get("p")
    does = {"reject": "tells receivers to refuse the message", "quarantine": "tells receivers to put the message in the spam folder",
            "none": "only asks for reports, so the message can still be delivered"}.get(policy or "")
    if passed and (word := lookalike(question, home)):
        return Judged(f"Yes, treat it as phishing: DMARC passes, but only for {home}, a domain that imitates the name {word.capitalize()}. "
                      "Whoever owns a lookalike domain can sign its mail correctly.", passed, home, policy)
    lead = f"No sign of spoofing: DMARC passes for {home}" if passed else f"Yes, this message is spoofed: it says it is from {home}, but DMARC fails"
    end = f" The policy p={policy} {does}." if does and not passed else "" if passed or policy else " No DMARC policy is given, so receivers decide themselves."
    return Judged(f"{lead}. {said[0][0].upper()}{'; '.join(said)[1:]}.{end}", passed, home, policy)
