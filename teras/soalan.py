"""Read figures out of a plain-text question. Pure text rules: the same text always gives the same tokens."""
import re
from dataclasses import dataclass
from decimal import Decimal
from functools import cache, lru_cache

from teras.tetapan import currencies

NUMBER = r"\d{1,3}(?:\.\d{3})+,\d{2}(?!\d)|\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*"
NOT_ITEMS = (r"days?|weeks?|months?|years?|minutes?|seconds?|of|and|or|in|on|at|to|for|the|is|was|were|are|has|have|but|with|from|per|by|as|against|"
             r"while|which|that|less|plus|minus|then|total|net|due|versus|vs|only|between|after|before|including|excluding|each|because|so|if|x|ledger|gl|invoice|"
             r"covers|totals|shows|lists|bills|charges|includes|contains|comes|says|states|asks|reads|equals|matches|needs|tax|vat|gst|freight|shipping|"
             r"stands|reads|sits|goes|runs|amounts|adds|remains|stays|gives|makes|became|becomes|now|still|already|also|plus|has|had|not|"
             r"discount|payment|credit|balance|subtotal|paid|owed|outstanding")
WORDS = {word: value for value, word in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())} | {"nil": 0, "twenty": 20, "fifty": 50}
SCALE = {"k": 1000, "thousand": 1000, "m": 10**6, "mn": 10**6, "million": 10**6, "bn": 10**9, "billion": 10**9}

# "PO 10 desks", "PO 10 steel desks at $200", "PO 10 @ $200": the number counts goods and is no reference.
GOODS_NEXT = (rf"(?:(?:\s+(?!(?:{NOT_ITEMS}|dated)\b)[a-z][a-z-]*){{1,3}}\s+(?:at|@|x|×)\s*[^\w\s]?\s?\d|\s*[@x×]\s*[^\w\s]?\s?\d)")
MOST_NAMES = 50  # identifiers looked for a second time in one question


@dataclass(frozen=True)
class Token:
    kind: str       # date, term, id, percent, money, quantity, number
    value: object
    start: int
    end: int
    extra: str = ""  # currency of money, item name of a quantity, prefix of an id


def number(text):
    if text.lower() in WORDS:
        return Decimal(WORDS[text.lower()])
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+,\d{2}", text):
        text = text.replace(".", "").replace(",", ".")
    return Decimal(text.replace(",", ""))


@cache
def currency_words():
    """Lower-case word or code -> ISO code, longest first."""
    words = {name: code for code, names in currencies()["names"].items() for name in names}
    words |= {code.lower(): code for code in currencies()["names"]}
    return dict(sorted(words.items(), key=lambda item: -len(item[0])))


@cache
def _patterns():
    symbols = "|".join(re.escape(s) for s in sorted(currencies()["symbols"], key=len, reverse=True))
    strict = currencies()["capitals_only"]
    capitals = f"(?-i:{'|'.join(strict)})"
    codes = "|".join([*(code for code in currencies()["names"] if code not in strict), capitals])
    words = "|".join([*(re.escape(w) for w in currency_words() if w.upper() not in strict), capitals])
    scale = r"(?:\s?(k|thousand|mn|m|million|bn|billion)\b)?"
    return [
        ("date", re.compile(rf"\b\d{{4}}-\d{{2}}-\d{{2}}\b|\b\d{{1,2}}/\d{{1,2}}/\d{{2,4}}\b|\b\d{{1,2}}(?:st|nd|rd|th)?\s+{MONTH}\b(?:,?\s+\d{{4}})?"
                            rf"|\b{MONTH}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?\b(?:,?\s+\d{{4}})?", re.I)),
        ("term", re.compile(r"\b\d+(?:\.\d+)?/\d+,?\s+net\s+\d+\b|\bnet[- ]\d+\b|\b\d+[- ](?:calendar |business )?days?\b(?!\s+(?:at|@)\s)", re.I)),
        ("percent", re.compile(rf"({NUMBER})\s?(?:%|percent\b|per cent\b)", re.I)),
        ("money", re.compile(rf"(?P<cur>{symbols})\s?(?P<num>{NUMBER}){scale}|\b(?P<cur2>{codes})\s?(?P<num2>{NUMBER}){scale}", re.I)),
        ("id", re.compile(rf"\b(?P<pre>INV|PO|GRN|GR|CN|CM|CR|DN|DM|JE|GL|AP|SO|SKU|PMT|PAY)[-#/_ ]{{0,2}}(?=[\w/-]*\d)(?!\d+{GOODS_NEXT})"
                          rf"(?!\d{{1,3}}\s+(?!(?:{NOT_ITEMS})\b)[a-z]+s\b)[A-Z0-9][\w/-]*(?![\w.,]*\d|\s+(?:units?|pcs|pieces)\b)")),
        ("id", re.compile(r"\b(?P<pre>invoice|purchase order|account|acct|credit (?:note|memo)|journal entry|goods receipt|receipt|order|line|item)s?\.?\s+"
                          rf"(?:no\.?\s*|number\s+|ref(?:erence)?\s+)?(?:#\s?)?(?!\d+{GOODS_NEXT})(?!\d+\s+(?!{NOT_ITEMS})[a-z]+s\b)"
                          r"[A-Z]{0,6}-?\d[\w/-]*(?![\w]*[.,]?\d)", re.I)),
        ("id", re.compile(r"\b(?P<pre>bill)\s+(?:no\.?\s*)?#?\d{3,}\b(?=\s+(?:came|is|was|for|from|of|totals|shows|has)\b|\s*[:=(,])", re.I)),
        ("id", re.compile(r"(?<![\w-])(?P<pre>[A-Z]{1,5})-\d[\w/-]*(?![.,]?\d)")),
        # "A1 $500, A2 at $700" and "1001 $500": a short code directly before an amount.
        ("id", re.compile(r"(?<![\w.,/-])(?P<pre>[A-Z]{1,3})\d{1,6}\b(?=\s*(?:[:=(]\s*)?(?:(?:is|at|as|for|of)\s+){0,2}[$€£]\s?\d)")),
        ("id", re.compile(r"(?<![\w.,/$€£-])(?P<pre>)(?:\d{4,}|\d+(?:[-/]\d+)+)(?=\s*(?:[:=(]\s*)?(?:(?:is|at|as|for|of)\s+){0,2}[$€£]\s?\d)")),
        ("id", re.compile(r"(?P<pre>#)\s?[A-Z]*\d[\w-]*", re.I)),
        ("money", re.compile(rf"(?<![\w.,-])(?P<num>{NUMBER}){scale}\s?(?P<cur>{words})s?\b", re.I)),
        ("quantity", re.compile(rf"(?<![\w.,/-])(?P<num>{NUMBER})\s+(?!(?:{NOT_ITEMS})\b)(?P<item>[a-z][a-z-]*)", re.I)),
        ("quantity", re.compile(rf"(?<![\w.,/-])(?P<num>{NUMBER})(?=\s?[x×@]\s?\S|(?:\s+(?:days?|weeks?|months?|years?))?\s+(?:at|@)\s+[^\w\s]?\s?\d)", re.I)),
        ("quantity", re.compile(rf"\b(?P<num>{'|'.join(WORDS)})\s+(?!(?:{NOT_ITEMS})\b)(?P<item>[a-z][a-z-]*)(?=\s+(?:at|for|@)\s+[^\w\s]?\s?\d)", re.I)),
        ("number", re.compile(r"\b(?P<nothing>zero|nil)(?=\s+balance\b)|(?<=\bbalance (?:is|of) )(?P<nothing2>zero|nil)\b", re.I)),
        ("quantity", re.compile(rf"\b(?:qty|quantity)\.?\s*(?:of|is|was|=|:)?\s*(?P<num>{NUMBER})", re.I)),
        ("number", re.compile(rf"(?<![\w.,/-])({NUMBER})(?![\w/]|[.,]\d)")),
    ]


