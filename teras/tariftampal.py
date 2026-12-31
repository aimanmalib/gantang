"""A tariff excerpt with its own headings (BAGGAGE, CHANGES, CANCELLATIONS/REFUNDS): what each heading says is told, and whether money comes back before departure."""
import re
from typing import NamedTuple

from teras.balasan import reply

HEADS = {"baggage": r"(?:checked\s+)?baggage(?:\s+allowance)?|luggage", "changes": r"changes?|rebooking|reissue|date\s+change",
         "refund": r"cancellations?(?:\s*(?:/|and|&)\s*refunds?)?|refunds?(?:\s*(?:/|and|&)\s*cancellations?)?|refundability"}
HEAD = re.compile("|".join(rf"(?P<{name}>(?<![\w-])(?:{words})(?=\s*:\s))" for name, words in HEADS.items()), re.I)
MONEY = re.compile(r"(?:\b(?P<code>[A-Z]{3})\s?|(?P<sign>[$€£])\s?)(?P<sum>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)")
SIGN = {"$": "USD", "€": "EUR", "£": "GBP"}
NEVER = re.compile(r"\bnon[- ]?refundable\b|\bnot\s+(?:be\s+)?(?:refundable|refunded|permitted|allowed)\b|\bno\s+refunds?\b", re.I)
BACK = re.compile(r"(?<!non)(?<!non[- ])(?<!not )(?<!be )\brefundable\b|\brefunds?\s+(?:are\s+|is\s+)?(?:permitted|allowed)\b|\bpermitted\b", re.I)
LATER = re.compile(r"\bafter\s+(?:departure|travel|the\s+first)\b|\bno[- ]show\b", re.I)
FREE = re.compile(r"\b(?:free|no\s+(?:fee|charge)|without\s+(?:a\s+)?(?:fee|charge))\b", re.I)


class Tariff(NamedTuple):
    text: str
    refundable: bool
    change_fee: float | None
    cancel_fee: float | None
    currency: str | None
    rules: list


def amount(text):
    m = MONEY.search(text)
    return (float(m["sum"].replace(",", "")), m["code"] or SIGN[m["sign"]]) if m else (0.0 if FREE.search(text) else None, None)


def read(question):
    """The Tariff of an excerpt with a heading for refunds and at least one more, or None."""
    marks = list(HEAD.finditer(question))
    names = [m.lastgroup for m in marks]
    if "refund" not in names or len(names) < 2 or len(set(names)) != len(names):
        return None
    said = {}
    for m, end in zip(marks, [*(m.start() for m in marks[1:]), len(question)], strict=True):
        part = question[m.end():end].lstrip(" :").split("?")[0] if end != len(question) else re.split(r"['\"’”]\s*(?=$|[A-Z?.])|\?|\n", question[m.end():].lstrip(" :"))[0]
        said[m.lastgroup] = part.strip(" .;'\"|-")
    if any(not part or len(part) > 400 for part in said.values()):
        return None
    before = [part for part in re.split(r"[;.]\s", said["refund"]) if not LATER.search(part)]
    gives, denies = any(BACK.search(part) for part in before), any(NEVER.search(part) for part in before)
    if gives == denies:
        return None
    lost = bool(NEVER.search(said["refund"])) and gives
    fee, code = amount(" ".join(before)) if gives else (None, None)
    change, other = amount(said.get("changes", ""))
    lead = "Yes, it is refundable before departure" + (f", less a cancellation penalty of {code} {fee:,.2f}" if fee else ", without a penalty" if fee == 0 else "") + (
        ", and not after it" if lost else "") if gives else "No, the fare is non-refundable"
    rest = [f"{title}: {said[name]}." for name, title in (("baggage", "Baggage"), ("changes", "Changes"), ("refund", "Cancellations and refunds")) if name in said]
    return Tariff(f"{lead}. {' '.join(rest)}", gives, change, fee, code or other, rest)


def replied(tariff, method, fare):
    """The reply of fare-rules for an excerpt."""
    return reply(tariff.text, verdict="refundable" if tariff.refundable else "non_refundable", method=method, confidence="computed",
                 fields={"fare": fare or "the fare in the question", "refundable": tariff.refundable, "change_fee": tariff.change_fee, "rules": tariff.rules},
                 currency=tariff.currency, cancellation_fee=tariff.cancel_fee,
                 limitations=["The rules are taken as the question states them; the airline's published conditions are not looked up."])
