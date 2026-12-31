"""One order in a foreign currency at several rates: booked at one, paid at another. The difference of the two is the realized exchange gain or loss."""
import re
from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

from teras.duamatawang import AMOUNT, SIGN, number

RATE = re.compile(r"\b(?P<one>[A-Z]{3})\s?/\s?(?P<other>[A-Z]{3})\s*(?:rate\s*)?(?:=|is|at|of|:)?\s*(?P<rate>\d{1,4}\.\d{2,6})(?!\d)\s*=\s*(?P<worth>[$€£]\s?[\d,]+\.\d\d"
    r"|[A-Z]{3}\s?[\d,]+\.\d\d)", re.I)
BOOKED = re.compile(r"\b(?:book\w*|peg|budget|ERP|standard|corporate|invoice\s+date|recogni[sz]ed|posting)\b", re.I)
PAID = re.compile(r"\b(?:settle\w*|payment|paid|spot|commercial\s+bank|remitt\w+)\b", re.I)
CUSTOMS = re.compile(r"\b(?:customs|import|bill\s+of\s+entry|ECB|central\s+bank)\b", re.I)
ASKS = re.compile(r"\b(?:FX|exchange|currency)\b[^.?!]{0,30}\b(?:gain|loss|differen\w+|variance)\b|\b(?:gain|loss)\b[^.?!]{0,30}\b(?:FX|exchange|currency)\b", re.I)
TAX = re.compile(r"(?P<sum>[$€£]\s?[\d,]+\.\d\d|[A-Z]{3}\s?[\d,]+\.\d\d)\s+(?:of\s+)?(?:import\s+)?VAT\b", re.I)


class Turned(NamedTuple):
    text: str
    booked: Decimal
    paid: Decimal
    loss: Decimal     # above zero: a loss
    code: str


def money(text):
    m = AMOUNT.search(text)
    return number(m["sum"]), (m["code"] or SIGN[m["sign"]]).upper()


def cents(value):
    return value.quantize(Decimal("0.01"), ROUND_HALF_UP)


def read(question):
    """The Turned of a foreign amount with a booked and a settled value, each at its own rate, or None when a figure does not agree with its rate."""
    if not ASKS.search(question):
        return None
    rows, last = {}, 0
    for m in RATE.finditer(question):
        before, last = question[last:m.start()], m.end()
        said = {name: max((k.end() for k in form.finditer(before)), default=-1) for name, form in (("booked", BOOKED), ("paid", PAID), ("customs", CUSTOMS))}
        name = max(said, key=said.get)
        worth, code = money(m["worth"])
        if said[name] < 0 or name in rows:
            return None
        rows[name] = (Decimal(m["rate"]), worth, code, m["one"].upper(), m["other"].upper())
    if not {"booked", "paid"} <= set(rows) or len({row[2:] for row in rows.values()}) != 1:
        return None
    home, one, other = rows["booked"][2:]
    foreign = one if home == other else other if home == one else None
    sums = {number(m["sum"] or m["bare"]) for m in AMOUNT.finditer(RATE.sub(" ", question)) if (m["code"] or m["behind"] or "").upper() == foreign}
    if foreign is None or len(sums) != 1:
        return None
    total = sums.pop()
    if any(worth not in (cents(total * rate), cents(total / rate)) for rate, worth, *_ in rows.values()):
        return None
    booked, paid = rows["booked"][1], rows["paid"][1]
    loss = paid - booked
    kind = "loss" if loss > 0 else "gain"
    text = (f"The realized FX {kind} is {home} {abs(loss):,.2f}: {home} {paid:,.2f} paid at {rows['paid'][0]} against {home} {booked:,.2f} booked at {rows['booked'][0]} for "
            f"{foreign} {total:,.2f}. " if loss else f"There is no realized FX gain or loss: {home} {paid:,.2f} was booked and paid. ")
    entry = f"debit accounts payable {home} {booked:,.2f}"
    text += f"Postings: at receipt debit inventory and credit accounts payable {home} {booked:,.2f}; at payment {entry}"
    text += f", debit FX loss {home} {loss:,.2f}" if loss > 0 else ""
    text += f", credit bank {home} {paid:,.2f}" + (f", credit FX gain {home} {-loss:,.2f}" if loss < 0 else "") + "."
    if (tax := TAX.search(question)):
        text += f" The import VAT of {home} {money(tax['sum'])[0]:,.2f} goes to input VAT, not into the cost."
    if "customs" in rows:
        text += f" The customs value of {home} {rows['customs'][1]:,.2f} only sets the tax base."
    return Turned(text, booked, paid, loss, home)
