#!/usr/bin/env python3
"""Turn the published sanctions files into the SQLite summary sanctions-screen reads.

    uv run python skrip/sekatan_sqlite.py --download state/sanctions-files        # fetch the files listed in config/sekatan.yaml
    uv run python skrip/sekatan_sqlite.py state/sanctions-files state/data/sanctions.sqlite

Every name and alias is kept, with the list, the reference, the programme and the dates of birth. The file is written next to the target and renamed at the end, and
only when every list has at least the number of entries and wallet addresses set in the configuration: a truncated download never replaces a good file.
"""
import csv
import json
import os
import re
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from teras.sekatan import settings, wallet_key, wallets_in, words  # noqa: E402
from teras.tetapan import limits  # noqa: E402

SETTINGS = settings()
csv.field_size_limit(10**7)
LATIN = re.compile(r"[A-Za-z\u00c0-\u024f]")
SCHEMA = """
CREATE TABLE lists (key TEXT PRIMARY KEY, name TEXT, url TEXT, dated TEXT, read_at TEXT, entries INTEGER);
CREATE TABLE entries (id TEXT PRIMARY KEY, list TEXT, reference TEXT, name TEXT, kind TEXT, program TEXT, listed TEXT, births TEXT) WITHOUT ROWID;
CREATE TABLE names (id INTEGER PRIMARY KEY, entry TEXT, name TEXT, words TEXT, weak INTEGER);
CREATE TABLE words (id INTEGER PRIMARY KEY, word TEXT UNIQUE, tail TEXT);
CREATE TABLE wallets (address TEXT, entry TEXT, PRIMARY KEY (address, entry)) WITHOUT ROWID;
CREATE TABLE ships (number TEXT, entry TEXT, PRIMARY KEY (number, entry)) WITHOUT ROWID;
CREATE TABLE name_words (word INTEGER, name INTEGER, PRIMARY KEY (word, name)) WITHOUT ROWID;
"""


