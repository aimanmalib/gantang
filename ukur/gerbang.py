"""The gate before registration. Runs on the host, after the release that holds the service.

    uv run python -m ukur.gerbang <name>... --address 0x… [--queue]

Checks every service against docs/SERVICE-CONTRACT.md and writes `rekod/gerbang/<name>.json` for each one that passes. With `--queue`
the names that passed are added to `state/sedia-daftar.json`, and the next round of `teras/kitar.py` registers them. A service that
fails gets no record (an older one is removed), is not queued, and is named with its reasons; exit status 1.
"""
import argparse
import asyncio
import datetime as dt
import json
import math
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from urllib.parse import urlsplit

import httpx
import yaml

from app import run
from teras import balasan, katalog, semak_pisah, yaml_jana
from teras.daftar import FAILURES, download, published, reason
from teras.kitar import queued
from teras.semak_pisah import leaf_problems
from teras.tetapan import ROOT, intent_sets, intent_specs, intents_of, limits, registration, sources
from ukur import helaian, rujukan
from ukur.rakaman import Replay


class Failed(Exception):
    """One check did not pass."""


def settings():
    return yaml.safe_load((ROOT / "config" / "gerbang.yaml").read_text(encoding="utf-8"))


def cases(name):
    return json.loads((ROOT / "ujian" / "emas" / f"{name}.json").read_text(encoding="utf-8"))


def alike(got, wanted):
    """Whether a field holds the expected figure. Of a record every key named must hold; of a list of records the first one is meant."""
    if isinstance(wanted, dict):
        got = got[0] if isinstance(got, list) and got else got
        return isinstance(got, dict) and all(alike(got.get(key), value) for key, value in wanted.items())
    if isinstance(wanted, bool) or wanted is None:
        return got is wanted
    if isinstance(wanted, str | list):   # an enum or a list of names: exactly the same
        return got == wanted
    return isinstance(got, int | float) and not isinstance(got, bool) and math.isclose(got, wanted, rel_tol=1e-6, abs_tol=1e-6)


def wrong(case, body):
    """What a reply to a golden case gets wrong; empty = right."""
    found = balasan.problems(body)
    if found or "verdict" in case:
        return found or ([] if body.get("verdict") == case["verdict"] else [f"verdict {body.get('verdict')} is not {case['verdict']}"])
    for field, wanted in case["expected"].items():
        got = len(body["records"]) if field == "count" else body.get(field)
        if not alike(got, wanted):
            found.append(f"{field}: {got} is not {wanted}")
    if "matches" in case and body.get("matches") is not case["matches"]:
        found.append("matches")
    return found


class Watching(Replay):
    """A recording that remembers which configured sources were asked."""

    def __init__(self, name):
        super().__init__(name)
        self.asked = set()

    async def fetch(self, source, *args, **more):
        self.asked.add(source)
        return await super().fetch(source, *args, **more)


def golden(name, conf):
    """({cases, edge, correct}, configured sources the service asked)."""
    held, used, bad = cases(name), set(), {}
    for case in held:
        client = Watching(name)
        problems = wrong(case, asyncio.run(run(katalog.live()[name], case["params"], client)))
        used |= client.asked
        if problems:
            bad[case["id"]] = problems
    edge = sum(bool(case.get("edge")) for case in held)
    if bad:
        raise Failed(f"golden cases: {bad}")
    if len(held) < conf["golden"]["cases_min"] or edge < conf["golden"]["edge_min"]:
        raise Failed(f"{len(held)} golden cases with {edge} edge cases")
    return {"cases": len(held), "edge": edge, "correct": len(held)}, sorted(used)


def judged(name, records, ours, keep_short=False):
    """The runs of the newest judge record that names the service. They count only for the answers it gives now. `keep_short` returns a run below the mark too,
    with `short`: a service that is registered already keeps an honest record instead of none."""
    for path in sorted(records.glob("*.json"), reverse=True):
        runs = [one for one in json.loads(path.read_text(encoding="utf-8"))["runs"] if one["service"] == name]
        if not runs:
            continue
        found = []
        for one in runs:
            if one.get("answers_sha256") != helaian.answers_sha256(ours):
                raise Failed(f"{path.name} judged other answers than the service gives now; run the judge again")
            result = helaian.verdict(one, helaian.config())
            if not result["ok"] and not keep_short:
                raise Failed(f"{one['judge']} passes {result['passed']} of {result['cases']} cases")
            found.append({"judge": result["judge"], "cases": result["cases"], "passed": result["passed"]} | ({} if result["ok"] else {"short": True}))
        return {"record": path.name, "runs": found}
    raise Failed("the local judge has not scored it")


