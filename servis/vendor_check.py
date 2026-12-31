"""Vendor check: is the VAT number valid in VIES, does the registered name match the vendor, and is the vendor on a sanctions list."""

import itertools
import re
import time

from teras import cukaias, pakejvendor, sekatan, syarikat, tapisan
from teras.balasan import missing, reply
from teras.klien import SourceDown
from teras.tetapan import services

VERSION = "1.1.0"
METHOD = (
    "valid is the answer of VIES, the European Commission's VAT number validation, for the member state in the number's prefix (EU states and Northern "
    "Ireland, XI). The vendor name is compared with the registered name after case, punctuation and legal forms are set aside. The vendor name is also "
    "screened against the sanctions lists of sanctions-screen (same score and threshold). valid says only whether the number is registered; the "
    "verdict adds the name comparison and the screening. A packet written in the question (tax number, bank account, register extract, certificate, screening result) is "
    "checked by its own figures, the form of the number and its check digits: one failing check fails the whole."
)
WHY_DISTINCT = "Separates the three checks a buyer needs, says which member states do not share the registered name, and never treats a sanctions match as an invalid number."
EXAMPLE = "Is IE6388047V a valid VAT number for Google Ireland Limited?"
NUMBER = re.compile(r"(?<![A-Za-z0-9])(?=([A-Z]{2})[\s.-]?([0-9A-Z](?:[0-9A-Z]|[\s.-](?=\d)){1,14})(?![0-9A-Za-z]))")  # overlapping: "IS IE63..." finds IE
DUTCH = re.compile(r"(?<![A-Za-z0-9])NL[\s.-]?((?:\d[\s.-]?){9}B[\s.-]?\d{2})(?![0-9A-Za-z])")  # written with dots or spaces, also before the B: NL 8590.48.313.B01
FOR = re.compile(r"\b(?:for|vendor|supplier|company|of|belong(?:s|ing)? to|registered to)\s+([A-Z0-9][\w&'.,-]*(?:\s+(?:[A-Z0-9&][\w&'.,-]*|de|der|la|of|and|und|et))*)")
SCREENED = re.compile(r"\bis\s+([A-Z0-9][\w&'.-]*(?:\s[A-Z0-9&][\w&'.-]*){0,6})\s(?:on|under|sanctioned)\b")  # "and is Siemens AG on any sanctions list?"
LABELLED = r"(?:VAT|TVA|BTW|MwSt|USt-IdNr)\b"
BESIDE = re.compile(r"(?<![\w&'.-])([A-Z0-9][\w&'.-]{0,40}(?:\s{1,3}(?:[A-Z&][\w&'.-]{0,40}|de|der|la|of|and|und|et)){0,6})[\"”]?\s{0,3},?\s{0,3}"
                    rf"\(?(?:(?:with\s{{1,3}}|has\s{{1,3}})?(?:the\s{{1,3}})?(?:EU\s{{1,3}})?{LABELLED}|[A-Z]{{2}}\d{{8}})")
LISTED = re.compile(rf":\s{{1,3}}([A-Z0-9][\w&'. -]{{1,60}}?)\s{{0,3}},[^:?]{{0,80}}\b(?:{LABELLED}|[A-Z]{{2}}\d{{8}})")  # "Vendor verification: SAP SE, Germany, VAT DE..."
NUMBER_LABEL = re.compile(r"(?:^|[\s,;]+)(?:EU\s+)?(?:VAT|TVA|BTW|MwSt|USt-IdNr)\b.*", re.S)  # "Acme Ltd, VAT IE...": the name ends before the label


def vat_of(text, rule):
    """(country, number) for the first VAT number with a known prefix and at least two digits; ('GB', number) style for prefixes VIES does not hold."""
    for country, rest in [*(("NL", number) for number in DUTCH.findall(text)), *NUMBER.findall(text)]:
        number = re.sub(r"[\s.-]", "", rest)
        country = rule["prefix_alias"].get(country, country)
        if sum(c.isdigit() for c in number) >= 2 and (country in rule["vies_states"] or country in rule["not_in_vies"]):
            return country, number
    return None


