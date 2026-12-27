"""Read how the node judges each registration and keep a line whenever that changes.

    uv run python -m teras.pantau              # read the node once
    uv run python -m teras.pantau --open       # refusals nobody has acted on, from the record alone; exit 1 when there is one (also --terbuka)

For every id in `state/daftar.jsonl` it reads `GET /api/miners/<id>` (activation status, rejection reason) and
`GET /api/miners/<id>/validation` (state of each intent). A line goes into `state/status.jsonl` only when something other than the
queue position changed, so the file stays short and every line is news. A 429 skips the id until the next round; the node caches
for 10 seconds anyway.
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

import httpx

from teras.daftar import Records
from teras.papan import last_lines, publish
from teras.tetapan import ROOT, limits, registration, services

KEPT = ("intent_id", "state", "basis", "reason", "decided_at", "attempts", "routable")


class Skip(Exception):
    """This id could not be read in this round."""


def http_get(path):
    reply = httpx.get(registration()["node"] + path, headers={"User-Agent": limits()["user_agent"]}, timeout=20)
    if reply.status_code == 429:
        raise Skip("429")
    if reply.status_code == 404:
        return 404, None
    reply.raise_for_status()
    return 200, reply.json()


def read(service, registration_id, get):
    code, miner = get(f"/api/miners/{registration_id}")
    if code == 404:
        return {"service": service, "registration_id": registration_id, "activation_status": "unknown_id", "rejection_reason": None, "intents": []}
    miner = miner.get("miner", miner)
    _, validation = get(f"/api/miners/{registration_id}/validation")
    validation = validation or {}
    return {
        "service": service,
        "registration_id": registration_id,
        "activation_status": miner.get("activation_status") or validation.get("activation_status"),
        "rejection_reason": miner.get("rejection_reason"),
        "retrying": miner.get("retrying"),
        "mode": validation.get("mode"),
        "intents": [{key: row[key] for key in KEPT if key in row} for row in validation.get("intents", [])],
    }


def same(old, new):
    return old is not None and {k: v for k, v in old.items() if k != "at"} == new


def poll(records, status_path, get=http_get, out=print, board=None):
    """Read every registration once; returns the number of new status lines. `board` = the file the catalogue page reads."""
    status_path = Path(status_path)
    before, written, read_any = last_lines(status_path), 0, False
    for service, registration_id in sorted(records.registered().items()):
        try:
            row = read(service, registration_id, get)
        except (Skip, httpx.HTTPError, ValueError) as error:
            out(f"{service} ({registration_id}): not read this round ({type(error).__name__} {error})")
            continue
        read_any = True
        states = ", ".join(f"{i['intent_id']} {i['state']}" for i in row["intents"]) or "no validation rows"
        out(f"{service} ({registration_id}): {row['activation_status']}; {states}" + (f"; {row['rejection_reason']}" if row["rejection_reason"] else ""))
        if not same(before.get(service), row):
            status_path.parent.mkdir(parents=True, exist_ok=True)
            with open(status_path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps({"at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), **row}, sort_keys=True) + "\n")
            written += 1
    if board and read_any:
        publish(board, last_lines(status_path), dt.datetime.now(dt.UTC).isoformat(timespec="seconds"))
    return written


def open_refusals(rows, sent, replacements):
    """[(service, intent, reason)] for every refused intent without an answer: no update of the service after the decision, and no registered service that
    replaces it. `rows` = the newest status line of each service, `sent` = the lines of the registration log, `replacements` = {service: its replacement}."""
    results = [line for line in sent if line["kind"] == "result" and line.get("service")]
    registered = {line["service"] for line in results}
    found = []
    for name, row in sorted(rows.items()):
        if replacements.get(name) in registered:
            continue
        refused = [intent for intent in row["intents"] if intent["state"] == "rejected"]
        if row["activation_status"] == "rejected" and not refused:   # refused as a whole, for its descriptor
            refused = [{"intent_id": "-", "reason": row["rejection_reason"]}]
        for intent in refused:
            when = dt.datetime.fromisoformat(intent.get("decided_at") or row["at"])
            if not any(line["service"] == name and dt.datetime.fromisoformat(line["at"]) > when for line in results):
                found.append((name, intent["intent_id"], intent.get("reason")))
    return found


def show_open(records, status_path):
    rows = last_lines(Path(status_path))
    replacements = {entry["replaces"]: entry["name"] for entry in services() if "replaces" in entry}
    refused = sorted(name for name, row in rows.items() if row["activation_status"] == "rejected" or any(i["state"] == "rejected" for i in row["intents"]))
    found = open_refusals(rows, records.lines(), replacements)
    for name in refused:
        print(f"refused: {name}" + (f", replaced by {replacements[name]}" if name in replacements else ""))
    for name, intent, why in found:
        print(f"OPEN: {name} {intent}: {why}")
    print(f"{len(rows)} registrations read, {len(refused)} with a refusal, {len(found)} without an action")
    return 1 if found else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Read the network's verdict on each registration.")
    parser.add_argument("--open", "--terbuka", dest="open", action="store_true", help="only list refusals without an action; asks the node nothing")
    args = parser.parse_args(argv)
    cfg = registration()
    if args.open:
        return show_open(Records(ROOT / cfg["records"]), ROOT / cfg["status"])
    poll(Records(ROOT / cfg["records"]), ROOT / cfg["status"], board=ROOT / cfg["board"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
