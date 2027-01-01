"""Bullion counted in bars: "50 bars of 1 kg, four of them held for somebody else" written as weights, which teras/rizab.py then adds up."""
import re

from teras.rizab import OUNCE
from teras.soalan import WORDS

COUNT = rf"(\d[\d,]*|{'|'.join(WORDS)}|one)"
UNIT = r"((?:fine\s+)?(?:troy\s+)?(?:ounces?|oz|kilograms?|kg|grams?|g))"
BARS = re.compile(rf"\b{COUNT}\s+(?:gold\s+|silver\s+|bullion\s+)?(?:bars|ingots)(?:\s*,)?\s+"
                  rf"(?:(?:each|every\s+one)\s+(?:(?:of|at|weighing|weighs|is)\s+)?|(?:of|at|weighing|with)\s+)(\d[\d,]*(?:\.\d+)?)[\s-]*{UNIT}(?:\s+each)?\b", re.I)
OTHERS = re.compile(rf"\b{COUNT}\s+(?:of\s+(?:the|these|those|its|them)\s*)?(?:bars\s+|ingots\s+)?(?:(?:belongs?\s+to|(?:is|are)\s+(?:owned\s+by|held\s+for))\s+"
                    r"(?:an?other|other|a\s+different|a\s+third|someone\s+else|third)\b(?:\s+(?:clients?|customers?|part(?:y|ies)|owners?|compan(?:y|ies)|funds?|issuers?))?"
                    r"|(?:is|are)\s+(?:pledged|encumbered|lent\s+out|on\s+loan)\b)", re.I)
STANDS = re.compile(r"\b(?:each|one|every|an?)\s+(?:[A-Z][\w-]{1,11}\s+)?token\s+(?:stands\s+for|represents|equals|is\s+backed\s+by|is\s+worth"
                    r"|(?:gives|is|has)\s+(?:a|the)\s+(?:claim|right)\s+(?:on|to)|is)\s+(?=\d)", re.I)
PURITY = re.compile(r"\b(?:purity|fineness|assay\w*|gross|karats?)\b", re.I)
FREE = re.compile(r"[,(]?\s*(?:and\s+|but\s+)?none\s+(?:of\s+(?:which|them|the\s+bars)\s+)?(?:is|are)\s+(?:pledged|encumbered|lent\s+out|on\s+loan)\b\)?", re.I)
LEFT = re.compile(rf"\b{COUNT}\s+(?:\w+\s+){{0,3}}(?:bars?|ingots?)\b|\b(?:bars?|ingots?)\b[^.;?]*\d", re.I)
SINGLE = re.compile(rf"\b(?:one|an?)\s+(?={UNIT}\b)", re.I)   # "backed by one ounce"
TERMS = re.compile(rf"\b(?:each|every|per|one|a)\b[^.;?]{{0,40}}?\b(?:\d[\d,.]*|one|an?)\s+{UNIT}\b", re.I)   # what one bar or one token weighs
MADE = re.compile(r"\b(?:bars?|ingots?)\b", re.I)


def count(text):
    low = text.lower()
    return 1 if low == "one" else int(WORDS[low]) if low in WORDS else int(low.replace(",", ""))


def weighed(question):
    """The question with its bars as weights; None when it counts bars in a way that is not understood; the question itself when it has none."""
    found = list(BARS.finditer(question))
    if PURITY.search(question):   # the fine weight would have to be worked out
        return None
    if not found:
        return None if LEFT.search(question) else question
    if len({(m[2], m[3].lower()) for m in found}) > 1:   # bars of two sizes: those of the other client may be either
        return None
    each, unit = float(found[0][2].replace(",", "")), found[0][3]
    text = BARS.sub(lambda m: f"{count(m[1]) * each:,.2f} {unit}", question)
    text = FREE.sub(" ", text)
    text = OTHERS.sub(lambda m: f"{count(m[1]) * each:,.2f} {unit} are owed to others", text)
    text = STANDS.sub("each token worth ", text)
    return None if LEFT.search(text) else text


def unclear(question):
    """Whether the question tells what a bar or a token weighs: its figures are then no plain reserve and supply, and must not be set against each other unread."""
    return bool(MADE.search(question) and re.search(r"\d", question) or TERMS.search(question))


def read(question, reader):
    """(what `reader` makes of the weights, whether the question counts bars)."""
    question = SINGLE.sub("1 ", question)
    if not MADE.search(question):
        return reader(STANDS.sub("each token worth ", question) if TERMS.search(question) else question), False
    text = weighed(question)
    made = bool(BARS.search(question))
    sheet = reader(text) if text else None
    if made and sheet and re.search(r"ounce|oz", BARS.search(question)[3], re.I):   # said in the unit of the question; the ratio is the same
        sheet.reserve, sheet.supply, sheet.owed, sheet.unit = sheet.reserve / OUNCE, sheet.supply / OUNCE, sheet.owed / OUNCE, " ounces"
    return sheet, made
