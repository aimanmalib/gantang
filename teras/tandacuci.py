"""Signs of wash trading that a question states as facts, when it lists no trades: who trades with whom, who owns or funds the wallets, how the trades look."""

import re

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
