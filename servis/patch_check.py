"""Patch check: the CI results written in the question combined into one conclusion, and the diff itself checked without running any code."""
import re

from teras import larian, tampalan
from teras.balasan import missing, reply

VERSION = "1.0.0"
METHOD = ("Each check's outcome is read from the words next to its name (build: success, test_login failed, 12 passed, 1 failed). A diff in the question is "
          "parsed: every hunk must hold the number of lines its header says, it must apply to an original file when one is given, and new or patched "
          "Python and JSON files must parse. All results are combined with failure first: success only when nothing failed, timed out, was cancelled or is "
          "pending. No code is run.")
WHY_DISTINCT = "Checks the diff itself (hunk counts, applies to the original, syntax of the result) next to the CI results, and never runs the code."
EXAMPLE = "Did the checks pass for octo/api@3f2c1d9? build: success, lint: success, test (ubuntu-latest): failure."
SHA = re.compile(r"(?<![\w/])(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}(?![\w/])", re.I)
URL = re.compile(r"https?://[^\s)>\]\"']+")
RUN = re.compile(r"\b(?:(?:ci|workflow|pipeline|build|job|actions?)\s+run|pipeline|workflow|build|job|run)\s+#?\d{1,12}\b", re.I)


def pipeline(text):
    urls = URL.findall(text)
    runs = [u for u in urls if re.search(r"/(?:actions/runs|pipelines|builds|jobs|checks|runs)/", u)]
    found = runs or RUN.findall(text)
    return (found[0].rstrip(".,;") if found else None), (urls[0].rstrip(".,;") if urls else None)


def diff_checks(text, fuzz):
    """[(name, conclusion, detail)] for the diff, or [] when there is none."""
    diffs, originals = tampalan.blocks(text)
    patches = [p for body in diffs for p in tampalan.parse(body)]
    if not patches:
        return [], []
    out, files = [], [p.name for p in patches]
    problems = [f"{p.name}: {problem}" for p in patches for problem in p.problems]
    out.append(("diff format", "failure" if problems else "success", "; ".join(problems) or f"{sum(len(p.hunks) for p in patches)} hunk(s) add up"))
    if problems:
        return out, files
    for patch in patches:
        if patch.created:
            result = tampalan.created_text(patch)
        else:
            mine = [body for before, body in originals if patch.name.rsplit("/", 1)[-1] in before]
            mine = mine or ([originals[-1][1]] if len(patches) == 1 and originals else [])
            if not mine:
                continue
            result, offsets, problem = tampalan.apply(mine[0], patch, fuzz)
            if problem:
                out.append((f"applies to {patch.name}", "failure", problem))
                continue
            moved = [o for o in offsets if o]
            out.append((f"applies to {patch.name}", "success", f"applies{f' with an offset of {moved[0]} lines' if moved else ' exactly'}"))
        if tampalan.checked(patch.name) and not patch.deleted:
            error = tampalan.syntax(patch.name, result)
            out.append((f"syntax of {patch.name}", "failure" if error else "success", error or "parses"))
    return out, files


def ci_checks(text):
    reading = larian.read(tampalan.without_code(text), checks=True)
    out = [(o.name, o.conclusion, "as written") for o in reading.outcomes]
    named = {c for _, c, _ in out}
    for kind, count in reading.counts.items():
        if count and kind not in named:
            out.append((f"{count} {kind.replace('_', ' ')}", kind, "count as written"))
    if reading.all_pass and not out:
        out.append(("all checks", "success", "as written"))
    return out, reading


async def answer(ask, client):
    text = ask.question
    if ask.get("patch") and ask.get("patch") not in text:
        text = f"{ask.get('patch')}\n{text}".strip()
    ours, files = diff_checks(text, ask.options["apply_fuzz_lines"])
    theirs, reading = ci_checks(text)
    every = theirs + ours
    if not every:
        return missing(["the CI check results or the diff"], EXAMPLE, METHOD)
    conclusion = larian.combined(c for _, c, _ in every)
    passed = conclusion == "success"
    commit = next(iter(SHA.findall(tampalan.without_code(text))), None)
    run, url = pipeline(text)
    bad = [f"{name} ({c.replace('_', ' ')}{'' if detail in ('as written', 'count as written') else ': ' + detail})" for name, c, detail in every if c != "success"
           and c not in ("skipped", "neutral") and (name, c, detail) not in ours]
    read = "the one check read succeeded" if len(every) == 1 else f"all {len(every)} checks read succeeded or were skipped"
    head = (f"Yes, the checks passed{f' for {commit}' if commit else ''}: {read}." if passed else
            f"No, the checks did not pass{f' for {commit}' if commit else ''}: {conclusion.replace('_', ' ')}." + (" " + "; ".join(bad[:5]) + "." if bad else ""))
    if ours:
        head += " Diff: " + "; ".join(f"{name}: {detail}" for name, _, detail in ours) + "."
    if not theirs:
        head += " No test or CI results were given, so only the diff itself was checked."
    unclear = reading.conflicts + reading.loose
    if unclear:
        head += f" Not read (negated, two outcomes, or no check name next to it): {', '.join(unclear[:3])}."
    limitations = ["Reads the results written in the question; it does not fetch CI logs or run the tests.",
                   "Syntax is checked for Python and JSON files only; other languages are named as not checked."]
    unchecked = [name for name in files if not tampalan.checked(name)]
    if unchecked:
        limitations.append(f"Syntax not checked for: {', '.join(unchecked[:5])}.")
    sure = theirs and not unclear
    return reply(head, verdict="passed" if passed else conclusion, method=METHOD, confidence="computed" if sure else "partial",
                 fields={"conclusion": conclusion, "passed": passed, "commit": commit, "pipeline": run or url},
                 checks=[{"name": name, "conclusion": c, "detail": detail} for name, c, detail in every], files=files, limitations=limitations)
