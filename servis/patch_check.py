"""Patch check: the CI result recorded for a run, commit or pull request, or the results written in the question; a diff is checked without running any code."""
import re

from teras import ci, ci_nama, larian, ringkasan_ci, tampalan
from teras.balasan import missing, reply, unavailable
from teras.klien import SourceDown
from teras.soalan import sentences
from teras.tetapan import ci_records

VERSION = "1.2.0"
METHOD = ("A GitHub Actions run or job, a commit, a pull request, or a GitLab.com pipeline, job, commit or merge request named in the question is read from "
          "the host's public API, and the conclusion recorded there is the answer. When the question lists results itself, those are read instead: the "
          "outcome next to each name (build: success, test_login failed, 12 passed, 1 failed), JSON, JUnit totals and exit codes; the last attempt "
          "counts, and a check marked as not required does not. A diff in the question is parsed: every hunk must hold the number of lines its header "
          "says, it must apply to an original file when one is given, and new or patched Python and JSON files must parse. Results are combined with "
          "failure first: success only when nothing failed, timed out, was cancelled or is pending. A project named without its owner is taken as the "
          "most starred repository of that name, and the answer says so. No code is run.")
WHY_DISTINCT = "Reads the recorded result of every check of a commit, and checks a diff itself (hunk counts, applies to the original, syntax); never runs the code."
EXAMPLE = "Did the checks pass for https://github.com/psf/requests/actions/runs/51690874457?"
SHA = re.compile(r"(?<![\w/])(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}(?![\w/])", re.I)
URL = re.compile(r"https?://[^\s)>\]\"']+")
HOSTS = {"github": "GitHub", "gitlab": "GitLab"}
KINDS = {"pull": "pull request", "check": "check run", "number": "run (among the newest 100) with number"}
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


def ci_checks(text, raw):
    """[(name, conclusion, detail)] of the results written in the text, what the word reader made of it, the commit a JSON object names, and a note."""
    bullets = ringkasan_ci.from_lines(raw) if "@@" not in raw else []  # "- lint: success" looks like a removed line of a diff
    text = re.sub(r"\s*\(?\ballow_failure\s*[:=]\s*false\b\)?", "", tampalan.without_code(text), flags=re.I)  # GitLab's default: the job counts
    fixed, commit = ringkasan_ci.from_json(text)
    fixed += ringkasan_ci.from_suite(text) or ringkasan_ci.from_process(text)
    text, note = ringkasan_ci.attempts(text)
    for data in re.findall(r"\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}|<testsuite[^>]*>", text) if fixed else []:
        text = text.replace(data, " ")
    table = ringkasan_ci.from_table(raw) or ringkasan_ci.from_log(raw)
    lines = table or ringkasan_ci.from_lines(text, 1 if note else 2) or ([] if note else bullets) or ringkasan_ci.from_commas(text)
    reading = larian.Reading() if lines else larian.read(text, checks=True)
    out = lines or [(o.name, o.conclusion, "as written") for o in reading.outcomes if o.name.lower() not in ("continue-on-error", "re-run")]
    known = {c for _, c, _ in out}
    for kind, count in reading.counts.items():
        if count and kind not in known:
            out.append((f"{count} {'failed' if kind == 'failure' else kind.replace('_', ' ')}", kind, "count as written"))
    if reading.all_pass and not out:
        out.append(("all checks", "success", "as written"))
    free = ringkasan_ci.excused(text, [name for name, c, _ in out if c != "success"])
    out = [(name, "neutral" if name in free else c, "does not count: not required" if name in free else detail) for name, c, detail in out]
    return out + fixed, reading, commit, note


def claimed(reading):
    """A single outcome without counts ("run 123 passed", "all checks are green") is a claim about the record, not a list of results."""
    return len(reading.outcomes) <= 1 and not reading.counts


ASKING = re.compile(r"\W*(?:please\s+|can you\s+|could you\s+|i need (?:you )?to\s+)*(?:verify|confirm|check|validate|determine|find out|tell me|(?:is it|it is) true)\b",
                    re.I)
QUERY = re.compile(r"\W*(?:did|does|do|is|are|was|were|has|have|had|can|could|should|will|would)\b[^\n]*\?\s*$", re.I)


def without_asked(text):
    """The text without the sentences that ask or that hand over a claim to verify: what they say is not evidence."""
    parts = [text[a:b] for a, b in sentences(text)]
    return " ".join(part for part in parts if not ASKING.match(part) and not QUERY.match(part))


def asked_check(text, checks):
    """The one check the question names ("did the lint job pass"), or None."""
    named = {name for name, _ in checks if len(name) > 2 and re.search(
        rf"[`'\"]{re.escape(name)}[`'\"]|(?<![\w-]){re.escape(name)}\s+(?:job|check|step|status)\b|\b(?:job|check|status)\s+{re.escape(name)}(?![\w-])", text, re.I)}
    return next(iter(named)) if len(named) == 1 else None


