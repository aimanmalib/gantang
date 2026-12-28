"""The inventory: every registration of our wallet with the network's own words about it, read fresh from the node.

    uv run python -m teras.inventori            # read the node, write rekod/inventori.json and the draft marker
    uv run python -m teras.inventori --final    # the same with the final marker; refused before the hour in config/inventori.yaml

An active registration is claimed, whatever the node says about its test: approved, inconclusive or queued is written beside each
intent. A test that is under way counts as queued, with the node's own word beside it in `kata_nod`. A word that config/inventori.yaml
does not name stops the run, because the readers of the file know four states.
A service that the blind check left below its limit (`not_claimed` in rekod/juri-buta.json, decision D76) is active and not claimed.
A refused registration is listed and not claimed, and a refused intent of an active service is left out of `intent`.
The active registrations of our record have to be the ones the node lists for the wallet; otherwise nothing is written.
"""
import argparse
import datetime as dt
import json
import os
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import yaml

from teras.daftar import Records
from teras.tetapan import ROOT, limits, registration, services


class Refused(Exception):
    """No inventory is written."""


def settings():
    return yaml.safe_load((ROOT / "config" / "inventori.yaml").read_text(encoding="utf-8"))


def reader(cfg, client=None, sleep=time.sleep):
    """get(path) -> JSON, patient with a busy node."""
    client = client or httpx.Client(base_url=registration()["node"], headers={"User-Agent": limits()["user_agent"]}, timeout=cfg["timeout_s"])

    def get(path):
        for tried in range(1, cfg["tries"] + 1):
            try:
                reply = client.get(path)
                if reply.status_code == 200:
                    return reply.json()
                problem = f"HTTP {reply.status_code}"
            except (httpx.HTTPError, ValueError) as error:
                problem = type(error).__name__
            if tried < cfg["tries"]:
                sleep(cfg["pause_s"] * tried)
        raise Refused(f"{path} was not read ({problem})")
    return get


def gate_record(name):
    """The latest run of our own check. It is repeated after a change, so it is often later than the registration. It covers the service, not one intent."""
    file = f"rekod/gerbang/{name}.json"
    if not (ROOT / file).is_file():
        return None
    held = json.loads((ROOT / file).read_text(encoding="utf-8"))
    return {"fail": file, "checked_at": held["checked_at"], "golden_cases": held["golden"]["cases"], "golden_correct": held["golden"]["correct"],
            "judges": [{"judge": run["judge"], "passed": run["passed"], "total": run["cases"]} for run in held["judge"]["runs"]]}


def newest_scores(rows):
    """{intent: its row of the latest epoch}."""
    found = {}
    for row in rows or []:
        if row["epoch_id"] > found.get(row["intent_id"], {"epoch_id": -1})["epoch_id"]:
            found[row["intent_id"]] = row
    return found


def test_state(name, intent, word, cfg):
    """{the state of the test, and the node's own word where it is another one}."""
    state = cfg["undecided"].get(word, word)
    if state not in cfg["tests"]:
        raise Refused(f"the node says {word!r} about the test of {intent} for {name}, a word config/inventori.yaml does not name")
    return {"ujian_nod": state} | ({"kata_nod": word} if word != state else {})


def pair(intent, tested, state, scored, record):
    score = scored and {"epoch": scored["epoch_id"], "skor": scored["score"], "masa": scored["scored_at"]}
    if scored and scored.get("failure_reason"):
        score["gagal"] = scored["failure_reason"]
    return {"intent": intent, **state, "lulus": tested.get("passed", 0), "dinilai": tested.get("graded", 0),
            "ditanya": tested.get("asked", 0), "skor_epoch": score or None, "rekod_gerbang": record}


def unit(name, miner, scores, cfg, why):
    tested, scored = {row["intent_id"]: row for row in miner.get("validation") or []}, newest_scores(scores)
    record, state = gate_record(name), miner["activation_status"]
    intents = list(dict.fromkeys([*miner["supported_intents"], *tested]))
    pairs = [pair(intent, held, test_state(name, intent, held.get("state", "none"), cfg), scored.get(intent), record)
             for intent, held in ((intent, tested.get(intent, {})) for intent in intents)]
    short = state in cfg["claimed"] and name in cfg.get("short", ())
    return {"id": str(miner["registration_id"]), "nama": name, "keadaan": state, "dituntut": state in cfg["claimed"] and not short,
            **({"sebab_tidak_dituntut": cfg["short_why"]} if short else {}),
            "intent": [row["intent"] for row in pairs if state not in cfg["claimed"] or row["ujian_nod"] != cfg["refused"]],
            "why_distinct": why, "access_url": f"{registration()['public_base']}/m/{name}", "pasangan": pairs}


