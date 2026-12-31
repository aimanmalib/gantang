"""Weaknesses of web applications that a question describes in words (config/lemah-web.yaml)."""
import re
from functools import cache

import yaml

from teras.tetapan import ROOT

LONGEST = 1500


@cache
def table():
    return yaml.safe_load((ROOT / "config" / "lemah-web.yaml").read_text(encoding="utf-8"))


def read(text):
    """{name, cwe, severity, text} of the weakness the text describes; the one with the most groups of words first. None when nothing fits."""
    text = text[:LONGEST]
    held = [row for row in table() if all(re.search(words, text, re.I) for words in row["words"]) and not any(re.search(words, text, re.I) for words in row["not"])]
    if not held:
        return None
    row = max(held, key=lambda one: len(one["words"]))
    return {key: row[key] for key in ("name", "cwe", "severity")} | {
        "text": f"{row['severity'].capitalize()} severity: {row['name']} ({row['cwe']}). {row['why'][0].upper()}{row['why'][1:]}. Fix: {row['fix']}."}
