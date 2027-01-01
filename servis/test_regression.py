"""Regression check: the test run after a change compared with the run before it, test by test."""
import re

from teras import anakpanah, kodkecil, larian, sisi
from teras.balasan import missing, reply
from teras.soalan import sentences

VERSION = "1.1.0"
METHOD = ("The question is split into the run before the change and the run after it, at words such as 'before', 'on main', 'after' or 'with the change'. "
          "Each test's outcome is read from the words next to it. A regression is a test that passed (or was covered by 'all tests pass') before and fails "
          "after, or a test that is new and fails. "
          "Results written as a change of state (P>F, pass -> fail) are read row by row, with the pass rate. "
          "When only counts are given, more failures after than before is a regression. No code is run.")
CODE_METHOD = "Two versions of one small Python function given with its tests are worked out for each test by a reader of plain expressions. No code is run."
WHY_DISTINCT = "Diffs the two runs it is given test by test, so it names the tests that went from passing to failing, the ones fixed and the ones that vanished."
EXAMPLE = "Before the change test_login and test_logout passed; after it, test_login fails and test_logout passes. Is this a regression?"
BAD = ("failure", "timed_out")
PARTS = re.compile(r"[.;,:](?=\s)|\n|\b(?:and|but|while|against|versus|vs)\b", re.I)
COUNTED = re.compile(r"\b\d{1,6}\s+(?:(?:tests?|checks?|specs?)\s+)?"
                     r"(?=(?:fail(?:s|ed|ing)?|pass(?:es|ed|ing)?)\s*[:(]\s*`?\w{1,60}[_./:-])", re.I)   # "3 tests fail: test_a, ..."
BRACKETED = re.compile(r"\b(?:\d{1,6}\s+)?(?:(?:tests?|checks?|specs?)\s+)?(fail(?:s|ed|ing|ures?)|pass(?:es|ed|ing))\s*(?:\(|[-–]\s)\s*"
                       r"(`?\w{1,60}[_./:-]\w[^()\n;]{0,300}?)(?:\)|(?=[.;]\s|\n|$))", re.I)   # "1 failed (test_c)"
OWN_BRANCH = re.compile(r"\b(on|in)\s+(?:the|our|my|this)\s+(?!(?:main|master|base|old|previous|release)\b)[\w./-]{1,40}\s+branch\b", re.I)   # "on the upgrade branch"
STILL, EARLIER, LATER = (re.compile(rf"\b(?:{words})\b", re.I) for words in ("still|again", "before|previously|earlier", "now|after|afterwards"))
MOST_SENTENCES, MOST_RESULTS = 40, 6   # what is searched for a left-out subject
ASKS = re.compile(r"\bregress\w*[^?]{0,200}\?|\b(?:cause[ds]?|br(?:eak|oke|oken)|introduce[ds]?)\b[^?]{0,200}\?", re.I)


ALREADY = re.compile(r"\b(was|were|is|are|had|has|have)\s+(?:already|always)\s+(?=(?:been\s+)?(?:fail|pass|broken|red|green))", re.I)
AGAIN = re.compile(r"(?:\b(?:and|but|yet)|,)\s+(?:(?:it|they|both|these|those)\s+)?(?=(?:(?:still|now|also|then|again|both|all)\s+)?"
                   r"(?:fail|pass|succeed|tim(?:e|es|ed)\s+out)(?:s|es|ed|ing)?\b)", re.I)


def named_after(text):
    """"341 passed, 1 failed (test_c)" with the names in brackets put after a colon, where they are read as the tests that failed."""
    return BRACKETED.sub(lambda m: f"{'failed' if m[1].lower().startswith('fail') else 'passed'}: {m[2]}", text)


