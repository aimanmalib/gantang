"""A transaction receipt that the question itself quotes: the block, the status bit and the fee figures, from JSON or "field: value" lines."""

import re

FIELD = r"[\"'`]?\b{name}\b[\"'`]?\s*(?:[:=|]|is|was|of)?\s*[\"'`]?(0x[0-9a-f]+|\d{{1,3}}(?:,\d{{3}})+|\d+)\b"
BLOCK = re.compile(FIELD.format(name=r"block[ _]?(?:number|height|no\.?)"), re.I)
STATUS = re.compile(r"[\"'`]?\bstatus\b[\"'`]?\s*(?:[:=|]|is|was)\s*[\"'`]?(0x[01]|[01]|success\w*|confirmed|fail\w*|revert\w*)\b", re.I)
PLAIN = re.compile(r"\bblock\s*#?\s*(\d{1,3}(?:,\d{3})+|\d{4,})\b", re.I)   # "in block 19,000,000": counts only beside a stated outcome
DONE, FAILED = re.compile(r"\b(?:succeeded|successful(?:ly)?|confirmed)\b", re.I), re.compile(r"\b(?:failed|reverted)\b", re.I)
GAS, PRICE = (re.compile(FIELD.format(name=name), re.I) for name in (r"gas[ _]?used", r"effective[ _]?gas[ _]?price"))


def number(text):
    return int(text, 16) if text.lower().startswith("0x") else int(text.replace(",", ""))


def quoted(question):
    """{"block", "status": "confirmed" | "reverted" | None, "fee_wei": int | None}, or None when no block, or more than one, is quoted as a field."""
    blocks = {number(found) for found in BLOCK.findall(question)}
    done, failed = bool(DONE.search(question)), bool(FAILED.search(question))
    told = STATUS.search(question) is not None or (done != failed and not question.rstrip().endswith("?"))
    if not blocks and told:
        blocks = {number(found) for found in PLAIN.findall(question)}
    if len(blocks) != 1:
        return None
    state, gas, price = STATUS.search(question), GAS.search(question), PRICE.search(question)
    if state:
        status = "confirmed" if re.match(r"0x1|1|succ|conf", state[1], re.I) else "reverted"
    else:
        status = None if not told else "confirmed" if done else "reverted"
    return {"block": blocks.pop(), "status": status, "fee_wei": number(gas[1]) * number(price[1]) if gas and price else None}
