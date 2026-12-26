"""The YAML writer, the set check and the status watcher. No network: the node is a function."""
import asyncio
import copy
import json

import pytest
from ujian_emas import cases

from app import run
from teras import katalog, pantau, semak_pisah, tetapan, yaml_jana
from teras.daftar import Records
from teras.semak_pisah import SET_FILE
from teras.tetapan import intent_sets, intents_of
from ukur.rakaman import Replay

# --- YAML --------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(katalog.live()))
def test_the_committed_yaml_is_what_the_writer_produces_now(name):
    existing = yaml_jana.versions(name)
    assert existing, f"run: uv run python -m teras.yaml_jana {name}"
    doc = yaml_jana.build(name)
    yaml_jana.check(doc, intents_of(yaml_jana.entry(name)))
    assert existing[-1][1].read_bytes() == yaml_jana.render(doc), f"{name} changed: write a new version with teras.yaml_jana"


def test_the_yaml_has_no_aliases_and_uses_the_leaf_id():
    data = yaml_jana.render(yaml_jana.build("dns-records")).decode()
    assert "&id" not in data and "*id" not in data
    assert "DNS_RECORD_LOOKUP_GENERAL" in data


@pytest.mark.parametrize("damage, reason", [
    (lambda d: d.update(extra=1), "Additional properties"),
    (lambda d: d["endpoints"][0].update(input_schema={}), "Additional properties"),
    (lambda d: d["semantics"]["signal_mapping"].update(type="x"), "Additional properties"),
    (lambda d: d.update(slug="Gantang_FX"), "does not match"),
    (lambda d: d["endpoints"][0]["intents"].append("FX_NOW_CAD"), "not listed in semantics.supported_intents"),
    (lambda d: d["endpoints"][0].pop("description"), "description"),
    (lambda d: d["semantics"].update(supported_intents=[]), "empty"),
    (lambda d: d.pop("input_schema"), "input_schema"),
    (lambda d: d.pop("output_schema"), "output_schema"),
    (lambda d: d.pop("intent_mapping"), "intent_mapping"),
    (lambda d: d["intent_mapping"].update(FX_NOW_CAD=d["intent_mapping"]["FX_NOW_EUR"]), "intent_mapping covers"),
    (lambda d: d["intent_mapping"]["FX_NOW_EUR"].update(output={}), "non-empty|enough properties"),
])
def test_a_yaml_the_node_would_refuse_is_refused_here(damage, reason):
    doc = copy.deepcopy(yaml_jana.build("fx-midrate", ["FX_NOW_EUR"]))
    damage(doc)
    with pytest.raises(yaml_jana.Invalid, match=reason):
        yaml_jana.check(doc)


@pytest.mark.parametrize("name", ["invoice-match", "fx-midrate", "dns-records"])
def test_the_descriptors_the_node_refused_are_refused_here(name):
    first = yaml_jana.yaml.safe_load((yaml_jana.folder() / f"{name}-v1.yaml").read_text(encoding="utf-8"))
    with pytest.raises(yaml_jana.Invalid, match="input_schema.*output_schema.*intent_mapping"):
        yaml_jana.check(first)


@pytest.mark.parametrize("name", sorted(katalog.live()))
def test_the_mapping_names_real_parameters_and_fields_the_service_returns(name):
    row = yaml_jana.entry(name)
    doc = yaml_jana.build(name, intents_of(row, every=True))
    yaml_jana.check(doc)
    query = doc["endpoints"][0]["params"]["query"]
    sent = {param["name"] for group in query.values() for param in group}
    replies = [asyncio.run(run(katalog.live()[name], case["params"], Replay(name))) for case in cases(name)]
    assert set(doc["input_schema"]["properties"]) == sent and doc["input_schema"].get("required", []) == [p["name"] for p in query.get("required", [])]
    for part in ("input_schema", "output_schema"):
        assert all(set(about) <= {"type", "description"} for about in doc[part]["properties"].values()), part
    for intent, held in doc["intent_mapping"].items():
        assert held["endpoint"] == doc["endpoints"][0]["path"] and "question" in held["input"] and set(held["input"]) <= sent
        assert set(held["output"]) <= set(doc["output_schema"]["properties"])
        for field in held["output"].values():
            assert any(field["path"] in reply for reply in replies), f"{intent}: no golden reply has {field['path']}"


def test_every_intent_of_the_catalogue_has_a_mapping():
    for row in tetapan.services():
        for intent in intents_of(row, every=True):
            params = yaml_jana.declared_params([intent])
            asked, given = yaml_jana.schemas([intent], params)
            assert yaml_jana.mapping([intent], "/m/x")[intent]["output"] and asked["properties"] and given["properties"]


def test_the_transaction_intents_must_match_the_yaml():
    with pytest.raises(yaml_jana.Invalid, match="transaction intents"):
        yaml_jana.check(yaml_jana.build("fx-midrate"), ["FX_NOW_EUR", "FX_NOW_CAD"])


