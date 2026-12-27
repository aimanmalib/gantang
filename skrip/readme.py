"""Writes every figure about the registrations into README.md and README.ms.md from the records, so that no figure is typed.

    uv run python skrip/readme.py           # writes the blocks between <!-- figures:NAME --> and <!-- /figures -->
    uv run python skrip/readme.py --check   # exit 1 when a file does not say what the records say

Run it after `python -m teras.inventori`. The words are in config/readme.json; everything outside the blocks is written by hand.
"""
import datetime as dt
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from teras import inventori  # noqa: E402
from teras.tetapan import intents_of, services  # noqa: E402

WORDS = json.loads((ROOT / "config" / "readme.json").read_text(encoding="utf-8"))
FILES = {"README.md": "en", "README.ms.md": "ms"}
BLOCK = re.compile(r"(<!-- figures:(\w+) -->\n).*?(<!-- /figures -->)", re.S)


def records():
    return json.loads((ROOT / inventori.settings()["file"]).read_text(encoding="utf-8"))


def moment(text, language):
    at = dt.datetime.fromisoformat(text).astimezone(dt.UTC)
    return f"{at.day} {WORDS['months'][language][at.month - 1]} {at:%Y, %H:%M}"


def tested(row, language):
    """The node's own word about one pair, with the questions behind it."""
    return WORDS["tests"][language][row["ujian_nod"]].format(passed=row["lulus"], graded=row["dinilai"], asked=row["ditanya"])


def checked(record, language):
    judges = ", ".join(f"{WORDS['foundation'][language] if run['judge'] == 'foundation' else run['judge']} {run['passed']}/{run['total']}" for run in record["judges"])
    return WORDS["check"][language].format(correct=record["golden_correct"], cases=record["golden_cases"], judges=judges)


def rows(found):
    """[(service, registration, its pairs)] by name; a registration that waits has no unit and gets its intents from the catalogue."""
    listed = [(one["nama"], one["id"], one["pasangan"]) for one in found["units"]]
    catalogue = {entry["name"]: entry for entry in services()}
    for name, said in found["waiting"].items():
        record = inventori.gate_record(name)
        listed.append((name, said.split()[0], [{"intent": intent, "ujian_nod": "waiting", "lulus": 0, "dinilai": 0, "ditanya": 0, "rekod_gerbang": record}
                                               for intent in intents_of(catalogue[name])]))
    return sorted(listed)


def headline(found, language):
    return WORDS["headline"][language].format(services=found["counts"]["registered"])


def node(found, language):
    counts = found["counts"]
    tests = {name: counts["pairs_by_test"].get(name, 0) for name in ("approved", "inconclusive", "queued")}
    asked = sum(row["ditanya"] for one in found["units"] if one["dituntut"] for row in one["pasangan"] if row["ujian_nod"] == "inconclusive")
    return WORDS["node"][language].format(read_at=moment(found["read_at"], language), asked=asked, **tests,
                                          **{name: counts[name] for name in ("registered", "active", "waiting", "refused")})


def table(found, language):
    said = json.loads((ROOT / "mesej" / f"{language}.json").read_text(encoding="utf-8"))["services"]
    lines = [WORDS["table"][language], "|---|---|---|---|---|"]
    for name, number, pairs in rows(found):
        lines.append(f"| **`{name}`**<br>{said[name]['does']} | {'<br>'.join(f'`{row['intent']}`' for row in pairs)} "
                     f"| [{number}]({found['node']}/api/miners/{number}/validation) | {'<br>'.join(tested(row, language) for row in pairs)} "
                     f"| {checked(pairs[0]['rekod_gerbang'], language)} |")
    return "\n".join(lines)


def checks(found, language):
    held = [pairs[0]["rekod_gerbang"] for _, _, pairs in rows(found)]
    ran = sorted(one["checked_at"] for one in held)
    return WORDS["checks"][language].format(services=len(held), first=moment(ran[0], language), last=moment(ran[-1], language),
                                            cases=sum(one["golden_cases"] for one in held), correct=sum(one["golden_correct"] for one in held),
                                            adapter_only=sum(all(run["judge"] != "foundation" for run in one["judges"]) for one in held))


BLOCKS = {"headline": headline, "node": node, "table": table, "checks": checks}


def filled(text, found, language):
    return BLOCK.sub(lambda m: f"{m[1]}{BLOCKS[m[2]](found, language)}\n{m[3]}", text)


def main(argv):
    found, stale = records(), []
    for name, language in FILES.items():
        now = (ROOT / name).read_text(encoding="utf-8")
        new = filled(now, found, language)
        if new != now:
            stale.append(name)
            if argv != ["--check"]:
                inventori.put(ROOT / name, new)
    print("not what the records say:" if argv == ["--check"] and stale else "written:", ", ".join(stale) or "nothing, every figure is right")
    return int(argv == ["--check"] and bool(stale))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
