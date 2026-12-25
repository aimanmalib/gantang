#!/usr/bin/env python3
"""Fetch the DB-IP City Lite file of this month for ip-location, unless the file in place is already of this month.

    uv run python skrip/lokasi_mmdb.py state/data/dbip-city-lite.mmdb

The new file is written next to the target, checked (size, and it must know one address) and renamed over it at the end, so a reader never sees half a file.
A month that is not published yet leaves the old file; exit status 1 only when the download or the check fails.
"""
import datetime as dt
import gzip
import os
import shutil
import sys
from pathlib import Path

import httpx
import maxminddb

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from teras.tetapan import _yaml, limits  # noqa: E402


def month_of(path):
    """The month the file was built in, or None when there is no readable file."""
    try:
        with maxminddb.open_database(path) as held:
            return f"{dt.datetime.fromtimestamp(held.metadata().build_epoch, dt.UTC):%Y-%m}"
    except (OSError, ValueError, maxminddb.InvalidDatabaseError):
        return None


def checked(path, rule):
    """Why the file cannot be used, or None."""
    if path.stat().st_size < rule["bytes_min"]:
        return f"only {path.stat().st_size} bytes"
    try:
        with maxminddb.open_database(path) as held:
            return None if held.get(rule["probe"]) else f"it does not know {rule['probe']}"
    except (ValueError, maxminddb.InvalidDatabaseError) as error:
        return str(error)


def refresh(target, rule, month):
    if month_of(target) == month:
        return f"{target.name} is already of {month}", 0
    packed, draft = target.with_name(target.name + ".gz.tmp"), target.with_name(target.name + ".tmp")
    try:
        with httpx.stream("GET", rule["url"].replace("{month}", month), headers={"User-Agent": limits()["user_agent"]}, timeout=rule["timeout_s"]) as reply:
            if reply.status_code == 404:
                return f"the file of {month} is not published yet; the old one stays", 0
            reply.raise_for_status()
            with open(packed, "wb") as out:
                for block in reply.iter_bytes():
                    out.write(block)
        with gzip.open(packed, "rb") as source, open(draft, "wb") as out:
            shutil.copyfileobj(source, out)
        if problem := checked(draft, rule):
            return f"the new file is refused: {problem}; the old one stays", 1
        os.replace(draft, target)
        return f"{target.name} is now of {month}", 0
    except (httpx.HTTPError, OSError, EOFError) as error:
        return f"not refreshed: {type(error).__name__}: {error}; the old file stays", 1
    finally:
        packed.unlink(missing_ok=True)
        draft.unlink(missing_ok=True)


if __name__ == "__main__":
    text, code = refresh(Path(sys.argv[1]), _yaml("lokasi.yaml"), f"{dt.datetime.now(dt.UTC):%Y-%m}")
    print(f"{dt.datetime.now(dt.UTC):%Y-%m-%dT%H:%M:%SZ} lokasi: {text}")
    sys.exit(code)
