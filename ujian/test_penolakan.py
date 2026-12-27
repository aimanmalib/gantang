"""teras.pantau --open: a refusal is open until its service is updated or replaced."""
import json

import pytest

from teras import pantau
from teras.daftar import Records

REFUSED = {"service": "a", "registration_id": 1, "activation_status": "rejected", "at": "2026-12-27T02:04:00+00:00", "rejection_reason": "failed",
           "intents": [{"intent_id": "X", "state": "rejected", "decided_at": "2026-12-27T01:55:00Z", "reason": "1 of 4"}]}


def sent(name, at, kind="result"):
    return {"kind": kind, "service": name, "at": at}


@pytest.mark.parametrize(("row", "log", "count"), [
    ({}, [sent("a", "2026-12-26T00:00:00+00:00")], 1), ({}, [sent("a", "2026-12-27T01:56:00+00:00")], 0), ({}, [sent("b", "2026-12-27T01:56:00+00:00")], 1),
    ({}, [sent("a", "2026-12-27T01:56:00+00:00", "intent")], 1), ({}, [sent("spare", "2026-12-25T00:00:00+00:00")], 0),
    ({"activation_status": "active"}, [], 1),   # a second intent that failed beside one that lives
    ({"intents": []}, [], 1), ({"intents": [], "activation_status": "active"}, [], 0)])
def test_open_refusals(row, log, count):
    assert len(pantau.open_refusals({"a": REFUSED | row}, log, {"a": "spare"})) == count


def test_the_command_ends_with_1_while_one_is_open(tmp_path, monkeypatch, capsys):
    records, status = Records(tmp_path / "sent.jsonl"), tmp_path / "status.jsonl"
    status.write_text(json.dumps(REFUSED) + "\n", encoding="utf-8")
    monkeypatch.setattr(pantau, "poll", lambda *a, **k: pytest.fail("the node was asked"))
    monkeypatch.setattr(pantau, "registration", lambda: {"records": records.path, "status": status, "board": tmp_path / "board"})
    assert pantau.main(["--terbuka"]) == 1 and "OPEN: a X: 1 of 4" in capsys.readouterr().out
    records.add(kind="result", service="a", registration_id=1, sha="0x", intents=["X"])
    assert pantau.main(["--open"]) == 0 and "1 with a refusal, 0 without an action" in capsys.readouterr().out
