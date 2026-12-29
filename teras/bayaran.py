"""Checksums and number ranges of payment identifiers: card numbers (Luhn), BIN prefixes, IBAN (ISO 7064 mod 97-10) and ABA routing numbers.

Pure arithmetic over config/bayaran.yaml; nothing is looked up on the network.
"""
import re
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
    remainder: int          # of the rearranged number under mod 97; 1 in a valid IBAN
    check_digits: str       # the ones this country, bank code and account need
    bank_code: str | None


def iban(text):
    """The IBAN written with or without spaces, checked for its country's length and the mod 97 remainder of 1."""
    compact = "".join(text.split()).upper()
    country = compact[:2]
    wanted = settings()["iban_lengths"].get(country)
    moved = compact[4:] + compact[:4]
    remainder = int("".join(str(int(char, 36)) for char in moved)) % 97
    without = int("".join(str(int(char, 36)) for char in f"{compact[4:]}{country}00")) % 97
    first, size = settings()["iban_bank"].get(country, (0, 0))
    return Iban(compact, country, None if wanted is None else len(compact) == wanted, remainder == 1, remainder, f"{98 - without:02d}",
                compact[first:first + size] if size and len(compact) == wanted else None)


def networks_named(text):
    """The card networks a text names, the published ones and their other spellings."""
    low, held = text.lower(), settings()
    names = {name.lower(): name for name in held["networks"]} | held["network_words"]
    return {name for word, name in names.items() if re.search(rf"(?<!\w){re.escape(word)}(?!\w)", low)}


def aba(digits):
    """(checksum passes, prefix is one the Federal Reserve assigns) of a nine-digit routing number."""
    d = [int(char) for char in digits]
    weighted = 3 * (d[0] + d[3] + d[6]) + 7 * (d[1] + d[4] + d[7]) + (d[2] + d[5] + d[8])
    head = int(digits[:2])
    known = any(low <= head <= high for _, low, high in map(_prefixes, settings()["aba_prefixes"]))
    return weighted % 10 == 0, known


def district(digits):
    """(number, city) of the Federal Reserve district in the first two digits of a routing number, None for 00 and 80."""
    head = int(digits[:2])
    number = head - next((add for add in (60, 20) if head > add), 0)
    cities = settings()["aba_districts"]
    return (number, cities[number - 1]) if 1 <= number <= len(cities) else None


def masked(digits):
    """A card number shown with the BIN's first six and the last four digits only."""
    return digits[:6] + "•" * (len(digits) - 10) + digits[-4:] if len(digits) > 10 else digits
