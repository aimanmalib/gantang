#!/usr/bin/env python3
"""Check the public address from a machine outside the host, every 5 minutes, and say when it stops or starts answering.

    python3 skrip/pantau_luar.py [--notify <command>] -- <command that opens a shell on the outside machine>

The outside machine only needs a shell and curl: the requests are written to the standard input of the given command. Each round adds one
line to the log named in config/pantau-luar.json. One notice goes out after `alert_after` failed rounds in a row and one when the address
answers again. When the outside machine itself cannot be reached there is no reading, which is not a failure of the service; it gets
its own notice after `blind_after` rounds.

Exit codes: 0 every path answered 200 in time, 1 one did not, 2 no reading.
"""
import argparse
import datetime as dt
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINE = re.compile(r"^OUTSIDE (\d+) (\d{3}) (\d+(?:[.,]\d+)?)\s*$", re.M)


def commands(cfg):
    """The shell lines the outside machine runs: one answer line per path, all paths at once."""
    form = "OUTSIDE {} %{{http_code}} %{{time_total}}\\n"
    asked = [
        f"curl -s -o /dev/null -A gantang/0.1 --max-time {cfg['request_timeout_s']} -w {shlex.quote(form.format(number))} {shlex.quote(cfg['base'] + path)} &"
        for number, path in enumerate(cfg["paths"])
    ]
    return "\n".join([*asked, "wait", "exit", ""])


def reading(text, cfg):
    """[{path, code, s, ok}] or None when the outside machine did not report on every path."""
    found = {int(number): (int(code), float(seconds.replace(",", "."))) for number, code, seconds in LINE.findall(text)}
    if set(found) != set(range(len(cfg["paths"]))):
        return None
    return [{"path": path.partition("?")[0], "code": code, "s": round(seconds, 2), "ok": code == 200 and seconds <= cfg["slow_s"]}
            for path, (code, seconds) in ((path, found[number]) for number, path in enumerate(cfg["paths"]))]


def ask(command, cfg, run=subprocess.run):
    try:
        done = run(command, input=commands(cfg), capture_output=True, text=True, timeout=cfg["round_timeout_s"])
    except (subprocess.TimeoutExpired, OSError):
        return None
    return reading(done.stdout, cfg)


def state(rows):
    return "blind" if rows is None else "up" if all(row["ok"] for row in rows) else "down"


def notice(past, now, cfg):
    """(sentence, level) to send after this round, or None. `past` = the states of the earlier rounds, oldest first."""
    streak = 1
    while streak <= len(past) and past[-streak] == now:
        streak += 1
    if now == "down" and streak == cfg["alert_after"]:
        return "does not answer from outside the host", "critical"
    if now == "blind" and streak == cfg["blind_after"]:
        return "is not being watched: the outside machine cannot be reached", "warn"
    if now == "up":
        before = [one for one in past if one != "blind"]
        failed = next((number for number, one in enumerate(reversed(before)) if one != "down"), len(before))
        if failed >= cfg["alert_after"]:
            return "answers again from outside the host", "info"
    return None


def earlier(path, count):
    if not path.is_file():
        return []
    return [json.loads(line)["state"] for line in path.read_text(encoding="utf-8").splitlines()[-count:]]


def main(argv=None, run=subprocess.run):
    parser = argparse.ArgumentParser(description="Check the public address from outside the host.")
    parser.add_argument("--notify", help="command that gets a sentence and a level")
    parser.add_argument("--config", type=Path, default=ROOT / "config" / "pantau-luar.json")
    parser.add_argument("outside", nargs="+", help="command that opens a shell on the outside machine")
    args = parser.parse_args(argv)
    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    log = ROOT / cfg["log"]
    rows = ask(args.outside, cfg, run)
    now, past = state(rows), earlier(log, 300)  # 300 rounds are a day
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as out:
        out.write(json.dumps({"at": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "state": now, "paths": rows}) + "\n")
    said = notice(past, now, cfg)
    if said and args.notify:
        failed = "" if now != "down" else " (" + ", ".join(f"{row['path']}: HTTP {row['code']}, {row['s']} s" for row in rows if not row["ok"]) + ")"
        run([*shlex.split(args.notify), f"gantang: {cfg['base']} {said[0]}{failed}.", said[1]], check=False)
    return {"up": 0, "down": 1, "blind": 2}[now]


if __name__ == "__main__":
    sys.exit(main())