def listing(names):
    return " and ".join(part for part in (", ".join(names[:-1]), names[-1]) if part)


def what_passed(checks, shown=8):
    """"build, unit and lint succeeded; docs skipped", or the counts as written."""
    named = {c: [n for n, k, _ in checks if k == c and not n[:1].isdigit()] for c in ("success", "skipped", "neutral")}
    if named["success"] == ["all checks"]:
        return "the question reports all of them as passed"
    out = [n.replace(" success", " passed") for n, c, _ in checks if c == "success" and n[:1].isdigit()]
    for c, word in (("success", "succeeded"), ("skipped", "skipped"), ("neutral", "did not succeed but do not count")):
        names = named[c]
        if names:
            word = "did not succeed but does not count" if c == "neutral" and len(names) == 1 else word
            out.append(f"{listing(names) if len(names) <= shown else f'{len(names)} checks'} {word}")
    return "; ".join(out + (["others were skipped"] if any(c == "skipped" and n[:1].isdigit() for n, c, _ in checks) else []))


def from_record(record, text, shown):
    """The reply for a run, job, commit or pull request that was read from its host."""
    name = asked_check(text, record.checks) if len(record.checks) > 1 else None
    conclusion = larian.combined(c for n, c in record.checks if n == name) if name else record.conclusion
    commit = (record.commit or "")[:7]
    where = f"{record.what}{f' at commit {commit}' if commit and commit not in record.what else ''}"
    limitations = ["The result is the one the CI host recorded; no code was run here, and a passing run does not prove that the change is correct.", *record.notes]
    fields = {"conclusion": conclusion, "passed": None if conclusion is None else conclusion == "success", "commit": record.commit, "pipeline": record.url}
    if conclusion is None:
        return reply(f"No check result is recorded for {where}, so it cannot be said that the checks passed or failed.", verdict="no_checks", method=METHOD,
                     confidence="partial", fields=fields, evidence=record.evidence, limitations=limitations)
    bad = [f"{n} ({c.replace('_', ' ')})" for n, c in sorted(record.checks, key=lambda item: item[1] == "pending") if c not in ("success", "skipped", "neutral")]
    tally = {c: sum(1 for _, k in record.checks if k == c) for _, c in record.checks}
    counts = ", ".join(f"{n} {c.replace('_', ' ')}" for c, n in sorted(tally.items(), key=lambda item: -item[1]))
    said = conclusion.replace("_", " ")
    if conclusion == "success":
        head = f"Yes, the {f'{name} check' if name else 'checks'} passed for {where}: the recorded conclusion is success."
    elif conclusion == "pending":
        head = f"Not yet: the {f'{name} check' if name else 'checks'} for {where} had not finished when read, so the conclusion is pending."
    else:
        head = f"No, the {f'{name} check' if name else 'checks'} did not pass for {where}: the recorded conclusion is {said}."
    if len(record.checks) > 1:
        head += f" Of {len(record.checks)} checks: {counts}."
    if bad and not name and conclusion != "success":
        head += f" Not successful: {', '.join(bad[:shown])}{f' and {len(bad) - shown} more' if len(bad) > shown else ''}."
    says = re.search(r"\b(?:says?|said|claims?|claimed|reports?|reported|told|according to|shows?)\b[^.?!\n]{0,80}"
                     r"\b(?:(passed|green|succeeded|success)|(failed|red|failure))\b", text, re.I)
    stated = larian.read(" ".join(text[a:b] for a, b in sentences(text) if not text[a:b].rstrip().endswith("?")), checks=True)  # a question states nothing
    told = "success" if stated.all_pass else next((o.conclusion for o in stated.outcomes), None) or (says and ("success" if says[1] else "failure"))
    if told and told != conclusion:
        head += f" The question says {told.replace('_', ' ')}; the record does not."
    return reply(head, verdict="passed" if conclusion == "success" else conclusion, method=METHOD, confidence="single", fields=fields,
                 checks=[{"name": n, "conclusion": c, "detail": "as recorded"} for n, c in record.checks[:100]], evidence=record.evidence, limitations=limitations)


