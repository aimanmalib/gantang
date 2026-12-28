"""Smart contracts in words: the weakness a question describes (config/kelemahan.yaml), and the direct answer to a plain question about a deployed contract."""

import re
from functools import cache

import yaml

from teras.tetapan import ROOT

SAFE = re.compile(r"\b(?:safe|secure|ok|okay|fine|recommended|good|acceptable)\b", re.I)
FUNCTION = re.compile(r"\b(\w+)(?:\(\))?\s+function\b|\bfunction\s+(?:called\s+|named\s+)?(\w+)|\b(mint|pause|blacklist|freeze|burn)(?:s|ed|ing|able)?\b", re.I)
YES_NO = re.compile(r"\W*(?:is|does|do|has|have|can|are)\b", re.I)


@cache
def table():
    return yaml.safe_load((ROOT / "config" / "kelemahan.yaml").read_text(encoding="utf-8"))


def described(text):
    """The weaknesses a text describes, at most two; the one with the most specific words, that is the most groups, comes first."""
    text = text[:2000]
    held = [row for row in table() if all(re.search(words, text, re.I) for words in row["words"])]
    return sorted(held, key=lambda row: -len(row["words"]))[:2]


def direct(text, functions, published, proxy, owner):
    """What answers the question before the grade: whether a function exists, whether the code can be replaced, whether the source is published, who the owner is."""
    said = []
    if YES_NO.match(text) and re.search(r"\bupgrad\w+|\bproxy\b", text, re.I):
        said.append("yes, its code can be replaced (proxy)" if proxy else "no, it is not a proxy that can be upgraded")
    if YES_NO.match(text) and re.search(r"\bverified\b|\bpublished\b", text, re.I):
        said.append(f"{'yes' if published else 'no'}, its source is {'' if published else 'not '}published")
    if (held := FUNCTION.search(text)) and published:
        name = next(part for part in held.groups() if part)
        if name.lower() not in ("a", "any", "the", "privileged", "admin", "owner"):
            found = sorted(one for one in functions if name.lower() in one)
            said.append(f"yes, it has {found[0]}()" if found else f"no function called {name} is in its interface")
    if re.search(r"\bown(?:s|er|ed)\b|\bcontrols?\b", text, re.I):
        said.append(f"its owner is {owner}" if owner else "it has no owner() function")
    return f"{'; '.join(said).capitalize() if not said or not owner else said[0][0].upper() + '; '.join(said)[1:]}. " if said else ""
