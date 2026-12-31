"""Registration against a fake chain (the `cast` command line) and a fake node. No network, no key, no real transaction."""
import json
import subprocess
from pathlib import Path

import pytest

from teras import daftar, kitar, pintu, yaml_jana
from teras.rantai import SEPOLIA, Cast, Refused
from teras.tetapan import registration

ADDRESS = "0x" + "ab" * 20
KEY = "0x" + "5e" * 32
TOPIC = "0x" + "77" * 32
CFG = registration()


class FakeChain:
    """Answers the `cast` sub-commands daftar uses, and remembers every send."""

    def __init__(self, chain=SEPOLIA, balance=0, allowance=0, held=0, covered=0, broken_send=None):
        self.base_fee = "1239"  # wei, as Sepolia had on 25 December 2026
        self.chain, self.balance, self.allowance, self.held, self.covered = chain, balance, allowance, held, covered
        self.sends, self.next_id, self.broken_send, self.on_send = [], 500, broken_send, None

    def __call__(self, command, **_):
        args = command[1:command.index("--rpc-url")] if "--rpc-url" in command else command[1:]
        if "--private-key" in args:
            args = args[:args.index("--private-key")]
        verb = args[0]
        if verb == "base-fee":
            return self.ok(self.base_fee) if self.base_fee else self.ok("", 1, "the RPC did not answer")
        if verb == "chain-id":
            return self.ok(str(self.chain))
        if verb == "keccak":
            return self.ok(TOPIC)
        if verb == "wallet":
            return self.ok(ADDRESS)
        if verb == "call":
            return self.ok(self.call(args[2], args[3:]))
        if verb == "send":
            return self.send(command, args[2], args[3:])
        raise AssertionError(command)

    @staticmethod
    def ok(out, code=0, err=""):
        return subprocess.CompletedProcess([], code, out + "\n", err)

    def call(self, signature, args):
        if signature.startswith("minerBondOf"):
            return f"{self.covered}\n{self.covered * 100000}\n{self.held}"
        if signature.startswith("quoteMinerBond"):
            return f"1000000\n{1000000 + 100000 * (int(args[0]) - 1)} [1e6]"
        if signature.startswith("balanceOf"):
            return str(self.balance)
        if signature.startswith("allowance"):
            return str(self.allowance)
        if signature.startswith("registerMiner"):
            return str(self.next_id)
        if signature.startswith("updateMiner"):
            return args[0]
        raise AssertionError(signature)

    def send(self, command, signature, args):
        tip, highest = (int(command[command.index(flag) + 1]) for flag in ("--priority-gas-price", "--gas-price"))
        if tip > highest:
            return self.ok("", 1, f"max priority fee per gas ({tip}) cannot exceed max fee per gas ({highest})")
        self.sends.append((signature, args, command))
        if self.on_send:
            self.on_send(signature)
        if self.broken_send:
            return self.ok("", 1, self.broken_send)
        if signature.startswith("mint"):
            self.balance += int(args[1])
        if signature.startswith("approve"):
            self.allowance = int(args[1])
        logs = []
        if signature.startswith(("registerMiner", "updateMiner")):
            found = self.next_id if signature.startswith("registerMiner") else int(args[0])
            self.next_id += signature.startswith("registerMiner")
            logs = [{"address": "0x" + "00" * 20, "topics": [TOPIC, hex(999)]},
                    {"address": CFG["diamond"].lower(), "topics": [TOPIC, hex(found), "0x" + "00" * 12 + ADDRESS[2:]]}]
        return self.ok(json.dumps({"status": "0x1", "transactionHash": "0x" + "cd" * 32, "logs": logs}))

    def registers(self):
        return [s for s in self.sends if s[0].startswith("registerMiner")]


def served(name):
    return yaml_jana.versions(name)[-1][1].read_bytes()


def fetch(url):
    return served(url.rsplit("/", 1)[1].rsplit("-v", 1)[0])


def empty_node(_path):
    return {"count": 0, "yamls": []}


@pytest.fixture
def world(tmp_path):
    chain = FakeChain(balance=10**9, allowance=10**9)
    cast = Cast("rpc", key=KEY, run=chain)
    records = daftar.Records(tmp_path / "state" / "daftar.jsonl")

    def go(name="fx-midrate", **kw):
        options = {"cast": cast, "address": ADDRESS, "records": records, "fetch": fetch, "lookup": empty_node, "lock": tmp_path / "state" / "lock"} | kw
        return daftar.register(name, **options)

    return chain, records, go