async def answer(ask, client):
    # `patch` repeats what the question says, so it is read only when the question alone holds nothing.
    text = ask.question or ask.get("patch")
    ref, rest = ci.find(tampalan.without_code(text))
    ours, files = diff_checks(text, ask.options["apply_fuzz_lines"])
    theirs, reading, seen, note = ci_checks(rest, text)
    if ask.question and ask.get("patch"):
        if not ref:
            ref = ci.find(tampalan.without_code(ask.get("patch")))[0]
        if not ours and not theirs and not reading.loose:
            text = f"{ask.get('patch')}\n{text}"
            ours, files = diff_checks(text, ask.options["apply_fuzz_lines"])
            theirs, reading, seen, note = ci_checks(ci.find(tampalan.without_code(text))[1], text)
    if len(theirs) == 1 and theirs[0][2] == "as written" and claimed(reading) and larian.read(without_asked(rest), checks=True).empty():
        theirs = []  # "Verify that PR 12 passed all tests" is the claim, not a result
    unread = how = None
    if not ref and not ours and not theirs and claimed(reading) and (loose := ci_nama.find(rest) or ci_nama.find(tampalan.without_code(ask.get("patch")))):
        try:
            ref, how = await ci_nama.resolve(client, loose)
        except SourceDown as reason:
            return unavailable(str(reason), METHOD)
    if ref and not ours and claimed(reading):
        try:
            record = await ci.look_up(client, ref)
        except SourceDown as reason:
            record, unread = None, str(reason)
        if record and how:
            record.notes.insert(0, how)
        if record and (record.conclusion or not theirs):
            return from_record(record, rest, ci_records()["shown"])
        if not theirs:
            if unread:
                return unavailable(unread, METHOD)
            return reply(f"{HOSTS[ref.host]} holds no public {KINDS.get(ref.kind, ref.kind)} {ref.ident} of {ref.repo}, "
                         "so no check result can be read for it.", verdict="not_found",
                         method=METHOD, confidence="partial", fields={"conclusion": None, "passed": None, "commit": None, "pipeline": None},
                         limitations=["A private repository looks the same as one that does not exist."])
    if ours and theirs and ours[0][:2] == ("diff format", "failure") and larian.combined(c for _, c, _ in theirs) == "success" \
            and any(detail != "as written" for _, _, detail in theirs):  # output of a run, not only a statement that it passed
        ours = [("diff format", "neutral", ours[0][2] + "; the tests that were run count, not the header of the pasted diff")]
    every = theirs + ours
    if not every:
        point = next((m for pattern in (ci.PULL, ci.RUN, ci.COMMIT) if (m := pattern.search(rest))), None)
        body = missing(["the run, commit or pull request to look up (with its repository), the CI check results, or the diff"], EXAMPLE, METHOD)
        if point:
            body["answer"] = (f"It cannot be verified whether the checks passed: the question names {point.group().strip()} but not its repository, "
                              "and it holds no check results. "
                              f"Name the repository as owner/name, or paste the results. Example: {EXAMPLE}")
        return body
    conclusion = larian.combined(c for _, c, _ in every)
    passed = conclusion == "success"
    commit = seen or next(iter(SHA.findall(tampalan.without_code(text))), None)
    run, url = pipeline(text)
    bad = [f"{name} ({c.replace('_', ' ')}{'' if detail in ('as written', 'count as written') else ': ' + detail})" for name, c, detail in every if c != "success"
           and c not in ("skipped", "neutral") and (name, c, detail) not in ours]
    read = what_passed(theirs) or "the diff itself is sound"
    told = [f"{name}: {detail}" for name, _, detail in theirs if detail not in ("as written", "count as written") and not detail.startswith(("attempt", "does not count"))]
    if passed and told:
        read += f" ({'; '.join(told[:3])})"
    head = (f"Yes, the checks passed{f' for {commit}' if commit else ''}: {read}, so the conclusion is success." if passed else
            f"No, the checks did not pass{f' for {commit}' if commit else ''}: {conclusion.replace('_', ' ')}." + (" " + "; ".join(bad[:5]) + "." if bad else ""))
    if ours:
        head += " Diff: " + "; ".join(f"{name}: {detail}" for name, _, detail in ours) + "."
    if note:
        head += f" Of the results listed, {note}."
    if not theirs:
        head += " No test or CI results were given, so only the diff itself was checked."
    unclear = [] if passed is False and theirs else reading.conflicts + reading.loose
    if unclear:
        head += f" Not read (negated, two outcomes, or no check name next to it): {', '.join(unclear[:3])}."
    limitations = ["Read from the results written in the question; the tests were not run.",
                   "Syntax is checked for Python and JSON files only; other languages are named as not checked."]
    if unread:
        limitations.append(f"The record itself could not be read: {unread}.")
    unchecked = [name for name in files if not tampalan.checked(name)]
    if unchecked:
        limitations.append(f"Syntax not checked for: {', '.join(unchecked[:5])}.")
    sure = theirs and not unclear
    return reply(head, verdict="passed" if passed else conclusion, method=METHOD, confidence="computed" if sure else "partial",
                 fields={"conclusion": conclusion, "passed": passed, "commit": commit, "pipeline": run or url},
                 checks=[{"name": name, "conclusion": c, "detail": detail} for name, c, detail in every], files=files, limitations=limitations)
