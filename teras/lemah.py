"""Smart contracts in words: the weakness a question describes (config/kelemahan.yaml), and the direct answer to a plain question about a deployed contract."""

import re
from functools import cache

import yaml

from teras.tetapan import ROOT

SAFE = re.compile(r"\b(?:safe|secure|ok|okay|fine|recommended|good|acceptable)\b", re.I)
FUNCTION = re.compile(r"\b(\w+)(?:\(\))?\s+function\b|\bfunction\s+(?:called\s+|named\s+)?(\w+)|\b(mint|pause|blacklist|freeze|burn)(?:s|ed|ing|able)?\b", re.I)
RENOUNCED = re.compile(r"\brenounc\w*|\b(?:owner\w*|control)\b[^.?]{0,40}\b(?:given up|abandoned|burn(?:ed|t)|zero address)\b", re.I)
NOBODY = ("0x" + "0" * 40, "0x000000000000000000000000000000000000dead")   # owners whose key nobody holds
YES_NO = re.compile(r"\W*(?:is|does|do|has|have|can|are)\b", re.I)


@cache
def table():
    return yaml.safe_load((ROOT / "config" / "kelemahan.yaml").read_text(encoding="utf-8"))


def described(text):
    """The weaknesses a text describes, at most two; the one with the most specific words, that is the most groups, comes first."""
    text = text[:2000]
    held = [row for row in table() if all(re.search(words, text, re.I) for words in row["words"])]
    return sorted(held, key=lambda row: -len(row["words"]))[:2]


def function_asked(text):
    """The name of the function a question asks for, or None."""
    held = FUNCTION.search(text)
    name = next(part for part in held.groups() if part) if held else "a"
    return None if name.lower() in ("a", "any", "the", "privileged", "admin", "owner") else name


def direct(text, functions, published, proxy, owner, renounced=False, compiler="", whole=True):
    """What answers the question before the grade: whether a function exists, whether the code can be replaced, whether the source is published, who the owner is."""
    said = []
    if RENOUNCED.search(text):
        if renounced:
            when = "the day it was renounced is not read here; its" if re.match(r"\W*when\b", text, re.I) else "yes, its"
            still = ", but it is a proxy, whose code its admin can still replace" if proxy else ""
            said.append(f"{when} ownership is renounced: owner() is the {'burn' if owner else 'zero'} address{still}")
        elif owner:
            said.append(f"no, its ownership is not renounced: owner() is {owner}")
        else:
            said.append("it cannot be told whether its ownership was renounced: it has no owner() function")
    if compiler and re.search(r"\bcompiler\b|\b(?:which|what)\s+(?:solidity\s+)?version\b|\bsolidity version\b", text, re.I):
        said.append(f"it was compiled with Solidity {compiler}")
    if YES_NO.match(text) and re.search(r"\bupgrad\w+|\bproxy\b", text, re.I):
        said.append("yes, its code can be replaced (proxy)" if proxy else "no, it is not a proxy that can be upgraded")
    if YES_NO.match(text) and re.search(r"\bverified\b|\bpublished\b", text, re.I):
        said.append(f"{'yes' if published else 'no'}, its source is {'' if published else 'not '}published")
    if published and (name := function_asked(text)):
        found = sorted(one for one in functions if name.lower() in one)
        said.append(f"yes, it has {found[0]}()" if found else f"no function called {name} is in its interface" if whole else
                    f"it cannot be told whether it has a {name} function: it is a proxy, and the interface of the code behind it could not be read")
    if re.search(r"\bown(?:s|er|ed)\b|\bcontrols?\b", text, re.I) and not RENOUNCED.search(text):
        said.append("nobody owns it: owner() is the zero or burn address" if renounced else f"its owner is {owner}" if owner else "it has no owner() function")
    return f"{said[0][0].upper()}{'; '.join(said)[1:]}. " if said else ""
