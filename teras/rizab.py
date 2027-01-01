"""The reserves and the supply of a sample attestation that a question gives with its deductions: parts of a reserve, debts to take off, a supply on several chains, tokens
that a bridge holds while their copies circulate elsewhere, a unit of weight, and the coverage that was promised."""

import re
from dataclasses import dataclass, field
from decimal import Decimal

from teras.nisbah import SCALE, UNIT

AMOUNT = re.compile(rf"(?<![\w.,-])[$€£]?\s?(\d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*({UNIT})?\b(?!\s*%|[-/:]\d|\.\d|,\d{{3}})", re.I)
PERCENT = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*(?:%|percent\b)", re.I)
OUNCE = Decimal("31.1034768")   # the troy ounce, in grams
WEIGHT = {"kg": Decimal(1000), "kilogram": Decimal(1000), "g": Decimal(1), "gram": Decimal(1), "tonne": Decimal(10**6), "ounce": OUNCE, "oz": OUNCE}
WEIGHED = re.compile(r"\s*(?:of\s+)?(?:fine\s+)?(?:troy\s+)?(kg|kilograms?|g|grams?|tonnes?|ounces?|oz)\b", re.I)
UNIT_EACH = r"(USD|EUR|AUD|GBP|CHF|SGD|dollars?|euros?|grams?|g|kg|troy\s+ounces?|ounces?|oz)"
AT = r"(?:(?<=\btokens)|(?<=\btoken)|(?<=\bcirculate)|(?<=\bcirculation)|(?<=\boutstanding))\s+(?:at|worth)\s+"
EACH = re.compile(rf"\b(?:(?:per|one|a)\s+token\s+(?:is\s+|=\s+)?|worth\s+)?[$€£]?\s?(\d+(?:\.\d+)?)\s*{UNIT_EACH}?\s*(?:each|apiece|per\s+token)\b"
                  rf"|\beach\s+(?:token\s+)?(?:is\s+|for\s+|worth\s+|backed\s+by\s+)?[$€£]?\s?(\d+(?:\.\d+)?)\s*{UNIT_EACH}\b"
                  rf"|{AT}[$€£]?\s?(\d+(?:\.\d+)?)\s*{UNIT_EACH}\b"
                  rf"|{AT}[$€£]\s?(\d+(?:\.\d+)?)" r"(?![\d,.]*\d|\s*(?:million|billion|m|bn)\b)", re.I)
MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*"
DATE = re.compile(rf"\b\d{{1,2}}\s+{MONTH}(?:\s+\d{{4}})?|\b{MONTH}\s+\d{{1,2}}(?:,?\s+\d{{4}})?\b|\b\d{{4}}-\d\d-\d\d\b"
                  r"|\b(?:19|20)\d\d\b(?!\s*(?:kg|tokens?))", re.I)
CASH = re.compile(r"[$€£]\s?\d|\b\d[\d,.]*\s*(?:million\s+|billion\s+)?(?:USD|EUR|GBP|dollars|euros|pounds)\b", re.I)
MOST_AMOUNTS = 14   # a sheet with more figures is no question of this kind
UNSETTLED = re.compile(r"\b(?:of\s+which|including|rose|fell|grew|from\s+[$€£]?\d|burn\w*|retired|redeemed|last\s+(?:month|year|quarter)"
                       r"|before|previously|(?:not|n't)\s+count|exclud\w*|ineligible|haircuts?)\b", re.I)   # no plain sum
