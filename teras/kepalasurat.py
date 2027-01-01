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


# Results told in words, such as "DKIM: pass with d=b.example", -> the form of an Authentication-Results header.
WORDED = ((re.compile(rf"\bSPF\s*(?:result\s*)?(?:[:=]|is|was|gives?|returned)\s*"
                      r"(pass|fail|softfail|neutral|none|permerror|temperror)(?:e[sd])?\b"
                      r"(?:\s+(?:for|with|on))?"
                      rf"(?:\s+(?:the\s+)?(?:MAIL\s?FROM|envelope(?:[- ]from)?|Return-Path)\b(?:\s+(?:domain|of|is))*)?\s*[:=]?\s*"
                      rf"(?!smtp\.|header\.)(?:[^\s<>@;,]+@)?{NAME}", re.I), r" spf=\1 mailfrom=\2 "),
          (re.compile(rf"\bDKIM\s*(?:result\s*)?(?:[:=]|is|was|gives?|returned)\s*(pass|fail|none)(?:e[sd])?\b"
                      rf"(?:\s+(?:for|with|on))?\s*(?:\(?(?:header\.)?d\s*=\s*){NAME}", re.I), r" dkim=\1 header.d=\2 "),
          (re.compile(r"\bDKIM\s*(?:result\s*)?(?:[:=]|is|was)\s*(none|fail)(?:ed)?\b(?!\s+(?:for|with|on)\b)", re.I), r" dkim=\1 "),
          (re.compile(rf"\bSPF\s+(pass|fail|softfail)(?:e[sd]|s|ed)?\s+(?:for|with|on)\s+(?:(?:the|envelope|domain|sender)\s+){{0,3}}(?:[^\s<>@;,]+@)?{NAME}", re.I),
           r" spf=\1 mailfrom=\2 "),
          (re.compile(r"\bSPF\s+(fail|softfail)(?:s|ed)?\b", re.I), r" spf=\1 "),
          (re.compile(rf"\bDKIM\s+(pass|fail)(?:e[sd]|s|ed)?\s+(?:for|with|on)\s+(?:d\s*=\s*)?{NAME}", re.I), r" dkim=\1 header.d=\2 "),
          (re.compile(rf"\bDKIM\s+signature\s+(?:by|of|from|for)\s+(?:d\s*=\s*)?{NAME}\s+(?:is\s+|was\s+)?(?:verified|verifies|valid|passe[sd])\b", re.I),
           r" dkim=pass header.d=\1 "),
          (re.compile(r"\bno\s+DKIM\s+signature\b|\b(?:not|without)\s+(?:a\s+)?DKIM(?:[- ]signed|\s+signature)\b", re.I), " dkim=none "),
          (re.compile(r"\bDKIM\s+fail(?:s|ed)?\b", re.I), " dkim=fail "),
          (re.compile(r"\b(?:From\s+header|header\s+From|visible\s+From|RFC\s?5322\.From)\s*(?:[:=]|is)\s*", re.I), " From: "),
          (re.compile(rf"\bFrom\s+(?:domain|address)\s*(?:[:=]|is)\s*(?:[^\s<>@;,]+@)?{NAME}", re.I), r" From: x@\1 "),
          (re.compile(rf"\b(?:e-?mail|mail|message)\s+from\s+[^\s<>@;,]+@{NAME}", re.I), r" From: x@\1 "))
TAG = re.compile(r"(?<![\w.-])(p|sp|adkim|aspf|pct)\s*=\s*(none|quarantine|reject|[rs]|\d{1,3})\b", re.I)   # "policy p=reject, adkim=s" without the whole record
FATE = re.compile(r"\bwhat\s+(?:happens|will\s+happen)\b"
                  r"|\b(?:will|would|does|is|gets?)\b(?:[^.?!]|\.(?=\w)){0,60}\b(?:rejected|refused|quarantined|delivered|accepted|blocked)\b", re.I)
STRAY = re.compile(r"\b(SPF|DKIM)\b(?!\s*=)[^.;?]{0,30}\b(?:pass|fail)", re.I)   # a result that was not read with its domain
NO_RECORD = re.compile(r"\bno\s+DMARC\s+(?:record|policy)\b|\bwithout\s+a\s+DMARC\s+record\b", re.I)
SENTENCE = re.compile(r"[^.?!]+[.?!]?")
OPENS = re.compile(r"\b(?:does|did|will|would|is|do)\b", re.I)
OUTCOME = re.compile(r"\b(?:pass\w*|fail\w*|result|outcome|verdict)\b", re.I)


