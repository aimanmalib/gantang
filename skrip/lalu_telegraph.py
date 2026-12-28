"""Writes rekod/telegraph.json: the requests this team made through the Telegraph MCP server that the page shows.

    python3 skrip/lalu_telegraph.py <file with the full records>

config/laman.yaml (`through`) names the requests. Of an answer the opening sentence is kept, word for word. Services of other teams are not named.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from teras.tetapan import page  # noqa: E402

OWN = "gantang-"


def opening(answer):
    """Up to the first full stop that is followed by a capital letter or by the data of the reply."""
    return re.split(r"(?<=\.)\s+(?=[A-Z{])", answer.strip(), maxsplit=1)[0]


def shorten(records, wanted):
    held = {record["id"]: record for record in records}
    rows = []
    for name in wanted:
        record = held[name]
        miner = record["input"].get("miner", "")
        rows.append({"id": name, "at": record["date_utc"], "own_service": miner.removeprefix(OWN) if miner.startswith(OWN) else None,
                     "question": record["input"]["question"], "answer": opening(record["result"]), "usd": record["cost"]["usd"],
                     "receipt": record["cost"]["receipt"]})
    return {"made": len(records), "requests": sorted(rows, key=lambda row: row["at"], reverse=True)}


if __name__ == "__main__":
    cfg = page()["through"]
    found = shorten(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), cfg["shown"])
    (ROOT / cfg["record"]).write_text(json.dumps(found, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(found['requests'])} of {found['made']} requests written")
