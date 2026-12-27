"""How the network judged each registration, in the words the catalogue page uses.

`teras/pantau.py` publishes a small file after every reading of the node (`board` in config/daftar.yaml); the API reads it through
GANTANG_STATUS. Without that file the committed copy of the status record is used, so the page works in a clean checkout too.
"""
import json
import os
from pathlib import Path


def last_lines(path):
    """The newest line of each service in a status record."""
    found = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                found[row["service"]] = row
    return found


def state(row):
    """approved = the network graded at least one intent as passed; active = live but the check gave no decision; waiting = not checked yet."""
    if row["activation_status"] == "rejected":
        return "refused"
    if any(intent["state"] == "approved" for intent in row["intents"]):
        return "approved"
    return {"active": "active", "pending": "waiting"}.get(row["activation_status"], "unregistered")


def board(rows, read_at):
    return {"read_at": read_at, "services": {
        name: {"id": row["registration_id"], "state": state(row), "intents": {intent["intent_id"]: intent["state"] for intent in row["intents"]}}
        for name, row in sorted(rows.items())}}


def publish(path, rows, read_at):
    """Replace the file in one step: a reader sees the old one or the new one."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    fresh.write_text(json.dumps(board(rows, read_at), sort_keys=True) + "\n", encoding="utf-8")
    os.replace(fresh, path)


def load(published, record):
    """The published file, or the board worked out from the record when there is none that can be read."""
    try:
        found = json.loads(Path(published).read_text(encoding="utf-8"))
        if found["read_at"] and isinstance(found["services"], dict):
            return found
    except (OSError, ValueError, KeyError, TypeError):
        pass
    rows = last_lines(Path(record))
    return board(rows, max((row["at"] for row in rows.values()), default=""))