class Judged(NamedTuple):
    text: str
    passed: bool | None
    domain: str
    policy: str | None


def asks_outcome(question):
    """Whether a sentence asks if DMARC passes ("Does DMARC pass?", "DMARC result?")."""
    return any("dmarc" in part.lower() and OUTCOME.search(part) and (part.endswith("?") or OPENS.match(part.strip())) for part in SENTENCE.findall(question))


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
    """The Judged of a message with a From line and an authentication result, or None. A message that brings its own record but cannot be judged gives a doubt:
    the live record of that name would answer another question."""
    asks_pass, text = asks_outcome(question) or bool(FATE.search(question)), question
    for form, header in WORDED:
        text = form.sub(header, text)
    if not DMARC.search(text) and (tags := TAG.findall(text)):
        text = f"{text}\nv=DMARC1; " + "; ".join("=".join(tag) for tag in tags)
    told = judge(text, asks_pass)
    stated = DMARC.search(text) or NO_RECORD.search(question) or SPF.search(text) or DKIM.search(text)
    if told or not (asks_pass and stated and (home := one(FROM, text)) and re.search(r"\b(?:SPF|DKIM)\b", question, re.I)):
        return told
    why = "no DMARC record is published, so there is nothing to apply" if NO_RECORD.search(question) else \
        "not every result of SPF and DKIM in the question could be placed with its domain"
    return Judged(f"Cannot tell whether DMARC passes for {home}: {why}.", None, home, None)


def judge(question, asks_pass):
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
            ways.append(("SPF", fine))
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
        ways.append(("DKIM", fine))
        said.append(f"the DKIM signature of {signer} is valid and {'matches' if fine else 'does not match'} {home}" if result == "pass" else
                    "there is no DKIM signature" if result == "none" else f"DKIM gave {result}")
    passed, stated = any(fine for _, fine in ways), RESULT.search(question)
    stray = {word.upper() for word in STRAY.findall(question)}
    if asks_pass and not passed and any(not found and re.search(rf"\b{word}\b(?!\s*\?)", question, re.I) for word, found in (("SPF", spf), ("DKIM", dkim))):
        return None   # "DKIM survives the forwarding": the other result is told in a way that was not read
    sure = any(fine and name not in stray for name, fine in ways)
    if asks_pass and (stray and not sure or NO_RECORD.search(question)):
        return None
    if stated and (stated[1].lower() == "pass") != passed:
        return None   # the header and the parts of it do not agree
    place = re.search(rf"_dmarc\.{NAME}", question, re.I)
    under = home != (place[1].lower() if place else registered(home))   # the record of a parent domain: its sp= covers this one
    policy, share = tags.get("sp") or tags.get("p") if under else tags.get("p"), tags.get("pct")
    does = {"reject": "tells receivers to refuse the message", "quarantine": "tells receivers to put the message in the spam folder",
            "none": "only asks for reports, so the message can still be delivered"}.get(policy or "")
    if asks_pass:
        way = next(part for part in said if part.startswith("SPF passed" if ("SPF", True) in ways else "the DKIM signature")) if passed else "; ".join(said)
        end = ("No DMARC policy is given" if not policy else f"The policy {policy} is not applied, because it acts only on mail that fails" if passed
               else f"The policy {policy} applies" + (f", to {share} % of such mail" if share and share != "100" else "") + f": it {does}")
        rest = [part for part in said if part != way] if passed else []
        why = f"{way}{' (' + '; '.join(rest) + '; one match is enough)' if rest else ''}"
        return Judged(f"{'Yes, DMARC passes' if passed else 'No, DMARC fails'} for {home}: {why}. {end}.", passed, home, policy)
    if passed and (word := lookalike(question, home)):
        return Judged(f"Yes, treat it as phishing: DMARC passes, but only for {home}, a domain that imitates the name {word.capitalize()}. "
                      "Whoever owns a lookalike domain can sign its mail correctly.", passed, home, policy)
    lead = f"No sign of spoofing: DMARC passes for {home}" if passed else f"Yes, this message is spoofed: it says it is from {home}, but DMARC fails"
    end = f" The policy p={policy} {does}." if does and not passed else "" if passed or policy else " No DMARC policy is given, so receivers decide themselves."
    return Judged(f"{lead}. {said[0][0].upper()}{'; '.join(said)[1:]}.{end}", passed, home, policy)