def test_a_second_run_does_not_register_again(world):
    chain, records, go = world
    assert go() == ("registered", 500)
    assert go() == ("unchanged", 500)
    assert len(chain.registers()) == 1
    assert records.registered() == {"fx-midrate": 500}


def stop_in_home(home, monkeypatch):
    """The stop file at its configured place, under a home folder of the test's own."""
    monkeypatch.setenv("HOME", str(home))
    path = Path(CFG["stop_file"]).expanduser()
    assert home in path.parents
    path.parent.mkdir(parents=True)
    path.touch()


def test_the_suite_does_not_read_the_stop_file_of_the_machine(world, tmp_path, monkeypatch):
    chain, _records, go = world
    stop_in_home(tmp_path / "home", monkeypatch)
    assert go() == ("registered", 500) and len(chain.registers()) == 1


def test_the_configured_stop_file_stops_a_registration_and_a_bond(world, tmp_path, monkeypatch):
    chain, records, go = world
    stop_in_home(tmp_path / "home", monkeypatch)
    monkeypatch.delenv("PERANAN_HENTI", raising=False)
    with pytest.raises(pintu.Stopped):
        go()
    chain.balance = chain.allowance = 0
    with pytest.raises(pintu.Stopped):
        go()
    assert chain.sends == [] and records.lines() == []


def test_the_intent_line_is_written_before_the_transaction(world, tmp_path):
    chain, records, go = world
    seen = []
    chain.on_send = lambda signature: seen.append((signature, records.lines()[-1]["kind"] if records.lines() else None))
    go()
    assert seen == [(daftar.REGISTER, "intent")]


def test_a_send_without_a_result_blocks_the_next_one(world):
    chain, records, go = world
    chain.broken_send = "error sending request: connection reset"  # may have been broadcast
    with pytest.raises(Refused):
        go()
    chain.broken_send = None
    with pytest.raises(Refused, match="no recorded result"):
        go()
    assert len(chain.registers()) == 1


def test_a_revert_closes_the_intent(world):
    chain, records, go = world
    chain.broken_send = "Error: execution reverted: MinerRegistryFacet: below min floor"
    with pytest.raises(Refused):
        go()
    chain.broken_send = None
    assert go() == ("registered", 500)


@pytest.mark.parametrize("intent, reason", [("DNS_RECORD_LOOKUP", "leaf id DNS_RECORD_LOOKUP_GENERAL"), ("NOT_AN_INTENT", "not in M or R")])
def test_a_family_name_or_a_foreign_intent_is_refused_before_the_chain(world, intent, reason):
    chain, records, go = world
    with pytest.raises(Refused, match=reason):
        go("dns-records", intents=[intent])
    assert chain.sends == [] and records.lines() == []


def test_an_intent_from_the_evaluator_sets_is_refused(world):
    from teras.tetapan import intent_sets
    chain, _, go = world
    with pytest.raises(Refused, match="K or A"):
        go(intents=[intent_sets()["K"][0]["intent"]])
    assert chain.sends == []


def test_another_chain_is_refused(world):
    chain, records, go = world
    chain.chain = 1
    with pytest.raises(Refused, match="only Ethereum Sepolia"):
        go()
    assert chain.sends == [] and records.lines() == []


def test_the_hash_comes_from_the_downloaded_bytes(world):
    chain, records, go = world
    with pytest.raises(Refused, match="other bytes"):
        go(fetch=lambda url: fetch(url) + b"\n")
    go()
    signature, args, _ = chain.registers()[0]
    assert args[1] == yaml_jana.sha256(served("fx-midrate")) and args[0].endswith("/yaml/" + yaml_jana.versions("fx-midrate")[-1][1].name)
    assert args[2:4] == [ADDRESS, str(CFG["min_price_usdc"])] and json.loads(args[4]) == ["FX_NOW_EUR", "FX_NOW_CAD", "FX_NOW_SEK", "CURRENCY_EXCHANGE_CONVERT"]


def test_a_dry_run_sends_and_records_nothing(world):
    chain, records, go = world
    assert go(dry=True) == ("dry-register", 500)
    assert chain.sends == [] and not records.path.exists()


def test_a_changed_yaml_updates_the_same_id(world):
    chain, records, go = world
    records.add(kind="result", service="fx-midrate", action="register", registration_id=42, sha="0xold", intents=["FX_NOW_EUR"], url="u", tx="t")
    assert go() == ("updated", 42)
    assert [s[0] for s in chain.sends] == [daftar.UPDATE] and chain.sends[0][1][0] == "42"


