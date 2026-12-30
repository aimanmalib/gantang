"""Raw figures of a chain that a question gives itself: a total supply before its decimals, the sums of an Esplora address record, and an address as a call argument."""

import re
from decimal import Decimal

RAW = r"[`'\"]?(0x[0-9a-fA-F]{1,64}|\d{1,3}(?:,\d{3}){2,}|\d{7,})\b(?!\.\d)"
SUPPLY = re.compile(rf"\b(?:raw\s+)?[`'\"]?total_?supply(?:\s*\(\s*\))?[`'\"]?\s*(?:(?:value|call|result)\s+)?"
                    rf"(?:(?:is|was|of|=|:|returns?|returned|gives|gave|reads)\s*)+(?:raw\s+)?{RAW}", re.I)
PLACES = re.compile(r"\bdecimals?[`'\"]?(?:\s*\(\s*\))?[`'\"]?\s*(?:(?:is|are|was|were|of|=|:|returns?|returned)\s*)*[`'\"]?(\d{1,2})\b(?!\.\d)"
                    r"|\b(\d{1,2})[- ]decimals?\b", re.I)
HELD = re.compile(r"[\"'`]?(funded|spent)_txo_sum[\"'`]?\s*[:=]\s*[\"'`]?(\d[\d,]*)", re.I)
MEMPOOL = re.compile(r"\bmempool_stats\b", re.I)
CODED = r"(?:encod\w+|padd\w+|calldata|call\s+data)"
ENCODED = re.compile(rf"\baddress\b(?:(?!\bresult\b)[^?]){{0,120}}\b{CODED}\b|\b{CODED}\b[^?]{{0,60}}\baddress\b", re.I)
SELECTOR = "70a08231"   # balanceOf(address)


def whole(text):
    return int(text, 16) if text.lower().startswith("0x") else int(text.replace(",", ""))


def supply(question):
    """(raw supply, decimals) that the question gives, or None. Two different counts of decimals ("8, NOT 18"): the one that is not denied."""
    found = SUPPLY.search(question)
    places = {int(m[1] or m[2]) for m in PLACES.finditer(question)}
    return (whole(found[1]), places.pop()) if found and len(places) == 1 and max(places) <= 36 else None


def coins(question):
    """(confirmed satoshis, funded, spent) of an address record that the question quotes, or None when a sum is missing or the record holds the mempool too."""
    found = [(m[1].lower(), whole(m[2])) for m in HELD.finditer(question)]
    sums = dict(found)
    if len(found) != 2 or len(sums) != 2 or MEMPOOL.search(question) or sums["funded"] < sums["spent"]:
        return None
    return sums["funded"] - sums["spent"], sums["funded"], sums["spent"]


def encoded(question, address):
    """The 32-byte word of an address as a call argument, with the whole call data when balanceOf is named; None when the question asks for something else."""
    if not ENCODED.search(question) or not re.fullmatch(r"0x[0-9a-fA-F]{40}", address) or not re.search(r"\b(?:how|what|show|give)\b", question, re.I):
        return None
    word = address[2:].lower().rjust(64, "0")
    return word, f"0x{SELECTOR}{word}" if re.search(r"\bbalanceOf\b", question) else None


def fraction(raw, places):
    return Decimal(raw).scaleb(-places)