def documented(used, text):
    """Every source the service asks, and every address that source may be read from, is in the source document."""
    hosts = {urlsplit(url).hostname for key in used for url in [sources()[key]["url"], *sources()[key].get("fallback", [])]}
    gone = [key for key in used if f"`{key}`" not in text] + [host for host in sorted(hosts) if not re.search(rf"(?<![\w.-]){re.escape(host)}(?![\w.-])", text)]
    if gone:
        raise Failed(f"not in the source document: {', '.join(gone)}")
    return used


def close(got, wanted, evaluator):
    """The comparison of the network: 1 = absolute, 2 = relative, 3 = the same truth value."""
    if evaluator["code"] == 3:
        return got is wanted
    if isinstance(got, bool) or not isinstance(got, int | float):
        return False
    if evaluator["code"] == 1:
        return abs(got - wanted) <= evaluator["tolerance_bps"] / evaluator["scale"]
    return abs(got - wanted) <= abs(wanted) * evaluator["tolerance_bps"] / 10_000


def scored_fields(intents, ask, conf):
    """For intents the network scores on a field: every key it asks about, at the public address, against another publisher."""
    found = []
    for intent in intents:
        spec = intent_specs()[intent]
        evaluator = spec["penilai"]
        if not evaluator:
            continue
        if intent not in rujukan.REFERENCES:
            raise Failed(f"{intent} is scored on a field and ukur/rujukan.py has no reference for it")
        field = next(item["name"] for item in spec["medan"] if item.get("scored"))
        wanted = rujukan.REFERENCES[intent](conf["reference"])
        required = [param["name"] for param in spec["param"] if param.get("required")]
        for key in evaluator["question_keys"]:
            ways = [{"question": evaluator["question_template"].replace("{key}", key)}] + ([{required[0]: key}] if len(required) == 1 else [])
            for params in ways:
                got = ask(params).get(field)
                if not close(got, wanted[key], evaluator):
                    raise Failed(f"{intent} {params}: {field} {got}, the reference says {wanted[key]}")
                expected = wanted[key] if isinstance(wanted[key], bool) else round(wanted[key], 6)
                found.append({"intent": intent, "asked": params, "field": field, "got": got, "reference": expected})
    return found


def asker(name):
    """ask(params) -> reply of the service at the public address."""
    base = f"{registration()['public_base']}/m/{name}"
    client = httpx.Client(headers={"User-Agent": limits()["user_agent"]}, timeout=limits()["request_timeout_s"] + 5)

    def ask(params):
        reply = client.get(base, params=params)
        if reply.status_code != 200:
            raise Failed(f"HTTP {reply.status_code} from {base}")
        return reply.json()

    return ask


def guarded(name, ask, conf):
    """The SSRF tests pass and the public address refuses an inside address. None for a service that connects to no such host."""
    if name not in conf["guarded"]:
        return None
    verdict = ask(conf["guarded"][name]).get("verdict")
    if verdict != "refused":
        raise Failed(f"an inside address got the verdict {verdict}")
    # No -q here: pyproject.toml already has one, and a second one drops the line with the count.
    done = subprocess.run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *conf["guard_tests"]], cwd=ROOT, capture_output=True, text=True, timeout=300)
    passed = re.search(r"(\d+) passed", done.stdout)
    if done.returncode or not passed:
        raise Failed(f"{' '.join(conf['guard_tests'])} exit {done.returncode}: {(done.stdout or done.stderr).strip()[-300:]}")
    return {"tests_passed": int(passed[1]), "inside_address": "refused"}


def p95(seconds):
    return sorted(seconds)[math.ceil(0.95 * len(seconds)) - 1]


async def timed(name, conf):
    """Seconds of each request; the golden questions in turn."""
    url, slots = f"{registration()['public_base']}/m/{name}", asyncio.Semaphore(conf["timing"]["parallel"])
    questions = [case["params"] for case in cases(name)]
    async with httpx.AsyncClient(headers={"User-Agent": limits()["user_agent"]}, timeout=limits()["request_timeout_s"] + 5) as client:
        async def one(number):
            async with slots:
                started = time.monotonic()
                reply = await client.get(url, params=questions[number % len(questions)])
                if reply.status_code != 200:
                    raise Failed(f"HTTP {reply.status_code} while timing")
                return time.monotonic() - started
        return await asyncio.gather(*map(one, range(conf["timing"]["requests"])))