OWES = re.compile(r"\b(?:owes?|owed|owing|debts?|unpaid|unsettled|payables?|liabilit\w+|to\s+be\s+taken\s+off|deduct\w*|minus|less|encumbered|pledged)\b", re.I)
LOCKED = re.compile(r"\b(?:locked|bridge\w*|escrow\w*|vault\s+contract)\b", re.I)
TWICE = re.compile(r"(?<!not )(?<!not be )(?<!never )(?<!not to be )\b(?:counted|reported|listed|appears?|included)\s+twice\b|\bdouble[- ]count\w*|\boverlap\w*", re.I)
SHARED = re.compile(rf"\b(?:in|on|by)\s+both(?=\s+(?:reports?|lists?|statements?|attestations?|custodians?|accounts?|books)\b|\s*(?:[.,;]|$)|\s+of\b)"
                    rf"|\bboth\s+(?:reports?|custodians?|lists?)\s+(?:include|count|show|list|report|hold|claim)\b"
                    rf"|{TWICE.pattern}", re.I)   # one deposit that two custodians report
COPY = re.compile(r"\b(?:cop(?:y|ies)|wrapped|same|mirrored|represent\w*)\b", re.I)
SUPPLY = re.compile(r"\b(?:tokens?|supply|circulat\w+|outstanding|issued|minted|coins?)\b", re.I)
RESERVE = re.compile(r"\b(?:reserves?|assets|collateral|backing|behind|custod\w+|vaults?|held|cash|bills|bonds|deposits|holds|treasur\w+|gold|silver|bars|bullion|repos?"
                     r"|funds?)\b", re.I)
ONE_CLAIM = re.compile(r"\bone\s+claim\b|\bsame\b|\b(?:not|never)\s+(?:be\s+)?count\w*\s+twice\b|\bcounted\s+once\b", re.I)
PART = re.compile(r"[;:()?\n]|(?<!\d)[.,](?=\s)|[.,](?=\s+\D)|\.(?=\s)|\s(?:and|but|while|against|versus)\s", re.I)
SENTENCE = re.compile(r"[;?\n]|\.(?=\s)")


@dataclass
class Sheet:
    reserve: Decimal
    supply: Decimal
    promised: Decimal | None = None
    owed: Decimal = Decimal(0)
    shared: Decimal = Decimal(0)   # in two reports, counted once
    notes: list = field(default_factory=list)

    unit: str = ""
    simple: bool = False   # one reserve, one supply and nothing else

    @property
    def ratio(self):
        return self.reserve * 100 / self.supply


def side(text, start, end, last):
    """What an amount is, from the words of its own part and then of its sentence: "shared", "owed", "locked", "copy", "supply" or "reserve"."""
    left = max((m.end() for m in PART.finditer(text, 0, start)), default=0)
    right = next((m.start() for m in PART.finditer(text, end)), len(text))
    first = max((m.end() for m in SENTENCE.finditer(text, 0, start)), default=0)
    stop = next((m.start() for m in SENTENCE.finditer(text, end)), len(text))
    for part, kinds in ((text[left:right], (("shared", SHARED), ("owed", OWES), ("copy", COPY), ("locked", LOCKED), ("supply", SUPPLY), ("reserve", RESERVE))),
                        (text[first:stop], (("supply", SUPPLY), ("reserve", RESERVE)))):
        found = [name for name, form in kinds if form.search(part)]
        if found and not {"supply", "reserve"} <= set(found):
            return found[0]
    near = []
    for name, form in (("supply", SUPPLY), ("reserve", RESERVE)):   # "reserves of $1.05 billion back 1.0 billion tokens": the nearest word
        near += [(m.start() - end if m.start() >= end else start - m.end() + 0.5, name) for m in form.finditer(text, left, right)]
    if near:
        return min(near)[1]
    return last


