"""Document authenticity from what can be computed: hashes, signatures and certificate chains."""
import asyncio
import base64
import hashlib
import re

import httpx

from teras import duasalinan, kodmac, meterai, patahbaris, petikdoi, petunjuk, sirisijil, tarikbalik, tarikh
from teras.balasan import missing, reply
from teras.klien import SourceDown
from teras.pagar import Blocked
from teras.tetapan import limits

VERSION = "1.2.0"
METHOD = ("Hashes are recomputed over the exact bytes of the quoted text or of the linked file and compared with the claimed ones. Signatures are checked with the public key "
          "given (RSA, ECDSA, Ed25519, or a signed token), an HMAC with the shared key, and each certificate with the one that issued it, its dates and the Mozilla root "
          "store; a revocation the question reports is set beside the "
          "date of signing. Line breaks that were lost on the way are put back when that makes the hash or signature fit. "
          "One failed check = not authentic; when a second copy in the question holds the hash, the words that differ are named. "
          "With nothing to "
          "compute, the findings the question reports are weighed and named.")
WHY_DISTINCT = "Recomputes the hash or signature and shows the value, so the verdict can be repeated with openssl; it says inconclusive when there is nothing to compute."
EXAMPLE = 'Is the document "hello" authentic? Its SHA-256 is 2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824'
LINK = re.compile(r"https?://[^\s\"'<>`]+", re.I)
LAPSED = re.compile(r"\b(commission|certificate|licen[cs]e|seal|authori[sz]ation|appointment)\s+(?:had\s+|has\s+)?(?:expired|ended|lapsed)\s+(?:on\s+)?", re.I)
DATED = re.compile(r"\b(?:dated|signed on|notari[sz]ed on|issued on)\s+", re.I)
LAPSED_YEAR = re.compile(r"\b(commission|certificate|licen[cs]e)\s+(?:had\s+|has\s+)?expired\s+in\s+(\d{4})\b", re.I)
SIGNED_YEAR = re.compile(r"\b(?:signed|dated|notari[sz]ed|issued)\s+in\s+(\d{4})\b", re.I)
SIGNED_ON = re.compile(r"\b(?:signature|signed|signing|issued?|approv\w+)\b[^.;?\d]{0,25}$", re.I)
MADE_ON = re.compile(r"\b(?:manufactur\w+|production|produced|sampl\w+|harvest\w*|test(?:ed|ing)?|analysed|analyzed)\b[^.;?\d]{0,25}$", re.I)
REPORTS = re.compile(r"\b(?:if|when|because|since|given|although|though|where|whose|that|with|but)\b")
GIVEN_ROOT = re.compile(r"\b(?:trusted|trust|our|corporate|pinned)\s+(?:\w+\s+){0,2}?(?:root|anchor)", re.I)
WORDS = re.compile(r"[^\W\d_]{2,}")


class TooLarge(Exception):
    """The linked file is over the size limit of the guard, so its bytes were not kept."""


async def linked(client, url):
    """(bytes, evidence) of a file the caller links to, read through the address guard."""
    try:
        held = await client.named(url)
    except Blocked as reason:
        if "larger than" in str(reason):
            raise TooLarge from None
        raise
    except (OSError, httpx.HTTPError):
        raise SourceDown("the linked document could not be read") from None
    if held["status"] != 200:
        raise SourceDown(f"the link answered with HTTP {held['status']}")
    return base64.b64decode(held["body"]), {"source": "linked document", "url": held["url"], "retrieved_at": held["read_at"]}


def too_large(url, claimed):
    """The reply for a linked file over the limit: nothing was compared, so neither yes nor no."""
    size = limits()["guard"]["max_body_bytes"]
    own = f" Compute the hash of the file yourself and compare it with {claimed[0]}." if claimed else ""
    return reply(f"It cannot be told whether the linked file is authentic: it is larger than the limit of {size / 2**20:g} MB "
                 f"({size:,} bytes) of this service, so its hash was not compared.{own}",
                 method=METHOD, confidence="partial", fields={"document": url, "authentic": None, "verdict": "Inconclusive"}, checks=[], certificates=[],
                 limitations=["The limit is a safety rule for links that a question names; the text of a document can be given in quotes instead."])


