"""patch-check reads the public CI record; datacenter-pue reads data rows and answers what was asked (decisions D46, D47). Every question here was once
answered wrongly, or is a form that must stay doubtful."""
import asyncio
import json
import time
from pathlib import Path

import pytest

from app import run
from teras import ci, katalog, telemetri
from teras.klien import Client, SourceDown
from ujian import ulangan
from ukur.rakaman import Replay


def ask(name, question, client=None, **more):
    return asyncio.run(run(katalog.live()[name], {"question": question, **more}, client or Replay()))


class Host(Client):
    """A CI host that answers from a table of paths; anything else is 404."""

    def __init__(self, pages, status=None):
        super().__init__()
        self.pages, self.status, self.asked = pages, status, []

    async def _http(self, method, url, headers, body):
        self.asked.append(url)
        if self.status:
            return self.status, b"{}"
        page = self.pages.get(url.split("?")[0].split("/", 3)[3])
        return (200, json.dumps(page).encode()) if page is not None else (404, b'{"message": "Not Found"}')


SHA = "76dfda3dbbe33933fa68700320ad889a3b97aa6a"


def commit(*runs, statuses=()):
    return {f"repos/o/r/commits/{SHA}/check-runs": {"total_count": len(runs), "check_runs": [
        {"name": name, "status": "completed" if done else "in_progress", "conclusion": done} for name, done in runs]},
        f"repos/o/r/commits/{SHA}/status": {"sha": SHA, "state": "pending", "statuses": [{"context": c, "state": s} for c, s in statuses]}}


@pytest.mark.parametrize(("runs", "statuses", "conclusion", "passed"), [
    ([("a", "success"), ("b", "skipped")], [], "success", True),
    ([("a", "success"), ("b", "failure")], [], "failure", False),
    ([("a", "success")], [("legacy", "error")], "failure", False),
    ([("a", "success"), ("b", None)], [], "pending", False),
    ([("a", "timed_out"), ("b", "cancelled")], [], "timed_out", False),
    ([], [], None, None),
])
def test_every_check_of_a_commit_counts(runs, statuses, conclusion, passed):
    body = ask("patch-check", f"Did CI pass for o/r@{SHA}?", Host(commit(*runs, statuses=statuses)))
    assert (body["conclusion"], body["passed"], body["commit"]) == (conclusion, passed, SHA)


@pytest.mark.parametrize(("text", "ref"), [
    ("https://github.com/o/r/actions/runs/123456/attempts/2", ci.Ref("github", "run", "o/r", "123456", "2")),
    ("https://github.com/o/r/actions/runs/123456/job/987", ci.Ref("github", "job", "o/r", "987")),
    ("see https://github.com/o/r/pull/12/files.", ci.Ref("github", "pull", "o/r", "12")),
    ("PR #12 on o/r", ci.Ref("github", "pull", "o/r", "12")),
    ("o/r#12", ci.Ref("github", "pull", "o/r", "12")),
    ("commit 76dfda3 in o/r", ci.Ref("github", "commit", "o/r", "76dfda3")),
    ("run 38751178422 in fastapi/fastapi", ci.Ref("github", "run", "fastapi/fastapi", "38751178422")),
    ("https://gitlab.com/g/s/p/-/merge_requests/7", ci.Ref("gitlab", "pull", "g/s/p", "7")),
    ("commit 76dfda3 in src/app.py", None),
    ("o/r@../../users/x", None),
    ("o/..@main", None),
    ("lint and/or build failed", None),
])
def test_what_a_question_points_at(text, ref):
    assert ci.find(text)[0] == ref


def test_only_the_configured_hosts_are_read():
    host = Host({})
    for question in ("Did https://evil.example/o/r/actions/runs/123456 pass?", "Did http://127.0.0.1/o/r/pull/1 pass?", "o/r@main%2F..%2Fx passed?",
                     f"https://github.com/o/r/commit/{SHA}?x=//evil.example/ ok?"):
        ask("patch-check", question, host)
    assert host.asked and all(url.startswith(("https://api.github.com/repos/", "https://gitlab.com/api/v4/projects/")) for url in host.asked)


