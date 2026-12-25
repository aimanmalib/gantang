"""The readers behind the wave-1 services: outcomes of tests and checks, the sides of a comparison, diffs, and the port factors of shipment-delay."""
import asyncio
import json
import re
from urllib.parse import parse_qs, urlsplit

import pytest

from app import run
from teras import katalog, larian, pelabuhan, sisi, tampalan
from teras.klien import Client
from ukur.rakaman import Replay

# --- Outcomes ------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("text", "named"), [
    ("test_login fails and test_logout passes", {"test_login": "failure", "test_logout": "success"}),
    ("FAILED tests/test_api.py::test_refresh", {"tests/test_api.py::test_refresh": "failure"}),
    ("test_a and test_b fail", {"test_a": "failure", "test_b": "failure"}),
    ("failing tests: test_x, test_y", {"test_x": "failure", "test_y": "failure"}),
    ("`checkout flow` timed out", {"checkout flow": "timed_out"}),
])
def test_names_take_the_outcome_written_next_to_them(text, named):
    assert larian.read(text).named() == named


def test_plain_check_names_count_only_when_checks_are_read():
    assert larian.read("build: success, lint: failure", checks=True).named() == {"build": "success", "lint": "failure"}
    assert larian.read("build: success, lint: failure").named() == {}


def test_a_negated_outcome_is_unknown_not_its_opposite():
    found = larian.read("test_sum no longer passes")
    assert found.named() == {} and found.loose
    tap = larian.read("not ok - test_c")  # TAP: the outcome comes first, so only the negation keeps it from reading as a pass
    assert tap.named() == {} and tap.loose


def test_a_question_about_an_outcome_is_not_a_result():
    assert larian.read("Did the CI checks pass for commit a1b2c3d?", checks=True).empty()
    assert larian.read("Did the checks pass? build: failure", checks=True).named() == {"build": "failure"}


def test_counts_and_everything_passing():
    found = larian.read("312 passed, 0 failed, 4 skipped")
    assert found.counts == {"success": 312, "failure": 0, "skipped": 4}
    assert larian.read("Previous build: 52 tests, all passed").all_pass
    assert not larian.read("not all tests passed").all_pass


def test_two_outcomes_for_one_name_are_named_as_a_conflict():
    assert larian.read("test_a passed. test_a failed.").conflicts == ["test_a"]


@pytest.mark.parametrize(("conclusions", "combined"), [
    (["success", "failure"], "failure"), (["success", "skipped"], "success"), (["skipped"], "skipped"), (["pending", "success"], "pending"),
    (["timed_out", "cancelled"], "timed_out"), (["neutral", "success"], "success"),
])
def test_failure_wins_and_skipped_checks_do_not_stop_a_success(conclusions, combined):
    assert larian.combined(conclusions) == combined


# --- Sides ---------------------------------------------------------------------------------------------------------------------------

MARKERS = {"after": ["after", "the change"], "before": ["before the change", "before", "on main"]}


def test_sides_start_at_their_marker_and_the_first_side_takes_the_opening():
    parts = sisi.split("test_a fails. On main test_a passed; after the change test_b fails.", MARKERS)
    assert parts == {"after": "test_a fails. after the change test_b fails.", "before": "On main test_a passed;"}


def test_a_longer_marker_wins_over_a_shorter_one_inside_it():
    assert sisi.split("Before the change test_a passed.", MARKERS)["before"] == "Before the change test_a passed."


# --- Diffs ---------------------------------------------------------------------------------------------------------------------------

ORIGINAL = "def add(a, b):\n    return a + b\n\n\ndef sub(a, b):\n    return a - b\n"
DIFF = "--- a/calc.py\n+++ b/calc.py\n@@ -4,3 +4,6 @@\n \n def sub(a, b):\n     return a - b\n+\n+def mul(a, b):\n+    return a * b\n"


def test_a_diff_applies_and_its_result_parses():
    (patch,) = tampalan.parse(DIFF)
    result, offsets, problem = tampalan.apply(ORIGINAL, patch, 3)
    assert problem is None and offsets == [0] and "def mul" in result and tampalan.syntax("calc.py", result) is None


def test_a_hunk_moved_by_two_lines_applies_with_an_offset():
    (patch,) = tampalan.parse(DIFF)
    assert tampalan.apply("# one\n# two\n" + ORIGINAL, patch, 3)[1] == [2]
    assert tampalan.apply("\n" * 5 + ORIGINAL, patch, 3)[2]  # five lines away is past the allowed three