def lapsed(text, today):
    """'the commission expired on 2024-01-31, before the document date 2024-03-15', when the question gives both dates in that order; else None."""
    end, made = LAPSED.search(text), DATED.search(text)
    if not end or not made:
        years = LAPSED_YEAR.search(text), SIGNED_YEAR.search(text)
        late = all(years) and int(years[0][2]) < int(years[1][1])
        return f"the {years[0][1].lower()} expired in {years[0][2]}, before the document was signed in {years[1][1]}" if late else None
    days = dict(tarikh.dates(text, today))
    ends, dated = days.get(end.end()), days.get(made.end())
    return f"the {end[1].lower()} expired on {ends}, before the document date {dated}" if ends and dated and ends < dated else None


def too_early(text, today):
    """'it was signed on 2026-11-02, before the goods were made or tested on 2026-11-18', when the question gives both dates in that order; else None."""
    held = {}
    for end, day in tarikh.dates(text, today):
        at = max((m.start() for m in tarikh.DATE.finditer(text) if m.start() <= end), default=end)
        for name, form in (("signed", SIGNED_ON), ("made", MADE_ON)):
            if form.search(text[max(0, at - 60):at]):
                held[name] = max(day, held.get(name, day))
    if {"signed", "made"} <= set(held) and held["signed"] < held["made"]:
        return f"it was signed on {held['signed']}, before the goods it describes were made or tested on {held['made']}"
    return None


def from_mac(ask, held):
    """The reply for a text with an HMAC tag and the shared key, or None when no text is quoted."""
    how, secret, tag, raw, rest = held
    given = ask.get("document")
    text = meterai.content_of(rest) or kodmac.quoted(rest) or (given if given and not meterai.HEX.search(given) else None)
    if text is None:
        return None
    title, real = f"HMAC-{meterai.TITLES[how]}", kodmac.worked(how, secret, text.encode())
    good = real == tag
    lead = f"Yes, the text is intact: its {title} under the shared key is the tag given ({tag})." if good else (
        f"No, the text or the tag was changed: the {title} of the text under the shared key is {real}, not {tag}.")
    return reply(lead, method=METHOD, confidence="computed", fields={"document": f"the quoted text ({len(text.encode())} bytes)", "authentic": good,
                                                                 "verdict": "Authentic" if good else "Forged"},
                 checks=[{"check": title, "passed": good, "detail": f"computed: {real}"}], certificates=[],
                 limitations=[f"The key was read as {'hex' if raw else 'text'}.", "Everybody who holds the shared key can make such a tag, so it does not tell who did."])


def only_asked(low, at):
    """True for "was it edited in photoshop?": the phrase is what the question asks, not what it reports."""
    start = max(low.rfind(mark, 0, at) for mark in (". ", "? ", "! ", "\n")) + 1
    rest = re.split(r"[.!](?:\s|$)", low[at:])[0]
    return "?" in rest and bool(re.match(r"\W*(?:is|was|were|are|has|have|does|do|did|can|could)\b", low[start:])) and not REPORTS.search(low[start:at])


def stated(text, rule):
    """(finding, True | False) that the question itself reports, or None. Bad news counts first."""
    low = " ".join(text.lower().split())
    for words, good in ((rule["bad"], False), (rule["ok"], True)):
        for phrase in words:
            hit = re.search(rf"(?<!not )(?<!no )(?<!in)\b{re.escape(phrase)}\b", low)
            if hit and not only_asked(low, hit.start()):
                return phrase, good
    return None


def withdrawn(checks):
    """The signature fits and yet the document cannot be relied on, because the certificate was withdrawn."""
    return any(c.what == "signature" and c.ok for c in checks) and [c.what for c in checks if c.ok is False] == ["revocation"]


def summed_up(checks):
    """(verdict of the specification, authentic, rule for the confidence)."""
    if any(check.ok is False for check in checks):
        return "Forged" if any(c.ok is False and c.what in ("signature", "signed token") for c in checks) else "Likely forged", False, "computed"
    good = [check for check in checks if check.ok]
    strong = [check for check in good if check.what in ("signature", "signed token") or check.what.endswith("hash")]
    if strong and not any(check.what.startswith(("MD5", "SHA-1 ")) for check in strong):
        return "Authentic", True, "computed"
    if strong or any(check.what in ("certificate chain", "trusted root") for check in good):
        return "Likely authentic", True, "single"
    return "Inconclusive", None, "partial"


