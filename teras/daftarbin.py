"""Who issued a card: the row of a BIN in a community list, or in a list that the question brings with it.

The list is a CSV of 27 MB in rising order of the BIN. It is not loaded: a few small pieces are read, each closer to the row, and kept for a day."""
import asyncio
import csv
import json
import re
from dataclasses import dataclass

from teras.klien import SourceDown

LIST = "bin-list"
ROW = 400   # longer than any row
OPEN = re.compile(r"\[\s*\{|\{\s*[\"']")


@dataclass(frozen=True)
class Row:
    number: str
    brand: str
    kind: str
    level: str
    issuer: str
    country: str
    code: str
    given: bool = False      # it stands in the question

    def told(self):
        """"an American Express credit card, issued by AMERICAN EXPRESS in Norway"."""
        what = " ".join(part for part in (self.brand.title() if len(self.brand) > 4 else self.brand.capitalize(), self.kind.lower(), "card") if part)
        the = "the " if self.country.startswith("United ") else ""
        level = f" ({self.level.title()})" if self.level else ""
        by = f", issued by {self.issuer}" if self.issuer else ", with no issuer named"
        return f"{'an' if what[:1] in 'AEIOU' else 'a'} {what}{level}{by}{f' in {the}{self.country}' if self.country else ''}"


def whole_rows(body, first):
    """The complete CSV rows of a piece as [(BIN as a number, fields)]; the cut rows at both ends are dropped, the head of the file too."""
    lines = body.decode("utf-8", "replace").split("\n")
    rows = csv.reader(lines[0 if first else 1:-1])
    return [(int(row[0]), row) for row in rows if len(row) >= 10 and row[0].isdigit()]


async def piece(client, at, size):
    held = await client.fetch(LIST, headers={"Range": f"bytes={at}-{at + size - 1}", "Accept-Encoding": "identity"}, empty=(206, 416), part=f"{at}-{size}")
    return (whole_rows(held.body, at == 0) if len(held.body) <= size + 1 else []), held


async def looked_up(client, digits, most, size, wide):
    """(Row or None, reading). In each round `wide` pieces, evenly spread between the last one known to start at or before the BIN and the first one known to start
    after it, are read at once. Pieces overlap by more than a row, so that no row is lost between two."""
    want, low, high, stride = int(digits), 0, most, size - ROW
    while True:
        step = max((high - low) // wide, stride)
        marks = list(range(low, high, step))
        parts = await asyncio.gather(*(piece(client, at, size) for at in marks))
        rows, held = parts[0]
        for at, (found, reading) in zip(marks, parts, strict=True):
            if not found or found[0][0] > want:   # past the end of the file, or past the BIN
                high = at
                break
            low, rows, held = at, found, reading
        if row := next((row for number, row in rows if number == want), None):
            return made(row), held
        if step == stride or not rows or rows[-1][0] > want or high <= low:
            return None, held


def made(row):
    return Row(row[0], row[1].strip(), row[2].strip(), row[3].strip(), row[4].strip(), country(row[9]), row[7].strip())


def country(name):
    name = name.strip()
    return re.sub(r"\b(?:And|Of|The)\b", lambda m: m.group().lower(), name.title()) if name.isupper() and len(name) > 3 else name


def in_question(text, digits):
    """The row for the BIN in a JSON list that the question quotes, or None."""
    for start in OPEN.finditer(text):
        try:
            held, _ = json.JSONDecoder().raw_decode(text[start.start():])
        except ValueError:
            continue
        for item in held if isinstance(held, list) else [held]:
            low = {str(key).lower(): value for key, value in item.items()} if isinstance(item, dict) else {}
            number = str(low.get("bin") or low.get("iin") or "")
            if len(number) < 6 or not digits.startswith(number):
                continue
            place = low.get("country")
            place = {str(key).lower(): value for key, value in place.items()} if isinstance(place, dict) else {"name": place}
            issuer = low.get("issuer") or low.get("bank")
            issuer = issuer.get("name") if isinstance(issuer, dict) else issuer
            return Row(number, *(str(low.get(key) or "") for key in ("scheme", "type", "cardtier")), str(issuer or ""), str(place.get("name") or ""),
                       str(place.get("a2") or ""), True)
    return None


async def find(client, digits, text, rule):
    """(Row or None, reading or None). A BIN of eight digits is looked up whole, then by its first six."""
    if row := in_question(text, digits):
        return row, None
    held = None
    for number in dict.fromkeys((digits[:8], digits[:6])):
        try:
            row, held = await looked_up(client, number, rule["file_bytes_most"], rule["piece_bytes"], rule["pieces_at_once"])
        except SourceDown:
            return None, None
        if row:
            return row, held
    return None, held
