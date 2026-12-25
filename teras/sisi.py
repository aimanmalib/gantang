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


LEAD = re.compile(r"(?:[\W_]|\b(?:and|but|then|so|while|whereas|however|yet|also)\b)*", re.I)  # nothing but joining words before a marker
SENTENCE = re.compile(r"(?:[^.;!?]|[.;!?](?!\s|$))+(?:[.;!?]+|$)")  # a dot inside a name (test_x.py) does not end the sentence


def split(text, markers, trailing=False):
    """{side: text}. Every character of the question lands on exactly one side; sides keep the order of the text.

    trailing=True: in a sentence whose first marker comes after other words ("test_x failed before the patch and fails after it"), each marker
    takes the words written since the previous marker, and the words after the last one. Sentences that open with a marker read as before."""
    frozen = tuple((side, tuple(words)) for side, words in markers.items())
    pattern, sides = _pattern(frozen), {side: [] for side, _ in frozen}
    current, cursor = frozen[0][0], 0
    for sentence in (SENTENCE.finditer(text) if trailing else [re.match(r"(?s).*", text)]):
        found = [(m, frozen[int(m.lastgroup[1:])][0]) for m in pattern.finditer(text, sentence.start(), sentence.end())]
        if trailing and found and not LEAD.fullmatch(text, sentence.start(), found[0][0].start()):
            sides[current].append(text[cursor:sentence.start()])
            cursor = sentence.start()
            for m, side in found:
                sides[side].append(text[cursor:m.end()])
                cursor, current = m.end(), side
            continue
        for m, side in found:
            if side == current:
                continue
            sides[current].append(text[cursor:m.start()])
            current, cursor = side, m.start()
    sides[current].append(text[cursor:])
    return {side: " ".join(part.strip() for part in parts if part.strip()) for side, parts in sides.items()}


def marked(text, markers):
    """Whether any side other than the first has a marker in the text."""
    return any(split(text, markers)[side] for side in list(markers)[1:])
