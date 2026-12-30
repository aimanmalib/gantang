"""Arithmetic on yields and the comparisons a question makes: a stated APR compounded, stated parts added, an amount left for some time, pools side by side."""
import re
from decimal import Decimal

RATE = r"(\d+(?:\.\d+)?)\s*(?:%|percent\b)"
APR = re.compile(rf"\bAPR\s*(?:of|is|=|:|at)?\s*{RATE}|{RATE}\s*(?:nominal\s+)?APR\b", re.I)
BASE = re.compile(rf"\bbase\s*(?:supply\s*)?(?:APY|APR|yield|rate)?\s*(?:of|is|=|:)?\s*{RATE}|{RATE}\s*base\b", re.I)
REWARD = re.compile(rf"\b(?:rewards?|incentives?)\s*(?:tokens?\s*)?(?:APY|APR|yield|rate)?\s*(?:of|is|=|:)?\s*{RATE}|{RATE}\s*(?:in\s+)?(?:rewards?|incentives?)\b", re.I)
TIMES = {"hour": 8760, "da": 365, "week": 52, "month": 12, "quarter": 4}
OFTEN = re.compile(r"\bcompound\w*\s+(?:every\s+)?(hour|da|week|month|quarter|continuous)|\b(hour|dai|week|month|quarter)ly\s+compound|\b(continuous)\w*\s+compound", re.I)
AMOUNT = re.compile(r"(?<![\w.,])([$])?\s?(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*(k|m|million|thousand)?\b"
                    r"(?!\s*(?:%|percent|bps|basis|days?|weeks?|months?|years?|hours?))"
                    r"\s*([A-Za-z]{2,7})?", re.I)
EARN = re.compile(r"\b(?:earn\w*|interest|income|return\w*|make|yield on|grow|worth)\b", re.I)
SPAN = re.compile(r"\b(\d+(?:\.\d+)?|a|an|one|two|three|six)\s*(day|week|month|year)s?\b|\b(annual|yearly|per year|a year)", re.I)
WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "six": 6}
DAYS = {"day": 1, "week": 7, "month": Decimal(365) / 12, "year": 365}
SCALE = {"k": 1000, "thousand": 1000, "m": 10**6, "million": 10**6}
APART = re.compile(r"\s*(?:,|;|\?|\bor\b|\band\b|\bvs\.?|\bversus\b|\bagainst\b|\bthan\b|\bwith\b|\bto\b)\s*", re.I)
COMPARES = re.compile(r"\b(?:compare\w*|versus|vs|which|higher|lower|better|more|less|difference|differ|spread|gap|against|between)\b", re.I)


def figure(match):
    return Decimal(next(part for part in match.groups() if part))


def stated(question):
    """(percent, sentence) worked out from rates that the question itself gives, or None."""
    apr, often, base, reward = APR.search(question), OFTEN.search(question), BASE.search(question), REWARD.search(question)
    if apr and often:
        rate, word = figure(apr) / 100, next(part for part in often.groups() if part).lower()
        if word == "continuous":
            grown, how = rate.exp() - 1, "e^r - 1, compounded continuously"
        else:
            times = TIMES["da" if word == "dai" else word]
            grown, how = (1 + rate / times) ** times - 1, f"(1 + r / {times})^{times} - 1"
        return grown * 100, f"An APR of {figure(apr)} % is an APY of {grown * 100:.4f} % ({grown * 10000:.2f} basis points), by {how}."
    if base and reward and base.span() != reward.span():
        total = figure(base) + figure(reward)
        return total, f"The total APY is {total} % ({total * 100:.2f} basis points): {figure(base)} % base plus {figure(reward)} % in rewards."
    return None


def earned(question, percent, symbol):
    """"25,000 USDC would earn 704.85 USDC in 365 days at this rate." for an amount the question gives, or ""."""
    if not EARN.search(question):
        return ""
    for found in AMOUNT.finditer(question):
        if found[1] or (found[4] or "").upper() in symbol.split("-"):
            break
    else:
        return ""
    amount = Decimal(found[2].replace(",", "")) * SCALE.get((found[3] or "").lower(), 1)
    span = SPAN.search(question)
    count = Decimal(WORDS.get(span[1].lower(), 0) or span[1]) if span and span[1] else Decimal(1)
    days = count * DAYS[span[2].lower()] if span and span[2] else Decimal(365)
    if days > 36500:
        return ""
    gain = amount * ((1 + Decimal(str(percent)) / 100) ** (days / 365) - 1)
    unit = ("$", "") if found[1] else ("", f" {found[4].upper()}")
    return f"{unit[0]}{amount:,f}{unit[1]} would earn {unit[0]}{gain:,.2f}{unit[1]} in {days:.0f} days if the rate stayed the same. "


def sides(question, pools, whole, read, fitting):
    """The pools a question sets side by side: the largest that fits each part of "aave-v3 or compound-v3", what a part leaves open taken from the whole question."""
    found = {}
    for part in APART.split(question) if COMPARES.search(question) else []:
        named = {name: ids for name, ids in read(part, pools).items() if ids}
        held = sorted(fitting(pools, whole | named), key=lambda pool: (pool.base is None, -pool.tvl)) if named else []
        if held:
            found.setdefault(held[0].id, held[0])
    return list(found.values())[:4]
