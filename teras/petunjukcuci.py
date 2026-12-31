"""Figures about the trading of a token that are written as name=value (self_trade_share=0.44): the share that goes round decides, the rest is told beside it."""
import re
from typing import NamedTuple

PAIR = re.compile(r"\b([a-z][a-z0-9_]{3,40})\s*[=:]\s*(\d{1,6}(?:\.\d+)?)\s?(%)?(?![\w.]*\d)", re.I)
ROUND = re.compile(r"(?:round_?trip|circular|self_?trade|wash|loop)\w*(?:pct|percent|ratio|share|fraction)|(?:pct|share|ratio)_(?:round_?trip|circular|self_?trade"
    r"|loop)", re.I)
FUNDED = re.compile(r"(?:shared|common|same|single)_?(?:funder|funding|source)\w*|funder_(?:overlap|share|ratio)", re.I)
RHYTHM = re.compile(r"weibull\w*_k|arrival_k|weibull_shape", re.I)


class Told(NamedTuple):
    circular: float
    funded: float | None
    signs: list


def percent(value, sign, name):
    """0.44 and 44 % are the same share; a name that ends in pct with a value up to 1 is a fraction too."""
    number = float(value)
    return number if sign or number > 1 else number * 100


def read(question):
    """The Told of a row of such figures with a share of round trips, or None."""
    found = {m[1].lower(): (m[2], m[3]) for m in PAIR.finditer(question)}
    rounds = [percent(*found[name], name) for name in found if ROUND.fullmatch(name)]
    if len(found) < 2 or len(rounds) != 1 or rounds[0] > 100:
        return None
    funds = [percent(*found[name], name) for name in found if FUNDED.fullmatch(name)]
    if len(funds) > 1 or funds and funds[0] > 100:
        return None
    signs = [f"{rounds[0]:g} % of the volume is round trips"] + ([f"{funds[0]:g} % of the wallets share one funder"] if funds else [])
    shape = next((float(found[name][0]) for name in found if RHYTHM.fullmatch(name)), None)
    if shape is not None:
        signs.append(f"the orders arrive {'at even, machine-like steps' if shape > 1.5 else 'at random, as independent traders do' if shape >= 0.8 else 'in bursts'} "
            f"(Weibull k = {shape:g})")
    return Told(rounds[0], funds[0] if funds else None, signs)
