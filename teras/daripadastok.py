"""Stock written as a whole and its parts: "Out of 64 stools, 5 are torn and 7 on hold."
Every figure needs its part in the sum; otherwise nothing is worked out here and the general reader names what it did not understand."""
import re
from decimal import Decimal

from teras.soalan import WORDS, number
from teras.stokkumpulan import BOTH, NUM, Sum, cleaned, plain

COUNT = rf"(?:{NUM}|{'|'.join(WORDS)})"
WHOLE = re.compile(rf"\b(?:out\s+)?of\s+(?:the\s+|our\s+|all\s+)?(?P<whole>{NUM})\s+(?P<thing>[a-z][a-z -]{{1,40}}?)"
                   r"(?P<where>\s+(?:at|in|on|held|stored|kept)\b(?:(?!\s+and\s)[^,;.?\d])*)?,\s*"
                   r"(?P<parts>[^.;?!]+)[.;?!]", re.I)
PART = re.compile(rf"^(?:only\s+|another\s+|a\s+further\s+)?(?P<n>{COUNT})\s+(?:(?:of\s+them|units?|pieces?)\s+)?"
                  r"(?:are|is|were|have\s+been|sit|stand)\s+(?P<what>[a-z].*)$", re.I)
JOIN = re.compile(rf",\s*(?:and\s+)?(?={COUNT}\b)|\s+and\s+(?={COUNT}\b)", re.I)
BLOCKED = re.compile(r"\b(?:samples?|display|demo\w*|never\s+(?:sold|for\s+sale)|not\s+(?:for\s+sale|sellable|saleable|usable|available)|damaged?|broken"
                     r"|cracked|torn|dented|scratched|rusted|spoiled|contaminated|defective|faulty|expired|recalled"
                     r"|reserved|allocated|promised|committed|quarantin\w*|on\s+hold|blocked|scrap\w*|leaking|returned\s+to\s+the\s+supplier|already\s+sold"
                     r"|unsellable)\b", re.I)
FINE = re.compile(r"\b(?:sellable|saleable|available|undamaged|in\s+good\s+(?:order|condition)|free|for\s+sale|ready)\b", re.I)
DENIED = re.compile(r"\b(?:not|no\s+longer|never|un)\s*(?:damaged|broken|defective|faulty|expired|recalled|reserved|allocated|promised|committed|blocked|on\s+hold"
                    r"|quarantin\w*|leaking)\b"
                    r"|\b(?:released|repaired|perhaps|maybe|might|may|some|last\s+\w+|yesterday|previously|formerly|earlier)\b", re.I)
LEVEL = re.compile(rf"\b(?:re-?stock|re-?order|replenish|order\s+more|top\s+up)\b[^.;?\d]{{0,60}}?\b"
                   rf"(?P<how>at\s+or\s+below|(?:is|falls|drops|goes)?\s*(?:below|under)|less\s+than|fewer\s+than|"
                   rf"reaches)\s+(?P<level>{NUM})\b", re.I)
FIGURE = re.compile(rf"(?<![\w.,-])(?:{NUM})(?![\w%-]|[.,]\d)")
SPELT = re.compile(rf"\b(?:{'|'.join(word for word, value in WORDS.items() if value > 1)})\b", re.I)


def short(what):
    """"display models that stay in the shop" as "display models"."""
    return re.split(r"\s+(?:that|which|and|because|kept|held|set|for|from|by|in|at|on(?!\s+hold))\b|,", what.strip())[0].strip()


def read(question, code=""):
    """The Sum of a whole with its parts, or None."""
    text = cleaned(question, code)
    found = list(WHOLE.finditer(text))
    if len(found) != 1 or BOTH.search(text):
        return None
    whole, thing, blocked = Decimal(number(found[0]["whole"])), found[0]["thing"].strip().lower(), []
    for piece in JOIN.split(found[0]["parts"].strip()):
        part = PART.match(piece.strip())
        if not part or DENIED.search(part["what"]) or SPELT.search(part["what"]) or FIGURE.search(part["what"]):
            return None
        stops, fine = BLOCKED.search(part["what"]), FINE.search(BLOCKED.sub(" ", part["what"]))
        if not stops or fine:
            return None
        blocked.append((Decimal(number(part["n"])), short(part["what"])))
    rest = text[:found[0].start()] + " " * len(found[0][0]) + text[found[0].end():]
    levels = list(LEVEL.finditer(rest))
    for m in levels:
        rest = rest.replace(m[0], " ")
    if len(levels) > 1 or FIGURE.search(rest) or SPELT.search(rest):
        return None
    free = whole - sum(value for value, _ in blocked)
    if free < 0:
        return None
    sums = f"{plain(whole)} − " + " − ".join(f"{plain(value)} {what}" for value, what in blocked) + f" = {plain(free)}"
    more, turn = {"blocked": whole - free}, ""
    if levels:
        level, how = Decimal(number(levels[0]["level"])), levels[0]["how"].lower()
        now = free <= level if "or below" in how or "reaches" in how else free < level
        beside = "below" if free < level else "at" if free == level else "above"
        turn = f" {'Yes, replenish' if now else 'No need to replenish'}: {plain(free)} is {beside} the restock level of {plain(level)}" + (
            f", {plain(level - free)} short of it." if free < level else ".")
        more |= {"reorder_now": now, "reorder_point": level}
    return Sum(f"{plain(free)} {thing} are available: {sums}.{turn}", free, whole, more, ["The groups named are taken as separate: no unit is in two of them."])