def read(question):
    """The Sheet of a question whose every amount has a part, or None."""
    text = DATE.sub(lambda m: " " * len(m[0]), question)
    if len({re.sub(r"\W+", " ", m[0].lower()) for m in DATE.finditer(question) if re.search(r"[a-z]|-", m[0], re.I)}) > 1:   # figures of two days are no sum
        return None
    shares = [Decimal(m[1]) for m in PERCENT.finditer(text)]
    if len(shares) > 1 or UNSETTLED.search(text) or not (RESERVE.search(text) and SUPPLY.search(text)):
        return None
    each = EACH.search(text)
    text = EACH.sub(lambda m: " " * len(m[0]), PERCENT.sub(lambda m: " " * len(m[0]), text))
    worth, unit = (Decimal(each[1] or each[3] or each[5] or each[7]), (each[2] or each[4] or each[6] or "").lower()) if each else (Decimal(1), "")
    held, last, weighed = {"shared": [], "owed": [], "copy": [], "locked": [], "supply": [], "reserve": []}, None, False
    amounts = list(AMOUNT.finditer(text))
    for m in amounts if len(amounts) <= MOST_AMOUNTS else []:
        weight = WEIGHED.match(text, m.end())
        if not m[2] and not weight and "," not in m[1] and Decimal(m[1]) < 1000:   # "two banks", "3 chains": no amount of money or tokens
            return None
        kind = side(text, m.start(), m.end(), last)
        if kind is None:
            return None
        value = Decimal(m[1].replace(",", "")) * SCALE[(m[2] or "").lower()]
        if weight:
            weighed, value = True, value * WEIGHT[re.sub(r"s$", "", weight[1].lower())]
        held[kind].append(value)
        last = kind if kind in ("supply", "reserve") else last
    if weighed and CASH.search(text):   # gold and money are not added without a price
        return None
    grams = re.sub(r"^troy\s+|s$", "", unit)
    if weighed != (grams in WEIGHT):   # a weight against tokens without a weight says nothing
        return None
    worth *= WEIGHT.get(grams, 1)
    if not held["reserve"] or not held["supply"] or not worth:
        return None
    if held["locked"] or held["copy"]:
        if not ONE_CLAIM.search(question) or len(held["locked"]) != 1 or any(value != held["locked"][0] for value in held["copy"]):
            return None
    owed, supply = sum(held["owed"], Decimal(0)), sum(held["supply"], Decimal(0)) * worth
    shared = sum(held["shared"], Decimal(0))
    if shared and (len(held["shared"]) > 1 or len(held["reserve"]) < 2 or shared > sorted(held["reserve"])[-2]):
        return None
    if SHARED.search(question) and not shared and not held["locked"]:   # something is counted twice, and no figure tells how much
        return None
    reserve = sum(held["reserve"], Decimal(0)) - owed - shared
    if reserve < 0 or not supply:
        return None
    notes = ["Bridged tokens and their copies on the other chain are counted once."] if held["locked"] else []
    notes += ["What two custodians both report is counted once."] if shared else []
    simple = len(held["reserve"]) == len(held["supply"]) == 1 and not (owed or shared or shares or weighed or held["locked"] or held["copy"]) and worth == 1
    return Sheet(reserve, supply, shares[0] if shares else None, owed, shared, notes, " grams" if weighed else "", simple)


def plain(value):
    """"298 million", "2,000,000 grams"-like figures without a unit: the scale a reader would use."""
    for size, word in ((10**9, " billion"), (10**6, " million")):
        if value >= size:
            return f"{value / size:,.4f}".rstrip("0").rstrip(".") + word
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def written(sheet):
    """(sentence, whether the promise, or full backing without one, is kept)."""
    bound = sheet.promised or Decimal(100)
    kept = sheet.ratio >= bound
    against = f"the promised {bound:f} %" if sheet.promised else "full backing"
    less = [f"{plain(sheet.owed)} owed is taken off"] if sheet.owed else []
    less += [f"the {plain(sheet.shared)} in both reports is counted once"] if sheet.shared else []
    how = f"{plain(sheet.reserve)}{sheet.unit}{f' after {' and '.join(less)}' if less else ''} against {plain(sheet.supply)}{sheet.unit} in circulation"
    return f"{'Yes' if kept else 'No'}: the reserves cover {sheet.ratio:.2f} % of the supply ({how}), {'at or above' if kept else 'below'} {against}.", kept