def test_hunks_that_do_not_add_up_are_named():
    assert "more lines" in tampalan.parse("@@ -1,1 +1,1 @@\n-a\n+b\n c\n")[0].problems[0]
    assert "header says" in tampalan.parse("@@ -1,3 +1,3 @@\n-a\n+b\n")[0].problems[0]


def test_syntax_is_checked_without_running_anything(tmp_path):
    marker = tmp_path / "ran"
    code = f"open({str(marker)!r}, 'w').write('x')\nraise SystemExit(3)\n"
    assert tampalan.syntax("evil.py", code) is None and not marker.exists()
    assert "line 1" in tampalan.syntax("bad.py", "def f(:\n")
    assert "JSON" in tampalan.syntax("x.json", "{")


def test_patch_check_keeps_the_indentation_of_a_diff():
    case = next(c for c in json.load(open("ujian/emas/patch-check.json", encoding="utf-8")) if c["id"] == "diff-applies-and-parses")
    body = asyncio.run(run(katalog.live()["patch-check"], case["params"], Replay()))
    assert {"name": "applies to calc.py", "conclusion": "success", "detail": "applies exactly"} in body["checks"]


# --- Ports ---------------------------------------------------------------------------------------------------------------------------


class Ports(Client):
    """A port with one disruption event and a stormy forecast, without the network."""

    def __init__(self, gust=90, km=40):
        super().__init__()
        self.gust, self.km, self.urls = gust, km, []

    def now(self):
        import datetime as dt
        return dt.datetime(2026, 12, 25, tzinfo=dt.UTC)

    async def _http(self, method, url, headers, body):
        self.urls.append(url)
        if "PortWatch_ports_database" in url:
            rows = [{"attributes": {"portid": "port9", "portname": "Testport", "lat": 1.0, "lon": 2.0}}] if "TESTPORT" in url else []
            return 200, json.dumps({"features": rows}).encode()
        if "disruptions_with_ports" in url:
            event = {"eventid": 1, "eventname": "Storm X", "fromdate": 1798416000000, "todate": 1798848000000, "distance_km": self.km}
            return 200, json.dumps({"features": [{"attributes": event}]}).encode()
        days = [f"2026-12-{d}" for d in range(25, 32)]
        return 200, json.dumps({"daily": {"time": days, "wind_gusts_10m_max": [20, 30, self.gust, 25, 20, 20, 20]}}).encode()


def ship(client):
    question = "Container shipment to Testport, ETA 2026-12-30, deadline 2027-01-02, carrier on-time rate 80 %."
    return asyncio.run(run(katalog.live()["shipment-delay"], {"question": question}, client))


def test_a_disruption_and_a_storm_at_the_port_raise_the_odds():
    calm, stormy = ship(Ports(gust=40, km=900)), ship(Ports())
    assert calm["factors"] == ["time buffer only"]
    assert [f.split(" near")[0].split(" up to")[0] for f in stormy["factors"]] == ["Storm X", "gusts"]
    odds = 0.25 * 2.0 * 1.5  # on-time 80 % -> odds 0.25; disruption × 2; gust × 1.5
    assert stormy["delay_probability"] == round(odds / (1 + odds) * 2.718281828459045 ** (-3 / 5), 4)


def test_a_port_name_cannot_break_out_of_the_query():
    assert pelabuhan.safe_name("Rotterdam' OR 1=1 --") == "ROTTERDAM'' OR  --"
    client = Ports()
    asyncio.run(run(katalog.live()["shipment-delay"], {"question": "Ship to Rotter'dam; DROP, ETA 2026-12-30, deadline 2027-01-02."}, client))
    wheres = [parse_qs(urlsplit(url).query)["where"][0] for url in client.urls if "PortWatch_ports_database" in url]
    assert wheres and all(re.fullmatch(r"UPPER\(portname\) ?(?:=|LIKE) ?'(?:[^']|'')*'", where) for where in wheres), wheres


def test_a_wrong_enum_or_list_fails_a_golden_case():
    from ukur.gerbang import wrong
    body = {"answer": "x", "verdict": "pass", "method": "m", "evidence": [], "confidence": 0.99, "limits": [], "version": "1", "failing_tests": ["a"]}
    assert wrong({"expected": {"verdict": "pass", "failing_tests": ["a"]}}, body) == []
    assert wrong({"expected": {"verdict": "fail"}}, body) and wrong({"expected": {"failing_tests": ["a", "b"]}}, body)
    assert wrong({"expected": {"value": 1.0}}, body | {"value": True})  # a bool is not a number