def test_a_source_that_is_down_or_refuses_is_no_verdict():
    body = ask("patch-check", "Did CI pass for o/r@main?", Host({}, status=403))
    assert body["verdict"] == "source_unavailable" and "passed" not in body


def test_results_in_the_question_win_over_a_repository_that_holds_none():
    body = ask("patch-check", "Checks for o/r@3f2c1d9: build: success, lint: failure. Did they pass?", host := Host({}))
    assert body["conclusion"] == "failure" and not host.asked


def test_a_claim_is_compared_with_the_record():
    body = ask("patch-check", f"Our bot says o/r@{SHA} passed. True?", Host(commit(("unit", "failure"))))
    assert body["passed"] is False and "The question says success" in body["answer"]


@pytest.mark.parametrize(("question", "conclusion"), [
    ('{"name":"system-tests","head_sha":"c0ffee1234","status":"completed","conclusion":"timed_out"} Did it pass?', "timed_out"),
    ('{"job":"t","tests":{"passed":640,"failed":0},"coverage":{"covered_lines":1176,"total_lines":1500,"fail_under":80}} Conclusion?', "failure"),
    ("Attempt 1: test (ubuntu) failure - ECONNRESET\nAttempt 2 (re-run, same commit): test (ubuntu) success\nFinal result?", "success"),
    ("python 3.12: success\npython 3.15-dev: failure (continue-on-error: true)\nWhat is the run's conclusion?", "success"),
    ("- typecheck: success\n- unit: success\n- integration: queued (waiting for a runner)\nCan I merge?", "pending"),
    ("Reason: OOMKilled\nExit Code: 137\nThe log stops at 'Running 57 of 130 tests'. Did it pass?", "failure"),
    ('Run 311 shows: "Canceling since a higher priority waiting request for ci-x exists". Conclusion?', "cancelled"),
])
def test_machine_written_summaries(question, conclusion):
    assert ask("patch-check", question)["conclusion"] == conclusion


@pytest.mark.parametrize(("question", "verdict"), [
    ("On Monday the tests failed. After the fix was pushed on Tuesday, all tests passed. What is the current state of CI?", "passed"),
    ("The nightly run had 3 failures before the patch and none after the patch. Does the patch fix the failures?", "passed"),
    ("There were 5 failures before the fix and 2 after the fix. Did the fix work?", "failure"),
    ("All tests passed on Monday. After the refactor was pushed on Tuesday, the tests failed. What is the current state of CI?", "failure"),
])
def test_only_the_result_after_the_change_counts(question, verdict):
    """Regression: the failures from before the fix were reported as the state of CI, at full confidence."""
    assert ask("patch-check", question)["verdict"] == verdict


@pytest.mark.parametrize(("question", "start"), [
    ("A site advertises a PUE under 1.2. It used 910,000 kWh in total and the IT equipment 780,000 kWh. Does it live up to the advert?", "Yes"),
    ("PDU-3A. 3-phase, 400 V line-to-line, 32 A per phase, pf 0.9. kW?", "PDU-3A draws 19.95 kW"),
    ("Which racks are above our 8 kW cap?\n| rack | kW |\n|---|---|\n| E01 | 7.9 |\n| E02 | 8.3 |\n| E04 | 8.0 |\n| E05 | 9.2 |", "2 of 4 readings are over 8 kW: E02"),
    ("UPS-N2 is rated at 500 kW and showed 412 kW. No UPS may be loaded beyond 80% of its rating. Did we break the policy?", "Yes, UPS-N2 carries 412 kW, 82.4%"),
    ("Which site has the best PUE?\nsite; total_kW; IT_kW\nOslo; 660; 550\nMadrid; 1120; 800", "Oslo has the best (lowest) PUE at 1.2"),
    ("Supply air rose above 27 °C at 11:05 and dropped back below 27 °C at 11:50. It may not stay above for more than 30 consecutive minutes. Breached?", "Yes"),
    ("Rack G7 has 3.8 kW of load and a 6 kW allocation. Can we add a server that needs 2.5 kW without going over?", "No, 3.8 kW + 2.5 kW = 6.3 kW"),
    ("Rack D03 power has dropped 20%.\nBefore: 10.0 kW\nAfter: 8.5 kW\nTrue or false?", "No"),
])
def test_the_first_words_answer_the_question(question, start):
    body = ask("datacenter-pue", question)
    assert body["answer"].startswith(start), body["answer"]


