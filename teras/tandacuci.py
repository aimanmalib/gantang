"""Signs of wash trading that a question states as facts, when it lists no trades: who trades with whom, who owns or funds the wallets, how the trades look."""

import re
from decimal import Decimal

from teras.soalan import sentences

WALLET = r"(?:wallets?|accounts?|address(?:es)?|traders?|part(?:y|ies)|entit(?:y|ies)|sellers?|buyers?|counterpart(?:y|ies))"
FEW = r"(?:the\s+same\s+)?(?:two|2|three|3|a\s+few|a\s+handful\s+of|the\s+same)"
NOT = re.compile(r"\b(?:no|not|none|never|without|unrelated|unconnected|independent|different|distinct|zero|0(?:\.0+)?\s*%?\s+of)\b|n['’]t\b", re.I)


def any_of(*forms):
    return re.compile(r"\b(?:" + "|".join(forms) + ")", re.I)


STRONG = {  # one person on both sides of a trade
    "the same owner stands on both sides": any_of(
        r"same\s+(?:beneficial\s+|ultimate\s+)?(?:owner(?:ship)?|entity|person|user|operator|controller|trader|party|individual)\b",
        r"common(?:ly)?\s+(?:beneficial\s+)?(?:owner|owned|control)\w*",
        r"(?:controlled|owned|operated)\s+by\s+(?:the\s+same|one|a\s+single)\b",
        rf"related\s+{WALLET}\b",
        r"owners?\s+of\s+both\b", r"(?:owns?|owned|controls?|controlled|operates?|runs?|ran|behind)\s+both\b",
    ),
    "a party trades with itself": any_of(r"self[- ]?trad\w+", r"(?:with|to|from|between)\s+(?:itself|himself|herself|themselves)\b",
                                         r"its\s+own\s+(?:orders?|wallets?|accounts?)\b"),
    "the wallets were funded from one source": any_of(r"funded\s+(?:by|from)\s+(?:the\s+same|one|a\s+single|a\s+common)\b",
                                                      r"(?:common|same|single|shared)\s+funding\s+(?:source|wallet|address)"),
}
WEAK = {  # seen in wash trading, but in honest trading too
    "the same parties trade back and forth": any_of(
        r"back[- ]and[- ]forth\b", r"round[- ]?trip\w*", r"circular(?:ly)?\b", r"in\s+(?:a\s+)?(?:circles?|loops?)\b", rf"between\s+{FEW}\s+(?:\w+\s+)?{WALLET}\b"
    ),
    "the net position does not change": any_of(
        r"(?:no|zero|little|minimal|negligible|unchanged)\s+(?:net\s+)?(?:change\s+in\s+)?(?:net\s+|beneficial\s+|economic\s+)?(?:position|exposure|ownership|risk)\b",
        r"net\s+(?:position|exposure)\s+(?:(?:is|was|stays|stayed|remains|remained|near|at)\s+)*(?:zero|0|flat|unchanged)\b",
    ),
    "the trades have one size or one rhythm": any_of(
        r"(?:identical|same|equal|uniform|matching)\s+(?:trade\s+|order\s+)?(?:sizes?|amounts?|quantit\w+|prices?|volumes?)\b",
        r"(?:regular|fixed|exact)\s+intervals?\b", r"every\s+\d+\s+(?:seconds?|minutes?)\b"
    ),
}
SHARE = re.compile(rf"\b(?:top|largest|same)\s+(?:\w+\s+)?{WALLET}\s+(?:\w+\s+){{0,4}}?(\d{{1,3}}(?:\.\d+)?)\s*%", re.I)
NUMBER = r"[$€£]?(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?:\s?(k|m|thousand|million|billion)\b)?"
PARTS = [   # the part of the volume that a sentence gives in figures: (pattern, group of the part, group of the total)
    (re.compile(rf"{NUMBER}(?:\s+[A-Za-z]{{2,10}})?,?\s+(?:out\s+)?of\s+(?:(?:an?|the|total|overall|whole|daily|weekly|trading|volume|of)\s+){{0,6}}{NUMBER}", re.I), 1, 3),
    (re.compile(rf"\bvolume\b[^.;\d]{{0,30}}?{NUMBER}[^.;\d]{{0,30}}?\bof\s+which\b[^.;\d]{{0,20}}?{NUMBER}", re.I), 3, 1),
]
BOTH = re.compile(r"\b(?:both|between|each other|itself|themselves|self[- ]?trad\w+)\b", re.I)   # the owner stands on the two sides of one trade, not only on one
PERCENT = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%\s+of\s+(?:the\s+|all\s+)?(?:\w+\s+)?volume\b", re.I)
SCALE = {"k": 10**3, "thousand": 10**3, "m": 10**6, "million": 10**6, "billion": 10**9}


def part(text):
    """(share in percent, part, total) of the volume that a sentence with one owner on both sides gives; part and total are None when it gives a percentage."""
    for start, end in sentences(text):
        piece = text[start:end].strip()
        if piece.endswith("?") or not any((m := form.search(piece)) and not NOT.search(piece[:m.start()]) for form in STRONG.values()):
            continue
        for form, small, whole in PARTS:
            if m := form.search(piece):
                one, all_ = (Decimal(m[at].replace(",", "")) * SCALE.get((m[at + 1] or "").lower(), 1) for at in (small, whole))
                if 0 < one <= all_:
                    return one * 100 / all_, one, all_
        if (m := PERCENT.search(piece)) and 0 < Decimal(m[1]) <= 100:
            return Decimal(m[1]), None, None
    return None


def stated(text, share_pct):
    """([strong signs], [weak signs], [signs denied]) that the text states. The question itself states nothing."""
    strong, weak, denied = [], [], []
    for start, end in sentences(text):
        piece = text[start:end].strip()
        if piece.endswith("?"):
            continue
        for clause in re.split(r"[;,]\s|\b(?:but|while|whereas)\b", piece):
            for held, found in ((STRONG, strong), (WEAK, weak)):
                for name, pattern in held.items():
                    if match := pattern.search(clause):
                        into = denied if NOT.search(clause[: match.start()]) else found
                        into += [name] if name not in into else []
        if (share := SHARE.search(piece)) and float(share[1]) >= share_pct:
            weak.append(f"a few wallets carry {share[1]} % of the volume")
    return strong, weak, denied
