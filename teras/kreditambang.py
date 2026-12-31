"""A non-refundable fare whose conditions give a travel credit after a fee: what is left as credit."""
import re
from decimal import Decimal
from typing import NamedTuple

from teras.soalan import tokens

CREDIT = re.compile(r"\b(?:(?:travel|flight|airline|future)\s+credits?|credits?(?!\s*(?:cards?|union|score))|vouchers?)\b", re.I)
FEE = re.compile(r"\b(?:fees?|penalt(?:y|ies)|charges?|deduction)\b", re.I)
CHANGE = re.compile(r"\s*\bchange\s+(?:fee|penalty)\s*(?:of|is|:)?\s*$|\s*(?:for\s+)?(?:a\s+)?change\s+(?:fee|penalty)\b", re.I)
LESS = re.compile(r"\b(?:less|minus|after|net\s+of|deduct\w*|subtract\w*|keeps?|withh\w+)\b", re.I)
CANCEL = re.compile(r"\bcancel\w*", re.I)
NO_CREDIT = re.compile(r"\b(?:no|not\s+(?:give|get|receive)|without)\s+(?:any\s+)?(?:\w+\s+){0,2}(?:credits?|vouchers?)\b"
                       r"|\bneither\b|%|\bper\s?cent\b", re.I)
OTHER = re.compile(r"\b(?:airline|carrier|they)\s+(?:has\s+|have\s+)?cancel\w*"
                   r"|\bcancel(?:l?ed)?\s+by\s+the\s+(?:airline|carrier)|\bhours?\b|\bper\s+(?:person|passenger|ticket|segment)\b"
                   r"|\beach\b|\b(?:two|three|four|five|six|\d+)\s+(?:tickets|passengers|people|travell?ers|seats)\b|\bno[- ]show\b|\bfare\s+difference\b"
                   r"|\b(?:booked|bought)\b[^.?!]{0,30}\b(?:yesterday|today|this\s+morning|last\s+night)\b|\bjust\s+(?:booked|bought)\b", re.I)
YES_NO = re.compile(r"(?:^|[.?!,;:]\s+)(?:can|could|is|are|will|would|do|does|should|am)\b[^.?!]*\?", re.I)


class Left(NamedTuple):
    fare: Decimal
    fee: Decimal
    credit: Decimal
    currency: str
    text: str


def read(question):
    """The Left of a question with one fare and one fee, or None."""
    if not (CREDIT.search(question) and CANCEL.search(question) and FEE.search(question) and LESS.search(question)) or NO_CREDIT.search(question) or OTHER.search(question):
        return None
    money = [token for token in tokens(question) if token.kind == "money" and not (CHANGE.search(question[max(0, token.start - 24):token.start])
             or CHANGE.match(question[token.end:]))]
    if len({token.extra for token in money}) != 1:
        return None
    fees = {token.value for token in money if FEE.search(re.split(r"[.;,]\s", question[token.end:token.end + 40])[0])
            or re.search(r"\b(?:fee|penalty|charge)\s*(?:of|is|:)?\s*$", question[max(0, token.start - 20):token.start], re.I)}
    fares = {token.value for token in money} - fees
    if len(fees) != 1 or len(fares) != 1:
        return None
    fare, fee, code = fares.pop(), fees.pop(), money[0].extra or ""
    credit = max(fare - fee, Decimal(0))

    def show(value):
        return f"{code} {value:,.2f}".strip()
    lead = "No cash refund: " if YES_NO.search(question) else ""
    if credit:
        text = f"{lead}{show(credit)} comes back as a travel credit, not as cash: the fare of {show(fare)} less the fee of {show(fee)}."
    else:
        text = f"{lead}Nothing is left: the fee of {show(fee)} is not below the fare of {show(fare)}, so there is no travel credit."
    return Left(fare, fee, credit, code, text)
