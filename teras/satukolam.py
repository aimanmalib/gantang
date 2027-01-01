"""One pool, vault or market of a protocol ("the 3pool on Curve", "the yvUSDC vault of Yearn"): its value is not the one of the protocol."""
import re

HERE = "\x00"   # stands for the names of the protocols and chains that were found
WORD = r"[\w.$₮+/-]*\w"
POOL = re.compile(rf"(?<![\w-])((?:(?:{WORD}|\x00|\d+(?:\.\d+)?%)[ ,]+){{0,4}})(pool|vault|gauge|farm)(?![\w-])", re.I)
JOINED = re.compile(r"(?<![\w-])(?=[\w-]*[a-z0-9])[\w-]*(?<!-)\w-?pool(?![\w-])|(?<![\w-])pool-?2(?![\w-])", re.I)   # "3pool"
AFTER = re.compile(rf"(?<![\w-])(?:pool|vault)\s+(?:(?:of|for|with|named|called|between|holding|against|that\s+holds)\s+)?[\"'(]?({WORD})", re.I)
TOKEN = re.compile(r"(?<![\w/-])(?=\w*[A-Z]\w*[A-Z0-9]|\w*[a-z][A-Z]|[a-z]*\d+[a-z]+\b|[a-z]{3,}\d+\b)[A-Za-z][\w.]{1,15}(?<!\.)(?![\w/-])")   # "stETH", "USDC", "tricrypto2"
MARKET = re.compile(rf"(?:{TOKEN.pattern}|(?<![\w-])[A-Z][a-z]+)\s+(?:lending\s+|supply\s+|borrow\s+)?market(?!\s+(?:cap|share|price|value))(?![\w-])")
HELD = re.compile(rf"\b(?:how\s+much|amount\s+of)\s+({TOKEN.pattern})\s+(?:is\s+|was\s+|are\s+)?(?:currently\s+|now\s+)?"
                  r"(?:locked|deposited|supplied|held|sits|(?:does|do|did)\s+(?:the\s+)?\x00\s+(?:hold|have))", re.I)
VERSION = re.compile(r"v\d+", re.I)


PAIR = r"(?<![\w/-])[A-Za-z][\w.]{1,9}(?:\s?[/-]\s?[A-Za-z][\w.]{1,9})"
THREE = re.compile(PAIR + r"{2,}(?![\w/-])")   # "DAI/USDC/USDT"
TWO = re.compile(r"(?<![\w/-])(?=\w*[A-Z])[A-Za-z][\w.]{1,9}\s?[/-]\s?(?=\w*[A-Z])[A-Za-z][\w.]{1,9}(?![\w/-])")


def elsewhere(text, rule):
    """The pair or the three tokens of a pool that is not one of Uniswap: three tokens, or another exchange in the question; "" otherwise."""
    if found := next((m for m in THREE.finditer(text) if m[0].upper().count("/") > 1 or sum(part.isupper() for part in re.split(r"[/-]", m[0])) > 2), None):
        return f"{found[0]} pool"
    found = TWO.search(text)
    if found and any(re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text, re.I) for name in rule["other_exchanges"]):
        return f"{found[0]} pool"
    return ""


def without(text, names, aliases):
    """The text with every found protocol and chain taken out, whichever of its names is written."""
    low = {name.lower() for name in names}
    said = low | {word for name in low for word in [name.split()[0]] if len(word) > 3} | {key for key, name in aliases.items()
                                                                                      if str(name).lower().replace("-", " ") in {one.replace("-", " ") for one in low}}
    said |= {key for key, name in aliases.items() if any(str(name).lower().split("-")[0] == one.split()[0] for one in low)}
    for name in sorted(said, key=len, reverse=True):
        text = re.sub(rf"(?<![\w-]){re.escape(name)}(?:['’]s)?(?![\w-])", HERE, text, flags=re.I)
    return text


def named(text, names, rule, protocols=()):
    """The pool, vault or market the question names beside the protocols and chains `names`, as it is written; "" when it asks for none. `protocols` = those of the names
    that are no chain: "the WBTC pool on Uniswap" names two, and the one before "pool" is a token there."""
    for name in protocols if len(protocols) > 1 else ():
        if found := re.search(rf"(?<![\w-]){re.escape(name)}\s+(?:\d+(?:\.\d+)?%\s+)?(?:pool|vault)(?![\w-])", text, re.I):
            return found[0]
    rest, plain = without(text, names, rule["aliases"]), set(rule["plain_pool_words"])

    def special(word):
        word = word.strip(" ,.$").lower()
        return word and word != HERE and word not in plain and not VERSION.fullmatch(word) and not re.fullmatch(r"[\d.,%]+", word)

    if joined := JOINED.search(rest):
        return joined[0]
    for found in POOL.finditer(rest):
        words = found[1].split()
        kept = next((words[at:] for at in range(len(words) - 1, -1, -1) if special(words[at])), None)
        if kept:
            first = next((at for at in range(len(words)) if all(special(word) for word in words[at:words.index(kept[0]) + 1])), 0)
            return " ".join(word.strip(",") for word in [*words[first:], found[2]] if word != HERE)
    if found := next((m for m in AFTER.finditer(rest) if special(m[1]) and (TOKEN.fullmatch(m[1]) or "/" in m[1])), None):
        return f"{found[1]} pool"
    if re.search(r"(?<![\w-])(?:pool|vault)(?![\w-])", rest, re.I) and (token := next((m[0] for m in TOKEN.finditer(rest) if special(m[0])), None)):
        return f"{token} pool"
    if found := MARKET.search(rest):
        return found[0] if special(found[0].split()[0]) else ""
    found = HELD.search(rest)
    return f"{found[1]} part" if found and special(found[1]) else ""