def test_a_slug_the_node_already_lists_is_not_registered_again(world):
    chain, _, go = world
    node = {"yamls": [{"registration_id": 77, "slug": "gantang-fx-midrate", "activation_status": "pending"}]}
    with pytest.raises(Refused, match="already lists"):
        go(lookup=lambda path: node)
    assert chain.sends == []


def test_test_usdc_is_minted_and_approved_when_the_bond_is_short(world):
    chain, _, go = world
    chain.balance, chain.allowance = 0, 0
    go()
    assert [s[0].split("(")[0] for s in chain.sends] == ["mint", "approve", "registerMiner"]


def test_every_transaction_carries_the_tip(world):
    chain, _, go = world
    chain.balance = 0
    go()
    for *_, command in chain.sends:
        assert command[command.index("--priority-gas-price") + 1] == str(CFG["priority_fee_wei"])


@pytest.mark.parametrize("base_fee", ["1239", "30000000000"])
def test_the_highest_fee_covers_the_tip_and_a_doubled_base_fee(world, base_fee):
    chain, _, go = world
    chain.base_fee = base_fee
    go()
    command = chain.sends[-1][-1]
    assert int(command[command.index("--gas-price") + 1]) >= 2 * int(base_fee) + CFG["priority_fee_wei"]


def test_an_unread_base_fee_leaves_no_open_intent(world):
    chain, records, go = world
    chain.balance = chain.allowance = 10**9
    chain.base_fee = None
    with pytest.raises(Refused, match="base-fee"):
        go()
    assert chain.sends == [] and records.lines() == []


def test_the_key_never_leaves_in_a_message_or_a_record(world):
    chain, records, go = world
    chain.broken_send = f"Error: bad key {KEY} / {KEY[2:]} rejected"
    with pytest.raises(Refused) as caught:
        go()
    assert KEY[2:] not in str(caught.value)
    assert KEY[2:] not in records.path.read_text()


def test_the_id_is_read_from_the_diamond_event_only(world):
    _, _, go = world
    assert go()[1] == 500  # the first log, from another contract, carries 999


def test_the_queue_round_registers_once_over_two_rounds(tmp_path):
    chain = FakeChain(balance=10**9, allowance=10**9)
    cast = Cast("rpc", key=KEY, run=chain)
    (tmp_path / "state").mkdir()
    (tmp_path / CFG["gas_marker"]).write_text("balance_wei=1\n")
    (tmp_path / CFG["queue"]).write_text(json.dumps({"services": ["fx-midrate", "dns-records"]}))

    def send(name, **kw):
        return daftar.register(name, fetch=fetch, lookup=empty_node, **kw)

    def node(path):
        return 200, {"miner": {"activation_status": "pending"}, "intents": []}

    for _ in range(2):
        assert kitar.cycle(tmp_path, lambda: (cast, ADDRESS), check=lambda argv: 0, get=node, send=send, out=lambda line: None) == 0
    assert len(chain.registers()) == 2
    assert daftar.Records(tmp_path / CFG["records"]).registered() == {"fx-midrate": 500, "dns-records": 501}


def test_the_queue_round_stops_when_the_sets_overlap(tmp_path):
    chain = FakeChain(balance=10**9, allowance=10**9)
    (tmp_path / "state").mkdir()
    (tmp_path / CFG["gas_marker"]).write_text("x")
    (tmp_path / CFG["queue"]).write_text(json.dumps(["fx-midrate"]))
    code = kitar.cycle(tmp_path, lambda: (Cast("rpc", key=KEY, run=chain), ADDRESS), check=lambda argv: 1, get=None, out=lambda line: None)
    assert code == 1 and chain.sends == []


def test_no_gas_marker_means_nothing_is_sent(tmp_path):
    (tmp_path / "state").mkdir()
    (tmp_path / CFG["queue"]).write_text(json.dumps(["fx-midrate"]))
    lines = []
    assert kitar.cycle(tmp_path, lambda: pytest.fail("no tools without gas"), get=None, out=lines.append) == 0
    assert lines == ["kitar: no gas marker; 1 waiting"]


def test_paths_are_relative_to_the_repository():
    for key in ("records", "lock", "queue", "status", "gas_marker"):
        assert not Path(CFG[key]).is_absolute() and CFG[key].startswith("state/")
