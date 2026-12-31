"""A shipment sent the long way round, against the days of stock the buyer holds: "+11 days, arrival was due in 6 days, 14 days of safety stock"."""
import re
from typing import NamedTuple

DAYS = r"(\d{1,3}(?:\.\d+)?)[\s-]*days?\b"
SLIP = re.compile(rf"\+\s?{DAYS}|\b(\d{{1,3}})\s+(?:extra|additional|more)\s+days\b"
                  rf"|\b{DAYS}\s+(?:longer|later|extra|more|of\s+(?:extra|additional)\s+(?:sailing|transit))|\badds?\s+(?:about\s+|some\s+)?{DAYS}"
                  rf"|\b(?:extra|additional|further)\s+{DAYS}|\bdelayed\s+(?:by\s+)?{DAYS}", re.I)
STOCK = re.compile(rf"\b{DAYS}\s+(?:of\s+)?(?:(?!and\b|but\b|with\b)[a-z]+\s+){{0,2}}(?:stock|inventory|cover|supply)\b"
                   rf"|\b(?:stock|inventory|cover)\s+(?:covers?\s+)?(?:for|of|lasts?)\s+(?:about\s+)?{DAYS}", re.I)
DUE = re.compile(rf"\b(?:ETA|arriv\w+|due|expected)\b[^.;?\d]{{0,25}}\bin\s+{DAYS}|\b{DAYS}\s+(?:away|out|from\s+(?:arrival|now))\b", re.I)


class Told(NamedTuple):
    text: str
    level: str
    gap: float   # days without stock when below zero
    arrives: float


def only(form, text):
    found = {float(next(part for part in m.groups() if part)) for m in form.finditer(text)}
    return found.pop() if len(found) == 1 else None


def days(value):
    return f"{value:g} day{'' if value == 1 else 's'}"


def read(question, close=3):
    """The Told of a question that gives the slip, the days until the first arrival date and the days of stock, and no other number of days; else None."""
    slip, stock, due = (only(form, question) for form in (SLIP, STOCK, DUE))
    if None in (slip, stock, due) or len(re.findall(DAYS, question, re.I)) > 6:
        return None
    if {float(value) for value in re.findall(DAYS, question, re.I)} - {slip, stock, due}:
        return None
    arrives = due + slip
    gap = stock - arrives
    way = f"the shipment now arrives in {days(arrives)} ({due:g} + {slip:g})"
    if gap < 0:
        level = "high"
        text = f"High delay risk: {way}, but the {days(stock)} of stock run out {days(-gap)} before that, unless other stock is on hand. Expedite or find another source."
    else:
        level = "moderate" if gap <= close else "low"
        text = f"{level.capitalize()} stock-out risk: {way}, and the {days(stock)} of stock last " + (f"{days(gap)} longer." if gap else "just until then.")
    return Told(text, level, gap, arrives)
