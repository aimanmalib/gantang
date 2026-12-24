"""One bad service must not hold up the queue, and the owner's stop switch must hold up everything that sends."""
import json
import re

import httpx
import pytest
from test_daftar import ADDRESS, CFG, KEY, FakeChain, empty_node, fetch

from teras import daftar, kitar, pintu, yaml_jana
from teras.rantai import Cast, Refused


@pytest.fixture
def queue(tmp_path, monkeypatch):
    """(chain, run): a queue in a temporary folder; `run` does one round and returns (exit code, lines, ids asked of the node)."""
    monkeypatch.setenv("PERANAN_HENTI", str(tmp_path / "stop"))
    chain = FakeChain(balance=10**9, allowance=10**9)
    (tmp_path / "state").mkdir()
    (tmp_path / CFG["gas_marker"]).write_text("balance_wei=1\n")

    def run(names, before=lambda name: None, make_tools=lambda: (Cast("rpc", key=KEY, run=chain), ADDRESS)):
        (tmp_path / CFG["queue"]).write_text(json.dumps(names))
        lines, read = [], []

        def send(name, **kw):
            before(name)
            return daftar.register(name, fetch=fetch, lookup=empty_node, **kw)

        def node(path):
            read.append(path)
            return 200, {"miner": {"activation_status": "pending"}, "intents": []}

        code = kitar.cycle(tmp_path, make_tools, check=lambda argv: 0, get=node, send=send, out=lines.append)
        return code, lines, read

    return chain, run


@pytest.mark.parametrize("error", [
    httpx.ConnectTimeout("the public address did not answer"), yaml_jana.Invalid("no description"), KeyError("fx-midrate"), Refused("no"), OSError("disk"),
])
def test_the_round_goes_on_after_a_service_that_fails(queue, error):
    chain, run = queue

    def before(name):
        if name == "fx-midrate":
            raise error

    code, lines, read = run(["fx-midrate", "dns-records"], before)
    assert code == 0 and len(chain.registers()) == 1
    assert "/api/miners/500" in read, "the node is read after a failure too"
    assert any("fx-midrate refused" in line for line in lines) and "kitar: dns-records registered id 500" in lines


def test_a_name_that_is_not_in_the_catalogue_does_not_stop_the_round(queue):
    chain, run = queue
    code, lines, read = run(["no-such-service", "dns-records"])
    assert code == 0 and len(chain.registers()) == 1 and read


def test_the_command_goes_on_after_a_service_that_fails(monkeypatch, capsys):
    asked = []

    def fake(name, **_):
        asked.append(name)
        if name == "fx-midrate":
            raise httpx.ReadTimeout("slow")
        return "registered", 7

    monkeypatch.setattr(daftar, "tools", lambda *_: (None, ADDRESS))
    monkeypatch.setattr(daftar, "register", fake)
    assert daftar.main(["no-such-service", "fx-midrate", "dns-records", "--wallet-file", "w"]) == 1
    assert asked == ["fx-midrate", "dns-records"] and "dns-records: registered id 7" in capsys.readouterr().out


def test_the_stop_switch_stops_every_send_and_leaves_no_open_intent(queue, tmp_path):
    chain, run = queue
    (tmp_path / "stop").touch()
    code, lines, _ = run(["fx-midrate", "dns-records"])
    assert code == pintu.STOPPED_EXIT and chain.sends == [] and any("stopped by the owner" in line for line in lines)
    assert daftar.Records(tmp_path / CFG["records"]).lines() == []
    (tmp_path / "stop").unlink()
    assert run(["fx-midrate", "dns-records"])[0] == 0 and len(chain.registers()) == 2


def test_the_stop_switch_also_stops_the_bond_steps(queue, tmp_path):
    chain, run = queue
    chain.balance = chain.allowance = 0
    (tmp_path / "stop").touch()
    assert run(["fx-midrate"])[0] == pintu.STOPPED_EXIT and chain.sends == []


def test_a_broken_reporter_does_not_open_the_gate(queue, tmp_path, monkeypatch):
    chain, run = queue
    (tmp_path / "stop").touch()
    monkeypatch.setenv("PERANAN_KELUAR_PY", str(tmp_path / "missing.py"))
    assert run(["fx-midrate"])[0] == pintu.STOPPED_EXIT and chain.sends == []


def test_a_key_that_cannot_be_used_still_lets_the_node_be_read(queue):
    chain, run = queue
    run(["dns-records"])

    def no_tools():
        raise Refused("the key file does not belong to the wallet address")

    code, lines, read = run(["fx-midrate"], make_tools=no_tools)
    assert code == 2 and read and len(chain.registers()) == 1


def test_every_round_leaves_a_dated_line_in_the_log(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(kitar, "ROOT", tmp_path)
    assert kitar.main([]) == 0
    assert re.fullmatch(r"kitar: no gas marker; 0 waiting\nkitar: \d{4}-\d\d-\d\dT\S+ round done, exit 0, 0 registered, 0 in the queue file\n", capsys.readouterr().out)
