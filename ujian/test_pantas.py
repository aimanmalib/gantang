"""The yardstick for long questions itself: one crowded moment is forgiven, slow work is not."""
from types import SimpleNamespace

import pytest

from ujian import pantas


def clock(monkeypatch, *costs):
    """A processor clock on which the tries cost what the test says."""
    ticks = [0.0]
    for cost in costs:
        ticks += [ticks[-1] + cost, ticks[-1] + cost]
    left = iter(ticks)
    monkeypatch.setattr(pantas, "time", SimpleNamespace(process_time=lambda: next(left)))


def test_one_crowded_moment_is_measured_again(monkeypatch):
    clock(monkeypatch, 4, 0.5)
    asked = []
    pantas.within(1.5, asked.append, "abcdef")
    assert asked == ["abcdef", "abcde"]


def test_slow_work_fails_after_the_last_try(monkeypatch):
    clock(monkeypatch, 4, 3, 1.5)
    asked = []
    with pytest.raises(AssertionError, match="1.50 s of processor time at best in 3 tries"):
        pantas.within(1.5, asked.append, "abcdef")
    assert asked == ["abcdef", "abcde", "abcd"]


def test_a_wrong_answer_is_never_asked_again(monkeypatch):
    clock(monkeypatch, 4, 0.5)

    def work(_):
        raise AssertionError("wrong")
    with pytest.raises(AssertionError, match="wrong"):
        pantas.within(1.5, work, "abcdef")