def with_breaks(data, claimed, signature, key, subject, most):
    """(bytes, subject) of a quoted text whose lost line breaks are put back, when only then the claimed hash or the signature fits."""
    def fits(raw):
        return any(hashlib.new(kind, raw).hexdigest() == digest for digest in claimed for kind in meterai.SIZES[len(digest)]) or bool(
            signature and key and meterai.signed_by(key, signature, raw))
    if not claimed and not (signature and key):
        return data, subject
    held = patahbaris.restored(data.decode(), fits, most["hash"] if claimed else most["signature"])
    if held is None or held.encode() == data:
        return data, subject
    return held.encode(), f"{subject.split(' (')[0]} ({len(held.encode())} bytes, with its {held.count(chr(10))} lost line break{'s' * (held.count(chr(10)) > 1)} put back)"


def reported(text, rule):
    """(verdict, authentic, sentence, checks) from the findings the question describes, or None."""
    signs = petunjuk.read(text, rule)
    authentic = petunjuk.weighed(signs)
    if authentic is None:
        return None
    bad, good = "; ".join(s.text for s in signs if not s.good), "; ".join(s.text for s in signs if s.good)
    lead = "Yes, likely authentic" if authentic else "No, likely forged or altered: it is not genuine and unaltered as it stands"
    told = f"{lead}. The question reports: {good if authentic else bad}." + (f" In its favour: {good}." if good and not authentic else "")
    return ("Likely authentic" if authentic else "Likely forged", authentic, f"{told} This rests on that report; nothing was given to recompute it.",
            [meterai.Check("reported finding", s.good, s.text) for s in signs])


async def of_citation(client, question, doi, title, before):
    """The reply for a citation with a DOI: the registration agency's record decides."""
    paper, held = await petikdoi.record(client, doi)
    genuine, told = petikdoi.told(doi, title, before, paper, question)
    return reply(told, method=METHOD, confidence="partial" if genuine is None else "single", evidence=[held.evidence()],
                 fields={"document": doi, "authentic": genuine, "verdict": {True: "Likely authentic", False: "Likely "
                     r"forged", None: "Inconclusive"}[genuine]}, checks=[], certificates=[],
                 limitations=["Crossref registers most journals; other agencies (DataCite, mEDRA) hold DOIs that it does not.", "A genuine citation says nothing about "
                     r"whether the work is right."])


