"""The record of the blind check: frozen questions, complete judgements, and the newest round decides."""
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("juri_buta", ROOT / "skrip" / "juri_buta.py")
juri = importlib.util.module_from_spec(spec)
spec.loader.exec_module(juri)
CFG = json.loads(juri.CONFIG.read_text(encoding="utf-8"))


def folder(root, name, results, at="2026-12-28T12:00:00+00:00"):
    """A round with one service, judged as given."""
    numbers = range(1, len(results) + 1)
    questions = json.dumps([{"n": n, "question": f"Question {n}?", "params": {}, "expect": "answer", "reference_plan": "count"} for n in numbers]).encode()
    replies = [{"n": n, "asked_at": at, "error": None, "reply": {"answer": f"Answer {n}.", "confidence": 0.9, "version": "1.0.0"}} for n in numbers]
    judged = [{"n": n, "result": result, "reference": "7", "reference_source": "computed", "note": ""} for n, result in zip(numbers, results, strict=True)]
    held = {"q": questions, "a": json.dumps({"questions_sha256": hashlib.sha256(questions).hexdigest(), "rows": replies}).encode(), "j": json.dumps(judged).encode()}
    for part, raw in held.items():
        (root / part).mkdir(parents=True, exist_ok=True)
        (root / part / f"{name}.json").write_bytes(raw)
    return root


GOOD, POOR = ["right"] * 4 + ["wrong"], ["right"] * 3 + ["wrong", "not_answered"]


def test_a_service_below_the_limit_is_named_and_not_claimed(tmp_path):
    folder(tmp_path, "alpha", GOOD)
    found = juri.build([folder(tmp_path, "beta", POOR)], CFG)
    assert found["not_claimed"] == ["beta"] and found["services_passed"] == 1
    assert found["rounds"][0] | {"from": 0, "to": 0} == {"round": 1, "services": 2, "questions": 10, "right": 7, "from": 0, "to": 0}


def test_the_newest_round_decides_and_the_first_one_stays_in_the_record(tmp_path):
    one, two = folder(tmp_path / "1", "alpha", POOR), folder(tmp_path / "2", "alpha", GOOD)
    held = juri.build([one, two], CFG)["services"][0]
    assert (held["held_to_round"], held["right"], held["claimed"]) == (2, 4, True)
    assert [row["right"] for row in held["rounds"]] == [3, 4]
    assert juri.build([two, one], CFG)["not_claimed"] == ["alpha"]


def test_a_signed_token_is_told_by_length_and_fingerprint():
    token = ".".join(["eyJ" + "hbGciOiJFUzI1NiJ9", "a" * 20, "b" * 20])
    told = f"[signed token, {len(token)} characters, SHA-256 {hashlib.sha256(token.encode()).hexdigest()[:12]}]"
    assert juri.shown([["text", f"Is {token} genuine?"], 5]) == [["text", f"Is {told} genuine?"], 5]
    assert juri.shown("eyJ is how such a token begins.") == "eyJ is how such a token begins."


def test_a_void_question_does_not_count_as_right(tmp_path):
    assert juri.build([folder(tmp_path, "alpha", ["right"] * 3 + ["void"] * 2)], CFG)["not_claimed"] == ["alpha"]


def test_questions_changed_after_asking_are_refused(tmp_path):
    path = folder(tmp_path, "alpha", GOOD) / "q" / "alpha.json"
    path.write_text(path.read_text().replace("Question 5?", "An easier question?"))
    with pytest.raises(juri.Unfit, match="changed after"):
        juri.build([tmp_path], CFG)


@pytest.mark.parametrize("results, said", [(["right"] * 4, "not 5 questions"), (["right"] * 4 + ["fine"], "unknown result")])
def test_an_incomplete_or_unknown_judgement_is_refused(tmp_path, results, said):
    with pytest.raises(juri.Unfit, match=said):
        juri.build([folder(tmp_path, "alpha", results)], CFG)


def test_the_kept_record_agrees_with_itself():
    held = json.loads((ROOT / CFG["record"]).read_text(encoding="utf-8"))
    assert held["needed"] == CFG["needed"]
    for one in held["services"]:
        newest = one["rounds"][-1]
        assert one["right"] == newest["right"] == sum(row["result"] == "right" for row in newest["rows"])
        assert one["claimed"] == (one["right"] >= CFG["needed"]) == (one["service"] not in held["not_claimed"])
    for number, total in enumerate(held["rounds"], 1):
        rows = [row for one in held["services"] for part in one["rounds"] if part["round"] == number for row in part["rows"]]
        assert (len(rows), sum(row["result"] == "right" for row in rows)) == (total["questions"], total["right"])
