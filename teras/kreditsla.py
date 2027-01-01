"""The credit an uptime promise pays: a monthly fee, a table of tiers ("below 99.9%: 15%") and the uptime, all three stated in the question.
A table or a clause that is not understood gives a doubt, never an amount."""
import re
from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

from teras.balasan import reply

P = r"(\d{1,3}(?:\.\d+)?)\s*(?:%|percent\b)"
MONEY = r"(?P<sign>[$€£]|(?:USD|EUR|GBP|AUD|CAD|SGD|MYR|RM)\s?)(?P<sum>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?![\d,]*\d)"
TIER = re.compile(rf"(?:\bbelow|under|less\s+than|(?<!\w)<)\s*{P}\s*(?:uptime\s*)?"
                  rf"(?:[:,=]|->|→|\(|gives?|earns?|pays?|gets?|means|is|a|credit(?:\s+of)?|\s)*\s*{P}(?:\s*(?:service\s+)?credit)?\)?", re.I)
SHARE_FIRST = re.compile(rf"{P}\s*(?:service\s+)?(?:credits?\s*)?(?:(?:is\s+|are\s+)?(?:due|given|paid|owed)\s+)?(?:(?:if|when|for|where|at)\s+)?"
                         rf"(?:(?:the\s+)?(?:uptime|availability|it)\s+)?"
                         rf"(?:(?:is|falls|drops|was)\s+)?(?:(?:between|from)\s+{P}\s*(?:and|to|-|–)\s*{P}|(?:below|under|less\s+than)\s+{P})", re.I)
ASKS = re.compile(r"\bcredits?\b", re.I)
FEE = re.compile(rf"{MONEY}", re.I)
FEE_WORD = re.compile(r"\b(?:fees?|bill|charges?|price|costs?|pays?|paid|invoice|month(?:ly)?|subscription)\b", re.I)
DOWN = re.compile(r"\b(?:downtime|outage|down|unavailable)\b(?:\s+(?:of|was|for|is|totall?ed|time))*\s*[:=]?\s*(\d[\d,]*(?:\.\d+)?)\s*(minutes?|mins?|hours?|hrs?|h)\b"
                  r"|(\d[\d,]*(?:\.\d+)?)\s*(minutes?|mins?|hours?|hrs?|h)\s+(?:of\s+)?(?:downtime|outage|down)\b", re.I)
OUT_OF = re.compile(r"\s*(?:out\s+)?of\s+(?:a\s+total\s+of\s+)?(\d[\d,]*)(?:\s*(minutes?|mins?|hours?|hrs?|h)\b)?", re.I)
UPTIME = re.compile(rf"\b(?:uptime|availability)\b(?:\s+(?:of|was|is|came\s+to|reached|measured))*\s*[:=]?\s*{P}|{P}\s+(?:uptime|availability|available|up)\b", re.I)
PROMISE = re.compile(rf"\b(?:SLA|target|promised?|guaranteed?|commitment)\b(?:\s+(?:of|is|was|uptime))*\s*[:=]?\s*{P}", re.I)
ONE = re.compile(r"\b(?:(?:only\s+)?(?:the\s+)?(?:one|single|lowest|highest|worst|deepest)\s+(?:tier|band|row)(?:\s+(?:only|reached|hit|that\s+(?:fits|applies)|applies))*"
                 r"|(?:tiers|credits)\s+do(?:\s+not|n['’]t)\s+(?:add(?:\s+up)?|stack)|not\s+cumulative)\b", re.I)
OPEN = re.compile(r"\b(?:cumulat\w*|stack\w*|add(?:ed)?\s+(?:up|together)|sum(?:med)?|cap(?:ped|s)?|max(?:imum)?|at\s+most|min(?:imum)?|exclu\w*|maintenance|planned|scheduled"
                  r"|waiv\w*|except|unless|not\s+count\w*|pro[- ]?rat\w*|deadline|late|prior|previous|already|above|between|over|least|tax|VAT"
                  r"|per\s+(?:hour|minute|day|incident)|each|every|another|second|also)\b", re.I)
DATE = re.compile(r"\b(?:\d{1,2}\s*(?:to|-|–|and)\s*)?\d{1,2}\s+[A-Z][a-z]{2,8}\s+20\d\d\b|\b20\d\d-\d\d(?:-\d\d)?\b|\b[A-Z][a-z]{2,8}\s+20\d\d\b")
LEFT = re.compile(r"(?<![\w-])[$€£]?\d")


class Told(NamedTuple):
    text: str
    uptime: Decimal | None
    share: Decimal | None
    credit: Decimal | None
    target: Decimal | None


def number(text):
    return Decimal(text.replace(",", ""))


def show(value, places=3):
    return f"{value:,.{places}f}".rstrip("0").rstrip(".") if value % 1 else f"{value:,.0f}"


def doubt(why):
    return Told(f"Cannot tell the credit for certain: {why}.", None, None, None, None)