def fetch(item):
    """Download one file beside its final name. The EU address carries a public token, so it is read from the EU's own catalogue every time."""
    folder, name, entry = item
    with httpx.Client(headers={"User-Agent": limits()["user_agent"]}, timeout=60, follow_redirects=True) as client:
        address = entry.get("url") or re.search(entry["link"], client.get(entry["page"]).raise_for_status().text).group()
        partial = folder / f"{name}.part"
        with client.stream("GET", address) as reply, partial.open("wb") as out:
            reply.raise_for_status()
            for chunk in reply.iter_bytes():
                out.write(chunk)
            changed = reply.headers.get("last-modified")
    partial.rename(folder / name)
    return name, {"read_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "modified": parsedate_to_datetime(changed).date().isoformat() if changed else None}


def download(folder):
    folder.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(6) as pool:
        seen = dict(pool.map(fetch, [(folder, name, entry) for name, entry in SETTINGS["files"].items()]))
    (folder / "read.json").write_text(json.dumps(seen, indent=1), encoding="utf-8")


def iso(day):
    return datetime.strptime(day.strip(), "%d/%m/%Y").date().isoformat()


def entry_of(id_, list_, reference, name="", kind="", program="", listed=""):
    return {"id": id_, "list": list_, "reference": reference, "name": name, "kind": kind, "program": program, "listed": listed,
            "names": [], "births": [], "wallets": [], "ships": []}


def continued(folder, name):
    """{entry number: the rest of its remark}: OFAC cuts a long remark in the middle of a word and puts the rest in a second file."""
    with (folder / name).open(encoding="utf-8", errors="replace", newline="") as handle:
        return {row[0].strip(): row[1] for row in csv.reader(handle) if len(row) > 1 and row[0].strip().isdigit()}


def ofac(folder, main, aliases, comments, label, prefix):
    held, rest, cut = {}, continued(folder, comments), set()
    with (folder / main).open(encoding="utf-8", errors="replace", newline="") as handle:
        for row in csv.reader(handle):
            if len(row) < 12 or not row[0].strip().isdigit():
                continue
            if len(row[-1]) >= SETTINGS["remark_cut"]:
                cut.add(row[0].strip())
            row[-1] += rest.get(row[0].strip(), "")   # joined without a space, before anything is read: an address can lie across the cut
            number, name, kind, program, *_, remarks = (value.replace("-0-", "").strip() for value in row)
            entry = held[number] = entry_of(f"{prefix}:{number}", label, number, name, kind or "entity", program)
            entry["names"] = [(name, 0), *((alias, 0) for alias in re.findall(r"a\.k\.a\. '([^']+)'", remarks))]
            entry["wallets"] = re.findall(r"Digital Currency Address - \w+ ([A-Za-z0-9]{25,120})", remarks)
            entry["ships"] = re.findall(r"\bIMO\s+(\d{7})\b", remarks)
            entry["births"] = re.findall(r"DOB (?:circa )?((?:\d{1,2} )?(?:[A-Z][a-z]{2} )?\d{4})", remarks)
    if cut != set(rest):
        raise SystemExit(f"{main} and {comments} do not belong together ({len(cut)} remarks cut, {len(rest)} continued); the old summary is kept")
    with (folder / aliases).open(encoding="utf-8", errors="replace", newline="") as handle:
        for row in csv.reader(handle):
            if len(row) >= 4 and row[0].strip() in held:
                held[row[0].strip()]["names"].append((row[3].strip(), 0))
    return held, None


def european(folder):
    held, made = {}, None
    with (folder / "eu.csv").open(encoding="utf-8-sig", errors="replace", newline="") as handle:
        for row in csv.DictReader(handle, delimiter=";"):
            key = row["Entity_LogicalId"]
            if not key:
                continue
            made = made or iso(row["fileGenerationDate"])
            if key not in held:
                held[key] = entry_of(f"eu:{key}", "EU financial sanctions", row["Entity_EU_ReferenceNumber"], "", row.get("Entity_SubjectType_ClassificationCode") or "",
                                     row.get("Entity_Regulation_Programme") or "", row.get("Entity_DesignationDate") or "")
            if name := (row.get("NameAlias_WholeName") or "").strip():
                if not LATIN.match(held[key]["name"]) and (LATIN.match(name) or not held[key]["name"]):  # the first name in Latin letters stands for the entry
                    held[key]["name"] = name
                held[key]["names"].append((name, int("low quality" in (row.get("NameAlias_Remark") or "").lower())))
            if born := (row.get("BirthDate_BirthDate") or row.get("BirthDate_Year") or "").strip():
                held[key]["births"].append(born)
            held[key]["wallets"] += wallets_in(" ".join(str(value) for value in row.values() if value))
    return held, made


def british(folder):
    held = {}
    with (folder / "uk.csv").open(encoding="utf-8-sig", errors="replace", newline="") as handle:
        made = datetime.strptime(re.search(r"\d{1,2}-\w{3}-\d{4}", handle.readline()).group(), "%d-%b-%Y").date().isoformat()
        for row in csv.DictReader(handle):
            name = " ".join(part for key in ("Name 1", "Name 2", "Name 3", "Name 4", "Name 5", "Name 6") if (part := (row.get(key) or "").strip()))
            if not name:
                continue
            key, by_un = row["Unique ID"], "UN" in (row["Designation source"] or "")
            if key not in held:
                held[key] = entry_of(f"uk:{key}", "UK Sanctions List" + (" (UN designation)" if by_un else ""),
                                     key + (f", UN {row['UN Reference Number']}" if row["UN Reference Number"] else ""), "", row["Designation Type"].lower(),
                                     row["Regime Name"], iso(row["Date Designated"]) if row["Date Designated"] else "")
            entry = held[key]
            if row["Name type"].lower() == "primary name" or not entry["name"]:
                entry["name"] = name
            entry["names"] += [(n, int("low" in row["Alias strength"].lower())) for n in (name, (row["Name non-latin script"] or "").strip()) if n]
            entry["wallets"] += wallets_in(" ".join(str(value) for value in row.values() if value))
            entry["ships"] += re.findall(r"\d{7}", row.get("IMO number") or "")
            entry["births"] += [part.strip() for part in (row["D.O.B"] or "").split("|") if part.strip()]
    return held, made


def readings(folder):
    """{list key: (entries, date of the list, file name)}"""
    return {"ofac-sdn": (*ofac(folder, "sdn.csv", "sdn-alias.csv", "sdn-comments.csv", "OFAC SDN List", "sdn"), "sdn.csv"),
            "ofac-other": (*ofac(folder, "consolidated.csv", "consolidated-alias.csv", "consolidated-comments.csv", "OFAC Consolidated (non-SDN) List", "cons"),
                           "consolidated.csv"),
            "eu": (*european(folder), "eu.csv"), "uk": (*british(folder), "uk.csv")}


def build(folder, target):
    folder, target = Path(folder), Path(target)
    seen, sources = json.loads((folder / "read.json").read_text(encoding="utf-8")), readings(folder)
    wallets = {}
    for key, (entries, _, _) in sources.items():
        if len(entries) < SETTINGS["lists"][key]["entries_min"]:
            raise SystemExit(f"{key}: only {len(entries)} entries, expected at least {SETTINGS['lists'][key]['entries_min']}; the old summary is kept")
        wallets[key] = len({wallet_key(address) for entry in entries.values() for address in entry["wallets"]})
        if wallets[key] < SETTINGS["lists"][key].get("wallets_min", 0):
            raise SystemExit(f"{key}: only {wallets[key]} wallet addresses, expected at least {SETTINGS['lists'][key]['wallets_min']}; the old summary is kept")
        ships = len({number for entry in entries.values() for number in entry["ships"]})
        if ships < SETTINGS["lists"][key].get("ships_min", 0):
            raise SystemExit(f"{key}: only {ships} IMO numbers, expected at least {SETTINGS['lists'][key]['ships_min']}; the old summary is kept")
    partial = target.with_name(target.name + ".part")
    partial.unlink(missing_ok=True)
    db = sqlite3.connect(partial)
    db.executescript(SCHEMA)
    known, count = {}, 0
    for key, (entries, made, file) in sources.items():
        about = SETTINGS["lists"][key]
        db.execute("INSERT INTO lists VALUES (?, ?, ?, ?, ?, ?)", (key, about["name"], about["url"], made or seen[file]["modified"], seen[file]["read_at"], len(entries)))
        for item in entries.values():
            db.execute("INSERT INTO entries VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (*(item[k] for k in ("id", "list", "reference", "name", "kind", "program", "listed")),
                                                                               "|".join(dict.fromkeys(item["births"]))))
            db.executemany("INSERT INTO wallets VALUES (?, ?)", sorted({(wallet_key(address), item["id"]) for address in item["wallets"]}))
            db.executemany("INSERT INTO ships VALUES (?, ?)", sorted({(number, item["id"]) for number in item["ships"]}))
            forms = {}
            for name, weak in item["names"]:
                form = " ".join(words(name, company=item["kind"] not in ("individual", "person")))
                if form and (form not in forms or forms[form][1] > weak):
                    forms[form] = (name, weak)
            for form, (name, weak) in forms.items():
                count += 1
                db.execute("INSERT INTO names VALUES (?, ?, ?, ?, ?)", (count, item["id"], name, form, weak))
                for word in set(form.split()):
                    if word not in known:
                        known[word] = len(known) + 1
                        db.execute("INSERT INTO words VALUES (?, ?, ?)", (known[word], word, word[-3:]))
                    db.execute("INSERT INTO name_words VALUES (?, ?)", (known[word], count))
    db.execute("CREATE INDEX by_tail ON words (tail)")
    db.commit()
    db.close()
    os.replace(partial, target)
    return {key: len(entries) for key, (entries, _, _) in sources.items()} | {"names": count, "wallets": wallets}


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--download":
        download(Path(sys.argv[2]))
    elif len(sys.argv) == 3:
        print(build(sys.argv[1], sys.argv[2]))
    else:
        raise SystemExit(__doc__)
