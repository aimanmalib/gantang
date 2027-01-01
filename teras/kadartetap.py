"""An order in one currency, a fixed rate agreed for it, and a bill in the other currency: the bill is held against the agreed rate, and a market rate may explain a gap.
Every amount and rate of the question needs its part, or nothing is read here."""
import re
from decimal import Decimal

from teras.duamatawang import AMOUNT, INVOICE, LABEL, ORDER, RATE, Told, cents, number
from teras.tarikh import DATE

AGREED = re.compile(r"\b(?:fixed|agreed|contract(?:ual|ed)?|locked|PO|order)\s+(?:\w+\s+){0,2}?rate\b|\brate\s+(?:\w+\s+){0,3}(?:fixed|agreed|locked)\b", re.I)
MARKET = re.compile(r"\b(?:spot|market|day['’]?s|daily|current|bank)\s+(?:\w+\s+)?rate\b[^.;?\d]{0,20}?(\d+\.\d+)", re.I)
DENIED = re.compile(r"\bno\s+(?:other\s+|extra\s+|additional\s+)?(?:fees?|tax(?:es)?|vat|freight|charges|discounts?|credits?)"
                    r"(?:\s*(?:,|or|and)\s*(?:fees?|tax(?:es)?|vat|freight|charges|discounts?|credits?))*\b", re.I)
MORE = re.compile(r"\b(?:tax|vat|gst|fees?|freight|shipping|discount|credit|debit|deposit|instal+ments?"
                  r"|partial\w*|part|each|tolerance|short|twice|half|paid|payment)\b|%", re.I)
NOT_AGREED = re.compile(r"\b(?:no|not\s+a|without\s+a|never)\s+(?:fixed|agreed)\b|\bnot\s+(?:fixed|agreed)\b"
                        r"|\b(?:cancel\w*|expir\w*|lapsed|valid|until|replac\w*|amend\w*|supersed\w*|withdrawn|no\s+longer|renegotiat\w*|dropped|unless|if)\b", re.I)


def read(question):
    """The Told of an order, a bill in another currency and the rate agreed between them, or None."""
    found = {m.span(): m for form in RATE for m in form.finditer(question)}
    if len(found) != 1 or not AGREED.search(question) or NOT_AGREED.search(question):
        return None
    m = next(iter(found.values()))
    one, other, rate = m["one"].upper(), m["other"].upper(), Decimal(m["rate"])
    lead = re.split(r"[.;?!]\s", question[:m.start()])[-1]
    if not AGREED.search(lead + " " + question[m.start():m.end() + 30]) or one == other or not rate:
        return None
    text = question[:m.start()] + " " + question[m.end():]
    spots = MARKET.findall(text)
    text = DENIED.sub(" ", MARKET.sub(" ", text))
    if MORE.search(text) or len(spots) > 1:
        return None
    text = DATE.sub(" ", text)
    amounts = []
    for part in AMOUNT.finditer(text):
        before = text[:part.start()]
        near = [max((hit.end() for hit in form.finditer(before)), default=-1) for form in (ORDER, INVOICE)]
        code = (part["code"] or part["behind"] or {"$": "USD", "€": "EUR", "£": "GBP"}[part["sign"]]).upper()
        if max(near) < 0:
            return None
        amounts.append((number(part["sum"] or part["bare"]), code, "order" if near[0] > near[1] else "invoice"))
    if re.search(r"(?<![\w.,-])\d", LABEL.sub(" ", AMOUNT.sub(" ", text))):
        return None
    order, bill = ({(value, code) for value, code, doc in amounts if doc == name} for name in ("order", "invoice"))
    if len(order) != 1 or len(bill) != 1:
        return None
    (ordered, home), (billed, away) = order.pop(), bill.pop()
    if {home, away} != {one, other}:
        return None

    def turned(by):
        return cents(ordered * by if home == one else ordered / by)
    due, gap = turned(rate), billed - turned(rate)
    sums = f"{home} {ordered:,.2f} at the agreed rate of {rate} is {away} {due:,.2f}"
    if not gap:
        return Told(True, Decimal(0), f"Yes, the bill reconciles: {sums}, as billed.", away, billed, due)
    spot = Decimal(spots[0]) if spots else None
    why = f" The bill used the market rate of {spot} instead of the agreed one." if spot and turned(spot) == billed else ""
    what = f"It is {away} {gap:,.2f} too high: pay {away} {due:,.2f}" if gap > 0 else f"It is {away} {-gap:,.2f} below the agreed sum"
    return Told(False, gap, f"No, the bill of {away} {billed:,.2f} does not reconcile: {sums}. {what}.{why}", away, billed, due)
