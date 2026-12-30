"""The date a document was signed and the withdrawal of the signer's certificate, as a question reports them (an OCSP reply, a CRL entry)."""
import re
from typing import NamedTuple

from teras import tarikh
from teras.meterai import Check

REVOKED = re.compile(r"\brevo(?:ked|cation)\b", re.I)
NOT_REVOKED = re.compile(r"\b(?:not\s+(?:been\s+)?|never\s+(?:been\s+)?|un|no\s+)revo(?:ked|cation)\b", re.I)
GOOD = re.compile(r"\b(?:OCSP|CRL)\b[^.?!]{0,80}?(?:\b(?:status|response|result|returns?|says|shows|is)\b\W*(?:\w+\W+){0,2}?good\b|\bnot\s+(?:been\s+)?revoked\b)", re.I)
REASON = re.compile(r"\breason\b\W*(?:code\W*)?(?:is\W+|was\W+)?([A-Za-z]+(?:[ _-][Cc]ompromise)?)", re.I)
COMPROMISE = re.compile(r"\b(?:key|ca|private\s+key)[ _-]?compromise(?:d)?\b", re.I)
SIGNED = re.compile(r"\b(?:sign(?:ed|ing)|signature\s+(?:date|time|dated|made)|signing\s+(?:date|time))\b"
                    r"[^.?!:]{0,30}?(?:\bon\b|\bat\b|\bdate\b|\btime\b|:|=|\bis\b)\s*", re.I)
NO_STAMP = re.compile(r"\b(?:no|without(?:\s+an?)?|lacks?(?:\s+an?)?|missing)\s+(?:\w+\s+){0,2}?time[- ]?stamp", re.I)
STAMP = re.compile(r"\b(?:trusted|RFC\s?3161|TSA|qualified)\s+(?:\w+\s+)?time[- ]?stamp", re.I)


class Signing(NamedTuple):
    signed: object    # the date the question gives for the signing, or None
    revoked: object   # the date of the revocation, or None
    checks: list


def first_day(days, start, span=40):
    return next((day for at, day in days if start <= at <= start + span), None)


def read(text, today):
    """What the question says about the signing date and a revocation, with the check that follows from the two."""
    days = sorted(tarikh.dates(text, today))
    signed = next((day for m in SIGNED.finditer(text) if (day := first_day(days, m.end(), 6))), None)
    hit = next((m for m in REVOKED.finditer(text) if not NOT_REVOKED.search(text[max(0, m.start() - 16):m.end()])), None)
    if not hit:
        return Signing(signed, None, [Check("revocation", True, "the question reports that the certificate is not revoked")] if GOOD.search(text) else [])
    if re.match(r"[^.!]*\?", text[hit.end():]) and not first_day(days, hit.end()):   # "was it revoked?" reports nothing
        return Signing(signed, None, [])
    day, reason = first_day(days, hit.end()), REASON.search(text[hit.end():hit.end() + 120])
    why = f" ({reason[1]})" if reason else " (key compromise)" if COMPROMISE.search(text) else ""
    stamped = bool(STAMP.search(text)) and not NO_STAMP.search(text)
    told = f"the signer's certificate was revoked{f' on {day}' if day else ''}{why}"
    if signed and day and signed < day:
        if stamped:
            return Signing(signed, day, [Check("revocation", True, f"{told}, after the timestamped signing on {signed}")])
        return Signing(signed, day, [Check("revocation", False, f"{told}; the claimed signing on {signed} is earlier, but no trusted timestamp proves that date")])
    if signed and day:
        told += f", before the claimed signing on {signed}"
    return Signing(signed, day, [Check("revocation", False, told + ("" if stamped else ", and no trusted timestamp shows an earlier signing"))])
