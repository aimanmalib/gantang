"""What the local judge reads, and what its scores mean.

    uv run python -m ukur.helaian write <sheet.json> <name>...      our answers from the recordings, next to a good and a bad answer
    uv run python -m ukur.helaian read <sheet.json> <scores.json>   the verdict per service; exit 1 when one fails
    uv run python -m ukur.helaian keep <sheet.json> <scores.json>   the same, and the scores go into today's record in rekod/hakim/

`ukur/hakim/<name>.json` holds, for ten golden cases of a service, the reference answer, a right answer in other words and an answer that is
nearly right. The node passes an answer that scores at least halfway from the bad one to the good one, and so does `read`.
"""
import argparse
import asyncio
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

import httpx

from teras.tetapan import ROOT, limits

FOLDER = Path(__file__).resolve().parent / "hakim"


def config():
    return json.loads((ROOT / "config" / "hakim.json").read_text(encoding="utf-8"))


def active_adapter(intent, cfg):
    """The adapter the node uses for this intent, or None when it scores with the foundation or a fixed comparison."""
    reply = httpx.get(cfg["node"] + cfg["intent_path"] + intent, headers={"User-Agent": limits()["user_agent"]}, timeout=20)
    reply.raise_for_status()
    evaluation = reply.json().get("evaluation") or {}
    adapter = evaluation.get("adapter")
    if evaluation.get("kind") != "judgment" or not adapter:
        return None
    return {key: adapter[key] for key in ("registration_id", "hash", "url")}


def rows(name):
    """The judged cases of one service with our own answer, computed from the recorded sources."""
    from app import run
    from teras import katalog
    from teras.katalog import Ask
    from ukur.rakaman import Replay

    golden = {case["id"]: case for case in json.loads((ROOT / "ujian" / "emas" / f"{name}.json").read_text(encoding="utf-8"))}
    service, out = katalog.live()[name], []
    for row in json.loads((FOLDER / f"{name}.json").read_text(encoding="utf-8")):
        params = golden[row["case"]]["params"]
        body = asyncio.run(run(service, params, Replay(name)))
        question = Ask(params.get("question", ""), {key: value for key, value in params.items() if key != "question"}).text()
        out.append({**row, "question": question, "ours": body["answer"]})
    return out


def verdict(held, cfg):
    """Per case: did the judge tell good from bad, and is our answer at least halfway to the good one?"""
    count = len(held["rows"])
    apart = [row["good"] > row["bad"] for row in held["rows"]]
    passed = [row["ours"] >= (row["good"] + row["bad"]) / 2 for row in held["rows"]]
    return {"judge": held["judge"], "cases": count, "good_above_bad": sum(apart), "passed": sum(passed),
            "failed_cases": [row["case"] for row, fine in zip(held["rows"], passed, strict=True) if not fine],
            "judge_wrong_on": [row["case"] for row, fine in zip(held["rows"], apart, strict=True) if not fine],
            "seconds_per_text": held["seconds_per_text"], "ok": count >= cfg["cases_min"] and sum(passed) >= cfg["pass_share"] * count}


def answers_sha256(answers):
    """Ties a judge record to the exact answers it scored."""
    return hashlib.sha256(json.dumps(answers, ensure_ascii=False).encode()).hexdigest()


def keep(sheet, scores, folder, cfg, today=None):
    """Add the runs to the record of the day. A second run of the same service and judge replaces the first."""
    found, data = read(sheet, scores, cfg), json.loads(scores.read_text(encoding="utf-8"))
    ours = {name: answers_sha256([row["ours"] for row in held["rows"]]) for name, held in json.loads(sheet.read_text(encoding="utf-8"))["services"].items()}
    path = folder / f"{today or dt.datetime.now(dt.UTC):%Y-%m-%d}.json"
    record = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"date": path.stem, "rule": cfg["rule"], "runs": []}
    for name, held in data["services"].items():
        one = {"service": name, "judge": held["judge"], "adapter_hash": held["adapter_hash"], "answers_sha256": ours[name], "load_s": data["load_s"],
               "seconds_per_text": held["seconds_per_text"], "cases": found[name]["cases"], "passed": found[name]["passed"],
               "good_above_bad": found[name]["good_above_bad"], "rows": held["rows"]}
        record["runs"] = [old for old in record["runs"] if (old["service"], old["judge"]) != (name, held["judge"])] + [one]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return found


def write(path, names, cfg):
    from teras.yaml_jana import entry
    sheet = {"services": {name: {"adapter": active_adapter(entry(name)["register"], cfg), "rows": rows(name)} for name in names}}
    path.write_text(json.dumps(sheet, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def read(sheet, scores, cfg):
    data = json.loads(scores.read_text(encoding="utf-8"))
    if data["sheet_sha256"] != hashlib.sha256(sheet.read_bytes()).hexdigest():
        raise ValueError("the scores belong to another sheet")
    return {name: verdict(held, cfg) for name, held in data["services"].items()}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Prepare the local judge's sheet, or read its scores.")
    parser.add_argument("action", choices=["write", "read", "keep"])
    parser.add_argument("sheet", type=Path)
    parser.add_argument("rest", nargs="+")
    args = parser.parse_args(argv)
    if args.action == "write":
        write(args.sheet, args.rest, config())
        return 0
    scores = Path(args.rest[0])
    found = keep(args.sheet, scores, ROOT / "rekod" / "hakim", config()) if args.action == "keep" else read(args.sheet, scores, config())
    for name, one in found.items():
        print(name, json.dumps(one))
    return 0 if all(one["ok"] for one in found.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
