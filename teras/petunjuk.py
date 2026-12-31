"""What a question reports about a thing, for or against it: each clause is read by itself and quoted as it was written. The words are in the configuration
(`evidence` of a service). A clause that only asks something reports nothing."""
import re
from functools import cache
from typing import NamedTuple

SPLIT = re.compile(r"[;!\n]|\.(?=\s|$)|\s[—–-]\s|—|,(?!\d)\s*(?:and\s+|but\s+|yet\s+|while\s+|though\s+)?|\b(?:but|yet|while|whereas|although|though|however|despite|except)\b"
                   r"|\band\b(?=\s+(?:the|its|it|a|an|no|one|my|his|her|their|has|have|was|is|comes?|came|modif\w+|there)\b)|\baccompanied\s+by\b", re.I)
ASKS = re.compile(r"\W*(?:so\s+)?(?:is|are|was|were|does|do|did|has|have|can|could|will|would|should|what|which|who|how|whether|genuine|authentic|real|fake|legit\w*|"
                  r"verdict|verify|check|"
                  r"evaluate|assess|determine|state|give|tell|please)\b", re.I)
REASON = re.compile(r"\b(?:with|given|because|since|when|where|if|after)\b\s+", re.I)
HEAD = re.compile(r"^(?:.*?\b(?:shows?|reports?|has|have|had)\b\s+)?", re.I)


class Sign(NamedTuple):
    good: bool
    text: str
    firm: bool   # it settles the matter against the thing, whatever else is right


WISH = re.compile(r"\W*(?:please\s+)?(?:help\s+(?:me|us)|compare|let\s+me|i\s+(?:am\s+checking|want|need)"
    r"|i['’]m\s+checking)\b", re.I)   # says what is wanted, not what was found


SHORT = 3   # words of a question without a verb


@cache
def pattern(words):
    return re.compile(r"(?<![\w-])(?:" + "|".join(words) + r")(?![\w-])", re.I) if words else re.compile(r"(?!)")


def clauses(text):
    """The parts of the text that report something."""
    out = []
    for sentence in re.findall(r"[^?]*\??", text):
        parts = [part.strip(" \t\n,.:;?()\"'") for part in SPLIT.split(sentence) if part and part.strip()]
        for index, part in enumerate(parts):
            last = index == len(parts) - 1 and sentence.endswith("?")
            if last and len(part.split()) <= SHORT and re.search(rf"[.!:]\s+{re.escape(part)}\W*\?$", sentence):   # "... no lot code. Consistent?" asks, it reports nothing
                part = ""
            elif WISH.match(part):
                part = ""
            elif ASKS.match(part) or last and len(parts) == 1:   # "is it real with a crooked label?" reports the label
                part = REASON.split(part, maxsplit=1)[1] if REASON.search(part) else ""
            if part:
                out.append(part)
    return out


def read(text, rule, words_max=14):
    """[Sign] in the order of the text."""
    found = []
    for clause in clauses(text):
        if pattern(tuple(rule.get("skip", ()))).search(clause):
            continue
        clean = pattern(tuple(rule["clean"])).search(clause)   # "no spelling mistakes" speaks for it
        rest = pattern(tuple(rule["clean"])).sub(" ", clause)
        firm = pattern(tuple(rule["firm"])).search(rest)
        bad = firm or pattern(tuple(rule["bad"])).search(rest)
        if not bad and not clean and not pattern(tuple(rule["ok"])).search(rest):
            continue
        words = clause.split()
        said = " ".join(words[:words_max]) + ("..." if len(words) > words_max else "")
        found.append(Sign(not bad, said, bool(firm)))
    return list(dict.fromkeys(found))


def weighed(signs):
    """True (for), False (against) or None. One firm sign against settles it; otherwise more signs against than for."""
    bad, good = [s for s in signs if not s.good], [s for s in signs if s.good]
    if any(s.firm for s in bad) or len(bad) > len(good):
        return False
    return True if good and not bad else None
