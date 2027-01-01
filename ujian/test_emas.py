"""Golden cases: the service agrees with the second path, on recorded sources."""
import ast
import asyncio
import json
from pathlib import Path

import pytest

from app import run
from teras import balasan, katalog
from ukur import (
    laluan_kedua,
    laluan_kedua_3c,
    laluan_kedua_4b,
    laluan_kedua_5,
    laluan_kedua_6,
    laluan_kedua_7,
    laluan_kedua_8,
    laluan_kedua_9,
    laluan_kedua_10,
    laluan_kedua_11,
    laluan_kedua_12,
    laluan_kedua_13,
    laluan_kedua_14,
    laluan_kedua_15,
    laluan_kedua_16,
    laluan_kedua_r,
)
from ukur.gerbang import wrong
from ukur.rakaman import Replay

FOLDER = Path(__file__).resolve().parent / "emas"
FILES = {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in sorted(FOLDER.glob("*.json"))}
CASES = [pytest.param(name, case, id=f"{name}:{case['id']}") for name, cases in FILES.items() for case in cases]

BUILT = katalog.live() | katalog.spare()


def ask(name, params, drop=()):
    return asyncio.run(run(BUILT[name], params, Replay(name, drop)))


def test_every_built_service_has_golden_cases():
    assert set(BUILT) <= set(FILES)
    for name, cases in FILES.items():
        assert len(cases) >= 10 and sum(bool(case.get("edge")) for case in cases) >= 3, name
        assert len({case["id"] for case in cases}) == len(cases), name


@pytest.mark.parametrize(("name", "case"), CASES)
def test_golden_case(name, case):
    body = ask(name, case["params"])
    assert wrong(case, body) == [], body["answer"]


@pytest.mark.parametrize(("name", "case"), CASES)
def test_expected_values_come_from_the_second_path(name, case):
    assert laluan_kedua.expected(name, Replay(name).data, case) == case.get("expected")


def test_second_path_imports_nothing_from_the_services():
    for part, allowed in (
            (laluan_kedua, {"ukur.laluan_kedua_3c", "ukur.laluan_kedua_4b", "ukur.laluan_kedua_5", "ukur.laluan_kedua_6",
                            "ukur.laluan_kedua_7", "ukur.laluan_kedua_8", "ukur.laluan_kedua_9", "ukur.laluan_kedua_10", "ukur.laluan_kedua_11",
                            "ukur.laluan_kedua_12", "ukur.laluan_kedua_13", "ukur.laluan_kedua_14", "ukur.laluan_kedua_r"}),
            (laluan_kedua_3c, set()), (laluan_kedua_4b, set()), (laluan_kedua_5, set()), (laluan_kedua_6, set()),
            (laluan_kedua_7, set()), (laluan_kedua_8, set()), (laluan_kedua_9, set()), (laluan_kedua_10, set()), (laluan_kedua_11, set()), (laluan_kedua_12, set()),
            (laluan_kedua_13, set()), (laluan_kedua_14, {"ukur.laluan_kedua_15", "ukur.laluan_kedua_16"}), (laluan_kedua_15, set()), (laluan_kedua_16, set()),
            (laluan_kedua_r, set())):
        tree = ast.parse(Path(part.__file__).read_text(encoding="utf-8"))
        names = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
        names |= {f"{node.module}.{alias.name}" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) for alias in node.names}
        assert not {name for name in names if name.split(".")[0] in ("servis", "teras", "app", "ukur")} - allowed


def test_same_question_same_numbers():
    for name, cases in FILES.items():
        assert ask(name, cases[0]["params"]) == ask(name, cases[0]["params"])


def test_rate_falls_back_to_central_banks_when_the_chains_are_down():
    body = ask("fx-midrate", {"currency": "EUR"}, drop=("rpc", "drpc"))
    assert body["evidence"][0]["source"].startswith("European Central Bank")
    assert body["rate"] == pytest.approx(2 / (1.0678 + 1.5344 / 1.4377), rel=1e-6)   # the mean of the two banks, ECB and Bank of Canada, both of 23 December
    assert any("No on-chain feed" in line for line in body["limits"])


def test_nothing_is_invented_when_every_source_is_down():
    for name, params in (("fx-midrate", {"currency": "EUR"}), ("dns-records", {"name": "example.com", "record_type": "MX"})):
        body = ask(name, params, drop=("http", "dns:"))
        assert balasan.problems(body) == []
        assert body["verdict"] == "source_unavailable" and body["confidence"] == 0
        assert not {"rate", "has_record", "value"} & set(body)