def _build(kind, match, text):
    groups = {key: value for key, value in match.groupdict().items() if value}
    if kind in ("date", "term"):
        return Token(kind, match.group(), match.start(), match.end())
    if kind == "id":
        return Token(kind, match.group(), match.start(), match.end(), groups.get("pre", "").lower())
    if kind in ("percent", "number"):
        return Token(kind, number(match.group(match.lastindex)), match.start(), match.end(), "nothing" if match.lastgroup else "")
    value = number(groups.get("num") or groups["num2"])
    if kind == "quantity":
        return Token(kind, value, match.start(), match.end(), groups.get("item", "").lower())
    scale = next((g.lower() for g in match.groups() if g and g.lower() in SCALE), None)
    raw = (groups.get("cur") or groups.get("cur2")).strip()
    symbols = {key.upper(): code for key, code in currencies()["symbols"].items()}
    code = symbols.get(raw.upper()) or currency_words().get(raw.lower())
    return Token(kind, value * SCALE.get(scale, 1), match.start(), match.end(), code)


def _repeated(text, found):
    """An identifier named once ("invoice 1001") and used again on its own ("the ledger shows 1001 at $500")."""
    names = {token.value.split()[-1].lstrip("#") for token in found if token.kind == "id"}
    names = sorted((name for name in names if len(name) > (2 if name.isdigit() else 1)), key=lambda name: (-len(name), name))[:MOST_NAMES]
    if not names:
        return []
    plain = "|".join(re.escape(name) for name in names)
    after_for = rf"(?<=\bfor )(?:{plain})(?=[.,;?!]?(?:\s+(?:and|in|on)\b|\s*$|[.,;?!]\s))"
    return re.finditer(rf"(?<![\w.,$€£#-])(?:{plain})(?![\w-]|[.,]\d)(?:(?<=[a-z]\d)|(?=\s*(?:[:=($€£]|(?:is|at|for|as|has|was|shows?|of)\b)))|{after_for}", text, re.I)


@lru_cache(maxsize=4)  # several readers ask about the same question
def tokens(text):
    """Every figure in the text, once, in order. Earlier patterns claim their span first, so a date is never read as an amount."""
    taken, found = [False] * len(text), []
    patterns = _patterns()
    last_id = max(index for index, (kind, _) in enumerate(patterns) if kind == "id")
    for index, (kind, pattern) in enumerate(patterns):
        for match in pattern.finditer(text):
            if not any(taken[match.start():match.end()]):
                found.append(_build(kind, match, text))
                taken[match.start():match.end()] = [True] * (match.end() - match.start())
        if index == last_id:
            for match in _repeated(text, found):
                if not any(taken[match.start():match.end()]):
                    found.append(Token("id", match.group(), match.start(), match.end(), "repeated"))
                    taken[match.start():match.end()] = [True] * (match.end() - match.start())
    return tuple(sorted(found, key=lambda token: token.start))


# The mark comes first and the abbreviations before it second: the other way round every letter of the text is tried against all of them.
STOP = re.compile(r"[.?!](?=\s|$)(?<!\bno.)(?<!\bvs.)(?<!\bacct.)(?<!\bi\.e.)(?<!\be\.g.)(?<!\bincl.)(?<!\bexcl.)|\n+", re.I)


def sentences(text):
    """Spans of sentences. A full stop inside a number or an abbreviation does not end one."""
    spans, start = [], 0
    for match in STOP.finditer(text):
        if text[start:match.end()].strip():
            spans.append((start, match.end()))
        start = match.end()
    if text[start:].strip():
        spans.append((start, len(text)))
    return spans