def test_a_question_is_not_a_claim_and_only_the_results_after_a_patch_count():
    assert "question says" not in ask("patch-check", f"Was everything green for o/r@{SHA}?", Host(commit(("unit", "failure"))))["answer"]
    body = ask("patch-check", "Before patch: 3 failed (test_a, test_b, test_c), 97 passed\nAfter patch: 100 passed\nDid it pass?")
    assert body["conclusion"] == "success"


def test_a_percentage_that_is_a_limit_is_not_a_claim():
    body = ask("datacenter-pue", "The hall load rose from 100 kW to 120 kW. Did it rise by more than 10%?")
    assert body["answer"].startswith("Yes, the figure rose") and "not 10%" not in body["answer"]


def test_no_reading_is_named_as_such():
    body = ask("datacenter-pue", "What is the inlet temperature of cabinet 0412 right now?", facility="cabinet 0412")
    assert body["verdict"] == "insufficient_input" and "contains no reading" in body["answer"]


def test_a_thousands_comma_is_not_a_list():
    assert telemetri.read("The meter advanced by 4,380,000 kWh in 2025.")[0] == []


@pytest.mark.parametrize(("name", "part"), [(name, part) for name, parts in (("datacenter-pue", ulangan.TELEMETRY), ("patch-check", ulangan.CI)) for part in parts])
def test_repeated_fragments_cost_little(name, part):
    started = time.process_time()
    body = ask(name, (part * 8000)[:8000])
    assert body["verdict"] != "error" and time.process_time() - started < 2


def test_a_run_whose_jobs_cannot_be_read_still_has_its_conclusion():
    class Half(Host):
        async def _http(self, method, url, headers, body):
            return (500, b"") if "/jobs" in url else await super()._http(method, url, headers, body)

    page = {"name": "CI", "status": "completed", "conclusion": "failure", "head_sha": SHA, "html_url": "https://github.com/o/r/actions/runs/123456"}
    body = ask("patch-check", "https://github.com/o/r/actions/runs/123456 ok?", Half({"repos/o/r/actions/runs/123456": page}))
    assert body["conclusion"] == "failure" and any("list of jobs was not available" in line for line in body["limits"])


def test_source_down_is_not_swallowed_by_the_reader():
    with pytest.raises(SourceDown):
        asyncio.run(ci.look_up(Host({}, status=500), ci.Ref("github", "commit", "o/r", "main")))


@pytest.mark.parametrize(("name", "param", "file"), [("datacenter-pue", "facility", "ayat-telemetri.json"), ("patch-check", "patch", "ayat-ci.json")])
def test_questions_written_without_seeing_the_code(name, param, file):
    """Three sets of questions, each written by someone who had not seen the readers; every answer below was compared with the writer's own."""
    wrong = []
    for case in json.loads((Path(__file__).parent / file).read_text(encoding="utf-8")):
        body = ask(name, case["question"], **{param: case[param]})
        if not body["answer"].startswith(case["starts"]) or (body["verdict"], body["confidence"]) != (case["verdict"], case["confidence"]):
            wrong.append((case["question"][:80], body["verdict"], body["answer"][:160]))
    assert not wrong, wrong


@pytest.mark.parametrize(("question", "start"), [
    ("Sensor log for env01: 04:12 22.9 °C, 04:13 -127.0 °C, 04:14 23.1 °C. What was the average?", "The average temperature is 23 °C over 2 readings"),
    ("Pod 4 was at 26.8 at 14:00, 27.6 at 14:05, 27.9 at 14:10 and 26.7 at 14:15. It must not be above 27 °C for more than 15 minutes in a row. Broken?", "No"),
])
def test_rows_without_a_unit_and_broken_sensors(question, start):
    assert ask("datacenter-pue", question)["answer"].startswith(start)


