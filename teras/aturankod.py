"""A rule for the codes of a maker that the question itself states ("the first letter names the factory: V = Vienna", "only AB and CD prefixes are issued",
"serial numbers have 8 digits"), applied to the code on the item."""
import re

from teras.soalan import WORDS

Q = r"[\"'“”‘’]"
PAIR = re.compile(rf"(?<![\w-]){Q}?([A-Z0-9]{{1,3}}){Q}?\s*(?:=|→|->|\bmeans\b|\bstands\s+for\b|\bfor\b|\bis\b(?=\s+[A-Z]))\s*"
                  rf"{Q}?([A-Z][\w'’-]*(?:\s[A-Z][\w'’-]*)*|(?:19|20)\d\d)")
KIND = r"(?:serial(?:\s+(?:number|no\.?|code))?|lot(?:\s+(?:code|number))?|batch(?:\s+(?:code|number))?|date\s+code|model\s+number|code)"
ITEM = re.compile(rf"\b{KIND}\s*(?:is|reads|shows|says|of|:|#|=|stamped|printed)?\s*{Q}?((?=[\w-]*\d)[A-Z0-9][A-Z0-9-]{{2,19}}){Q}?(?![\w-])", re.I)
STARTS = re.compile(rf"\b(?:start(?:s|ing)?|begin(?:s|ning)?)\s+with\s+(?:the\s+(?:letters?|digits?|prefix)\s+)?{Q}?([A-Z0-9]{{1,5}}){Q}?(?![\w-])", re.I)
PLACE = re.compile(r"\b(first|second|third|fourth|last)\s+(?:(two|three)\s+)?(?:letters?|characters?|digits?)\b", re.I)
MARK = rf"{Q}?[A-Z0-9]{{1,5}}{Q}?"
LIST = rf"({MARK}(?:\s*(?:,|/|\bor\b|\band\b|,\s*(?:or|and))\s*{MARK})*)"
ONLY = re.compile(rf"\bonly\s+(?:ever\s+)?(?:issues?|issued|uses?|used|assigns?|has|have)\s+(?:the\s+)?(?:prefix(?:es)?\s+)?"
                  rf"{LIST}(?=\s*(?:prefix|as\s+prefix|serial|codes?\b|[.,;]))"
                  rf"|\b(?:serials?|serial\s+numbers|codes|genuine\s+\w+|all\s+\w+)\s+(?:\w+\s+){{0,3}}?(?:always|only|must|all)\s+(?:start|begin)\s+with\s+{LIST}", re.I)
LENGTH = re.compile(rf"\b(?:genuine|real|authentic|all|its|the\s+(?:brand|maker|manufacturer)'?s?)?\s*(?:serial\s+numbers|serials|codes)\s+"
                  rf"(?:\w+\s+){{0,2}}?(?:have|has|are|contain|use)\s+"
                    rf"(?:exactly\s+|always\s+)?(\d{{1,2}}|{'|'.join(WORDS)})[\s-]+(?:digits?|characters?|letters?)", re.I)
ORDER = {"first": 0, "second": 1, "third": 2, "fourth": 3}


def part_of(code, text):
    """The characters of the code that the rule speaks of; the first ones when it names no place."""
    said, plain = PLACE.search(text), re.sub(r"\W", "", code)
    if not said:
        return None
    size = {"two": 2, "three": 3}.get((said[2] or "").lower(), 1)
    return plain[-size:] if said[1].lower() == "last" else plain[ORDER[said[1].lower()]:][:size]


def by_table(text):
    """(fits, sentence) for "V = Vienna, Z = Zagreb" with a code and the place or year printed beside it."""
    pairs = {m[1].upper(): m[2] for m in PAIR.finditer(text)}
    if len(pairs) < 2:
        return None
    bare = PAIR.sub(lambda m: " " * len(m.group()), text)
    code = next((m[1] for m in ITEM.finditer(bare)), None)
    if not code:
        return None
    mark = part_of(code, text) or next((code[:size].upper() for size in (3, 2, 1) if code[:size].upper() in pairs), code[:1])
    meaning, told = pairs.get(mark.upper()), [value for value in dict.fromkeys(pairs.values()) if re.search(rf"(?<!\w){re.escape(value)}(?!\w)", bare)]
    if not meaning:
        return False, f"the code {code} has {mark}, which the rule in the question gives to nothing ({', '.join(f'{k} = {v}' for k, v in pairs.items())})"
    if not told:
        return None
    if meaning in told:
        return True, f"the code {code} has {mark}, which stands for {meaning}, and the item says {meaning} too"
    return False, f"the code {code} has {mark}, which stands for {meaning}, but the item says {told[0]}"


def by_prefix(text):
    said = ONLY.search(text)
    if not said:
        return None
    allowed = [mark.upper() for mark in re.findall(r"[A-Z0-9]+", re.sub(r"\b(?:or|and)\b", " ", said[1] or said[2]))]
    bare = text[:said.start()] + " " * len(said.group()) + text[said.end():]
    start = next((m[1] for m in STARTS.finditer(bare)), None) or next((m[1] for m in ITEM.finditer(bare)), None)
    if not allowed or not start:
        return None
    fits = any(start.upper().startswith(mark) for mark in allowed)
    return fits, f"the code starts with {start if len(start) < 6 else start[:max(map(len, allowed))]}, and the maker issues {'' if fits else 'only '}{' and '.join(allowed)}"


def by_length(text):
    said = LENGTH.search(text)
    code = next((m[1] for m in ITEM.finditer(text)), None) if said else None
    if not code:
        return None
    wanted, size = int(WORDS.get(said[1].lower(), 0) or said[1]), len(re.sub(r"\W", "", code))
    return size == wanted, f"the code {code} has {size} characters, and the maker's have {wanted}"


def judged(text):
    """[(whether the code keeps the rule, the sentence)] for every rule the question states."""
    return [found for found in (by_table(text), by_prefix(text), by_length(text)) if found]
