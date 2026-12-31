"""What a euro (or other single-currency) stablecoin's reserve is made of, against the rules of MiCA for e-money tokens. All figures come from the question.

Article 54 of Regulation (EU) 2023/1114: at least 30 % of the funds received are deposited with credit institutions, and the rest is invested in secure,
low-risk assets in the currency that the token follows."""
import re
from dataclasses import dataclass
from decimal import Decimal

from teras.nisbah import SCALE, UNIT

ASKS = re.compile(r"\bMiCAR?\b|\b(?:single|same)[- ]currency\b|\bcurrency\s+(?:mis)?match\w*", re.I)
MONEY = re.compile(rf"(?:\b(?P<code>EUR|USD|GBP|CHF)\s?|(?P<sign>[€$£])\s?)?(?<![\w.,])(?P<n>\d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*(?P<unit>{UNIT})?\b"
                   r"(?!\s*%|[-/:]\d|\.\d|,\d{3}|\s*days?\b)", re.I)
CODES = {"€": "EUR", "$": "USD", "£": "GBP"}
NAMES = {"EUR": r"\beuro?s?\b", "USD": r"\bUSD\b|\bUS\b|\bdollars?\b", "GBP": r"\bGBP\b|\bsterling\b|\bpounds?\b", "CHF": r"\bCHF\b|\bfrancs?\b"}
FOREIGN = r"(?:{names})[- ](?:denominated|T-?bills|treasur\w+)|(?:denominated\s+)?in\s+(?:{names})|\bunhedged\b"
DEPOSIT = re.compile(r"\b(?:cash|deposit\w*|bank|credit\s+institution)\b", re.I)
ALONE = re.compile(r"\b(?:single|one|same)\s+(?:EU\s+)?(?:credit\s+institution|bank)\b", re.I)
SUPPLY = re.compile(r"\b(?:supply|circulat\w+|outstanding|issued|tokens?)\b", re.I)
TOTAL = re.compile(r"\b(?:total\w*|altogether|in\s+all)\b[^.;:\d]{0,20}$|\breserves?\s+(?:of|are|is)\s*$", re.I)
LEAST = Decimal(30)


@dataclass(frozen=True)
class Made:
    text: str
    ratio: Decimal
    reserve: Decimal
    matched: Decimal
    complies: bool


def short(value):
    return f"{value / 10**6:,.4f}".rstrip("0").rstrip(".") + " million" if value >= 10**6 else f"{value:,.2f}".rstrip("0").rstrip(".")


def read(question):
    """The Made of a question that gives the supply and every part of the reserve, or None."""
    if not ASKS.search(question):
        return None
    text = re.sub(r"\b\d{4}-\d\d-\d\d\b|\([^)\d]*\b1\s+\w+\s*=\s*1\s+\w+\)|[<>≤]\s*\d+\s+days?", lambda m: " " * len(m[0]), question)
    found = list(MONEY.finditer(text))
    home = next((code for code, names in NAMES.items() if re.search(rf"\b1\s*\w+\s*=\s*1\s*{code}\b|(?-i:\b{code}[A-Z]{{1,3}}\b)|"
                                                                      rf"(?:{names})[- ](?:stablecoin|e-money|token|pegged)", question, re.I)), None)
    if not home or not 3 <= len(found) <= 10:
        return None
    supply, total, parts = None, None, []
    for at, m in enumerate(found):
        value = Decimal(m["n"].replace(",", "")) * SCALE[(m["unit"] or "").lower()]
        before = re.split(r"[.;:](?=\s)", text[max(0, m.start() - 70):m.start()])[-1]
        end = found[at + 1].start() if at + 1 < len(found) else len(text)
        about = re.split(r"[.;?](?=\s|$)", text[m.end():end])[0]
        code = (m["code"] or CODES.get(m["sign"] or "", "")).upper()
        if supply is None and not code and (SUPPLY.search(before) or SUPPLY.search(about[:25])):
            supply = value
        elif total is None and TOTAL.search(before):
            total = value
        elif code:
            away = code != home or any(re.search(FOREIGN.format(names=names), about, re.I) for other, names in NAMES.items() if other != home)
            parts.append((value, about, away, code))
        else:
            return None
    held = sum((value for value, *_ in parts), Decimal(0))
    if not supply or len(parts) < 2 or total is not None and total != held:
        return None
    foreign = sum((value for value, _, away, _ in parts if away), Decimal(0))
    bank = sum((value for value, about, away, _ in parts if not away and DEPOSIT.search(about)), Decimal(0))
    ratio, matched, share = held * 100 / supply, held - foreign, bank * 100 / supply
    complies = not foreign and share >= LEAST and ratio >= 100
    lead = f"{'Yes' if ratio >= 100 else 'No'} on coverage: reserves of {home} {short(held)} are {ratio:.4g} % of the {short(supply)} in circulation."
    other = {code for *_, away, code in parts if away} - {home}
    lead = lead.replace(f"of {home} ", "of ", 1).removesuffix(".") + f", if {' and '.join(sorted(other))} is counted one to one." if other else lead
    faults = []
    if foreign:
        faults.append(f"{other.pop() if len(other) == 1 else home} {short(foreign)} is in another currency, and Article 54 asks for assets in {home}; "
                      f"without it {home} {short(matched)} covers {matched * 100 / supply:.4g} %")
    if share < LEAST:
        faults.append(f"only {share:.4g} % is deposited with banks, below the minimum of {LEAST} %")
    if ratio < 100:
        faults.append("the reserve is smaller than the claims on it")
    rule = f"No on MiCA: {'; '.join(faults)}." if faults else "Yes on the MiCA rules tested: every part is in the token's own currency."
    rule += f" The bank deposits are {share:.4g} % of the supply, above the minimum of {LEAST} %." if share >= LEAST else ""
    rule += " All of them lie with one bank, which is a concentration risk." if bank and ALONE.search(question) else ""
    return Made(f"{lead} {rule}", ratio, held, matched, complies)