def with_subjects(text):
    """"test_a and test_b passed before and pass now": the second result gets the names of the first, sentence by sentence."""
    text, out = ALREADY.sub(r"\1 ", text), []
    for start, end in sentences(text)[:MOST_SENTENCES]:
        part, at, built = text[start:end], 0, ""
        for m in list(AGAIN.finditer(part))[:MOST_RESULTS]:
            built += part[at:m.start()]
            told = larian.read(built).outcomes
            alike = told and len({one.conclusion for one in told}) == 1
            now = "now " if STILL.match(part, m.end()) and EARLIER.search(built) and not LATER.search(part) else ""   # "passed before and still passes"
            built += f"{m.group().split()[0]} {now}{' and '.join(one.name for one in told)} " if alike else m.group()
            at = m.end()
        out.append(built + part[at:])
    return " ".join(out) + " " * (len(out) > 0) + "".join(text[a:b] for a, b in sentences(text)[MOST_SENTENCES:])


def side_failures(reading):
    """Failures in one run: stated count first, then named failures, then 0 when everything passed; None when unknown."""
    if "failure" in reading.counts:
        return reading.counts["failure"]
    named = [name for name, c in reading.named().items() if c in BAD]
    if named or reading.outcomes:
        return len(named)
    return 0 if reading.all_pass or reading.counts.get("success") else None


def compare(before, after):
    old, new = before.named(), after.named()

    def passed_before(name):
        return old.get(name) == "success" or (name not in old and before.all_pass)

    failing = [name for name, c in new.items() if c in BAD and old.get(name) not in BAD]
    regressed = [name for name in failing if passed_before(name)]
    fixed = [name for name, c in old.items() if c in BAD and (new.get(name) == "success" or (name not in new and after.all_pass))]
    still = [name for name, c in new.items() if c in BAD and old.get(name) in BAD]
    gone = [name for name in old if name not in new and new and not after.all_pass]
    f0, f1 = side_failures(before), side_failures(after)
    by_count = not failing and f0 is not None and f1 is not None and f1 > f0
    return {"failing": failing, "regressed": regressed, "fixed": fixed, "still": still, "gone": gone, "f0": f0, "f1": f1, "by_count": by_count}


def listed(names, most=5):
    shown = ", ".join(names[:most])
    return shown + (f" and {len(names) - most} more" if len(names) > most else "")


def counted_twice(text):
    """True when one kind of result is counted more than once ("3 failed ... 6 failed"): several runs or suites, whose sum is no run's figure."""
    told = [larian.read(part).counts for part in PARTS.split(text) if part and re.search(r"\w", part)]
    return any(sum(kind in counts for counts in told) > 1 for kind in BAD)


def not_told(why, failing, limitations, **counts):
    """The reply when the runs given cannot settle the question: neither yes nor no."""
    summary = f"It cannot be told whether there is a regression: {why}."
    return reply(summary, verdict="inconclusive", method=METHOD, confidence="partial", fields={"regression_found": None, "failing_tests": failing, "summary": summary},
                 fixed_tests=[], still_failing=[], missing_after=[], **({"failures_before": None, "failures_after": None} | counts), limitations=limitations)


RUN_THEM = re.compile(r"(?:^|[.?!;:]\s+|\bplease\s+|\byou\s+|\band\s+)(?:run|execute|re-?run|launch|trigger)\s+(?:\w+\s+){0,3}(?:tests?|suite|CI)\b", re.I)


def alone(after, text, only_before):
    """The reply for one run without another to compare it with, or None when that run answers by itself (every test passes)."""
    limits = ["Reads the results written in the question; it does not run the tests or fetch CI logs.", "Give the results of the run before the change as well."]
    failures, failing = side_failures(after), [name for name, c in after.named().items() if c in BAD]
    if after.conflicts or counted_twice(text) and not failing:
        return not_told("results of more than one run or suite are given, but not which of them is from before the change", [], limits)
    if RUN_THEM.search(text) and not after.named() and (failures is None or after.all_pass and not after.counts):   # an older run that passed is not the one asked for
        return not_told("no test result is given, and the tests of a repository are not run here", [], limits)
    if only_before:
        return not_told("only the run before the change is given, and none after it", [], limits, failures_before=failures)
    if failing and ASKS.search(text):
        return not_told(f"{listed(failing)} fail{'s' if len(failing) == 1 else ''} after the change, but no earlier run is given to compare", failing, limits,
                        failures_after=failures)
    if failures and not failing:
        return not_told(f"the run given has {failures} failure{'s' * (failures != 1)}, but no earlier run is given to compare", [], limits, failures_after=failures)
    return None


