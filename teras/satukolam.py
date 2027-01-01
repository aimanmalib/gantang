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
    return f"{found[1]} part" if found and special(found[1]) and found[1].lower() not in rule["plain_amounts"] else ""


ONE = "[\ue000-\uf8ff]"   # one found protocol each: the same sign wherever it is named
COIN = rf"(?:{ONE}|{TOKEN.pattern})"
JOINS = re.compile(r"[;:?!]|\.\s|\b(?:and|or|but|vs|versus|against|than|compared?|comparison|relative|more|less|lead|ahead|behind|ratio|difference|plus|while)\b|,|&", re.I)
NEXT = re.compile(rf"({COIN})(?=([^\n]{{0,80}}?)(?<![\w-])(?:in|on|at|inside|within|into|through|via|under"
                  rf"|(?:held|locked|staked|deposited|supplied|lent|kept|parked|used|owned)\s+(?:by|with|to))\s+(?:the\s+)?({ONE}))")   # "TVL of USDC on Aave"
MUCH = re.compile(rf"\bhow\s+(?:much|many)\s+(?:of\s+)?(?:the\s+)?({ONE}|[\w.$₮-]*\w)([^.?!;]*)", re.I)
OWN = re.compile(rf"({ONE})(?:['’]s)?\s+(?:(?:holds?|held|has|have|in|for|total|overall|current)\s+){{0,3}}({COIN})(?![\w-])")   # "Aave's WBTC", "Aave holds WBTC"
BEFORE = re.compile(rf"({COIN})\s+({ONE})(?:['’]s)?(?![\w-])")   # "USDC Aave TVL"
PLACED = re.compile(rf"\b(?:in|on|at|by|with|inside|within|do|does|did|has|have)\s+(?:the\s+)?{ONE}", re.I)
SHARE = re.compile(rf"\b(?:how\s+much|share|portion|part|fraction|percent(?:age)?|proportion|%)\s+of\s+(?:the\s+)?({ONE})([^.?!;]*)", re.I)   # "how much of Aave is USDC"


def token_in(text, protocols, rule):
    """The token whose part in a protocol is asked ("How much WBTC is locked in Aave?"), as "WBTC part", or "". A token may be a listed protocol too, so `protocols` can
    hold both; two that are joined or compared are two protocols."""
    signs = {}
    for name in sorted(dict.fromkeys(protocols), key=len, reverse=True):
        sign = chr(0xE000 + len(signs))
        signs[sign], text = name, without(text, [name], rule["aliases"]).replace(HERE, sign)
    if not any(sign in text for sign in signs):
        return ""
    plain = set(rule["plain_pool_words"]) | set(rule["plain_amounts"])

    def coin(word, home):
        low = word.strip("$.").lower()
        return word != home and low not in plain and not VERSION.fullmatch(low) and not re.fullmatch(r"[\d.,%]+", low)

    for found in MUCH.finditer(text):
        homes = [sign for sign in signs if sign in text and sign != found[1]]
        home = PLACED.search(found[2]) or PLACED.search(text[:found.start()].rpartition(".")[2])   # "in Aave, how much WBTC is deposited?"
        if homes and coin(found[1], "") and (found[1] not in signs or home):
            return f"{signs.get(found[1], found[1])} part"
    for found in SHARE.finditer(text):
        if token := next((m[0] for m in re.finditer(COIN, found[2]) if coin(m[0], found[1])), None):
            return f"{signs.get(token, token)} part"
    for found in NEXT.finditer(text):
        if coin(found[1], found[3]) and not JOINS.search(found[2]) and not re.search(ONE, found[2]):
            return f"{signs.get(found[1], found[1])} part"
    for found in OWN.finditer(text):
        if coin(found[2], found[1]):
            return f"{signs.get(found[2], found[2])} part"
    for found in BEFORE.finditer(text):
        if coin(found[1], found[2]):
            return f"{signs.get(found[1], found[1])} part"
    return ""