def sourced(name, used, conf):
    """Whether the service waits for someone else: a configured source, or the host the caller names."""
    return bool(used) or name in conf["guarded"]


def timing(name, waits, conf):
    seconds, limit = asyncio.run(timed(name, conf)), conf["timing"]["p95_sourced_s" if waits else "p95_computed_s"]
    if p95(seconds) > limit:
        raise Failed(f"p95 is {p95(seconds):.2f} s, the limit is {limit} s")
    return {"requests": len(seconds), "p95_s": round(p95(seconds), 2), "max_s": round(max(seconds), 2), "limit_s": limit}


def check(name, conf, commit, keep_short=False):
    """The record of a service that passes, or with `keep_short` of one that only the judge puts below the mark.
    Raises Failed, or one of the failures of teras/daftar.py, at the first check that does not."""
    if name not in katalog.live():
        raise Failed("not a live service of the catalogue")
    entry, ask = yaml_jana.entry(name), asker(name)
    problems = leaf_problems(intents_of(entry), intent_sets())
    if problems:
        raise Failed("; ".join(problems))
    correct, used = golden(name, conf)
    judge = judged(name, ROOT / conf["judge_records"], [row["ours"] for row in helaian.rows(name)], keep_short)
    documented(used, (ROOT / conf["sources_doc"]).read_text(encoding="utf-8"))
    url, sha = published(name, intents_of(entry), download)
    return {"service": name, "passed": not any(run.get("short") for run in judge["runs"]),
            "checked_at": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "release": commit,
            "version": katalog.live()[name].module.VERSION, "register": entry["register"], "yaml": {"url": url, "sha256": sha}, "golden": correct,
            "judge": judge, "scored_fields": scored_fields(intents_of(entry, every=True), ask, conf), "sources": used,
            "ssrf": guarded(name, ask, conf), "timing": timing(name, sourced(name, used, conf), conf), "intent_sets": "apart, checked against the node"}


def released(conf, git=subprocess.run):
    """The commit at the public address, after checking that it answers with the code of this folder."""
    reply = httpx.get(f"{registration()['public_base']}/healthz", timeout=20, headers={"User-Agent": limits()["user_agent"]})
    commit = reply.raise_for_status().json()["commit"]
    if git(["git", "diff", "--quiet", commit, "--", *conf["answering_code"]], cwd=ROOT).returncode:
        raise Failed(f"the public address runs {commit}, which answers with other code than this folder; deploy first")
    return commit


def write(path, data):
    """The whole file or nothing: cron may read it at any moment."""
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    draft.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(draft, path)


def enqueue(path, names):
    waiting = queued(path)
    write(path, waiting + [name for name in names if name not in waiting])


def gate(names, conf, commit, output, look=check, out=print):
    """Names that passed; their records are written, and the record of one that failed is removed."""
    def one(name):
        try:
            return look(name, conf, commit), None
        except (Failed, *FAILURES) as error:
            return None, str(error) if isinstance(error, Failed) else reason(error)

    passed = []
    with ThreadPoolExecutor(conf["services_parallel"]) as pool:
        for name, (record, problem) in zip(names, pool.map(one, names), strict=True):
            path = output / f"{name}.json"
            if problem:
                path.unlink(missing_ok=True)
                out(f"{name}: failed: {problem}")
                continue
            write(path, record)
            if record.get("passed", True):
                passed.append(name)
            else:
                out(f"{name}: below the mark of the judge; the record says so")
                continue
            out(f"{name}: passed: {json.dumps({key: record.get(key) for key in ('golden', 'judge', 'timing')})}")
    return passed


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check services before they are registered.")
    parser.add_argument("names", nargs="+")
    parser.add_argument("--address", required=True, help="wallet address, to check what it already registered")
    parser.add_argument("--queue", action="store_true", help="add the services that pass to the registration queue")
    parser.add_argument("--keep-short", action="store_true", help="for services that are registered: record a judge run below the mark instead of removing the record")
    args = parser.parse_args(argv)
    conf = settings()
    try:
        commit = released(conf)
    except (Failed, httpx.HTTPError) as error:
        print(f"gerbang: {error}", file=sys.stderr)
        return 1
    if semak_pisah.main(["--address", args.address]) != 0:
        return 1
    passed = gate(args.names, conf, commit, ROOT / conf["output"], partial(check, keep_short=args.keep_short))
    if args.queue and passed:
        enqueue(ROOT / registration()["queue"], passed)
    return 0 if len(passed) == len(args.names) else 1


if __name__ == "__main__":
    sys.exit(main())