async def answer(ask, client):
    given, question = ask.get("document"), ask.question
    text = "\n".join(part for part in (given, question) if part)
    if not WORDS.search(text):
        return missing(["the document (its text or a link, with a hash, signature or certificate to check it against)"], EXAMPLE, METHOD)
    if (held := kodmac.read(question)) and (told := from_mac(ask, held)):
        return told
    if (cited := petikdoi.read(text)) and not meterai.HEX.search(meterai.PEM.sub(" ", text).replace(cited[0], " ")) and not meterai.JWS.search(text):
        return await of_citation(client, text, *cited)
    found, evidence, checks, notes = meterai.pems(text), [], [], []
    key, content, link = meterai.public_key(found, text), meterai.content_of(text), LINK.search(meterai.PEM.sub(" ", text))
    if content is None and not link:
        content = meterai.passage_of(text)
    claimed = meterai.claimed_hashes(text.replace(content, " ") if content else text)
    signature = meterai.signature_bytes(text)
    if content is not None:
        data, subject = content.encode(), f"the quoted text ({len(content.encode())} bytes)"
    elif link and "BEGIN" not in given and not meterai.JWS.search(text):
        try:
            data, source = await linked(client, link.group().rstrip(".,;)?"))
        except TooLarge:
            return too_large(link.group().rstrip(".,;)?"), claimed)
        evidence, subject = [source], f"the linked file ({len(data)} bytes)"
    elif given and question and "BEGIN" not in given and (claimed or signature) and not meterai.HEX.fullmatch(given) and not meterai.HEX.search(given):
        data, subject = given.encode(), f"the text in the document parameter ({len(given.encode())} bytes)"
    else:
        data, subject = None, "the document"
    if data is not None and not evidence:
        data, subject = await asyncio.to_thread(with_breaks, data, claimed, signature, key, subject, ask.options["breaks_most"])
    if data is not None:
        checks += [meterai.hash_check(data, digest, text) for digest in claimed]
    elif len(claimed) > 1 and len(claimed[0]) == len(claimed[1]):
        checks.append(meterai.Check("hash", False, f"the two hashes given are different ({claimed[0]} and {claimed[1]}), so they are not of the same file"))
    elif claimed and len(re.findall(claimed[0], text, re.I)) > 1:
        checks.append(meterai.Check("stated hash", True, f"the two hashes given are the same ({claimed[0]})"))
        notes.append("The hashes were compared as given; the file itself was not hashed.")
    chain = []
    if "CERTIFICATE" in found:
        signing = tarikbalik.read(meterai.PEM.sub(" ", text), client.now().date())
        more, chain = meterai.chain_checks(found["CERTIFICATE"], client.now(), signing.signed, bool(GIVEN_ROOT.search(meterai.PEM.sub(" ", text))))
        checks += more + signing.checks
    if "BROKEN" in found:
        checks.append(meterai.Check("key or certificate", False, "a PEM block is damaged and cannot be decoded"))
    checks += [check for check in (meterai.signature_check(text, data, key), meterai.jws_check(text, key)) if check]
    verdict, authentic, confidence = summed_up(checks)
    if checks:
        done = "; ".join(check.detail.rstrip(".") for check in sorted(checks, key=lambda c: (c.ok is not False, c.ok is None)))
        lead = {True: f"Yes, {subject} is {verdict.lower()}", False: f"No, {subject} is not authentic ({verdict.lower()})", None: f"Inconclusive for {subject}"}[authentic]
        answer_text = f"{lead}: {done}."
        if withdrawn(checks):
            rest = "; ".join(c.detail.rstrip(".") for c in checks if c.what not in ("revocation", "signature"))
            answer_text = (f"No, do not rely on {subject}: {next(c.detail for c in checks if c.what == 'revocation')}. The signature itself does verify with the key given, "
                           f"but whoever took the key could have made it. Also checked: {rest}.")
        if authentic is False and (other := await asyncio.to_thread(duasalinan.compared, text, content, claimed, ask.options["breaks_most"]["hash"])):
            answer_text += f" {other}"
    elif data is not None:
        digest = hashlib.sha256(data).hexdigest()
        wanted = next((kind for kind, title in meterai.TITLES.items() if re.search(rf"\bwhat\b[^?]{{0,60}}\b{title.replace('-', '[- ]?')}\b", question, re.I)), None)
        answer_text = (f"Inconclusive. The SHA-256 hash of {subject} is {digest}. Compare it with the hash its issuer published; no hash, signature or certificate was given "
                       "to check it against.")
        if wanted:
            answer_text = (f"The {meterai.TITLES[wanted]} hash of {subject} is {hashlib.new(wanted, data).hexdigest()}. Nothing was given to check it against, so whether the "
                           "document is authentic stays open.")
        checks.append(meterai.Check("SHA-256 hash", None, f"computed: {digest}"))
    elif late := lapsed(text, client.now().date()) or too_early(text, client.now().date()):
        authentic, verdict = False, "Likely forged"
        answer_text = f"No, not valid as it stands and likely forged: {late}. This rests on the dates in the question."
        checks.append(meterai.Check("dates", False, late))
    elif weighed := reported(sirisijil.told(text), ask.options["evidence"]):
        verdict, authentic, answer_text, more = weighed
        checks += more
    elif report := stated(text, ask.options["stated"]):
        phrase, authentic = report
        verdict = "Likely authentic" if authentic else "Likely forged"
        lead = "Yes, likely authentic" if authentic else "No, likely forged"
        answer_text = f'{lead}: the question reports "{phrase}". This rests on that report; nothing was given to recompute it.'
        checks.append(meterai.Check("reported finding", authentic, f"the question says: {phrase}"))
    else:
        answer_text = ("Inconclusive. The document's authenticity cannot be computed from a description. Send its text in quotes or a link, with the hash its issuer "
                       "published, or a signature with the public key.")
        if claimed:
            answer_text = f"Inconclusive. A hash is given ({claimed[0]}), but not the document or a second hash to compare it with."
    return reply(answer_text, method=METHOD, confidence=confidence, evidence=evidence,
                 fields={"document": link.group() if link and evidence else subject, "authentic": authentic, "verdict": verdict},
                 checks=[{"check": check.what, "passed": check.ok, "detail": check.detail} for check in checks],
                 certificates=[{"subject": meterai.short(c.subject), "issuer": meterai.short(c.issuer), "not_after": c.not_valid_after_utc} for c in chain],
                 limitations=[*notes, "A matching hash shows the bytes are the ones that were hashed; who published that hash has to be known from elsewhere.",
                              "Signatures embedded in PDF files, stamps, handwriting and layout are not examined.", "Certificate revocation is not checked."])
