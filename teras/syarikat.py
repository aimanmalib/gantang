"""Company names, jurisdictions and identifiers, read narrowly; and the optional Companies House summary in SQLite.

A jurisdiction is a name listed in config/syarikat.yaml. Short codes (US, UK, BVI) count only in capitals, so "tell us" is not the United States.
"""
import os
import re
import sqlite3
import unicodedata
from contextlib import closing
from functools import cache
from pathlib import Path

import yaml

from teras.tetapan import ROOT

LEI = re.compile(r"\b[A-Z0-9]{18}[0-9]{2}\b")


@cache
def settings():
    return yaml.safe_load((ROOT / "config" / "syarikat.yaml").read_text(encoding="utf-8"))


def lei_ok(code):
    """ISO 17442 check digits: the code read as base 36 is 1 modulo 97."""
    return bool(LEI.fullmatch(code)) and int("".join(str(int(c, 36)) for c in code)) % 97 == 1


def key(name):
    """Comparable form of a legal name: lower case, '&' = 'and', punctuation and legal suffixes dropped."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))  # "Nestlé" = "Nestle"
    words = re.sub(r"[^\w\s]", " ", plain.lower().replace("&", " and ").replace(".", "")).split()  # "p.l.c." = "plc"
    text = f" {' '.join(words)} "
    for phrase in sorted((x for x in settings()["suffixes"] if " " in x), key=len, reverse=True):
        text = text.replace(f" {phrase} ", " ")
    drop = set(settings()["suffixes"])
    kept = [w for w in text.split() if w not in drop]
    return " ".join(kept or words)


def place(text):
    """(country code, jurisdiction code, the words as written) or (None, None, None). US states give US-XX."""
    found = []
    for code, names in settings()["countries"].items():
        for name in names:
            short = len(name.replace(".", "")) <= 3
            pattern = rf"(?<![\w.]){re.escape(name.upper() if short else name)}(?![\w])"
            match = re.search(pattern, text, 0 if short else re.I)
            if match:
                found.append((-len(name), match.start(), code, code, match.group()))
    for code, name in settings()["us_states"].items():
        match = re.search(rf"(?<![\w]){re.escape(name)}(?![\w])", text, re.I)
        if match:
            found.append((-len(name) - 100, match.start(), "US", f"US-{code}", match.group()))  # a state is more precise than "US"
    if not found:
        return None, None, None
    _, _, country, jurisdiction, name = min(found)
    return country, jurisdiction, name


def identifier(text):
    """An LEI, or a registry number: a token with digits, at least 5 characters, letters allowed in front (SC123456, HRB 12345)."""
    lei = next((m.group() for m in LEI.finditer(text.upper()) if lei_ok(m.group())), None)
    if lei:
        return "lei", lei
    number = re.search(r"(?<![\w-])(?:[A-Z]{1,3}\s?)?\d[\d-]{3,14}\d(?![\w-])", text)
    return ("number", re.sub(r"\s", "", number.group())) if number else (None, None)


def companies_house_path():
    value = os.environ.get(settings()["companies_house_db_env"], "")
    path = Path(value) if value else None
    return path if path and path.is_file() else None


def companies_house(number=None, name=None):
    """Rows from the Companies House summary, or None when it is not configured. Read only; a wrong path never creates a file."""
    path = companies_house_path()
    if path is None:
        return None
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        if number:
            rows = db.execute("SELECT * FROM companies WHERE number = ?", (number.upper().zfill(8) if number.isdigit() else number.upper(),)).fetchall()
        else:
            rows = db.execute("SELECT * FROM companies WHERE name_key = ? LIMIT 5", (key(name),)).fetchall()
        snapshot = db.execute("SELECT value FROM about WHERE name = 'snapshot'").fetchone()
    return [dict(row) | {"snapshot": snapshot[0] if snapshot else ""} for row in rows]
