"""Words around a name in a question: "the Russian shipping company Sovcomflot" names Sovcomflot, not Russia. Narrow reading, by pattern and not by word lists.

Used by sanctions-screen, company-enrich and filing-watch."""
import re
from functools import cache

from teras import syarikat

# An adjective of a country, as "Russian", "Danish" or "Swiss-based": it describes a name when a word in small letters follows it.
PEOPLE = (r"(?:(?:North|South|East|West)\s)?(?:[A-Z][a-z]{2,12}(?:ian|ean|ish|ese)|German|French|Swiss|Dutch|Greek|Czech|American|Mexican|Moroccan|Iraqi|Pakistani|Israeli|"
          r"Emirati|Omani|Saudi|Qatari|Kuwaiti|Yemeni|Thai|(?:[A-Z][A-Za-z]{1,14}-)(?:based|owned|born|registered|listed|flagged|controlled))")
DESCRIBES = re.compile(rf"(?<![\w'’-]){PEOPLE}\s+(?=[a-z])")
TITLE = re.compile(r"(?:Mr|Mrs|Ms|Miss|Dr|Prof|Professor|Sir|President|General|Gen|Colonel|Col|Minister|Senator|CEO)\.?\s+(?=\S)")
JOINERS = frozenset("a al abu bin ibn ben el de da do di du of and the van von der den des dos das del della delle degli la le les y e i und et für for zu ul ur ould".split())
LINKS = frozenset("by at from with to in on owned subsidiary parent versus against or about under between".split())  # what follows is another name


@cache
def countries():
    return frozenset(name for names in syarikat.settings()["countries"].values() for name in names)


def without_adjectives(text):
    return DESCRIBES.sub("", text)


def is_name(word):
    return any(letter.isupper() or letter.isdigit() for letter in word)


def readings(text):
    """(sure, unsure): the names a phrase can mean, the likeliest first. "Iranian bank Bank Melli" is Bank Melli for sure; "Moscow bank Sovcombank" may be either."""
    if title := TITLE.match(text):   # both ways, because "Dr. Reddy's" and "General Electric" are names
        sure, unsure = readings(text[title.end():])
        return [text, *sure], unsure
    words = re.sub(r"^(?:of|and|the)\s+(?=[A-Z])", "", text).split()
    named = [is_name(word) for word in words]
    if not any(named):   # no capital letter shows where the name begins: any ending of the phrase may be it
        return [text], [" ".join(words[at:]) for at in range(1, len(words)) if at >= len(words) - 3 and words[at] not in JOINERS]
    end = max(at for at, is_one in enumerate(named) if is_one) + 1
    plain = [at for at in range(end) if not named[at] and words[at].lower() not in JOINERS]
    whole = [" ".join(words[:end]), text]
    if not plain:
        rest = [" ".join(words[1:end])] if end > 1 and re.fullmatch(rf"{PEOPLE}|[A-Z]\w+['’]s", words[0]) else []
        return list(dict.fromkeys(whole)), rest
    first = next((at for at in plain if any(named[:at])), 0)
    head, tail = words[:first], words[plain[-1] + 1:end]
    while tail and not is_name(tail[0]):
        tail = tail[1:]
    linked = any(words[at].lower() in LINKS for at in plain) or "of" in words[first:plain[-1] + 1]
    if not head or (re.fullmatch(PEOPLE, " ".join(head)) and not linked):
        return list(dict.fromkeys([" ".join(tail), *whole])), []
    return list(dict.fromkeys([*whole, " ".join(head)])), [" ".join(tail)]
