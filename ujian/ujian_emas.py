"""Shared by the tests: the golden cases of one service."""
import json
from pathlib import Path


def cases(name):
    return json.loads((Path(__file__).resolve().parent / "emas" / f"{name}.json").read_text(encoding="utf-8"))
