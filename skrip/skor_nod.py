"""Reads the node's epoch scores again, without a new inventory.

    uv run python skrip/skor_nod.py     # writes rekod/skor-nod.json and `skor_epoch` of rekod/inventori.json; then run skrip/readme.py

`python -m teras.inventori` does the same as a part of its work. States, tests and the time of the inventory are not touched here.
"""
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from teras import inventori, skor  # noqa: E402
from teras.daftar import Records  # noqa: E402
from teras.tetapan import registration  # noqa: E402


def refresh(registered, get, cfg, root, now):
    held = skor.record(inventori.read_node(registered, get, cfg), cfg, registration()["node"], now)
    inventory = skor.join(json.loads((root / cfg["file"]).read_text(encoding="utf-8")), held)
    inventori.put(root / cfg["score_file"], inventori.as_text(held))
    inventori.put(root / cfg["file"], inventori.as_text(inventory))
    return held


def main():
    cfg, now = inventori.settings(), dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    try:
        held = refresh(Records(ROOT / registration()["records"]).registered(), inventori.reader(cfg), cfg, ROOT, now)
    except inventori.Refused as error:
        print(f"refused: {error}", file=sys.stderr)
        return 1
    pairs = [found for held_pairs in held["services"].values() for found in held_pairs.values()]
    print(f"{held['read_at']}: {sum(found is not None for found in pairs)} of {len(pairs)} pairs have a score")
    return 0


if __name__ == "__main__":
    sys.exit(main())
