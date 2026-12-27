"""skrip/kebolehpercayaan.py: the figures come from the log, failures stay visible, and the shell lines work. No network."""
import base64
import copy
import json
import re
import subprocess
from types import SimpleNamespace

import pytest
import yaml

from skrip import kebolehpercayaan as tool
from skrip import readme

CONF = {"at_once": 4, "services": ["sla-math"], "request_timeout_s": 5, "shell_timeout_s": 20}


def row(minute, state="up", *seconds):
    return {"at": f"2026-12-26T{10 + minute // 60}:{minute % 60:02}:00Z", "state": state, "paths": None if state == "blind" else [{"s": s} for s in seconds or (0.1, 0.2)]}


def test_the_figures_of_a_log_counted_by_hand():
    log = [row(0), row(5, "down", 0.1, 9.0), row(10, "blind"), row(15), row(22)]
    assert tool.summary(log) == {"dari": "2026-12-26T10:00:00Z", "hingga": "2026-12-26T10:22:00Z", "pusingan": 4, "up": 3, "peratus": 75.0, "p95_s": 9.0,
                                 "permintaan": 8, "tanpa_bacaan": 1, "selang_min": 7, "jurang_terpanjang_min": 10}


def test_p95_leaves_out_the_slowest_twentieth():
    assert tool.summary([row(n, "up", (n + 1) / 100) for n in range(100)])["p95_s"] == 0.95


@pytest.mark.parametrize(("part", "whole", "said"), [(1, 1, 100.0), (99999, 100000, 99.99), (2, 3, 66.66), (0, 5, 0.0)])
def test_one_failure_never_becomes_a_round_hundred(part, whole, said):
    assert tool.percent(part, whole) == said


def body(answer):
    return base64.b64encode(json.dumps({"answer": answer}).encode()).decode()


def test_only_the_same_answer_with_200_is_right():
    text = "Welcome\n" + "\n".join([f"REPLY 1 200 0.10 {body('yes')}", f"REPLY 2 200 0.20 {body('no')}", f"REPLY 3 502 0.30 {body('yes')}", "REPLY 4 000 5.00 "])
    assert tool.measured("x", text, 4, "yes") == {"nama": "x", "permintaan": 4, "betul": 1, "ralat": 3, "p95_s": 5.0, "maks_s": 5.0}


def test_a_request_without_a_report_ends_the_run():
    with pytest.raises(SystemExit, match="1 of 2"):
        tool.measured("x", f"REPLY 1 200 0.10 {body('yes')}", 2, "yes")


def shell(tmp_path, answer):
    """A real shell with a curl that writes a reply where it was told to: quoting, files and base64 have to survive."""
    (tmp_path / "reply").write_text(json.dumps({"answer": answer, "more": "x" * 2000}))
    fake = tmp_path / "curl"
    fake.write_text('#!/bin/sh\nwhile [ $# -gt 1 ]; do [ "$1" = -o ] && file=$2; shift; done\n'
                    f'cat {tmp_path / "reply"} > "$file"; printf "200 0.25"; echo "$1" >> {tmp_path / "asked"}\n')
    fake.chmod(0o755)
    return ["env", f"PATH={tmp_path}:/usr/bin:/bin", "sh"]


def test_the_shell_lines_ask_all_at_once_and_are_read_back(tmp_path):
    expected = "Uptime was 99.8843% over 30 days (50 minutes down out of 43,200); the 99.9% SLA was not met: it allows 43.2 minutes, exceeded by 6.8 minutes."
    found = tool.capacity(shell(tmp_path, expected), CONF, "https://example.org")
    assert found["servis"] == [{"nama": "sla-math", "permintaan": 4, "betul": 4, "ralat": 0, "p95_s": 0.25, "maks_s": 0.25}]
    assert (found["serentak"], found["permintaan"], found["ralat"], found["kadar_ralat_peratus"]) == (4, 4, 0, 0)
    asked = (tmp_path / "asked").read_text().split()
    assert len(asked) == 4 and len(set(asked)) == 1 and asked[0].startswith("https://example.org/m/sla-math?question=We+had+50+minutes")
    assert tool.commands("https://example.org", 4, 5).index("wait") > tool.commands("https://example.org", 4, 5).index("&")


def test_another_answer_counts_as_an_error(tmp_path):
    found = tool.capacity(shell(tmp_path, "something else"), CONF, "https://example.org")
    assert (found["ralat"], found["kadar_ralat_peratus"]) == (4, 100)


