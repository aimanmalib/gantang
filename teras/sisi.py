"""Split a question into the sides it compares: the claim and the record, the run before a change and the run after it.

A side starts where one of its marker words is written and lasts until another side's marker, inside one sentence or across the next ones.
Text before the first marker belongs to the first side the caller names. Markers are service options in config/servis.yaml (decision D24).
"""
import re
from functools import lru_cache


@lru_cache(maxsize=16)
def _pattern(markers):
    """markers: ((side, (word, ...)), ...) -> one pattern with a named group per side."""
    groups = []
    for index, (_, words) in enumerate(markers):
        alternation = "|".join(re.escape(w).replace(r"\ ", r"\s+") for w in sorted(words, key=len, reverse=True))
        groups.append(rf"(?P<s{index}>(?<![\w-])(?:{alternation})(?![\w-]))")
    return re.compile("|".join(groups), re.I)


def split(text, markers):
    """{side: text}. Every character of the question lands on exactly one side; sides keep the order of the text."""
    frozen = tuple((side, tuple(words)) for side, words in markers.items())
    sides = {side: [] for side, _ in frozen}
    current, cursor = frozen[0][0], 0
    for match in _pattern(frozen).finditer(text):
        side = frozen[int(match.lastgroup[1:])][0]
        if side == current:
            continue
        sides[current].append(text[cursor:match.start()])
        current, cursor = side, match.start()
    sides[current].append(text[cursor:])
    return {side: " ".join(part.strip() for part in parts if part.strip()) for side, parts in sides.items()}


def marked(text, markers):
    """Whether any side other than the first has a marker in the text."""
    return any(split(text, markers)[side] for side in list(markers)[1:])
