"""Read figures out of a plain-text question. Pure text rules: the same text always gives the same tokens."""
import re
from dataclasses import dataclass
from decimal import Decimal
from functools import cache

from teras.tetapan import currencies

NUMBER = r"\d{1,3}(?:\.\d{3})+,\d{2}(?!\d)|\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*"
NOT_ITEMS = (r"days?|weeks?|months?|years?|minutes?|seconds?|of|and|or|in|on|at|to|for|the|is|was|were|are|has|have|but|with|from|per|by|as|against|"
             r"while|which|that|less|plus|minus|then|total|net|due|versus|vs|only|between|after|before|including|excluding|each|because|so|if")
SCALE = {"k": 1000, "thousand": 1000, "m": 10**6, "mn": 10**6, "million": 10**6, "bn": 10**9, "billion": 10**9}


@dataclass(frozen=True)
class Token:
    kind: str       # date, term, id, percent, money, quantity, number
    value: object
    start: int
    end: int
    extra: str = ""  # currency of money, item name of a quantity, prefix of an id


def number(text):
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
        ("term", re.compile(r"\b\d+(?:\.\d+)?/\d+,?\s+net\s+\d+\b|\bnet[- ]\d+\b|\b\d+[- ](?:calendar |business )?days?\b", re.I)),
        ("percent", re.compile(rf"({NUMBER})\s?(?:%|percent\b|per cent\b)", re.I)),
        ("money", re.compile(rf"(?P<cur>{symbols})\s?(?P<num>{NUMBER}){scale}|\b(?P<cur2>{codes})\s?(?P<num2>{NUMBER}){scale}", re.I)),
        ("id", re.compile(r"\b(?P<pre>INV|PO|GRN|GR|CN|CM|CR|DN|DM|JE|GL|AP|SO|SKU|PMT|PAY)[-#/_ ]{0,2}(?=[\w-]*\d)[A-Z0-9][\w-]*(?![\w.,]*\d|\s+(?:units?|pcs|pieces)\b)")),
        ("id", re.compile(r"\b(?P<pre>invoice|purchase order|account|acct|credit (?:note|memo)|journal entry|goods receipt|receipt|order|line|item)s?\.?\s+"
                          rf"(?:no\.?\s*|number\s+|ref(?:erence)?\s+)?(?:#\s?)?(?!\d+\s+(?!{NOT_ITEMS})[a-z]+s\b)[A-Z]{{0,6}}-?\d[\w-]*(?![\w]*[.,]?\d)", re.I)),
        ("id", re.compile(r"(?P<pre>#)\s?[A-Z]*\d[\w-]*", re.I)),
        ("money", re.compile(rf"(?<![\w.,-])(?P<num>{NUMBER}){scale}\s?(?P<cur>{words})s?\b", re.I)),
        ("quantity", re.compile(rf"(?<![\w.,/-])(?P<num>{NUMBER})\s+(?!(?:{NOT_ITEMS})\b)(?P<item>[a-z][a-z-]*)", re.I)),
        ("quantity", re.compile(rf"(?<![\w.,/-])(?P<num>{NUMBER})(?=\s?[x×@]\s?\S)", re.I)),
        ("quantity", re.compile(rf"\b(?:qty|quantity)\.?\s*(?:of|is|was|=|:)?\s*(?P<num>{NUMBER})", re.I)),
        ("number", re.compile(rf"(?<![\w.,/-])({NUMBER})(?![\w/]|[.,]\d)")),
    ]


def _build(kind, match, text):
    groups = {key: value for key, value in match.groupdict().items() if value}
    if kind in ("date", "term"):
        return Token(kind, match.group(), match.start(), match.end())
    if kind == "id":
        return Token(kind, match.group(), match.start(), match.end(), groups["pre"].lower())
    if kind in ("percent", "number"):
        return Token(kind, number(match.group(1)), match.start(), match.end())
    value = number(groups.get("num") or groups["num2"])
    if kind == "quantity":
        return Token(kind, value, match.start(), match.end(), groups.get("item", "").lower())
    scale = next((g.lower() for g in match.groups() if g and g.lower() in SCALE), None)
    raw = (groups.get("cur") or groups.get("cur2")).strip()
    symbols = {key.upper(): code for key, code in currencies()["symbols"].items()}
    code = symbols.get(raw.upper()) or currency_words().get(raw.lower())
    return Token(kind, value * SCALE.get(scale, 1), match.start(), match.end(), code)


def tokens(text):
    """Every figure in the text, once, in order. Earlier patterns claim their span first, so a date is never read as an amount."""
    taken, found = [False] * len(text), []
    for kind, pattern in _patterns():
        for match in pattern.finditer(text):
            if not any(taken[match.start():match.end()]):
                found.append(_build(kind, match, text))
                taken[match.start():match.end()] = [True] * (match.end() - match.start())
    return sorted(found, key=lambda token: token.start)


def sentences(text):
    """Spans of sentences. A full stop inside a number or an abbreviation does not end one."""
    spans, start = [], 0
    for match in re.finditer(r"(?<!\bno)(?<!\bvs)(?<!\bacct)[.?!](?=\s|$)|\n+", text, re.I):
        if text[start:match.end()].strip():
            spans.append((start, match.end()))
        start = match.end()
    if text[start:].strip():
        spans.append((start, len(text)))
    return spans
