"""Checksums and number ranges of payment identifiers: card numbers (Luhn), BIN prefixes, IBAN (ISO 7064 mod 97-10) and ABA routing numbers.

Pure arithmetic over config/bayaran.yaml; nothing is looked up on the network.
"""
from dataclasses import dataclass
from functools import cache

import yaml

from teras.tetapan import ROOT


@cache
def settings():
    return yaml.safe_load((ROOT / "config" / "bayaran.yaml").read_text(encoding="utf-8"))


def luhn(digits):
    """True when the digit string passes the Luhn check (ISO/IEC 7812-1)."""
    total = 0
    for place, char in enumerate(reversed(digits)):
        value = int(char) * (2 if place % 2 else 1)
        total += value - 9 if value > 9 else value
    return total % 10 == 0


def _prefixes(rule):
    """'51-55' -> (2, 51, 55); '4' -> (1, 4, 4)."""
    low, _, high = rule.partition("-")
    return len(low), int(low), int(high or low)


@dataclass(frozen=True)
class Network:
    name: str
    prefix_length: int      # digits of the range that matched; the longest wins
    lengths: tuple


def network(digits):
    """The card network whose published range holds the most digits of the prefix, or None."""
    best = None
    for name, entry in settings()["networks"].items():
        for rule in entry["ranges"]:
            size, low, high = _prefixes(rule)
            if len(digits) >= size and low <= int(digits[:size]) <= high and (best is None or size > best.prefix_length):
                best = Network(name, size, tuple(entry["lengths"]))
    return best


@dataclass(frozen=True)
class Iban:
    text: str
    country: str
    length_ok: bool | None   # None = a country this table does not list
    checksum_ok: bool


def iban(text):
    """The IBAN written with or without spaces, checked for its country's length and the mod 97 remainder of 1."""
    compact = "".join(text.split()).upper()
    country = compact[:2]
    wanted = settings()["iban_lengths"].get(country)
    moved = compact[4:] + compact[:4]
    number = "".join(str(int(char, 36)) for char in moved)
    return Iban(compact, country, None if wanted is None else len(compact) == wanted, int(number) % 97 == 1)


def aba(digits):
    """(checksum passes, prefix is one the Federal Reserve assigns) of a nine-digit routing number."""
    d = [int(char) for char in digits]
    weighted = 3 * (d[0] + d[3] + d[6]) + 7 * (d[1] + d[4] + d[7]) + (d[2] + d[5] + d[8])
    head = int(digits[:2])
    known = any(low <= head <= high for _, low, high in map(_prefixes, settings()["aba_prefixes"]))
    return weighted % 10 == 0, known


def masked(digits):
    """A card number shown with the BIN's first six and the last four digits only."""
    return digits[:6] + "•" * (len(digits) - 10) + digits[-4:] if len(digits) > 10 else digits
