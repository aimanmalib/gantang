"""Tokens "burned" by sending them to an address nobody holds, while totalSupply() stays as it was: what that does to the supply."""
import re
from decimal import Decimal
from typing import NamedTuple

SCALE = {"": 1, "k": 10**3, "thousand": 10**3, "m": 10**6, "mn": 10**6, "million": 10**6, "b": 10**9, "bn": 10**9, "billion": 10**9, "t": 10**12, "trillion": 10**12}
ADDRESS = re.compile(r"\b0x[0-9a-f]{40}\b", re.I)
NOBODY = re.compile(r"\b0x0{35,40}(?:dead)?\b|\b0x0*(?:\.{2,}|…)(?:0*|dead)\b|\b(?:dead|burn|null|zero)\s+(?:address|wallet)\b", re.I)
AMOUNT = re.compile(r"(?<![\w.,$])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s?(k|thousand|mn?|million|bn?|billion|t|trillion)?\b(?!\s*%)", re.I)
TOTAL = re.compile(r"\btotal\s?supply\b(?:\s*\(\s*\))?`?[^\d.?]{0,40}$", re.I)
OUT_OF = re.compile(r"\b(?:out\s+)?of\s+(?:the\s+|a\s+)?(?:total\s+|initial\s+)?$", re.I)
MOVED = re.compile(r"\b(?:transferr?\w*|sen[dt]\w*|mov(?:ed|ing)|went|sit|sits|held|parked)\b", re.I)
CLAIM = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*(?:%|per\s?cent\b)", re.I)
AFTER = re.compile(r"\b(?:fell|dropped|decreased|reduced\s+to|now\s+returns\s+less|was\s+lowered)\b", re.I)


def without_dead(text):
    """The text without the addresses nobody holds: they are never the token that is asked about."""
    return ADDRESS.sub(lambda m: " " if NOBODY.fullmatch(m[0]) else m[0], text)


class Burn(NamedTuple):
    supply: Decimal
    dead: Decimal
    text: str


def show(value):
    return f"{value:,.4f}".rstrip("0").rstrip(".")


def read(question):
    """The Burn of a question that gives totalSupply() and the amount sent away, or None. Another contract address, or a third amount, stops the reading."""
    if not NOBODY.search(question) or not MOVED.search(question) or AFTER.search(question) or any(not NOBODY.fullmatch(m[0]) for m in ADDRESS.finditer(question)):
        return None
    bare = NOBODY.sub(lambda m: " " * len(m[0]), question)
    totals, parts = set(), set()
    for m in AMOUNT.finditer(CLAIM.sub(lambda m: " " * len(m[0]), bare)):
        value = Decimal(m[1].replace(",", "")) * SCALE[(m[2] or "").lower()]
        (totals if TOTAL.search(bare[:m.start()]) or OUT_OF.search(bare[:m.start()]) else parts).add(value)
    parts -= totals
    if len(totals) != 1 or len(parts) != 1 or not any(TOTAL.search(bare[:m.start()]) for m in AMOUNT.finditer(bare)):
        return None
    supply, dead = totals.pop(), parts.pop()
    if not 0 < dead < supply:
        return None
    share = dead * 100 / supply
    text = (f"The total supply is still {show(supply)}: the {show(dead)} tokens at the burn address were transferred, not burned by the contract, "
            "so totalSupply() counts them. "
            f"They are {show(share)}% of the supply and out of circulation, which leaves {show(supply - dead)} that can move.")
    claims = {Decimal(m[1]) for m in CLAIM.finditer(question)}
    if len(claims) == 1 and (said := claims.pop()) != round(share, max(-said.as_tuple().exponent, 0)):
        text += f" The claimed {show(said)}% does not fit these figures."
    return Burn(supply, dead, text)
