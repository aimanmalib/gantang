"""A quantity at a price on an invoice against named ledger postings of which some are void: only the active ones count. Every amount needs its posting."""
import re
from decimal import Decimal

from teras.duamatawang import Told, cents, number

N = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
CASH = rf"(?:(?P<code>(?-i:[A-Z]{{3}}))\s?|(?P<sign>[$€£])\s?)(?P<sum>{N})(?![\d,]*\d|\s*%)"
NAME = r"(?-i:[A-Z]{1,4}-?\d{1,5})"
PRICED = re.compile(rf"\b(?P<count>{N})\s+(?P<unit>[a-z]+)(?P<goods>\s+of\s+[a-z ]{{2,40}}?)?\s+(?:at|@|x)\s+{CASH}\s*(?:per|an?|each|/)\b\s*[a-z]*", re.I)
POSTED = re.compile(rf"\b(?P<name>{NAME})\s*(?:,\s*)?(?:of|for|at|=|:|\()?\s*(?:an?\s+)?(?:active\s+|open\s+|valid\s+)?{CASH}", re.I)
VOID = re.compile(rf"\b(?P<name>{NAME})\s+(?:is|was|has\s+been)\s+(?:marked\s+(?:as\s+)?|now\s+)?(?:void(?:ed)?|cancel+ed|reversed"
                  r"|superseded|withdrawn|an?\s+duplicate)\b", re.I)
STATE = re.compile(rf"\b{NAME}\s+(?:is|was|were|has|had|may|might|looks|seems|belongs)\b", re.I)
SAME = re.compile(rf"\ball\s+(?:the\s+)?(?P<count>{N})\s+[a-z]+", re.I)
ALIVE = re.compile(rf"\b(?P<name>{NAME})\s+(?:is|was|has)\s+(?:not|never)\s+(?:been\s+)?(?:void(?:ed)?|cancel+ed|reversed|withdrawn)\b", re.I)
LEDGER = re.compile(r"\b(?:ledger|AP|GL|account|postings?)\b", re.I)
MORE = re.compile(r"\b(?:tax|vat|gst|fees?|freight|shipping|discount|deposit|tolerance|refund|partial\w*|debits?|exchange"
                  r"|rate\s+of|perhaps|maybe|pending|unposted|draft|disputed|not\s+sure|too|also|(?:in|by)\s+(?:error|mistake)|wrong\w*|incorrect\w*"
                  r"|as\s+well|both|others?|same|latter|former|reinstated|restored|again)\b|%", re.I)


def unsettled(question):
    """Whether postings are called void or not void around one priced line, so that no reader may pass over that."""
    named = {m["name"] for m in POSTED.finditer(question)}
    return bool(len(list(PRICED.finditer(question))) == 1 and LEDGER.search(question) and (len(named) > 1 or VOID.search(question) or ALIVE.search(question)))


def read(question):
    """The Told of an invoice of one priced line against postings with a void one among them, or None."""
    lines, void = list(PRICED.finditer(question)), {m["name"] for m in VOID.finditer(question)}
    alive = {m["name"] for m in ALIVE.finditer(question)}
    if len(lines) != 1 or MORE.search(question) or not LEDGER.search(question):
        return None
    line = lines[0]
    rest = question[:line.start()] + " " + question[line.end():]
    posted, coins = {}, {line["code"] or line["sign"]}
    for m in POSTED.finditer(rest):
        if m["name"] in posted:
            return None
        posted[m["name"]] = number(m["sum"])
        coins.add(m["code"] or m["sign"])
    rest = POSTED.sub(" ", rest)
    if any(number(m["count"]) != number(line["count"]) for m in SAME.finditer(rest)):
        return None
    rest = re.sub(rf"\b{NAME}\b", " ", SAME.sub(" ", rest))
    if STATE.search(ALIVE.sub(" ", VOID.sub(" ", question[:line.start()] + " " + question[line.end():]))):   # "L3 belongs to another invoice"
        return None
    if len(coins) != 1 or not void | alive <= set(posted) or len(posted) < 2 or re.search(r"(?<![\w-])\d|[$€£]", rest):
        return None
    coin = coins.pop()
    money = (lambda value: f"{coin}{cents(value):,.2f}") if coin in "$€£" else (lambda value: f"{coin} {cents(value):,.2f}")
    billed = cents(number(line["count"]) * number(line["sum"]))
    active = {name: value for name, value in posted.items() if name not in void}
    booked, gap = sum(active.values(), Decimal(0)), billed - sum(active.values(), Decimal(0))
    listed = " + ".join(f"{name} {money(value)}" for name, value in active.items())
    sums = f"{line['count']} {line['unit']} x {money(number(line['sum']))} = {money(billed)}; active postings {listed} = {money(booked)}"
    left = f"{' and '.join(sorted(void))} {'is' if len(void) == 1 else 'are'} void and not counted" if void else "no posting is void"
    code = {"$": "USD", "€": "EUR", "£": "GBP"}.get(coin, coin)
    if not gap:
        text = f"Yes, they are reconciled: {sums}. {left[0].upper()}{left[1:]}. No posting is unmatched, and the discrepancy is {money(Decimal(0))}."
        return Told(True, Decimal(0), text, code, billed, booked)
    side = "more than" if gap < 0 else "less than"
    text = f"No, they are not reconciled: the ledger holds {money(abs(gap))} {side} the invoice. {sums[0].upper()}{sums[1:]}. {left[0].upper()}{left[1:]}."
    return Told(False, gap, text, code, billed, booked)