def test_a_broken_yardstick_is_not_an_error_of_the_server(monkeypatch):
    """27 Dec 2026: the expected answer was computed without a client, failed here, and 20 right replies were counted as wrong."""
    monkeypatch.setattr(tool, "Client", lambda: SimpleNamespace(close=lambda: tool.asyncio.sleep(0)))
    with pytest.raises(SystemExit, match="does not compute the answer itself"):
        tool.capacity(["never"], CONF, "https://example.org", lambda *a, **k: pytest.fail("asked although there is nothing to compare with"))


def test_an_outside_machine_that_hangs_writes_nothing():
    def hangs(*args, **more):
        raise subprocess.TimeoutExpired("shell", 9)
    with pytest.raises(SystemExit, match="cannot be used"):
        tool.capacity(["x"], CONF, "https://example.org", hangs)


@pytest.fixture
def folder(tmp_path, monkeypatch):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "pantau-luar.json").write_text(json.dumps({"base": "https://example.org", "log": "log.jsonl"}))
    (tmp_path / "config" / "kebolehpercayaan.json").write_text(json.dumps({"record": "rekod.json", "capacity": CONF}))
    (tmp_path / "log.jsonl").write_text("".join(json.dumps(row(5 * n)) + "\n" for n in range(6)))
    monkeypatch.setattr(tool, "ROOT", tmp_path)
    return tmp_path


def test_a_new_summary_keeps_the_capacity_and_the_check_reads_the_same_period(folder, capsys):
    (folder / "rekod.json").write_text(json.dumps({"kapasiti": {"pada": "then"}}))
    assert tool.main([]) == 0
    held = json.loads((folder / "rekod.json").read_text())
    assert held["kapasiti"] == {"pada": "then"} and held["pusingan"] == 6
    with (folder / "log.jsonl").open("a") as log:
        log.write(json.dumps(row(40, "down")) + "\n")  # later than the record: not its business
    assert tool.main(["--check"]) == 0
    (folder / "rekod.json").write_text(json.dumps(held | {"up": 5}))
    assert tool.main(["--check"]) == 1 and "not what the log says: up" in capsys.readouterr().out


# --- the record in the repository and the README

FOUND = readme.records()


def test_the_committed_record_adds_up():
    held, load = FOUND["reliability"], FOUND["reliability"]["kapasiti"]
    assert 0 <= held["up"] <= held["pusingan"] and held["peratus"] == tool.percent(held["up"], held["pusingan"]) and held["dari"] < held["hingga"]
    assert [one["nama"] for one in load["servis"]] == tool.config("kebolehpercayaan")["capacity"]["services"]
    assert load["permintaan"] == sum(one["permintaan"] for one in load["servis"]) and load["ralat"] == sum(one["ralat"] for one in load["servis"])
    assert all(one["betul"] + one["ralat"] == one["permintaan"] == load["serentak"] for one in load["servis"])
    assert not re.search(r"kolam|/home/", json.dumps(held))


@pytest.mark.parametrize("language", ["en", "ms"])
def test_failures_and_missing_readings_reach_the_readme(language):
    other = copy.deepcopy(FOUND)
    assert readme.WORDS["reliability"][language]["blind"].split("{")[0] not in readme.reliability(other, language) or other["reliability"]["tanpa_bacaan"]
    other["reliability"] |= {"pusingan": 804, "up": 803, "peratus": 99.87, "p95_s": 7.654, "tanpa_bacaan": 806, "jurang_terpanjang_min": 807}
    other["reliability"]["kapasiti"] |= {"permintaan": 808, "ralat": 809, "serentak": 810}
    other["reliability"]["kapasiti"]["servis"][0]["p95_s"] = 8.111
    other["reliability"]["kapasiti"]["servis"][1]["maks_s"] = 812.5
    other["cpus"] = 811
    said = readme.reliability(other, language)
    for figure in ("804", "803", "99.87%", "7.65 s", "806", "807", "808", "809", "810", "8.11 s", "811 CPU", "812.50 s"):
        assert figure in said, figure


def test_the_cpus_are_those_the_server_gets():
    compose = yaml.safe_load((readme.ROOT / "deploy" / "compose.yml").read_text(encoding="utf-8"))
    assert f"One server with {compose['services']['gantang-api']['cpus']} CPUs" in (readme.ROOT / "README.md").read_text(encoding="utf-8")


def test_both_languages_have_the_same_sentences():
    words = readme.WORDS["reliability"]
    fields = [{part: set(re.findall(r"{(\w+)}", text)) for part, text in words[language].items()} for language in ("en", "ms")]
    assert fields[0] == fields[1]