def minutes_of(size, unit):
    return number(size) * (60 if unit.lower().startswith("h") else 1)


def measured(text, period):
    """(uptime in per cent, how it was worked out, the text without it), or a word on why not."""
    downs, ups = list(DOWN.finditer(text)), list(UPTIME.finditer(text))
    if len(downs) + len(ups) != 1:
        return None, "the question gives no single uptime or downtime", text
    if ups:
        return Decimal(ups[0][1] or ups[0][2]), "", text.replace(ups[0][0], " ", 1)
    m = downs[0]
    down, end = minutes_of(m[1] or m[3], m[2] or m[4]), m.end()
    whole = period
    if out := OUT_OF.match(text, end):
        whole, end = minutes_of(out[1], out[2] or m[2] or m[4]), out.end()
        if period and whole != period:
            return None, f"the period has {show(period)} minutes, not {show(whole)}", text
    if not whole or down > whole:
        return None, "the length of the period is not given", text
    return 100 - down * 100 / whole, f" ({show(down)} minutes down of {show(whole)})", text[:m.start()] + " " + text[end:]


def read(question, period=None):
    """The Told of a question that asks for a credit from a table of tiers, or None when it brings no such table. `period` = its minutes when a period is named."""
    if not ASKS.search(question):
        return None
    ahead, behind = list(TIER.finditer(question)), list(SHARE_FIRST.finditer(question))   # "below 99.9%: 10%" and "10% below 99.9%"
    form, found = (TIER, ahead) if len(ahead) > len(behind) else (SHARE_FIRST, behind)
    if not found:
        return None
    if len(ahead) == len(behind):
        return doubt("which credit belongs to which uptime is not clear")
    tiers = [(Decimal(m[1]), Decimal(m[2])) if form is TIER else (Decimal(m[3] or m[4]), Decimal(m[1])) for m in found]
    floors = {Decimal(m[2]) for m in found if form is SHARE_FIRST and m[2]}
    if floors - {low for low, _ in tiers}:
        return doubt("the tiers of the table leave a gap")
    rest = ONE.sub(" ", DATE.sub(" ", form.sub(" ", question)))
    fees = [m for m in FEE.finditer(rest)]
    tiers.sort(reverse=True)
    if len({low for low, _ in tiers}) < len(tiers) or any(one >= two for (_, one), (_, two) in zip(tiers, tiers[1:], strict=False)) or any(share > 100 for _, share in tiers):
        return doubt("the tiers of the table do not rise as the uptime falls")
    if len({(m["sign"].strip(), m["sum"]) for m in fees}) > 1 or fees and not FEE_WORD.search(rest):
        return doubt("more than one amount of money is given")
    rest = FEE.sub(" ", rest)
    promised = {Decimal(m[1]) for m in PROMISE.finditer(rest)}
    rest = PROMISE.sub(" ", rest)
    uptime, how, rest = measured(rest, period)
    if uptime is None:
        return doubt(how)
    if (word := OPEN.search(rest)) or LEFT.search(rest):
        return doubt(f'"{word[0]}" was not placed' if word else "a figure of the question was not placed")
    target = promised.pop() if len(promised) == 1 else tiers[0][0]
    hit = [(low, share) for low, share in tiers if uptime < low]
    shown = f"{show(uptime)}%"
    if not hit:
        return Told(f"No credit is due: uptime was {shown}{how}, not below {show(tiers[0][0])}%.", uptime, Decimal(0), Decimal(0) if fees else None, target)
    low, share = hit[-1]
    under = next((floor for floor, _ in tiers if floor < low), None)
    where = f"below {show(low)}%" + (f" but not below {show(under)}%" if under is not None else "")
    credit, due = None, ""
    if fees:
        sign, fee = fees[0]["sign"].strip(), number(fees[0]["sum"])
        credit = (fee * share / 100).quantize(Decimal("0.01"), ROUND_HALF_UP)
        sign += " " if sign.isalpha() else ""
        due = f": {sign}{credit:,.2f} of the {sign}{fee:,.2f} fee"
    return Told(f"Uptime was {shown}{how}, so the credit is {show(share)}%{due}. That uptime is {where}.", uptime, share, credit, target)


def body(ask, period, label, method):
    """The reply for a question with a table of credits, or None when it brings none."""
    if not (told := read(ask.question, period)):
        return None
    sure = told.uptime is not None
    uptime, target, share, credit = (None if value is None else float(round(value, 6)) for value in (told.uptime, told.target, told.share, told.credit))
    return reply(told.text, verdict=None if sure else "unknown", value=uptime, unit="percent", method=method, confidence="computed" if sure else "unplaced",
                 fields={"service": ask.get("service") or None, "uptime_pct": uptime, "sla_target_pct": target, "compliant": told.uptime >= told.target if sure else None,
                         "period": ask.get("period") or (label if period else None)}, credit_pct=share, credit_amount=credit,
                 limitations=["Worked out from the fee, the table and the uptime in the question; the lowest tier reached is applied alone. Nothing was measured here."])