def vendor_of(ask):
    if ask.get("vendor"):
        return ask.get("vendor")
    for found in FOR.finditer(ask.question):
        words = NUMBER_LABEL.sub("", found[1]).split()
        name = " ".join(itertools.takewhile(lambda word: not vat_of(word, ask.options), words)).rstrip(".,?")
        if name and not vat_of(name, ask.options):
            return name
    for form in (LISTED, BESIDE, SCREENED):
        for found in form.finditer(ask.question):
            words = list(itertools.dropwhile(lambda word: word in ask.options["not_names"], found[1].split()))
            if words and not vat_of(" ".join(words), ask.options):
                return " ".join(words)
    return ""


def compared(vendor, registered):
    """'same', 'similar' (every word of the shorter name is in the longer one), 'different', or None when there is nothing to compare."""
    if not vendor or not registered or registered.strip("- ") == "":
        return None
    ours, theirs = syarikat.key(vendor).split(), syarikat.key(registered).split()
    if ours == theirs:
        return "same"
    short, long = sorted((set(ours), set(theirs)), key=len)
    return "similar" if short and (short <= long or ours[0] == theirs[0]) else "different"  # "Amazon EU" and "Amazon Europe Core" start alike


async def asked_of_vies(client, country, number, rule):
    """The reading of VIES. When too many ask it at once it refuses with status 200, and a moment later it answers: it is asked again, past the cache, while there is time."""
    started = time.monotonic()
    held = await client.fetch("vies", path=f"/{country}/vat/{number}")
    for pause in rule["busy_pauses_s"]:
        if held.json().get("userError", "") not in rule["busy_states"] or time.monotonic() - started > rule["busy_last_try_s"]:
            break
        await client._pause(pause)
        held = await client.fetch("vies", path=f"/{country}/vat/{number}", fresh=True)
    return held


async def screened(client, vendor):
    """(matches, lists read) or (None, reason) when the list file is not there."""
    rule = next(entry["options"] for entry in services() if entry["name"] == "sanctions-screen")
    try:
        held = await client.local("sanctions", vendor.lower(), lambda: sekatan.search(vendor, rule))
    except SourceDown as reason:
        return None, str(reason)
    return [hit for hit in held["hits"] if hit["score"] >= rule["match_at"]], held["lists"]


def from_packet(told):
    """The reply for a vendor packet that stands in the question: one combined pass or fail, with the check that fails."""
    text, good, checks, held = told
    number = checks.get("tax identifier")
    return reply(text, verdict="pass" if good else "fail", method=METHOD, confidence="computed",
                 fields={"vendor": held["name"], "vat_number": held.get("tax"), "valid": False if number and not number[0] else None, "registered_name": held.get("extract"),
                         "registered_address": None},
                 checks=[{"check": name, "pass": fine, "why": words} for name, (fine, words) in checks.items()],
                 limitations=["Worked out from the packet in the question; VIES, the register and the sanctions lists were not asked.",
                              "A number that is written correctly can still be unregistered."])


async def by_employer_number(ask, client, ein, cik):
    """The reply for a US tax ID: the SEC's record of the company holds its employer number."""
    held = await client.fetch("edgar", path=f"/CIK{cik}.json", empty=404)
    if not held.body.startswith(b"{"):
        return missing([f"a CIK number that the SEC knows ({int(cik)} is not one)"], EXAMPLE, METHOD)
    record = held.json()
    good, text = cukaias.told(ein, record, vendor_of(ask), cik)
    return reply(text, verdict={True: "valid", False: "invalid", None: "not_checked"}[good], method=METHOD, confidence="single" if good is not None else "partial",
                 fields={"vendor": vendor_of(ask) or record.get("name"), "vat_number": ein, "valid": good, "registered_name": record.get("name"), "registered_address": None},
                 evidence=[held.evidence()], limitations=["A US employer number is no VAT number: VIES was not asked.", "The SEC holds only companies that report to it."])


