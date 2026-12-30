"""Company names, jurisdictions and identifiers, read narrowly; and the optional Companies House summary in SQLite.

A jurisdiction is a name listed in config/syarikat.yaml. Short codes (US, UK, BVI) count only in capitals, so "tell us" is not the United States.
"""
import hashlib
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


def name_hash(name):
    """The comparable form as a signed 64-bit number, the size SQLite keeps in its index."""
    return int.from_bytes(hashlib.blake2b(key(name).encode(), digest_size=8).digest(), "big", signed=True)


def written(name):
    """A name as registers write it: case, punctuation and the usual short forms aside, but with its legal suffix ("X Ltd" is not "X Holdings Ltd")."""
    words = re.sub(r"[^\w\s]", " ", name.lower().replace("&", " and ").replace(".", "").replace("public limited company", "plc")).split()
    return " ".join({"limited": "ltd", "company": "co"}.get(word, word) for word in words)


def form(name):
    """The legal form a name ends in, in one spelling ("spa" for "S.p.A." and "Società per azioni"), or ""."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c)).lower().replace(".", "").replace("'", "")
    words = re.sub(r"[^\w\s]", " ", plain).split()
    text = f" {' '.join(words)}"
    whole = next((short for long, short in settings()["same_forms"].items() if text.endswith(f" {long}")), None)
    return whole or (words[-1] if words and words[-1] in settings()["suffixes"] else "")


def other_form(name):
    """The name with its legal suffix written the other way ("Siemens AG" = "Siemens Aktiengesellschaft"), or None."""
    words = name.split()
    form = settings()["long_forms"].get(words[-1].lower().replace(".", "").strip(",")) if len(words) > 1 else None
    return " ".join([*words[:-1], form]) if form else None


def place(text):
    """(country code, jurisdiction code, the words as written) or (None, None, None). US states give US-XX."""
    if re.fullmatch(r"[A-Z]{2}", text.strip()) and text.strip() in {str(code) for code in settings()["countries"]}:   # the parameter holds the code: "NL"
        return text.strip(), text.strip(), text.strip()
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
    """Rows from the Companies House summary, or None when it is not configured. Read only; a wrong path never creates a file.

    By name: the companies written exactly that way, or, when there is none, every company whose comparable form is the same (at most max_candidates).
    """
    path = companies_house_path()
    if path is None:
        return None
    query = "SELECT number, name, statuses.status, incorporated, address FROM companies JOIN statuses ON statuses.id = companies.status WHERE "
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        if number:
            rows = db.execute(query + "number = ?", (number.upper().zfill(8) if number.isdigit() else number.upper(),)).fetchall()
        else:
            rows = [row for row in db.execute(query + "name_hash = ?", (name_hash(name),)) if key(row["name"]) == key(name)]
            rows = ([row for row in rows if written(row["name"]) == written(name)] or rows)[:settings()["max_candidates"]]
        snapshot = db.execute("SELECT value FROM about WHERE name = 'snapshot'").fetchone()
    return [dict(row) | {"snapshot": snapshot[0] if snapshot else ""} for row in rows]
