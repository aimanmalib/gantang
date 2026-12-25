"""Numbers printed on products: GTIN / UPC / EAN, ISBN, IMEI and VIN. Reads them from a text and checks the check digit."""

import re
from dataclasses import dataclass
from functools import cache

from teras.tetapan import product_codes

DIGITS = r"\d(?:[ -]?\d){7,13}"
LABEL = re.compile(
    r"\b(GTIN|UPC|EAN|JAN|ITF|barcode|bar code)(?:-?(?:8|12|13|14|A|E))?\b(?:\s+(?:code|number|no\.?|is|of)){0,2}\s*[:#=]?\s*(\d(?:[ -]?\d){4,17})(?![\d-])", re.I
)
ISBN = re.compile(r"\bISBN(?:-?1[03])?\b(?:\s+(?:number|is))?\s*[:#=]?\s*(\d(?:[ -]?[\dXx]){7,16})(?![\w])", re.I)
IMEI = re.compile(r"\bIMEI\b(?:\s+(?:number|no\.?|is))?\s*[:#=]?\s*(\d(?:[ -]?\d){9,17})(?![\w-])", re.I)
VIN = re.compile(r"\bVIN\b(?:\s+(?:number|no\.?|is))?\s*[:#=]?\s*([A-Z0-9]{11,20})\b|\b(?=[A-Z0-9]{0,16}\d)(?=[A-Z0-9]{0,16}[A-Z])([A-HJ-NPR-Z0-9]{17})\b")
BARE = re.compile(rf"(?<![\w.,$€£/-])({DIGITS})(?![\w/-]|[.,]\d)")
VIN_VALUE = dict(zip("ABCDEFGHJKLMNPRSTUVWXYZ", (1, 2, 3, 4, 5, 6, 7, 8, 1, 2, 3, 4, 5, 7, 9, 2, 3, 4, 5, 6, 7, 8, 9), strict=True)) | {str(d): d for d in range(10)}
VIN_WEIGHT = (8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2)


@dataclass(frozen=True)
class Code:
    kind: str  # GTIN, ISBN, IMEI, VIN
    text: str  # digits and letters only
    ok: bool | None  # check digit; None when this kind of number does not promise one
    detail: str


def gtin_digit(body):
    """The check digit for the digits before it: 3 and 1 in turn from the right."""
    return -sum(int(d) * (3 if place % 2 == 0 else 1) for place, d in enumerate(reversed(body))) % 10


def luhn_digit(body):
    doubled = [int(d) * (2 if place % 2 == 0 else 1) for place, d in enumerate(reversed(body))]
    return -sum(d - 9 if d > 9 else d for d in doubled) % 10


def _digit(kind, text, wanted):
    ok = text[-1].upper() == str(wanted)
    return Code(kind, text, ok, f"check digit {text[-1]} is {'correct' if ok else f'wrong (the other digits need {wanted})'}")


def gtin(text):
    text = re.sub(r"\D", "", text)
    if len(text) not in (8, 12, 13, 14):
        return Code("GTIN", text, False, f"{len(text)} digits, while a GTIN has 8, 12, 13 or 14")
    return _digit("GTIN", text, gtin_digit(text[:-1]))


def isbn(text):
    text = re.sub(r"[^\dXx]", "", text).upper()
    if len(text) == 13 and text.isdigit():
        if not text.startswith(("978", "979")):
            return Code("ISBN", text, False, "a 13-digit ISBN starts with 978 or 979")
        return _digit("ISBN", text, gtin_digit(text[:-1]))
    if len(text) != 10 or "X" in text[:-1]:
        return Code("ISBN", text, False, f"{len(text)} characters, while an ISBN has 10 or 13")
    rest = -sum(int(d) * (10 - i) for i, d in enumerate(text[:-1])) % 11
    return _digit("ISBN", text, "X" if rest == 10 else rest)


def imei(text):
    text = re.sub(r"\D", "", text)
    if len(text) != 15:
        return Code("IMEI", text, None if len(text) in (14, 16) else False, f"{len(text)} digits, while an IMEI has 15")
    return _digit("IMEI", text, luhn_digit(text[:-1]))


def vin(text):
    text = text.upper()
    if len(text) != 17 or set(text) & set("IOQ"):
        why = f"{len(text)} characters, while a VIN since 1981 has 17" if len(text) != 17 else "a VIN never contains the letters I, O or Q"
        return Code("VIN", text, False, why)
    rest = sum(VIN_VALUE[c] * w for c, w in zip(text, VIN_WEIGHT, strict=True)) % 11
    wanted = "X" if rest == 10 else str(rest)
    if text[8] == wanted:
        return Code("VIN", text, True, f"check character {text[8]} is correct")
    if text[0] in "12345":  # North America, where the check character is required
        return Code("VIN", text, False, f"check character {text[8]} is wrong (the other characters need {wanted}); it is required in North America")
    return Code("VIN", text, None, f"check character {text[8]} does not fit, but it is only required in North America")


def codes(text):
    """Every product number in the text, once, in order. A bare number counts only with 12 to 14 digits."""
    found, spans = [], []
    for pattern, read in ((ISBN, isbn), (IMEI, imei), (VIN, vin), (LABEL, lambda t: gtin(t))):
        for match in pattern.finditer(text):
            if not any(a < match.end() and match.start() < b for a, b in spans):
                found.append((match.start(), read(next(group for group in reversed(match.groups()) if group))))
                spans.append(match.span())
    for match in BARE.finditer(text):
        size = len(re.sub(r"\D", "", match.group()))
        if size in (12, 13, 14) and not any(a < match.end() and match.start() < b for a, b in spans):
            code = gtin(match.group())
            found.append((match.start(), isbn(match.group()) if size == 13 and code.text.startswith(("978", "979")) else code))
            spans.append(match.span())
    return list(dict.fromkeys(code for _, code in sorted(found, key=lambda item: item[0]))), spans


@cache
def _ranges(name):
    out = []
    for span, label in product_codes()[name]:
        low, _, high = span.partition("-")
        out.append((int(low), int(high or low), label))
    return out


def prefix(code):
    """(three digits, GS1 office or None, special use or None) of a GTIN with 12 to 14 digits; None for the short form."""
    if code.kind != "GTIN" or len(code.text) < 12:
        return None
    digits = code.text.zfill(14)[1:4]
    named = {name: next((label for low, high, label in _ranges(name) if low <= int(digits) <= high), None) for name in ("prefixes", "special")}
    return digits, named["prefixes"], named["special"]


def written(code):
    """The ways a notice may print this number: whole, without leading zeros, with dashes or spaces, and a UPC without its first and last digit."""
    whole = code.text.lstrip("0")
    forms = [code.text, whole]
    upc = code.text.zfill(14)[2:]
    if code.text.zfill(14)[:2] == "00":
        forms += [upc, f"{upc[0]}-{upc[1:6]}-{upc[6:11]}-{upc[11]}", f"{upc[0]} {upc[1:6]} {upc[6:11]} {upc[11]}", upc[1:11], f"{upc[1:6]}-{upc[6:11]}"]
    return list(dict.fromkeys(form for form in forms if len(form) >= 8))