async def answer(ask, client):
    if told := pakejvendor.read(ask.question, client.now().date()):
        return from_packet(told)
    if asked := cukaias.read(ask.question):
        return await by_employer_number(ask, client, *asked)
    rule = ask.options
    found = vat_of(f"{ask.get('vat_number').upper()} {ask.question}", rule)
    vendor = vendor_of(ask)
    if not found:
        return missing(["the VAT number with its country prefix (such as IE6388047V)"], EXAMPLE, METHOD)
    country, number = found
    vat = f"{country}{number}"
    limits = ["VIES confirms registration for intra-EU trade only; it does not say the vendor is trustworthy.", "Some member states do not share the name or address."]
    if country in rule["not_in_vies"]:
        return reply(
            f"{vat} was not checked: VIES holds EU member states and Northern Ireland (XI) only, not {rule['not_in_vies'][country]}. valid is left empty.",
            verdict="not_checked",
            method=METHOD,
            confidence="none",
            fields={"vendor": vendor or None, "vat_number": vat, "valid": None, "registered_name": None, "registered_address": None},
            limitations=limits,
        )
    held = await asked_of_vies(client, country, number, rule)
    body = held.json()
    state = body.get("userError", "")
    if state not in ("VALID", "INVALID", "INVALID_INPUT"):
        raise SourceDown(f"VIES did not give an answer for {country} ({state or 'no status'})")
    valid = bool(body.get("isValid"))
    name = None if str(body.get("name", "")).strip("- ") == "" else " ".join(body["name"].split())
    address = None if str(body.get("address", "")).strip("- ") == "" else ", ".join(line.strip() for line in body["address"].splitlines() if line.strip())
    evidence = [held.evidence(request_date=body.get("requestDate"))]
    year = tapisan.past_year(ask.question, client.now().year)
    lead = f"Cannot tell for {year}: VIES answers for the day of the check only. Today " if year else ""
    if not valid:
        return reply(
            f"{lead}{vat} is not a valid VAT number: VIES ({country}) has no active registration for it on {str(body.get('requestDate', ''))[:10]}.",
            verdict="invalid",
            method=METHOD,
            confidence="partial" if year else "single",
            fields={"vendor": vendor or None, "vat_number": vat, "valid": False, "registered_name": None, "registered_address": None},
            evidence=evidence,
            limitations=limits,
        )
    same = compared(vendor, name)
    hits, lists = await screened(client, vendor) if vendor else (None, "no vendor name was given")
    parts = [
        f"{lead}{vat} is a valid VAT number in VIES ({country})"
        + (f", registered to {name.rstrip('.')}" if name else ", but this member state does not share the registered name")
    ]
    if address and re.search(r"\b(?:address|where|located)\b", ask.question, re.I):
        parts.append(f"registered address: {address}")
    if same == "same":
        parts.append(f"the name matches {vendor}")
    elif same == "similar":
        parts.append(f"the registered name shares part of {vendor} but is not the same: check it is the same company")
    elif same == "different":
        parts.append(f"the registered name does not match {vendor}")
    elif not vendor:
        parts.append("no vendor name was given to compare")
    if hits:
        parts.append(f"{vendor} matches a sanctions entry: {hits[0]['matched_name']} ({hits[0]['list']}, {hits[0]['reference']}, score {hits[0]['score']:.2f})")
    elif hits is not None:
        parts.append(f"{vendor} is not on the {len(lists)} sanctions lists screened")
    else:
        parts.append(f"sanctions were not screened ({lists})")
    verdict = "sanctions_match" if hits else "name_differs" if same == "different" else "verified" if same == "same" and hits is not None else "valid"
    confidence = "single" if not year and verdict in ("verified", "sanctions_match", "name_differs") else "partial"
    return reply(
        ". ".join(part[0].upper() + part[1:] for part in parts) + ".",
        verdict=verdict,
        method=METHOD,
        confidence=confidence,
        fields={"vendor": vendor or None, "vat_number": vat, "valid": True, "registered_name": name, "registered_address": address},
        name_check=same,
        sanctions_matches=[{key: hit.get(key) for key in ("matched_name", "name", "score", "list", "reference")} for hit in hits or []],
        evidence=evidence,
        limitations=limits,
    )
