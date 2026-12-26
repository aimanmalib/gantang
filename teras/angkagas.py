"""Gas arithmetic on figures that the question itself gives: base fee + tip, price x gas used, wei to gwei. Nothing is read from a chain here."""

import re
from dataclasses import dataclass
from decimal import Decimal

AMOUNT = r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
GWEI = re.compile(rf"(?<![\w.,]){AMOUNT}\s*gwei\b", re.I)
WEI = re.compile(r"(?<![\w.,])(0x[0-9a-f]+|\d{1,3}(?:,\d{3})+|\d+)\s*wei\b", re.I)
RAW = re.compile(r"\b(?:eth_gasPrice|baseFeePerGas|gasPrice|effectiveGasPrice)\b[^0-9]{0,40}?(0x[0-9a-f]+|\d{6,})\b", re.I)
BASE = re.compile(rf"\bbase[ -]?fees?\b[^.\d]{{0,30}}{AMOUNT}\s*gwei|(?<![\w.,]){AMOUNT}\s*gwei\s+base\b", re.I)
TIP = re.compile(
    rf"\b(?:priority(?:[ -]fee)?|tip|max[ -]?priority[ -]?fee(?:[ -]per[ -]gas)?)\b[^.\d]{{0,30}}{AMOUNT}\s*gwei|(?<![\w.,]){AMOUNT}\s*gwei\s+(?:priority|tip)\b", re.I
)
USED = re.compile(
    rf"(?<![\w.,$]){AMOUNT}\s*(?:units?\s+of\s+gas|gas(?:\s+units?)?)\b|\bgas(?:\s+(?:used|limit|units?|consumed|usage))\b[^.\d]{{0,20}}{AMOUNT}(?!\s*gwei)", re.I
)
DOLLARS = re.compile(rf"(?:US)?\$\s?{AMOUNT}|(?<![\w.,]){AMOUNT}\s*(?:USD|US dollars|dollars)\b", re.I)


def figure(match):
    return Decimal(next(part for part in match.groups() if part).replace(",", "")) if match else None


def whole(text):
    return Decimal(int(text, 16) if text.lower().startswith("0x") else int(text.replace(",", "")))


@dataclass(frozen=True)
class Given:
    gwei: Decimal
    base: Decimal | None = None
    tip: Decimal | None = None
    used: Decimal | None = None
    usd: Decimal | None = None  # dollars for one native coin
    raw: bool = False  # the price was written in wei


def given(text, transfer_gas):
    """The figures of a question that can be answered from itself, or None. One price in gwei alone is a claim, not a sum."""
    base, tip = figure(BASE.search(text)), figure(TIP.search(text))
    prices = [figure(match) for match in GWEI.finditer(text)]
    used = figure(USED.search(text)) or (Decimal(transfer_gas) if re.search(r"\b(?:simple|plain|standard|basic|native|ETH)\b[\w ]{0,12}\btransfer\b", text, re.I) else None)
    usd = figure(DOLLARS.search(text))
    if base is not None and tip is not None:
        return Given(base + tip, base, tip, used, usd)
    if len(set(prices)) == 1 and used:
        return Given(prices[0], used=used, usd=usd)
    raw = {match[1] for pattern in (WEI, RAW) for match in pattern.finditer(text)}
    if not prices and len(raw) == 1 and not re.search(r"\bblock(?:\s+number)?\s+#?\d", text, re.I):
        return Given(whole(raw.pop()) / 10**9, used=used, usd=usd, raw=True)
    return None
