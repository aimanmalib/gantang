"""Writes rekod/kebolehpercayaan.json: what the outside monitor saw, and how the server did with many requests at once.

    uv run python skrip/kebolehpercayaan.py                               # sums up the log of skrip/pantau_luar.py; the capacity stays as it was
    uv run python skrip/kebolehpercayaan.py --capacity -- <command>       # also measures the capacity, from the machine whose shell the command opens
    uv run python skrip/kebolehpercayaan.py --check                       # exit 1 when the record is not what the log says for the same period

The capacity is one measurement: for each service in config/kebolehpercayaan.json, one service after the other, `at_once` separate clients ask the
question of the page at the same moment. A reply counts as right when its answer is word for word the one this repository computes.
These requests go straight to the server. They say something about the server, not about use through the network.
"""
import argparse
import asyncio
import base64
import datetime as dt
import json
import math
import re
import shlex
import statistics
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from teras import katalog  # noqa: E402
from teras.inventori import put  # noqa: E402
from teras.klien import Client  # noqa: E402
from teras.tetapan import page  # noqa: E402
from ukur.gerbang import p95  # noqa: E402

REPLY = re.compile(r"^REPLY (\d+) (\d{3}) (\d+(?:[.,]\d+)?) (\S*)\s*$", re.M)


def config(name):
    return json.loads((ROOT / "config" / f"{name}.json").read_text(encoding="utf-8"))


def lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def percent(part, whole):
    """Two decimals, rounded down: one failure never disappears in a round 100."""
    return math.floor(10000 * part / whole) / 100


def summary(rounds):
    """The monitor's rounds as figures. A round in which the outside machine could not be reached is no reading and is counted apart."""
    read = [one for one in rounds if one["state"] != "blind"]
    if len(read) < 2:
        raise SystemExit("reliability: the log has fewer than two readings")
    at = [dt.datetime.fromisoformat(one["at"]) for one in read]
    apart = [(later - earlier).total_seconds() for earlier, later in zip(at, at[1:], strict=False)]
    seconds = [row["s"] for one in read for row in one["paths"]]
    up = sum(one["state"] == "up" for one in read)
    return {"dari": read[0]["at"], "hingga": read[-1]["at"], "pusingan": len(read), "up": up, "peratus": percent(up, len(read)), "p95_s": p95(seconds),
            "permintaan": len(seconds), "tanpa_bacaan": len(rounds) - len(read), "selang_min": round(statistics.median(apart) / 60),
            "jurang_terpanjang_min": math.ceil(max(apart) / 60)}


def commands(address, count, timeout):
    """Shell lines for the outside machine: `count` clients at once, then one line per reply with code, seconds and the body in base64."""
    form = shlex.quote("%{http_code} %{time_total}")
    ask = f"curl -s -o \"$d/$n\" -A gantang/0.1 --max-time {timeout} -w {form} {shlex.quote(address)} > \"$d/$n.t\" &"
    return (f"d=$(mktemp -d)\nfor n in $(seq {count}); do\n{ask}\ndone\nwait\n"
            f"for n in $(seq {count}); do echo \"REPLY $n $(cat \"$d/$n.t\") $(base64 < \"$d/$n\" 2>/dev/null | tr -d '\\n')\"; done\nrm -r \"$d\"\nexit\n")


def right(code, body, answer):
    try:
        return code == "200" and json.loads(base64.b64decode(body))["answer"] == answer
    except (ValueError, KeyError, TypeError):
        return False


def measured(name, text, count, answer):
    """The figures of one service, or an end of the run when the outside machine did not report on every request."""
    replies = REPLY.findall(text)
    if sorted(int(number) for number, *_ in replies) != list(range(1, count + 1)):
        raise SystemExit(f"reliability: {name}: {len(replies)} of {count} requests were reported, nothing is written")
    seconds = [float(taken.replace(",", ".")) for _, _, taken, _ in replies]
    good = sum(right(code, body, answer) for _, code, _, body in replies)
    return {"nama": name, "permintaan": count, "betul": good, "ralat": count - good, "p95_s": round(p95(seconds), 2), "maks_s": round(max(seconds), 2)}


async def expected(name, question):
    """The answer this repository computes, or an end of the run: a broken yardstick must not be written down as an error of the server."""
    from app import run as answered
    client = Client()
    try:
        body = await answered(katalog.live()[name], {"question": question}, client)
    finally:
        await client.close()
    if body.get("verdict") in {"error", "unavailable", "input_too_long"}:
        raise SystemExit(f"reliability: {name}: this repository does not compute the answer itself ({body['verdict']}), nothing is written")
    return body["answer"]


def capacity(command, conf, base, run=subprocess.run):
    questions = {name: question for group in page()["groups"].values() for name, question in group.items()}
    answers = {name: asyncio.run(expected(name, questions[name])) for name in conf["services"]}
    began, found = dt.datetime.now(dt.UTC), []
    for name, answer in answers.items():
        address = f"{base}/m/{name}?{urlencode({'question': questions[name]})}"
        try:
            told = run(command, input=commands(address, conf["at_once"], conf["request_timeout_s"]), capture_output=True, text=True, timeout=conf["shell_timeout_s"]).stdout
        except (subprocess.TimeoutExpired, OSError) as error:
            raise SystemExit(f"reliability: {name}: the outside machine cannot be used ({type(error).__name__}), nothing is written") from None
        found.append(measured(name, told, conf["at_once"], answer))
    asked, wrong = (sum(one[key] for one in found) for key in ("permintaan", "ralat"))
    return {"pada": began.strftime("%Y-%m-%dT%H:%M:%SZ"), "dari_mesin": "another machine", "serentak": conf["at_once"], "permintaan": asked, "ralat": wrong,
            "kadar_ralat_peratus": math.ceil(10000 * wrong / asked) / 100, "servis": found}


def main(argv=None, run=subprocess.run):
    parser = argparse.ArgumentParser(description="Write the reliability record.")
    kind = parser.add_mutually_exclusive_group()
    kind.add_argument("--check", action="store_true", help="compare the record with the log")
    kind.add_argument("--capacity", action="store_true", help="measure the capacity too")
    parser.add_argument("outside", nargs="*", help="command that opens a shell on the outside machine")
    args = parser.parse_args(argv)
    if args.capacity != bool(args.outside):
        parser.error("--capacity and the command of the outside machine go together")
    conf, watch = config("kebolehpercayaan"), config("pantau-luar")
    file, rounds = ROOT / conf["record"], lines(ROOT / watch["log"])
    held = json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}
    if args.check:
        same = [one for one in rounds if held["dari"] <= one["at"] <= held["hingga"]]
        wrong = [key for key, value in summary(same).items() if held.get(key) != value]
        print("not what the log says: " + ", ".join(wrong) if wrong else f"the record is what the log says ({len(same)} rounds)")
        return int(bool(wrong))
    load = capacity(args.outside, conf["capacity"], watch["base"], run) if args.capacity else held.get("kapasiti")
    fresh = summary(rounds) | ({"kapasiti": load} if load else {})
    put(file, json.dumps(fresh, indent=1) + "\n")
    print(json.dumps(fresh))
    return 0


if __name__ == "__main__":
    sys.exit(main())
