"""How much of one text stands in another: shared runs of words, and winnowing fingerprints (Schleimer, Wilkerson, Aiken 2003)."""

import hashlib
import re
from collections import defaultdict

WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")


def words(text):
    """[(word in lower case, start, end)]"""
    return [(match.group().lower().replace("’", "'"), match.start(), match.end()) for match in WORD.finditer(text)]


def shared_runs(checked, source, least):
    """Longest runs of at least `least` equal words, as (start in checked, start in source, length), taken from left to right without overlap."""
    places = defaultdict(list)
    for at in range(len(source) - least + 1):
        places[tuple(source[at : at + least])].append(at)
    runs, at = [], 0
    while at <= len(checked) - least:
        best = (0, 0)
        for start in places.get(tuple(checked[at : at + least]), [])[:50]:  # a phrase repeated more often than this is filler
            length = least
            while at + length < len(checked) and start + length < len(source) and checked[at + length] == source[start + length]:
                length += 1
            best = max(best, (length, -start))
        if best[0]:
            runs.append((at, -best[1], best[0]))
            at += best[0]
        else:
            at += 1
    return runs


def covered(checked, source, least):
    """Number of checked words that lie in at least one run of `least` words standing in the source."""
    pieces = {tuple(source[at : at + least]) for at in range(len(source) - least + 1)}
    marked = {place for at in range(len(checked) - least + 1) if tuple(checked[at : at + least]) in pieces for place in range(at, at + least)}
    return len(marked)


def fingerprints(text, gram, window):
    """The smallest hash of every window of `window` pieces of `gram` letters; spaces, case and punctuation do not count."""
    letters = "".join(word for word, _, _ in words(text)).replace("'", "")
    hashes = [int.from_bytes(hashlib.blake2b(letters[i : i + gram].encode(), digest_size=8).digest()) for i in range(max(0, len(letters) - gram + 1))]
    if not hashes:
        return set()
    return {min(hashes[i : i + window]) for i in range(max(1, len(hashes) - window + 1))}
