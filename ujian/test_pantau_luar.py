"""skrip/pantau_luar.py: what counts as up, and when a notice goes out. No network: the outside machine is a function or a local shell."""
import importlib.util
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("pantau_luar", ROOT / "skrip" / "pantau_luar.py")
luar = importlib.util.module_from_spec(spec)
spec.loader.exec_module(luar)
CFG = {"base": "https://example.org", "paths": ["/healthz", "/m/a?x=1"], "slow_s": 8, "request_timeout_s": 5, "round_timeout_s": 9, "alert_after": 2, "blind_after": 3,
       "log": "unused"}


def told(*lines):
    return "Welcome\n" + "".join(f"OUTSIDE {line}\n" for line in lines)


@pytest.mark.parametrize(("text", "state"), [
    (told("0 200 0.05", "1 200 1.2"), "up"),
    (told("1 200 1.2", "0 200 8.0"), "up"),
    (told("0 200 0.05", "1 502 0.1"), "down"),
    (told("0 200 0.05", "1 000 5.0"), "down"),
    (told("0 200 0.05", "1 200 8.01"), "down"),
    (told("0 200 0.05"), "blind"),
    ("", "blind"),
])
def test_state_of_a_round(text, state):
    assert luar.state(luar.reading(text, CFG)) == state


def test_a_path_is_logged_without_its_question():
    assert [row["path"] for row in luar.reading(told("0 200 0.05", "1 200 1.2"), CFG)] == ["/healthz", "/m/a"]


@pytest.mark.parametrize(("past", "now", "word"), [
    ([], "down", None),
    (["up", "down"], "down", "does not answer"),
    (["up", "down", "down"], "down", None),
    (["down", "up"], "down", None),
    (["up", "down"], "up", None),
    (["up", "down", "down"], "up", "answers again"),
    (["down", "down", "blind"], "up", "answers again"),
    (["down", "down", "up"], "up", None),
    (["up"], "up", None),
    (["blind", "blind"], "blind", "not being watched"),
    (["blind"], "blind", None),
    (["blind", "blind", "blind"], "blind", None),
])
def test_one_notice_per_change(past, now, word):
    said = luar.notice(past, now, CFG)
    assert (said is None) if word is None else word in said[0]


def test_an_outside_machine_that_hangs_is_no_reading():
    def hangs(*args, **more):
        raise subprocess.TimeoutExpired("shell", 9)
    assert luar.ask(["x"], CFG, hangs) is None


def test_the_shell_lines_run_and_are_read_back(tmp_path):
    """A real shell with a curl that prints what it was asked to print: quoting and the format have to survive."""
    fake = tmp_path / "curl"
    fake.write_text('#!/bin/sh\nwhile [ $# -gt 1 ]; do [ "$1" = -w ] && form=$2; shift; done\n'
                    'printf "%b" "$(printf %s "$form" | sed "s/%{http_code}/200/; s/%{time_total}/0.25/")"; echo "$1" >> "$LOG"\n')
    fake.chmod(0o755)
    rows = luar.ask(["env", f"PATH={tmp_path}:/usr/bin:/bin", f"LOG={tmp_path / 'asked'}", "sh"], CFG)
    assert rows == [{"path": "/healthz", "code": 200, "s": 0.25, "ok": True}, {"path": "/m/a", "code": 200, "s": 0.25, "ok": True}]
    assert sorted((tmp_path / "asked").read_text().split()) == ["https://example.org/healthz", "https://example.org/m/a?x=1"]


def test_a_round_is_logged_and_the_second_failure_is_told(tmp_path):
    config = tmp_path / "c.json"
    config.write_text(json.dumps(CFG | {"log": str(tmp_path / "log.jsonl")}))
    sent = []

    def run(command, **more):
        if command[0] == "tell":
            sent.append(command[1:])
        return SimpleNamespace(stdout=told("0 200 0.05", "1 502 0.1"))

    codes = [luar.main(["--config", str(config), "--notify", "tell", "--", "outside"], run) for _ in range(3)]
    assert codes == [1, 1, 1]
    assert sent == [["gantang: https://example.org does not answer from outside the host (/m/a: HTTP 502, 0.1 s).", "critical"]]
    assert [json.loads(line)["state"] for line in (tmp_path / "log.jsonl").read_text().splitlines()] == ["down"] * 3