def from_rows(rows):
    """The reply for results written as a change of state ("login: P>F")."""
    summary, broke, kinds, passing, ran = anakpanah.told(rows)
    return reply(summary, verdict="fail" if broke else "pass", method=METHOD, confidence="computed",
                 fields={"regression_found": broke, "failing_tests": kinds["regressed"] + kinds["new"], "summary": summary}, fixed_tests=kinds["fixed"],
                 still_failing=kinds["still"], missing_after=kinds["stopped"], failures_before=sum(row.before == "fail" for row in rows),
                 failures_after=sum(row.after == "fail" for row in rows), tests_passing=passing, tests_run=ran,
                 limitations=["Reads the results written in the question; it does not run the tests or fetch CI logs."])


def from_code(rows):
    """The reply for two versions of a small function and its tests, worked out for both."""
    summary, kinds = kodkecil.told(rows)
    return reply(summary, verdict="fail" if kinds["regressed"] else "pass", method=CODE_METHOD, confidence="computed",
                 fields={"regression_found": bool(kinds["regressed"]), "failing_tests": kinds["regressed"], "summary": summary}, fixed_tests=kinds["fixed"],
                 still_failing=kinds["still"], missing_after=[], failures_before=sum(not row.before for row in rows), failures_after=sum(not row.after for row in rows),
                 tests_run=len(rows), limitations=["Worked out by a small reader of Python expressions, not by running the code.", "Only the tests in the question were "
                     r"tried."])