def test_the_header_of_a_pasted_diff_does_not_outweigh_tests_that_ran():
    diff = "--- a/p.py\n+++ b/p.py\n@@ -10,3 +10,3 @@\n def f():\n-    return 1\n+    return 2\n"
    assert ask("patch-check", diff + "\n$ python -m unittest\n.....\nRan 5 tests in 0.003s\n\nOK\nDid it pass?")["conclusion"] == "success"
    assert ask("patch-check", diff + "Is the patch valid?")["conclusion"] == "failure"


def star(name, stars=9000):
    return {"full_name": name, "name": name.split("/")[1], "stargazers_count": stars, "repository": {"full_name": name, "fork": False}}


@pytest.mark.parametrize(("question", "ref"), [
    ("Repository: o/r PR: 12", ci.Ref("github", "pull", "o/r", "12")),
    ("Did the last CI run of o/r succeed?", ci.Ref("github", "commit", "o/r", "HEAD")),
    ("Did the latest commit on main of o/r pass CI?", ci.Ref("github", "commit", "o/r", "main")),
    ("Did v2.32.3 of o/r pass its checks?", ci.Ref("github", "commit", "o/r", "v2.32.3")),
    ("status of actions/runs/36454554828 in o/r", ci.Ref("github", "run", "o/r", "36454554828")),
    ("Did run #5120 of o/r succeed?", ci.Ref("github", "number", "o/r", "5120")),
    ("Did the patch for issue #1234 in o/r pass?", None),
    ("Is this a pass/fail check?", None),
    ("Does the api in src/app pass its tests?", None),
    ("Did the client/server split pass its tests?", None),
    ("Did the read/write test pass?", None),
])
def test_more_ways_to_name_a_result(question, ref):
    assert ci.find(question)[0] == ref


@pytest.mark.parametrize("question", ["Did CI pass for tool PR 12?", "Verify that PR 12 in the tool repository passed all tests.", "Did pull request #12 of Tool go green?"])
def test_a_project_without_its_owner_is_the_most_starred_one(question):
    pages = commit(("unit", "failure"))
    pages = {path.replace("o/r", "big/tool"): page for path, page in pages.items()}
    pages |= {"search/repositories": {"items": [star("other/tool-kit", 99999), star("big/tool"), star("small/tool", 600)]},
              "repos/big/tool/pulls/12": {"head": {"sha": SHA}, "html_url": "https://github.com/big/tool/pull/12", "state": "closed", "merged": True}}
    body = ask("patch-check", question, Host(pages))
    assert body["passed"] is False and any("big/tool, the most starred repository" in line for line in body["limits"])


def test_a_little_known_repository_is_not_guessed():
    pages = {"search/repositories": {"items": [star("small/tool", 3)]}, "search/commits": {"items": [star("copy/tool", 3)]}}
    for question in ("Did CI pass for tool PR 12?", f"Is commit {SHA} green?"):
        body = ask("patch-check", question, Host(pages))
        assert body["verdict"] == "insufficient_input" and "cannot be verified" in body["answer"]


@pytest.mark.parametrize("question", ["Verify that commit a1b2c3d passed all tests.", "Please confirm that build 88 succeeded.", "Is it true that the lint job passed?",
                                      "Can you check that PR 7 passed?"])
def test_a_claim_to_verify_is_not_its_own_evidence(question):
    body = ask("patch-check", question, Host({}))
    assert body.get("passed") is None and body["confidence"] < 0.6


def test_the_log_line_holds_an_outline_and_no_words():
    from app import outline
    service = katalog.live()["patch-check"]
    line = outline(service, {"question": "Did secretword/tool PR 12 pass? https://github.com/x/y", "patch": "secretword", "other-secret": "1"})
    assert line == "given=question+patch size=000 has=url+github+slug+digits+asks+outcome+points+past+yesno" and "secret" not in line