def test_a_version_is_written_once_and_never_changed(tmp_path, monkeypatch):
    monkeypatch.setattr(yaml_jana, "folder", lambda: tmp_path)
    first = yaml_jana.write("fx-midrate")
    assert yaml_jana.write("fx-midrate") == first
    kept = first.read_bytes()
    second = yaml_jana.write("fx-midrate", ["FX_NOW_EUR", "FX_NOW_CAD"])
    assert (first.name, second.name) == ("fx-midrate-v1.yaml", "fx-midrate-v2.yaml")
    assert first.read_bytes() == kept and b"FX_NOW_CAD" in second.read_bytes()


# --- intent sets -------------------------------------------------------------------------------------------------------------------


def node(sets, mine=None):
    listed = {"intents": [{"intent_id": row["intent"], "canonical": True} for key in "MRKA" for row in sets[key]]}

    def fetch(url):
        if url.endswith("/engine/v1/intents"):
            return listed
        if "/address/" in url:
            return {"yamls": [{"registration_id": 9, "slug": "gantang-x", "activation_status": "active"}] if mine else []}
        return {"miner": {"supported_intents": mine or []}}
    return fetch


def write_sets(tmp_path, sets):
    path = tmp_path / "sets.json"
    path.write_text(json.dumps(sets))
    return path


def test_the_committed_sets_are_apart():
    assert semak_pisah.main(["--offline"]) == 0
    assert semak_pisah.main([], fetch=node(intent_sets())) == 0


def test_an_intent_in_two_sets_exits_1(tmp_path):
    sets = copy.deepcopy(intent_sets())
    sets["M"].append(dict(sets["K"][0]))
    assert semak_pisah.main(["--offline", "--set-file", str(write_sets(tmp_path, sets))]) == 1


def test_a_family_shared_by_two_sets_exits_1(tmp_path):
    sets = copy.deepcopy(intent_sets())
    sets["A"].append({"family": sets["M"][0]["family"], "intent": "SOMETHING_NEW_GENERAL"})
    assert semak_pisah.overlaps(sets)
    assert semak_pisah.main(["--offline", "--set-file", str(write_sets(tmp_path, sets))]) == 1


def test_a_copy_that_differs_exits_1(tmp_path):
    copy_path = tmp_path / "copy.json"
    copy_path.write_bytes(SET_FILE.read_bytes() + b" ")
    assert semak_pisah.main(["--offline", "--compare", str(copy_path)]) == 1
    copy_path.write_bytes(SET_FILE.read_bytes())
    assert semak_pisah.main(["--offline", "--compare", str(copy_path)]) == 0


def test_an_intent_the_node_does_not_know_exits_1():
    sets = intent_sets()
    fetch = node(sets)
    listing = fetch("x/engine/v1/intents")
    listing["intents"] = listing["intents"][1:]
    assert semak_pisah.main([], fetch=lambda url: listing if url.endswith("/intents") else fetch(url)) == 1


def test_our_wallet_carrying_an_evaluator_intent_exits_1():
    sets = intent_sets()
    assert semak_pisah.main(["--address", "0x" + "ab" * 20], fetch=node(sets, mine=[sets["M"][0]["intent"]])) == 0
    assert semak_pisah.main(["--address", "0x" + "ab" * 20], fetch=node(sets, mine=[sets["A"][0]["intent"]])) == 1


def test_an_unreadable_node_exits_2():
    def down(url):
        raise semak_pisah.Unreadable("down")
    assert semak_pisah.main([], fetch=down) == 2
    assert semak_pisah.main([], fetch=lambda url: ["unexpected"]) == 2


# --- status watcher ----------------------------------------------------------------------------------------------------------------


@pytest.fixture
def registered(tmp_path):
    records = Records(tmp_path / "daftar.jsonl")
    records.add(kind="result", service="fx-midrate", action="register", registration_id=812, sha="0x1", intents=["FX_NOW_EUR"], url="u", tx="t")
    return records, tmp_path / "status.jsonl"


def answers(state, position=1):
    def get(path):
        if path.endswith("/validation"):
            return 200, {"activation_status": "pending", "mode": "enforce", "intents": [{"intent_id": "FX_NOW_EUR", "state": state, "position": position}]}
        return 200, {"miner": {"activation_status": "pending", "rejection_reason": None, "retrying": False}}
    return get


def test_a_line_is_kept_only_when_the_judgement_changes(registered):
    records, status = registered
    quiet = {"out": lambda line: None}
    assert pantau.poll(records, status, get=answers("queued", 14), **quiet) == 1
    assert pantau.poll(records, status, get=answers("queued", 3), **quiet) == 0  # only the queue position moved
    assert pantau.poll(records, status, get=answers("rejected"), **quiet) == 1
    rows = [json.loads(line) for line in status.read_text().splitlines()]
    assert [row["intents"][0]["state"] for row in rows] == ["queued", "rejected"] and rows[0]["registration_id"] == 812


def test_a_429_skips_the_id_and_a_404_is_named(registered):
    records, status = registered
    lines = []

    def busy(path):
        raise pantau.Skip("429")
    assert pantau.poll(records, status, get=busy, out=lines.append) == 0 and "not read" in lines[0]
    assert pantau.poll(records, status, get=lambda path: (404, None), out=lines.append) == 1
    assert json.loads(status.read_text())["activation_status"] == "unknown_id"