async def answer(ask, client):
    text = ask.question
    if tried := kodkecil.read(text):
        return from_code(tried)
    if rows := anakpanah.read(f"{text}\n{ask.get('change')}") or anakpanah.read(text):
        return from_rows(rows)
    text = with_subjects(COUNTED.sub("", named_after(OWN_BRANCH.sub("on the branch", text))))   # the names say more than their number
    if ask.get("change") and ask.get("change") not in text:
        text = f"{ask.get('change')}. {text}".strip(". ")
    sides = sisi.split(larian.pronoun(text), ask.options["sides"], trailing=True)
    after, before = larian.read(sides["after"]), larian.read(sides["before"])
    if not before.read_anything():   # "It had 3 failures. After the upgrade it has 6": the run told first, without a marker, is the earlier one
        turned = sisi.split(larian.pronoun(text), {side: ask.options["sides"][side] for side in ("before", "after")}, trailing=True)
        first, then = larian.read(turned["before"]), larian.read(turned["after"])
        if first.read_anything() and then.read_anything():
            before, after = first, then
    swapped = after.empty()
    if swapped:
        if before.empty():
            if RUN_THEM.search(text):
                return not_told("no test result is given, and the tests of a repository are not run here", [],
                                ["Reads the results written in the question; it does not run the tests or fetch CI logs."])
            return missing(["the test results after the change"], EXAMPLE, METHOD)
        after, before = before, larian.Reading()  # one run, written with a 'before' word only
    if not before.read_anything() and (body := alone(after, text, swapped)):
        return body
    found = compare(before, after)
    unnamed_before = before.counts.get("failure", 0) - sum(c in BAD for c in before.named().values())
    if unnamed_before > 0 and found["failing"] and not found["regressed"]:   # they may be the ones that failed before
        if found["f1"] <= found["f0"]:
            return not_told(f"{listed(found['failing'])} fail{'s' if len(found['failing']) == 1 else ''} after the change, "
                            f"and the {found['f0']} failures before it are not named",
                            found["failing"], ["Name the tests that failed before the change as well."], failures_before=found["f0"], failures_after=found["f1"])
        found |= {"failing": [], "by_count": True}
    baseline = not before.empty()
    regression = bool(found["failing"]) or found["by_count"]
    pending = [name for name, c in after.named().items() if c == "pending"]
    fewer = 0 if found["f1"] or after.all_pass else max(before.counts.get("success", 0) - after.counts.get("success", 10**9), 0)
    if regression:
        verdict = "fail"
    elif found["gone"] or fewer or not after.read_anything() or (pending and not after.counts and not after.all_pass and len(pending) == len(after.outcomes)):
        verdict = "inconclusive"
    else:
        verdict = "pass"
    parts = []
    kept = [name for name, c in after.named().items() if c == "success" and (before.named().get(name) == "success" or (name not in before.named() and before.all_pass))]
    if found["failing"]:
        if found["regressed"]:
            late = all(after.named()[name] == "timed_out" for name in found["regressed"])
            beside = [f"; {listed(names)} {one if len(names) == 1 else more}" for names, one, more in (
                (kept, "passes on both", "pass on both"), (found["still"], "already failed before", "already failed before")) if names]
            parts.append(f"regression in {listed(found['regressed'])} (pass to {'timed out' if late else 'fail'}){''.join(beside)}.")
        new = [n for n in found["failing"] if n not in found["regressed"]]
        if new:
            parts.append(f"{listed(new)} fail{'s' if len(new) == 1 else ''} after the change"
                         + (" and did not fail before." if baseline else
                            f"; no earlier run was given, so it is not known whether {'it' if len(new) == 1 else 'they'} failed before."))
    elif found["by_count"]:
        parts.append(f"failures went from {found['f0']} before the change to {found['f1']} after it.")
    if kept and not found["by_count"] and not found["regressed"]:
        verb = "passes" if len(kept) == 1 else "pass"
        parts.append(f"{listed(kept)} {verb} before and after the change." if verdict == "pass" else f"{listed(kept)} still {verb}.")
    if found["fixed"]:
        parts.append(f"Fixed by the change: {listed(found['fixed'])}.")
    if found["still"] and not found["regressed"]:
        parts.append(f"Failed before and still fail{'s' if len(found['still']) == 1 else ''} (not a regression): {listed(found['still'])}.")
    if found["gone"]:
        parts.append(f"Ran before but not after, so not checked: {listed(found['gone'])}.")
    if fewer and not regression:
        parts.append(f"{fewer} fewer test{'s' * (fewer != 1)} passed after the change than before it, and what became of them is not given.")
    if pending:
        parts.append(f"Still running: {listed(pending)}.")
    clean = "No regression:" if kept and not found["fixed"] else "No regression was found."
    head = {"fail": "Yes," if found["regressed"] else "Yes:", "pass": clean, "inconclusive": "Inconclusive: no regression was found in what was given."}[verdict]
    if verdict == "pass" and not parts:
        if after.read_anything() and not found["f1"]:
            parts.append("Every test that was read passes after the change.")
        elif found["f0"] is not None and found["f0"] >= (found["f1"] or 0):
            parts.append(f"Failures went from {found['f0']} before the change to {found['f1']} after it; the tests are not named, so it is not "
                         "certain they are the same ones.")
        else:
            parts.append(f"The run after the change reports {found['f1']} failures, and the run before gives no count to compare.")
    unclear = after.conflicts + before.conflicts
    if unclear:
        parts.append(f"Given two different outcomes in the same run, so read with less confidence: {listed(unclear)}.")
    loose = after.loose + before.loose
    if loose:
        parts.append(f"Not read (negated, or not next to a test name): {listed([f'“{w}”' for w in loose], 3)}.")
        unclear = unclear + loose
    summary = " ".join([head, *parts])
    unnamed = bool(found["f1"]) and not [n for n, c in after.named().items() if c in BAD]  # failures known only as a count
    sure = baseline and not unclear and verdict != "inconclusive" and not (unnamed and not regression)
    limitations = ["Reads the results written in the question; it does not run the tests or fetch CI logs.",
                   "Only the outcome words listed in the method are read; a test described in other words is not counted."]
    if found["by_count"]:
        limitations.append("Only counts were given, so the failing tests cannot be named.")
    if not baseline:
        limitations.append("No run before the change was given: a failure may already have existed.")
    return reply(summary, verdict=verdict, method=METHOD, confidence="computed" if sure else "partial",
                 fields={"regression_found": regression, "failing_tests": found["failing"], "summary": summary},
                 fixed_tests=found["fixed"], still_failing=found["still"], missing_after=found["gone"],
                 failures_before=found["f0"], failures_after=found["f1"], limitations=limitations)
