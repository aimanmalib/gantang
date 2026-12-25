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
    assert line == "given=question+patch size=000 has=url+github+slug+digits+asks" and "secret" not in line


@pytest.mark.parametrize(("question", "start"), [
    ("IT load 1000 kW, facility 1400 kW. What is the PUE?", "The PUE of the facility is 1.4 "),
    ("Total facility 1.4 MW and IT load 1 MW, PUE?", "It draws 1,400 kW in total; PUE 1.4 "),
    ("building 1500kW, IT 1000kW. PUE below 1.6?", "The PUE of the facility is 1.5 "),
    ("Facility 7 draws 1400 kW, IT load 1000 kW. PUE?", "The PUE of Facility 7 is 1.4 "),
])
def test_a_reading_is_not_the_name_of_the_facility(question, start):
    assert ask("datacenter-pue", question)["answer"].startswith(start)
