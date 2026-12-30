"""Writes every figure about the registrations into README.md and README.ms.md from the records, so that no figure is typed.

    uv run python skrip/readme.py           # writes the blocks between <!-- figures:NAME --> and <!-- /figures -->
    uv run python skrip/readme.py --check   # exit 1 when a file does not say what the records say

Run it after `python -m teras.inventori`, `python skrip/skor_nod.py` or `python skrip/kebolehpercayaan.py`.
The words are in config/readme.json; everything outside the blocks is written by hand.
"""
import datetime as dt
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

from teras import inventori, skor  # noqa: E402
from teras.tetapan import intents_of, services  # noqa: E402

WORDS = json.loads((ROOT / "config" / "readme.json").read_text(encoding="utf-8"))
CFG = inventori.settings()
JUDGE = json.loads((ROOT / "config" / "hakim.json").read_text(encoding="utf-8"))
ACTIVE = CFG["claimed"]
FILES = {"README.md": "en", "README.ms.md": "ms"}
BLOCK = re.compile(r"(<!-- figures:(\w+) -->\n).*?(<!-- /figures -->)", re.S)


def records():
    """The inventory, with the reliability record and the limits of the server beside it."""
    def held(name):
        return json.loads((ROOT / name).read_text(encoding="utf-8"))
    server = yaml.safe_load((ROOT / "deploy" / "compose.yml").read_text(encoding="utf-8"))["services"]["gantang-api"]
    return held(CFG["file"]) | {"scores": held(CFG["score_file"]), "reliability": held(held("config/kebolehpercayaan.json")["record"]), "cpus": server["cpus"],
                                                 "blind": held(held("config/juri-buta.json")["record"]),
                                                 "watch": held("config/pantau-luar.json")}


def moment(text, language):
    at = dt.datetime.fromisoformat(text).astimezone(dt.UTC)
    return f"{at.day} {WORDS['months'][language][at.month - 1]} {at:%Y, %H:%M}"


def tested(row, language):
    """The node's own word about one pair, with the questions behind it."""
    return WORDS["tests"][language][row.get("kata_nod", row["ujian_nod"])].format(passed=row["lulus"], graded=row["dinilai"], asked=row["ditanya"])


def checked(record, language):
    judges = ", ".join(f"{WORDS['foundation'][language] if run['judge'] == 'foundation' else run['judge']} {run['passed']}/{run['total']}"
                       f"{WORDS['short'][language] if run['passed'] < JUDGE['pass_share'] * run['total'] else ''}" for run in record["judges"])
    return WORDS["check"][language].format(correct=record["golden_correct"], cases=record["golden_cases"], judges=judges)


def rows(found):
    """[(service, registration, its pairs)], the best mean of the node first and services without a score last.

    A registration that waits has no unit and gets its intents from the catalogue."""
    listed = [(one["nama"], one["id"], one["pasangan"]) for one in found["units"]]
    catalogue = {entry["name"]: entry for entry in services()}
    for name, said in found["waiting"].items():
        record = inventori.gate_record(name)
        listed.append((name, said.split()[0], [{"intent": intent, "ujian_nod": "waiting", "lulus": 0, "dinilai": 0, "ditanya": 0, "rekod_gerbang": record}
                                               for intent in intents_of(catalogue[name])]))

    def place(row):
        means = [found["purata"] for pair in row[2] if (found := skor.of(scores, row[0], pair["intent"]))]
        return (-sum(means) / len(means) if means else 1, row[0])
    scores = found["scores"]
    return sorted(listed, key=place)


def headline(found, language):
    return WORDS["headline"][language].format(services=found["counts"]["registered"])


def node(found, language):
    counts = found["counts"]
    tests = {name: counts["pairs_by_test"].get(name, 0) for name in ("approved", "inconclusive", "queued")}
    claimed = [(one["nama"], row) for one in found["units"] if one["keadaan"] in ACTIVE for row in one["pasangan"]]
    asked = sum(row["ditanya"] for _, row in claimed if row["ujian_nod"] == "inconclusive")
    said = WORDS["node"][language].format(read_at=moment(found["read_at"], language), asked=asked, **tests,
                                          **{name: counts[name] for name in ("registered", "active", "waiting", "refused")})
    refused = ", ".join(f"`{row['intent']}` (`{name}`)" for name, row in claimed if row["ujian_nod"] == "rejected")
    return said + (WORDS["node_refused"][language].format(intents=refused) if refused else "")


