"""Regression check: the test run after a change compared with the run before it, test by test."""
from teras import larian, sisi
from teras.balasan import missing, reply

VERSION = "1.0.1"
METHOD = ("The question is split into the run before the change and the run after it, at words such as 'before', 'on main', 'after' or 'with the change'. "
          "Each test's outcome is read from the words next to it. A regression is a test that passed (or was covered by 'all tests pass') before and fails "
          "after, or a test that is new and fails. When only counts are given, more failures after than before is a regression. No code is run.")
WHY_DISTINCT = "Diffs the two runs it is given test by test, so it names the tests that went from passing to failing, the ones fixed and the ones that vanished."
EXAMPLE = "Before the change test_login and test_logout passed; after it, test_login fails and test_logout passes. Is this a regression?"
BAD = ("failure", "timed_out")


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


def turned(names, before, after):
    """What the tests that regressed did in each run. A test covered only by "all tests passed" is not said to have been named there."""
    late = all(after.named()[name] == "timed_out" for name in names)
    one = len(names) == 1
    now = "timed out" if late else "fails" if one else "fail"
    if all(before.named().get(name) == "success" for name in names):
        return f"{listed(names)} passed before the change and {now} after it."
    return f"{'all ' + str(before.counts['success']) if before.counts.get('success') else 'all'} tests passed before the change, and {listed(names)} {now} after it."


def listed(names, most=5):
    shown = ", ".join(names[:most])
    return shown + (f" and {len(names) - most} more" if len(names) > most else "")


async def answer(ask, client):
    text = ask.question
    if ask.get("change") and ask.get("change") not in text:
        text = f"{ask.get('change')}. {text}".strip(". ")
    sides = sisi.split(larian.pronoun(text), ask.options["sides"], trailing=True)
    after, before = larian.read(sides["after"]), larian.read(sides["before"])
    if after.empty():
        if before.empty():
            return missing(["the test results after the change"], EXAMPLE, METHOD)
        after, before, sides = before, larian.Reading(), {"after": sides["before"], "before": ""}  # one run, written with a 'before' word only
    found = compare(before, after)
    baseline = not before.empty()
    regression = bool(found["failing"]) or found["by_count"]
    pending = [name for name, c in after.named().items() if c == "pending"]
    if regression:
        verdict = "fail"
    elif found["gone"] or not after.read_anything() or (pending and not after.counts and not after.all_pass and len(pending) == len(after.outcomes)):
        verdict = "inconclusive"
    else:
        verdict = "pass"
    parts = []
    kept = [name for name, c in after.named().items() if c == "success" and (before.named().get(name) == "success" or (name not in before.named() and before.all_pass))]
    if found["failing"]:
        if found["regressed"]:
            parts.append(turned(found["regressed"], before, after))
        new = [n for n in found["failing"] if n not in found["regressed"]]
        if new:
            parts.append(f"{listed(new)} fail{'s' if len(new) == 1 else ''} after the change"
                         + (" and did not fail before." if baseline else
                            f"; no earlier run was given, so it is not known whether {'it' if len(new) == 1 else 'they'} failed before."))
    elif found["by_count"]:
        passed = [side.counts.get("success") for side in (before, after)]
        parts.append(f"failures went from {found['f0']} before the change to {found['f1']} after it"
                     + (f" ({passed[0]} passed before, {passed[1]} after)" if None not in passed else "") + "; the failing tests are not named.")
    if kept and not found["by_count"]:
        parts.append(f"{listed(kept)} pass{'es' if len(kept) == 1 else ''} before and after the change.")
    if found["fixed"]:
        parts.append(f"Fixed by the change: {listed(found['fixed'])}.")
    if found["still"]:
        parts.append(f"Failed before and still fail{'s' if len(found['still']) == 1 else ''} (not a regression): {listed(found['still'])}.")
    if found["gone"]:
        parts.append(f"Ran before but not after, so not checked: {listed(found['gone'])}.")
    if pending:
        parts.append(f"Still running: {listed(pending)}.")
    head = {"fail": "Yes, this is a regression:", "pass": "No regression was found.", "inconclusive": "Inconclusive: no regression was found in what was given."}[verdict]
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
    if not baseline:
        limitations.append("No run before the change was given: a failure may already have existed.")
    return reply(summary, verdict=verdict, method=METHOD, confidence="computed" if sure else "partial",
                 fields={"regression_found": regression, "failing_tests": found["failing"], "summary": summary},
                 fixed_tests=found["fixed"], still_failing=found["still"], missing_after=found["gone"],
                 failures_before=found["f0"], failures_after=found["f1"], limitations=limitations)
