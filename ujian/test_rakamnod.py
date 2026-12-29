"""The private record of questions: what goes in, what stays out, and that it never costs an answer (D82)."""
import datetime as dt
import ipaddress
import json
import logging
import stat

import pytest
import yaml
from fastapi.testclient import TestClient

from app import create_app
from teras import katalog, rakamnod, tetapan
from ukur.rakaman import Replay

ASKED = {"question": "Invoice zebra-442 is $10.00 and the ledger shows $11.00"}
NODE = "192.0.2.7"
OTHERS = ["198.51.100.9", "192.0.2.70", "127.0.0.1", "", f"{NODE}, 198.51.100.9", f"198.51.100.9, {NODE}"]


@pytest.fixture
def cfg(monkeypatch):
    held = {"addresses": [NODE], "address_header": "x-real-ip", "file": "soalan.jsonl", "max_bytes": 100_000, "until": dt.date.max}
    monkeypatch.setattr(rakamnod, "recording", lambda: held)
    return held


@pytest.fixture
def folder(tmp_path, monkeypatch, cfg):
    monkeypatch.setenv(rakamnod.ENV, str(tmp_path))
    return tmp_path


@pytest.fixture(scope="module")
def http():
    return TestClient(create_app(Replay("invoice-match"), {"invoice-match": katalog.live()["invoice-match"]}), raise_server_exceptions=False)


def ask(http, address):
    reply = http.get("/m/invoice-match", params=ASKED, headers={"X-Real-Ip": address, "User-Agent": "Go-http-client/1.1"})
    assert reply.status_code == 200 and reply.json()["verdict"] == "not_reconciled"
    return reply.json()


def test_a_question_of_the_node_is_kept_with_its_answer(http, folder):
    first, _ = ask(http, NODE), ask(http, NODE)
    path = folder / "soalan.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 2 and rows[0]["params"] == ASKED and rows[0]["reply"]["answer"] == first["answer"]
    assert rows[0]["service"] == "invoice-match" and rows[0]["at"].endswith("+00:00") and rows[0]["ms"] >= 0
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


@pytest.mark.parametrize("address", OTHERS)
def test_a_direct_call_is_not_kept(http, folder, address):
    ask(http, address)
    assert list(folder.iterdir()) == []


def test_another_header_that_names_the_node_is_no_mark(http, folder):
    http.get("/m/invoice-match", params=ASKED, headers={"X-Forwarded-For": NODE, "Cf-Connecting-Ip": NODE})
    assert list(folder.iterdir()) == []


def test_nothing_is_kept_without_a_folder(http, cfg, monkeypatch, tmp_path, caplog):
    monkeypatch.delenv(rakamnod.ENV, raising=False)
    monkeypatch.chdir(tmp_path)
    ask(http, NODE)
    assert list(tmp_path.iterdir()) == [] and not [line for line in caplog.messages if line.startswith("record ")]


def test_nothing_is_kept_from_the_last_day_on(http, folder, cfg):
    cfg["until"] = dt.datetime.now(dt.UTC).date()
    ask(http, NODE)
    assert list(folder.iterdir()) == []


def no_space(*_):
    raise OSError(28, "No space left on device")


@pytest.mark.parametrize("fault", ["disk", "folder", "link", "full"])
def test_a_record_that_fails_still_answers(http, folder, cfg, monkeypatch, caplog, fault):
    if fault == "disk":
        monkeypatch.setattr(rakamnod.os, "write", no_space)
    elif fault == "folder":
        monkeypatch.setenv(rakamnod.ENV, str(folder / "missing"))
    elif fault == "link":
        (folder / "soalan.jsonl").symlink_to(folder / "elsewhere")
    else:
        cfg["max_bytes"] = 50
    with caplog.at_level(logging.INFO, "gantang"):
        ask(http, NODE)
    told = [line for line in caplog.messages if line.startswith("record service=invoice-match")]
    assert len(told) == 1 and "zebra" not in " ".join(caplog.messages)
    assert not (folder / "elsewhere").exists()
    assert not (folder / "soalan.jsonl").exists() or (folder / "soalan.jsonl").stat().st_size == 0


def test_the_configured_mark_is_an_address():
    """Whole public addresses, so no range, no private network and no empty value lets a direct call in."""
    held = tetapan.recording()
    assert held["max_bytes"] > 0 and isinstance(held["until"], dt.date) and held["addresses"]
    assert all(ipaddress.ip_address(address).is_global for address in held["addresses"])
    assert not any(rakamnod.from_node({held["address_header"]: address}) for address in OTHERS)
    assert not rakamnod.from_node({})


def test_the_container_gets_one_writable_folder():
    held = yaml.safe_load((tetapan.ROOT / "deploy" / "compose.yml").read_text(encoding="utf-8"))["services"]["gantang-api"]
    writable = [mount for mount in held["volumes"] if not mount.endswith(":ro")]
    assert held["read_only"] is True and [mount.rpartition(":")[2] for mount in writable] == [held["environment"][rakamnod.ENV]]