def scored(found, name, intent, language):
    held = skor.of(found["scores"], name, intent)
    return WORDS["score"][language].format(mean=skor.shown(held), epochs=held["bilangan"]) if held else WORDS["no_score"][language]


def scores(found, language):
    """What the column of scores means, with the pairs of active services counted."""
    held = [skor.of(found["scores"], one["nama"], row["intent"]) for one in found["units"] if one["keadaan"] in ACTIVE for row in one["pasangan"]]
    have = [one for one in held if one]
    good = sum(float(skor.shown(one)) >= CFG["score_middle"] for one in have)   # as the table prints it, so a reader counts the same
    return WORDS["scores"][language].format(read_at=moment(found["scores"]["read_at"], language), newest=found["scores"]["newest"], pairs=len(held), scored=len(have),
                                            middle=CFG["score_middle"], good=good, low=len(have) - good, first=min(one["epoch_pertama"] for one in have),
                                            last=max(one["epoch_terakhir"] for one in have))


def table(found, language):
    said = json.loads((ROOT / "mesej" / f"{language}.json").read_text(encoding="utf-8"))["services"]
    lines = [WORDS["table"][language], "|---|---|---|---|---|---|"]
    for name, number, pairs in rows(found):
        lines.append(f"| **`{name}`**<br>{said[name]['does']} | {'<br>'.join(f'`{row['intent']}`' for row in pairs)} "
                     f"| [{number}]({found['node']}/api/miners/{number}/validation) | {'<br>'.join(tested(row, language) for row in pairs)} "
                     f"| {'<br>'.join(scored(found, name, row['intent'], language) for row in pairs)} "
                     f"| {checked(pairs[0]['rekod_gerbang'], language)} |")
    return "\n".join(lines)


def checks(found, language):
    held = [pairs[0]["rekod_gerbang"] for _, _, pairs in rows(found)]
    ran = sorted(one["checked_at"] for one in held)
    return WORDS["checks"][language].format(services=len(held), first=moment(ran[0], language), last=moment(ran[-1], language),
                                            cases=sum(one["golden_cases"] for one in held), correct=sum(one["golden_correct"] for one in held),
                                            adapter_only=sum(all(run["judge"] != "foundation" for run in one["judges"]) for one in held))


def reliability(found, language):
    """What the monitor saw and the one measurement with many requests at once."""
    words, seen, watch = WORDS["reliability"][language], found["reliability"], found["watch"]
    load = seen["kapasiti"]
    each = ", ".join(f"`{one['nama']}` {one['p95_s']:.2f} s" for one in load["servis"])
    figures = {**seen, "first": moment(seen["dari"], language), "last": moment(seen["hingga"], language), "share": f"{seen['peratus']:g}", "p95": f"{seen['p95_s']:.2f}",
               "addresses": len(watch["paths"]), "slow": watch["slow_s"], "cpus": found["cpus"], "measured": moment(load["pada"], language), "at_once": load["serentak"],
               "asked": load["permintaan"], "wrong": load["ralat"], "services": len(load["servis"]), "each": each,
               "slowest": f"{max(one['maks_s'] for one in load['servis']):.2f}"}
    parts = ["server", "monitor", *(["blind"] if seen["tanpa_bacaan"] else []), "capacity"]
    return "\n\n".join(words[part].format(**figures) for part in parts)


def blind(found, language):
    """What separate review sessions found, round by round, and which services are not claimed for it."""
    words, held = WORDS["blind"][language], found["blind"]
    first, *later = held["rounds"]
    figures = {"each": held["services"][0]["of"], "needed": held["needed"]}
    parts = [words["first"].format(**figures, **first, day=moment(first["from"], language), below=sum(one["rounds"][0]["right"] < held["needed"] for one in held["services"]))]
    if later:
        parts.append(", ".join(words["later"].format(**one) for one in later) + ".")
    if len(held["rounds"]) >= (since := held.get("titles_seen_from_round", 99)):
        parts.append(words["seen"].format(from_round=since))
    names = ", ".join(f"`{name}`" for name in held["not_claimed"])
    parts.append(words["end"].format(**figures, passed=held["services_passed"], all=len(held["services"])) + (words["left"].format(names=names) if names else ""))
    return " ".join(parts)


BLOCKS = {"headline": headline, "node": node, "scores": scores, "table": table, "checks": checks, "blind": blind, "reliability": reliability}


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