def reasons(cfg):
    """{service: what it does, how, and from which sources}, from the texts the catalogue already uses."""
    said = json.loads((ROOT / "mesej" / "en.json").read_text(encoding="utf-8"))["services"]
    return {entry["name"]: cfg["why"].format(does=said[entry["name"]]["does"], compute=entry["compute"].rstrip("."), sources=entry["sources"].rstrip("."))
            for entry in services()}


def counts(units, waiting, cfg):
    active = [one for one in units if one["keadaan"] in cfg["claimed"]]
    claimed = [row for one in active if one["dituntut"] for row in one["pasangan"]]
    tests = Counter(row["ujian_nod"] for one in active for row in one["pasangan"])   # what the node says about every active service, claimed or not
    return {"registered": len(units) + len(waiting), "active": len(active), "claimed": sum(one["dituntut"] for one in active), "waiting": len(waiting),
            "refused": sum(one["keadaan"] == cfg["refused"] for one in units), "claimed_pairs": sum(row["ujian_nod"] != cfg["refused"] for row in claimed),
            "pairs_by_test": dict(sorted(tests.items()))}


def build(registered, get, cfg, read_at):
    """The whole inventory. `registered` = {service: registration id} from our own record."""
    def one(item):
        name, number = item
        miner = get(cfg["miner"].format(id=number))
        return name, miner["miner"], get(cfg["scores"].format(slug=miner["miner"]["slug"]))["scores"]

    wallet = cfg["wallet"]
    with ThreadPoolExecutor(cfg["readers"]) as pool:
        listing = pool.submit(get, cfg["list"])
        read = sorted(pool.map(one, registered.items()), key=lambda row: row[0])
    if strangers := [name for name, miner, _ in read if miner["miner_address"].lower() != wallet.lower()]:
        raise Refused(f"another wallet holds the registration of {', '.join(strangers)}")
    why = reasons(cfg)
    units = [unit(name, miner, scores, cfg, why[name]) for name, miner, scores in read if miner["activation_status"] in cfg["listed"]]
    waiting = {name: f"{miner['registration_id']} {miner['activation_status']}" for name, miner, _ in read if miner["activation_status"] not in cfg["listed"]}
    on_list = {str(row["id"]) for row in listing.result() if row["wallet_address"].lower() == wallet.lower() and row["activation_status"] in cfg["claimed"]}
    ours = {one["id"] for one in units if one["keadaan"] in cfg["claimed"]}
    if on_list != ours:
        raise Refused(f"the node lists {len(on_list)} active registrations and our record {len(ours)}; different: {', '.join(sorted(on_list ^ ours))}")
    return {"read_at": read_at, "node": registration()["node"], "wallet": wallet, "active_on_node_list": len(on_list),
            "counts": counts(units, waiting, cfg), "waiting": waiting, "units": units}


def put(path, text):
    """Replace a file in one step."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    fresh.write_text(text, encoding="utf-8")
    os.replace(fresh, path)


def write(found, cfg, root, final=False):
    """The file first, the marker after it: who sees the marker finds the file."""
    put(root / cfg["file"], json.dumps(found, indent=1, ensure_ascii=False) + "\n")
    put(root / cfg["markers"]["final" if final else "draft"], json.dumps({"read_at": found["read_at"], **found["counts"]}) + "\n")


def too_early(cfg, now):
    return now < dt.datetime.fromisoformat(cfg["final_from"])


def main(argv=None):
    parser = argparse.ArgumentParser(description="Write the inventory of our registrations from a fresh reading of the node.")
    parser.add_argument("--final", action="store_true", help="write the final marker instead of the draft one")
    args = parser.parse_args(argv)
    cfg, now = settings(), dt.datetime.now(dt.UTC)
    if args.final and too_early(cfg, now):
        print(f"refused: the inventory is final from {cfg['final_from']}", file=sys.stderr)
        return 1
    cfg["short"] = json.loads((ROOT / cfg["short_from"]).read_text(encoding="utf-8"))["not_claimed"]
    registered = Records(ROOT / registration()["records"]).registered()
    try:
        found = build(registered, reader(cfg), cfg, now.isoformat(timespec="seconds"))
    except Refused as error:
        print(f"refused: {error}", file=sys.stderr)
        return 1
    write(found, cfg, ROOT, args.final)
    print(f"active: {found['active_on_node_list']} on the node's list, {found['counts']['active']} in {cfg['file']}")
    print(json.dumps({"read_at": found["read_at"], **found["counts"], "waiting_names": found["waiting"]}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
