#!/usr/bin/env python3
"""Turn the Companies House Free Company Data Product (one CSV, or the ZIP that holds it) into the SQLite summary company-register reads.

    uv run python skrip/ch_sqlite.py BasicCompanyDataAsOneFile-2026-12-24.zip state/ch.sqlite

Keeps number, name, status, incorporation date and registered address, plus a 64-bit hash of the comparable name for the index: the full register has
more than five million rows, and the file has to stay under 1 GB. The file is written next to the target and renamed at the end, so a reader never
sees half of it. The snapshot date is taken from the file name.
"""
import csv
import io
import os
import re
import sqlite3
import sys
import zipfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from teras.syarikat import name_hash  # noqa: E402

ADDRESS = ["RegAddress.CareOf", "RegAddress.POBox", "RegAddress.AddressLine1", "RegAddress.AddressLine2", "RegAddress.PostTown", "RegAddress.County",
           "RegAddress.Country", "RegAddress.PostCode"]


def rows(source):
    """Rows of the CSV as dicts with the header names stripped (the published file has spaces in some of them)."""
    if source.suffix.lower() == ".zip":
        archive = zipfile.ZipFile(source)
        inner = next(name for name in archive.namelist() if name.lower().endswith(".csv"))
        handle = io.TextIOWrapper(archive.open(inner), encoding="utf-8", errors="replace", newline="")
    else:
        handle = source.open(encoding="utf-8", errors="replace", newline="")
    with handle:
        reader = csv.reader(handle)
        header = [name.strip() for name in next(reader)]
        for values in reader:
            yield dict(zip(header, values, strict=False))


def iso(day):
    try:
        return datetime.strptime(day.strip(), "%d/%m/%Y").date().isoformat()
    except ValueError:
        return None


def build(source, target):
    source, target = Path(source), Path(target)
    snapshot = re.search(r"\d{4}-\d{2}-\d{2}", source.name)
    partial = target.with_name(target.name + ".part")
    partial.unlink(missing_ok=True)
    db = sqlite3.connect(partial)
    db.executescript("CREATE TABLE companies (number TEXT PRIMARY KEY, name TEXT, name_hash INTEGER, status INTEGER, incorporated TEXT, address TEXT) WITHOUT ROWID;"
                     "CREATE TABLE statuses (id INTEGER PRIMARY KEY, status TEXT);"
                     "CREATE TABLE about (name TEXT PRIMARY KEY, value TEXT);")
    count = 0
    batch, statuses = [], {}
    for row in rows(source):
        number = row.get("CompanyNumber", "").strip().upper()
        if not number:
            continue
        address = ", ".join(part.strip() for part in (row.get(name, "") for name in ADDRESS) if part.strip())
        name = row.get("CompanyName", "").strip()
        status = statuses.setdefault(row.get("CompanyStatus", "").strip(), len(statuses) + 1)
        batch.append((number, name, name_hash(name), status, iso(row.get("IncorporationDate", "")), address))
        if len(batch) == 50000:
            db.executemany("INSERT OR REPLACE INTO companies VALUES (?, ?, ?, ?, ?, ?)", batch)
            count, batch = count + len(batch), []
    db.executemany("INSERT OR REPLACE INTO companies VALUES (?, ?, ?, ?, ?, ?)", batch)
    count += len(batch)
    db.executemany("INSERT INTO statuses VALUES (?, ?)", [(place, status) for status, place in statuses.items()])
    db.execute("CREATE INDEX by_name ON companies (name_hash)")
    db.execute("INSERT INTO about VALUES ('snapshot', ?), ('source', ?)", (snapshot.group() if snapshot else "", source.name))
    db.commit()
    db.close()
    os.replace(partial, target)
    return count


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    print(f"{build(sys.argv[1], sys.argv[2])} companies written to {sys.argv[2]}")
