"""A limit that a question sets for a figure ("above 3 billion", "at least 99.5 %"), and whether the figure is on that side of it."""
import re
from dataclasses import dataclass
from decimal import Decimal

SCALE = {"k": 10**3, "thousand": 10**3, "m": 10**6, "mn": 10**6, "million": 10**6, "b": 10**9, "bn": 10**9, "billion": 10**9, "trillion": 10**12}
LIMIT = re.compile(
    r"\b(?:(more than|above|over|greater than|higher than|exceed(?:s|ed|ing)?)|(at least|no less than|not less than)"
    r"|(less than|below|under|fewer than|lower than)|(at most|no more than|not more than|up to))\s+"
    r"[$~]?(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?:\s?(k|mn?|bn?|thousand|million|billion|trillion)\b)?", re.I)


@dataclass(frozen=True)
class Limit:
    side: int         # 1 more than, 2 at least, 3 less than, 4 at most
    value: Decimal
    end: int          # where it ends in the text: what follows is its unit

    def holds(self, figure):
        return {1: figure > self.value, 2: figure >= self.value, 3: figure < self.value, 4: figure <= self.value}[self.side]


def limit(text):
    """The first limit in the text, or None."""
    found = LIMIT.search(text)
    if not found:
        return None
    side = next(at for at in range(1, 5) if found[at])
    return Limit(side, Decimal(found[5].replace(",", "")) * SCALE.get((found[6] or "").lower(), 1), found.end())
