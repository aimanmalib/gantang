"""The blind check in one record: what separate review sessions asked each service, what it said, and how that was judged.

    uv run python skrip/juri_buta.py <folder of round 1> [<folder of round 2> …]   # writes rekod/juri-buta.json

A session saw only the name, the intents and the public description of a service. It wrote five questions, these were frozen, and each was
asked once at the public address. A folder holds q/ (questions), a/ (replies, with the SHA-256 of the frozen questions) and j/ (judgements).
A service is held to the newest round it was in. Below the limit in config/juri-buta.json it is named in `not_claimed`.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from teras.inventori import put  # noqa: E402

CONFIG = ROOT / "config" / "juri-buta.json"
SIGNED = re.compile(r"\beyJ[\w-]{10,}\.[\w-]+\.[\w-]*")   # a signed token (JWT) written for a test


class Unfit(Exception):
    """A round that cannot be used as it stands."""


def shown(value):
    """The text as it was asked, with a signed token told by its length and the start of its SHA-256: scanners for keys take every such token for a real one."""
    if isinstance(value, list):
        return [shown(part) for part in value]
    if not isinstance(value, str):
        return value
    return SIGNED.sub(lambda m: f"[signed token, {len(m.group())} characters, SHA-256 {hashlib.sha256(m.group().encode()).hexdigest()[:12]}]", value)


def service(folder, name, cfg):
    """The questions of one service in one round, side by side with reply and judgement."""
    raw = (folder / "q" / f"{name}.json").read_bytes()
    questions, asked, judged = json.loads(raw), json.loads((folder / "a" / f"{name}.json").read_text()), json.loads((folder / "j" / f"{name}.json").read_text())
    if hashlib.sha256(raw).hexdigest() != asked["questions_sha256"]:
        raise Unfit(f"{name}: the questions were changed after they were asked")
    numbers = [[row["n"] for row in rows] for rows in (questions, asked["rows"], judged)]
    if numbers != [list(range(1, cfg["questions"] + 1))] * 3:
        raise Unfit(f"{name}: not {cfg['questions']} questions, each with a reply and a judgement")
    if strange := {row["result"] for row in judged} - set(cfg["results"]):
        raise Unfit(f"{name}: unknown result {', '.join(sorted(strange))}")
    rows = []
    for question, reply, held in zip(questions, asked["rows"], judged, strict=True):
        said = reply["reply"] or {}
        rows.append({key: shown(value) for key, value in {
                     "question": question["question"], "params": [list(pair) for pair in question["params"].items()], "expected": question["expect"],
                     "asked_at": reply["asked_at"], "answer": said.get("answer") or reply["error"], "confidence": said.get("confidence"), "version": said.get("version"),
                     "reference": held["reference"], "reference_source": held["reference_source"], "result": held["result"], "note": held["note"]}.items()})
    return {"right": sum(row["result"] == "right" for row in rows), "questions_sha256": asked["questions_sha256"], "rows": rows}


def rounds(folders, cfg):
    return [{name: service(folder, name, cfg) for name in sorted(path.stem for path in (folder / "a").glob("*.json"))} for folder in folders]


def summed(held):
    rows = [row for one in held.values() for row in one["rows"]]
    times = sorted(row["asked_at"] for row in rows)
    return {"services": len(held), "questions": len(rows), "right": sum(row["result"] == "right" for row in rows), "from": times[0], "to": times[-1]}


def build(folders, cfg):
    held = rounds(folders, cfg)
    last = {name: number for number, found in enumerate(held, 1) for name in found}
    services = [{"service": name, "held_to_round": last[name], "right": held[last[name] - 1][name]["right"], "of": cfg["questions"],
                 "claimed": held[last[name] - 1][name]["right"] >= cfg["needed"],
                 "rounds": [{"round": number, **found[name]} for number, found in enumerate(held, 1) if name in found]} for name in sorted(last)]
    return {"method": cfg["method"], "needed": cfg["needed"], "titles_seen_from_round": cfg["titles_seen_from_round"],
            "rounds": [{"round": number, **summed(found)} for number, found in enumerate(held, 1)],
            "services_passed": sum(one["claimed"] for one in services), "not_claimed": [one["service"] for one in services if not one["claimed"]], "services": services}


def main(argv):
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    try:
        found = build([Path(folder) for folder in argv], cfg)
    except Unfit as error:
        print(f"refused: {error}", file=sys.stderr)
        return 1
    put(ROOT / cfg["record"], json.dumps(found, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps({key: found[key] for key in ("rounds", "services_passed", "not_claimed")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
