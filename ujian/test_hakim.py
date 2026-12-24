"""The local judge's sheet and verdict. The model itself runs elsewhere; here its scores are given."""
import hashlib
import json

import pytest

from teras import katalog
from ukur import hakim, helaian

CFG = helaian.config()


def held(rows):
    return {"judge": "foundation", "seconds_per_text": 1.0, "rows": [{"case": str(i), "ours": o, "good": g, "bad": b} for i, (o, g, b) in enumerate(rows)]}


def test_halfway_passes_and_just_below_does_not():
    found = helaian.verdict(held([(1.0, 2.0, 0.0), (0.99, 2.0, 0.0)]), CFG)
    assert found["passed"] == 1 and found["failed_cases"] == ["1"]


def test_eight_of_ten_are_enough_and_seven_are_not():
    fine, poor = (2.0, 2.0, 0.0), (0.0, 2.0, 0.0)
    assert helaian.verdict(held([fine] * 8 + [poor] * 2), CFG)["ok"] is True
    assert helaian.verdict(held([fine] * 7 + [poor] * 3), CFG)["ok"] is False
    assert helaian.verdict(held([fine] * 9), CFG)["ok"] is False, "nine cases are too few"


def test_a_judge_that_prefers_the_bad_answer_is_named():
    found = helaian.verdict(held([(1.0, 0.0, 1.0), (1.0, 1.0, 0.0)]), CFG)
    assert found["good_above_bad"] == 1 and found["judge_wrong_on"] == ["0"]


def test_scores_of_another_sheet_are_refused(tmp_path):
    sheet, scores = tmp_path / "sheet.json", tmp_path / "scores.json"
    sheet.write_text("{}")
    scores.write_text(json.dumps({"sheet_sha256": hashlib.sha256(b"{}").hexdigest(), "services": {"x": held([(1, 1, 0)] * 10)}}))
    assert helaian.read(sheet, scores, CFG)["x"]["ok"] is True
    sheet.write_text("{ }")
    with pytest.raises(ValueError, match="another sheet"):
        helaian.read(sheet, scores, CFG)


@pytest.mark.parametrize("name", sorted(path.stem for path in helaian.FOLDER.glob("*.json")))
def test_every_judged_case_is_a_golden_case_with_our_own_answer(name):
    rows = helaian.rows(name)
    assert name in katalog.live() and len(rows) >= CFG["cases_min"] and len({row["case"] for row in rows}) == len(rows)
    for row in rows:
        assert row["question"] and row["ours"] and row["reference"] and row["good"] != row["bad"], row["case"]


class Matrix:
    """Just enough of a tensor for `deltas`."""

    def __init__(self, rows):
        self.rows = rows

    def __matmul__(self, other):
        return Matrix([[sum(a * b for a, b in zip(row, column, strict=True)) for column in zip(*other.rows, strict=True)] for row in self.rows])

    def __rmul__(self, scale):
        return Matrix([[scale * value for value in row] for row in self.rows])

    @property
    def T(self):  # noqa: N802
        return Matrix([list(column) for column in zip(*self.rows, strict=True)])


def test_an_adapter_adds_scaled_b_times_a_and_replaces_the_head():
    package = {"layer.3.attn.query.A": Matrix([[1], [2], [3]]), "layer.3.attn.query.B": Matrix([[10, 20]]),
               "head.weight": Matrix([[1, 2], [3, 4]]), "head.bias": "bias"}
    add, head = hakim.deltas({"alpha": "2", "rank": "1"}, package)
    assert {name: tensor.rows for name, tensor in add.items()} == {
        "deberta.encoder.layer.3.attention.self.query_proj.weight": [[20, 40, 60], [40, 80, 120]]}  # (out, in) = (2, 3)
    assert head["classifier.weight"].rows == [[1, 3], [2, 4]] and head["classifier.bias"] == "bias"


def test_an_unknown_part_of_an_adapter_is_an_error():
    with pytest.raises(KeyError):
        hakim.deltas({"alpha": "1", "rank": "1"}, {"layer.0.ffn.dense.A": Matrix([[1]])})


def test_an_adapter_is_fetched_over_https_only(tmp_path):
    with pytest.raises(ValueError, match="https"):
        hakim.fetch_adapter({"hash": "ab", "url": "http://example.com/x"}, {**CFG, "adapters": str(tmp_path)})