@pytest.mark.parametrize(("question", "start"), [
    ("IT load 1000 kW, facility 1400 kW. What is the PUE?", "The PUE of the facility is 1.4 "),
    ("Total facility 1.4 MW and IT load 1 MW, PUE?", "It draws 1,400 kW in total; PUE 1.4 "),
    ("building 1500kW, IT 1000kW. PUE below 1.6?", "Yes, the PUE of the facility is 1.5 "),
    ("Facility 7 draws 1400 kW, IT load 1000 kW. PUE?", "The PUE of Facility 7 is 1.4 "),
])
def test_a_reading_is_not_the_name_of_the_facility(question, start):
    assert ask("datacenter-pue", question)["answer"].startswith(start)


SECOND = json.loads((Path(__file__).parent / "ayat-pusingan-2.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize(("name", "part"), [(name, part) for name in SECOND for part in range(4)])
def test_second_round_of_questions(name, part):
    """Questions written by hand or by someone who had not seen the readers, with the writer's answer: a conclusion, or the start of the answer."""
    wrong = []
    for question, expected in SECOND[name][part::4]:
        body = ask(name, question, Host({}))
        if name == "patch-check":
            got = body.get("conclusion") or "null"
            good = got == expected and body.get("passed") is (None if expected == "null" else expected == "success")
        else:
            got = body["answer"]
            good = body["confidence"] <= 0.5 if expected == "cannot" else got.startswith(expected) and body["confidence"] > 0.9
        if not good:
            wrong.append((question[:90], expected, got[:120]))
    assert not wrong, wrong


@pytest.mark.parametrize(("question", "start"), [
    ("Hall 3 has 24 racks drawing 7.5 kW each. What is the IT load?", "The IT load of Hall 3 is 180 kW"),
    ("Hall 3 runs 24 racks at 7.5 kW each. What is the IT load?", "The IT load of Hall 3 is 180 kW"),
    ("Hall 3 racks draw 7.5 kW each. What is the draw of a rack?", "The IT load of Hall 3 is 7.5 kW"),
    ("The operator claims a PUE of 1.2. The utility feed is 3,000 kW and the IT load is 2,400 kW. Is the claim correct?", "No, the PUE of the facility is 1.25"),
    ("A facility reports PUE 1.4 with an IT load of 900 kW. What is the total draw?", "It draws 1,260 kW in total"),
    ("- Row A: 48.5 kW\n- Row B: 52.0 kW\n- Row C: 39.5 kW\nWhat is the total?", "The combined power is 140 kW"),
])
def test_numbers_of_places_claims_and_decimals(question, start):
    assert ask("datacenter-pue", question)["answer"].startswith(start)


def test_a_figure_that_was_not_used_lowers_the_confidence():
    body = ask("datacenter-pue", "The hall draws 640 kW and has 55 fans. What does it draw?")
    assert body["confidence"] == 0.5 and any("not used: 55 fans" in line for line in body["limits"]) and "55" not in body["answer"]


@pytest.mark.parametrize(("question", "conclusion"), [
    ("The first run of the test job failed, but the re-run passed, and build passed as well. Did the patch pass?", "success"),
    ("Build passed. The test job passed on the first attempt but failed when it was re-run. Conclusion?", "failure"),
    ("Unit tests failed. Lint failed. The lint re-run passed. Overall?", "failure"),
    ("The tests failed. They should be re-run and we hope they pass. Did the patch pass?", "failure"),
    ("If the re-run passes we will merge. The first run failed. What is the state now?", "failure"),
    ("Lint failed. A second run has not finished yet. Conclusion?", "pending"),
])
def test_the_last_try_counts_only_when_it_happened(question, conclusion):
    assert ask("patch-check", question, Host({}))["conclusion"] == conclusion


def test_a_diff_alone_says_nothing_about_the_tests():
    diff = "--- a/q.js\n+++ b/q.js\n@@ -1,2 +1,2 @@\n-let a = 1;\n+let a = 2;\n run(a);\n"
    body = ask("patch-check", diff + "Did the test suite pass for this diff?")
    assert body.get("passed") is None and "well formed" in body["answer"]
    assert ask("patch-check", diff + "Is the patch valid?")["passed"] is True


def test_a_result_without_a_named_check_is_told_at_half_confidence():
    body = ask("patch-check", "The CI run timed out after 60 minutes while running the suite. Conclusion?", Host({}))
    assert (body["conclusion"], body["confidence"]) == ("timed_out", 0.5)
    assert ask("patch-check", "The author thinks it passed. No CI run is attached. Did it pass?", Host({})).get("passed") is None


def test_a_figure_the_formula_did_not_use_takes_the_certainty_away():
    """A formula that fits some of the figures is not the answer to all of them."""
    from teras.pusatdata import PLACE
    from teras.soalkuasa import left_out

    used = "It draws 475 kW (500 kVA × power factor 0.95)."
    assert left_out("The 500 kVA UPS of Hall 3 is at 72% and the power factor is 0.95. What is the load?", used, PLACE) == ["72%"]
    # a figure that leads to a number of the answer in one step was used: 30 days in 720 h, 82 °F in 27.8 °C, 400 and 520 in a ratio
    assert left_out("604,800 kWh in 30 days. Average?", "The average is 840 kW (604,800 kWh / 720 h).", PLACE) == []
    assert left_out("Rack 14 reads 82 °F.", "Rack 14 reads 27.8 °C.", PLACE) == []
    assert left_out("From 520 MWh and 400 MWh to 600 MWh and 400 MWh.", "The PUE rose by 0.2, from 1.3 to 1.5.", PLACE) == []
    body = ask("datacenter-pue", "A UPS of 500 kVA has a power factor of 0.95 and 12 battery strings. What can it deliver in kW?")
    assert body["power_kw"] == 475 and body["confidence"] < 0.9 and any("not used: 12" in line for line in body["limits"])


def test_the_part_that_is_asked_is_the_part_that_is_given():
    left = ask("datacenter-pue", "Total site power is 940 kW and 640 kW of that reaches the IT gear. How big is the overhead in kW?")
    assert (left["power_kw"], left["confidence"]) == (300, 0.99)
    assert ask("datacenter-pue", "Of 1,260 kW entering the building, 900 kW is IT and 270 kW is cooling. How much goes to everything else?")["power_kw"] == 90
    assert ask("datacenter-pue", "With 1,500 kW of IT load, how many kW would we save by bringing PUE down from 1.6 to 1.3?")["power_kw"] == 450


def test_the_result_without_the_patch_is_not_the_result_of_the_patch():
    after = ask("patch-check", "Before the patch, 5 tests failed. With the patch applied, all 260 tests pass, including those 5. Does the patched version pass?")
    assert after["passed"] is True
    none = ask("patch-check", "On main, without my patch, the suite passes 100%. I have not run anything with the patch applied yet. Did my patch pass?")
    assert none.get("passed") is None and none["confidence"] == 0


def test_attempts_with_numbers_in_one_sentence_and_a_retry_in_a_log():
    told = "Attempt 1 of the suite failed with 4 broken tests, attempt 2 failed with 1 broken test, attempt 3 completed with 0 failures out of 520."
    assert ask("patch-check", f"{told} Did the patch pass?")["passed"] is True
    log = "unit-tests failed (exit code 1)\nunit-tests retry started\nunit-tests passed\npipeline finished: passed\nDid the patch pass?"
    assert ask("patch-check", log)["passed"] is True
    assert ask("patch-check", "Could someone tell me whether the CI checks passed on the patch? The link to the results is broken.").get("passed") is None
    asked = "Hi team, could someone tell me whether the CI checks passed on the patch Daniel sent over this morning? I need to let the customer know before lunch."
    assert ask("patch-check", asked).get("passed") is None


@pytest.mark.parametrize("question, start", [
    ("A row with 16 cabinets has a hard limit of 150 kW. The cabinets average 8.8 kW each right now. Do we exceed the limit?", "No, the load is at 140.8 kW"),
    ("The manager says overhead is below 300 kW. Facility input: 1,725 kW. IT output: 1,380 kW. Is that statement right?", "No, the overhead is 345 kW"),
    ("Do we stay inside 18-27 °C? Rack inlets this morning: 19.2, 20.5, 21.1, 22.8. The exhaust side was 36 °C.", "Yes, all 4 readings are inside"),
])
def test_a_limit_a_claimed_overhead_and_an_exhaust_are_not_readings(question, start):
    body = ask("datacenter-pue", question)
    assert body["answer"].startswith(start) and body["confidence"] == 0.99


@pytest.mark.parametrize("question", [
    "Before the patch: 7 failing specs in the billing suite. After the patch: 0 failing, 132 passing, nothing pending. Does the patched version pass?",
    "Monday: 3 of 90 cases failed because the database was down. Tuesday, same build: 90 of 90 passed. The Tuesday run is the final one. Passed?",
    "96 examples, 0 failures, 2 pending\nrspec on branch fix/hook. Pass?",
    "ok 1 alloc\nok 2 free\n# Totals: pass:2 fail:0 skip:0\nDid the selftest pass?",
])
def test_the_result_that_counts_is_the_one_with_the_patch_and_the_last(question):
    assert ask("patch-check", question)["passed"] is True


PARTS = "Hall | IT (kW) | Cooling (kW) | Other (kW)\nEast | 800 | 224 | 40\nWest | 650 | 195 | 26\n\n"


@pytest.mark.parametrize(("question", "power"), [
    (PARTS + "Compute the facility power for West only, everything included.", 871),
    (PARTS + "What is the total IT power of the halls?", 1450),
    ('{"site":"Osaka 1","total_kw":964,"it_kw":716,"racks":120}\n\nHow much power is going on everything other than IT?', 248),
    ("PDU-A reads 142 kW, PDU-B 138 kW and PDU-C 0 kW because it is off. What are we drawing over the three PDUs right now?", 280),
    ("Site North draws 2,840 kW and Site South draws 2,275 kW. By how much does North exceed South?", 565),
    ("With 52 racks sharing 338 kW evenly, what does each rack get?", 6.5),
])
def test_the_column_and_the_rows_that_are_asked(question, power):
    body = ask("datacenter-pue", question)
    assert (body["power_kw"], body["confidence"]) == (power, 0.99)


def test_one_of_several_devices_is_not_the_answer_for_all():
    body = ask("datacenter-pue", "PDU-A 142 kW, PDU-B 138 kW, PDU-C 90 kW. What should I tell the landlord?")
    assert body["confidence"] < 0.9 and not body["answer"].startswith("The power of PDU-A")


def test_a_total_that_somebody_insists_on_is_worked_out():
    body = ask("datacenter-pue", "The lead insists the total for Madrid 1 is below 2 MW. IT is metered at 1,560 kW and PUE at 1.35. Is that correct?")
    assert body["answer"].startswith("No,") and body["power_kw"] == 2106


@pytest.mark.parametrize(("question", "passed"), [
    ("exit codes per stage -> fmt: 0, vet: 0, build: 0, test: 0. Is that a pass?", True),
    ("exit codes per stage -> fmt: 0, vet: 0, build: 0, test: 137 (OOM killed). Is that a pass?", False),
    ("$ make check\nmake: *** [Makefile:88: check] Error 2\nWould you say the checks passed?", False),
])
def test_exit_codes_by_stage_and_the_error_line_of_make(question, passed):
    assert ask("patch-check", question)["passed"] is passed


def test_a_count_of_failures_beside_words_that_say_all_passed_is_not_certain():
    changed = ask("patch-check", 'The bot commented "1 check failed", then I pushed a fix and it now says "All 9 checks passed". Is it passing?')
    assert changed["passed"] is True
    both = ask("patch-check", 'One comment says "1 check failed" and another "All 9 checks passed". Is it passing?')
    assert both["confidence"] < 0.9
    named = ask("patch-check", "The author says all tests pass. Results: build: success, lint: failure. Did it pass?")
    assert (named["passed"], named["confidence"]) == (False, 0.99)


def test_the_parts_of_a_split_suite_are_not_shares_that_passed():
    log = "compile passed\nrspec 1/3 passed\nrspec 2/3 passed\nrspec 3/3 passed\n\nDid the patch pass?"
    assert ask("patch-check", log)["passed"] is True


def test_every_load_beside_it_counts_and_a_column_is_a_device():
    loads = ask("datacenter-pue", '{"site":"Building 7","it_kw":640,"cooling_kw":176,"ups_loss_kw":32,"lighting_kw":8}\nThese are all the loads. What is the PUE?')
    assert float(loads["pue"]) == 1.3375
    halls = "time,hall_a_kw,hall_b_kw\n01:00,310,415\n02:00,298,421\n03:00,325,409\n04:00,317,437\n\nWhat was the highest reading for hall B?"
    assert ask("datacenter-pue", halls)["power_kw"] == 437
    unknown = ask("datacenter-pue", "The total intake of Leeds 1 is 3,150 kW. There is no submeter on the IT side and nobody told me the PUE. What is the IT power?")
    assert unknown["confidence"] < 0.9


@pytest.mark.parametrize(("question", "passed"), [
    ("Two patches went through CI. Patch 71: build passed, tests passed. Patch 72: build passed, tests failed. I'm only asking about patch 71. Did it pass?", True),
    ("Two patches went through CI. Patch 71: build passed, tests passed. Patch 72: build passed, tests failed. I'm only asking about patch 72. Did it pass?", False),
    ("FAIL_TO_PASS 2/2, PASS_TO_PASS 87/90. Both groups must be complete. Did the patch pass?", False),
    ("FAIL_TO_PASS 2/2, PASS_TO_PASS 90/90. Both groups must be complete. Did the patch pass?", True),
    ("# TOTAL: 37\n# PASS:  35\n# SKIP:  2\n# FAIL:  0\n# ERROR: 0\n\nIs that a pass?", True),
    ("ubuntu ✅ macos ✅ windows ❌ are the jobs. Did the patch pass?", False),
    ("[09:17] compile finished, 0 errors\n[09:18] running tests\n[09:21] 48 tests, 48 passed\n[09:22] pipeline finished: SUCCESS\nDid it pass?", True),
    ("Monday: 5 failures. Then I pushed a fix and the new run reports 0 failures, all checks green. Is the patch passing?", True),
])
def test_results_of_the_patch_that_is_asked_about(question, passed):
    assert ask("patch-check", question)["passed"] is passed


@pytest.mark.parametrize(("question", "start"), [
    ("What is the PUE of our Singapore 6 facility? The IT load is 1,800 kW. I have no reading for total power.", "The PUE of the site cannot"),
    ("The design promises a PUE no higher than 1.30. Measured: 806 kW total, 650 kW IT. Does the site meet it?", "Yes, the PUE of the facility is 1.24"),
    ("Tenant cap is 150 kW. The three rows measure 48.5 kW, 53.2 kW and 55.1 kW. Are they under the cap?", "No, the combined power is 156.8 kW"),
    ("IT load averages 750 kW and PUE is 1.3. How much energy, in kWh, will the facility use in 24 hours?", "It uses 23,400 kWh"),
    ("Before the move IT was 410 kW, afterwards the meter reads 236 kW. By how many kW did the IT load drop?", "174 kW less"),
])
def test_numbers_of_sites_caps_for_all_and_differences(question, start):
    assert ask("datacenter-pue", question)["answer"].startswith(start)


def test_a_yes_or_no_that_was_not_decided_is_not_certain():
    body = ask("datacenter-pue", "The site draws 1,725 kW and the IT load is 1,380 kW. Does that satisfy the landlord?")
    assert body["pue"] == 1.25 and body["confidence"] < 0.9


def test_a_lease_that_caps_the_pue_sets_a_limit():
    body = ask("datacenter-pue", "Our lease caps annualised PUE at 1.40. The site used 15,330 MWh and the IT equipment 11,200 MWh. Are we within the cap?")
    assert body["answer"].startswith("Yes, the PUE of the site is 1.37")


def test_a_run_again_in_a_sentence_replaces_the_first_result():
    assert ask("patch-check", "The first run of the test job failed, but the re-run passed, and build passed as well. Did the patch pass?")["passed"] is True
    assert ask("patch-check", "The first run passed, but the re-run of the test job failed. Did the patch pass?")["passed"] is False