def test_names_after_except_did_not_pass():
    found = larian.read("All checks have passed except codeql, which failed.", checks=True)
    assert found.all_pass and found.named() == {"codeql": "failure"} and not found.loose


def test_counts_with_a_word_between_and_in_the_plural():
    assert larian.read("before the upgrade 14 tests also failed").counts == {"failure": 14}
    assert larian.read("CI on main: 0 failures").counts == {"failure": 0}


def ask(name, question):
    return asyncio.run(run(katalog.live()[name], {"question": question}, Replay()))


def test_the_same_failure_count_before_and_after_is_not_certain():
    body = ask("test-regression", "CI on main: 2 failures. On the PR: 2 failures.")
    assert body["regression_found"] is False and body["confidence"] < 0.9


def test_two_energies_over_one_unstated_period_give_a_pue_but_no_power():
    body = ask("datacenter-pue", "The site consumed 12 GWh last year with IT at 8 GWh.")
    assert body["pue"] == 1.5 and body["power_kw"] is None
    alone = ask("datacenter-pue", "The facility used 900 MWh.")
    assert alone["power_kw"] is None and alone["verdict"] == "not_computed" and alone["confidence"] < 0.9


def test_a_label_is_not_read_past_another_figure():
    body = ask("datacenter-pue", "Our data center uses 5 MW overall, of which 4 MW goes to IT equipment. What is the PUE?")
    assert (body["total_power_kw"], body["it_power_kw"], body["pue"], body["confidence"]) == (5000, 4000, 1.25, 0.99)
    body = ask("datacenter-pue", "Site Dublin-4 measured 3.3 MW at the utility meter against 2.2 MW of critical load.")
    assert (body["total_power_kw"], body["it_power_kw"], body["confidence"]) == (3300, 2200, 0.99)
    clash = ask("datacenter-pue", "The facility draws 5 MW overall 4 MW to IT.")
    assert clash["confidence"] < 0.9 and "has 'total' before it and 'it' after it" in clash["limits"][0]


def test_two_different_totals_are_named_not_added():
    body = ask("datacenter-pue", "The meter read 2 MW on Monday and the utility meter read 2.4 MW on Tuesday; IT is 1.6 MW.")
    assert body["total_power_kw"] == 2000 and body["confidence"] < 0.9 and "two different total readings" in body["limits"][0]


def test_a_pue_asked_for_and_not_computed_is_not_certain():
    body = ask("datacenter-pue", "Hall 3 has 900 kW of IT load. What is the PUE?")
    assert body["pue"] is None and body["confidence"] < 0.9 and "cannot be worked out" in body["limits"][0]


def test_a_named_mode_beats_container_and_two_modes_are_not_certain():
    assert ask("shipment-delay", "Rail container shipment, 3 days of slack.")["mode"] == "rail"
    both = ask("shipment-delay", "Containers go by rail then truck, 2 days of buffer.")
    assert both["mode"] == "rail" and both["confidence"] < 0.9 and "more than one transport mode" in both["limits"][0]


def test_a_marker_after_its_words_takes_them():
    sides = sisi.split("test_x failed before the patch and fails after it.", {"after": ["after"], "before": ["before the patch"]}, trailing=True)
    assert sides == {"after": "and fails after it.", "before": "test_x failed before the patch"}
    assert larian.pronoun("test_search failed before and it still fails") == "test_search failed before and test_search still fails"
    assert larian.pronoun("test_a and test_b passed but fails") == "test_a and test_b passed but fails"


def test_a_head_noun_is_no_label_and_the_word_joined_to_the_figure_names_it():
    body = ask("datacenter-pue", "IT load: 750 kW. Facility load: 1,050 kW.")
    assert (body["total_power_kw"], body["it_power_kw"], body["pue"]) == (1050, 750, 1.4)
    mixed = ask("datacenter-pue", "Total IT load is 800 kW.")
    assert mixed["it_power_kw"] == 800 and mixed["total_power_kw"] is None
    rated = ask("datacenter-pue", "Rack R12 has 20 servers at 450 W each. The rack is rated 10 kW.")
    assert rated["power_kw"] == 9 and rated["confidence"] == 0.99 and {r["label"] for r in rated["readings"]} == {"it", "rating"}
