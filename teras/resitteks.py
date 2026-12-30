"""A transaction receipt that the question itself quotes, from JSON, a dump or "field: value" lines: block, status bit, parties, value, gas and fee."""

import datetime as dt
import re
from decimal import Decimal

SIGN = r"[\"'`]?\s*(?:[:=|]|is|was|of)?\s*[\"'`]?"
FIELD = r"[\"'`]?\b(?:{name})(?:[ _](?:hex|dec|raw|wei|flag))?\b" + SIGN + r"(0x[0-9a-f]+|\d{{1,3}}(?:,\d{{3}})+|\d+)\b(?![.,]\d)"
PARTY = r"[\"'`]?\b(?:{name})\b" + SIGN + r"(0x[0-9a-f]{{40}})\b"
BLOCK = re.compile(FIELD.format(name=r"block[ _]?(?:number|height|no\.?|hex)"), re.I)
STATUS = re.compile(r"[\"'`]?\bstatus(?:[ _](?:flag|bit|code|hex))?\b[\"'`]?\s*"
                    r"(?:(?:[:=|]|is|was)\s*[\"'`]?|(?=0x))(0x[01]|[01]|success\w*|confirmed|fail\w*|revert\w*)\b", re.I)
PLAIN = re.compile(r"\bblock\s*#?\s*(\d{1,3}(?:,\d{3})+|\d{4,}|0x[0-9a-f]+)\b", re.I)   # "in block 19,000,000": counts only beside a stated outcome
DONE, FAILED = re.compile(r"\b(?:succeeded|successful(?:ly)?|confirmed)\b", re.I), re.compile(r"\b(?:failed|reverted)\b", re.I)
GAS, PRICE, LAYER = (re.compile(FIELD.format(name=name), re.I) for name in (r"gas[ _]?used", r"effective[ _]?gas[ _]?price|gas[ _]?price", r"l1[ _]?fee"))
VALUE = re.compile(FIELD.format(name=r"(?:tx[ _]?)?value"), re.I)
GIVER = re.compile(PARTY.format(name=r"sender(?:[ _]from)?|from(?:[ _]address)?"), re.I)
TAKER = re.compile(PARTY.format(name=r"(?:recipient|receiver)(?:[ _]to)?|to(?:[ _]address)?"), re.I)
STAMP = re.compile(r"\b(20\d\d)-(\d\d)-(\d\d)[T ](\d\d):(\d\d)(?::(\d\d))?\s*(?:Z|UTC)\b")


def number(text):
    return int(text, 16) if text.lower().startswith("0x") else int(text.replace(",", ""))


def only(form, question):
    """The one figure or address written for a field; None when it is missing or written in two ways."""
    held = {found.lower() for found in form.findall(question)}
    values = {number(found) for found in held} if form not in (GIVER, TAKER) else held
    return values.pop() if len(values) == 1 else None


def wei(question):
    """The value in wei. A plain number counts only where "wei" stands beside it: "value: 5" may as well mean five coins."""
    found = VALUE.search(question)
    if not found or only(VALUE, question) is None:
        return None
    return number(found[1]) if found[1].lower().startswith("0x") or "wei" in question[found.start():found.end() + 5].lower() else None


def quoted(question):
    """What the receipt in the question says, or None when no block, or more than one, is quoted as a field:
    {"block", "status": "confirmed" | "reverted" | None, "fee_wei", "gas", "price", "value": Decimal | None, "from", "to", "when"}."""
    blocks = {number(found) for found in BLOCK.findall(question)}
    state = STATUS.search(question)
    done, failed = bool(DONE.search(question)), bool(FAILED.search(question))
    told = state is not None or (done != failed and not question.rstrip().endswith("?"))
    if not blocks and told:
        blocks = {number(found) for found in PLAIN.findall(question)}
    if len(blocks) != 1:
        return None
    if state:
        status = "confirmed" if re.match(r"0x1|1|succ|conf", state[1], re.I) else "reverted"
    else:
        status = None if not told else "confirmed" if done else "reverted"
    gas, price, layer, value = only(GAS, question), only(PRICE, question), only(LAYER, question) or 0, wei(question)
    times = {tuple(int(part or 0) for part in found) for found in STAMP.findall(question)}
    try:
        when = dt.datetime(*times.pop(), tzinfo=dt.UTC) if len(times) == 1 else None
    except ValueError:   # "2026-13-45 10:00 UTC"
        when = None
    return {"block": blocks.pop(), "status": status, "fee_wei": gas * price + layer if gas is not None and price is not None else None, "gas": gas, "price": price,
            "value": Decimal(value).scaleb(-18) if value is not None else None, "from": only(GIVER, question), "to": only(TAKER, question), "when": when}
