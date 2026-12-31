"""Is a Bitcoin payment final when a light client holds one header and a Merkle branch? What such a proof shows, by the number of headers on top of it."""
import re
from typing import NamedTuple

from teras.soalan import WORDS

PROOF = re.compile(r"\b(?:SPV|light\s+client|merkle|block\s+header)\b", re.I)
COIN = re.compile(r"\b(?:bitcoin|BTC)\b", re.I)
NUMBER = rf"(\d{{1,4}}|no|zero|{'|'.join(WORDS)})"
ON_TOP = re.compile(rf"\b{NUMBER}\s+(?:(?:subsequent|further|more|additional|later|block)\s+){{0,2}}(?:confirmations?|confirmation\s+headers?"
                    r"|headers?\s+(?:on\s+top|after)|blocks?\s+on\s+top)\b"
                    rf"|\bconfirmations?\s*(?:=|:|of|is|are)\s*{NUMBER}\b|\bunconfirmed\b", re.I)
ASKS = re.compile(r"\b(?:safe|final\w*|enough|sufficient|accept\w*|release|mint|secure|trust|ok(?:ay)?)\b[^.?!]*\?", re.I)
AMOUNT = re.compile(r"[$€£]\s?\d[\d,.]*\s*(?:k|m|bn|thousand|million|billion)?\b", re.I)


class Told(NamedTuple):
    text: str
    safe: bool
    depth: int


def read(question, needed=6):
    """The Told of the question, or None."""
    if not (PROOF.search(question) and COIN.search(question) and ASKS.search(question)):
        return None
    found = {0 if not (word := (m[1] or m[2] or "zero").lower()) or word in ("no", "zero") else int(WORDS.get(word) or word) for m in ON_TOP.finditer(question)}
    if len(found) != 1:
        return None
    depth, amount = found.pop(), AMOUNT.search(question)
    worth = f" for {amount[0].strip()}" if amount else ""
    shows = "the header and the Merkle branch prove only that the transaction is in that one block"
    if depth >= needed:
        return Told(f"Yes, by the usual rule of {needed} confirmations: {depth} headers stand on top. Check too that they link up, meet the current difficulty and belong to "
                    f"the chain with the most work{', and ask for more' + worth if amount else ''}.", True, depth)
    on = "no block on top" if not depth else f"only {depth} on top"
    return Told(f"No, not safe{worth}: {shows}. With {on} it can still be replaced by a longer chain, or mined in secret for about the price of {depth + 1} "
                f"block{'s' if depth else ''}. Wait for at least {needed} confirmations (about {needed * 10} minutes), and check the difficulty and that the headers "
                "belong to the chain with the most work.", False, depth)
