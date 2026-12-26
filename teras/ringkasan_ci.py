"""Machine-written CI summaries in a question: a check-run object, JUnit attributes, exit codes, linter totals, re-run attempts, required checks, a coverage gate.

Each reader returns (name, conclusion, detail) items, or nothing. They come before the word-by-word reader of teras/larian.py, which knows only names and outcomes.
"""

import json
import re

from teras import ci, larian
from teras.tetapan import ci_records

SUITE = re.compile(r"\b(tests|failures|errors|skipped)=\"?(\d+)\"?")
STAGED = re.compile(r"\bexit codes\b[^\d\n]*?[\w.-]+\s*[:=]\s*\d{1,3}\s*[,;]", re.I)  # "exit codes: fmt: 0, vet: 0, test: 1"
EXIT = re.compile(r"\bmake(?:\[\d+\])?: \*\*\* [^\n]*?\bError (\d{1,3})\b"
                  r"|\b(?:exit(?:ed)?(?:\s+with)?(?:\s+(?:code|status))|exit[_ ]code|returned\s+exit\s+code)\s*[:=]?\s*(\d{1,3})\b", re.I)
ATTEMPT = re.compile(r"\battempt\s+#?(\d+)[^:\n]{0,60}:\s*([^\n]+)", re.I)
NUMBERED = re.compile(r"^[ \t>*•-]*(?:attempt|run|try)\s+#?([1-9])\b[ \t:,=-]*([^\n]*)$", re.I | re.M)
REQUIRED = re.compile(r"\brequire[sd]?\b[^.:\n]{0,60}(?:checks?|status(?:es)?|jobs?)\b[^.:\n]{0,20}:\s*([^.\n]+)", re.I)
COVER = re.compile(r"\bcoverage\b[^.\n%]{0,40}?(?:\bfrom\s+\d[\d.]*\s?%?\s+(?:down\s+|up\s+)?to\s+)?(\d{1,3}(?:\.\d+)?)\s?%", re.I)
GATE = re.compile(r"\b(?:fail[_ -]under|minimum|threshold|gate|at least|below|required?)\b[^.\n%\d]{0,30}(\d{1,3}(?:\.\d+)?)\s?%", re.I)


LINES = re.compile(r"\b(\d[\d,]*) (?:of|/|out of) (?:the )?(\d[\d,]*) lines\b", re.I)
STAGE = re.compile(r"\b(?:stage|job|step|check|name)=\"?([\w./-]+)\"?[^\n]*?\b(?:status|conclusion|result|state)=\"?(\w+)", re.I)


def num(text):
    return int(text.replace(",", ""))


LINE = re.compile(
    r"^[ \t>*•-]*([A-Za-z][^\n:=|]{0,60}?)[ \t]*(?::|=|\||\s-\s|–|\.{2,}|\s(?=\S+\s*$))[ \t]*[`*]?([A-Za-z_]+(?: (?:out|progress))?)[`*]?(?![\w])([^\n]{0,80})$",
    re.M,
)


def from_lines(text, least=2):
    """One check per line ("typecheck: success", "python 3.12: failure (continue-on-error: true)"), when at least `least` lines have that form."""
    out = []
    for m in LINE.finditer(text):
        conclusion, name = larian.conclusion_of(m[2]), m[1].strip(" `*\"'.-")
        if m[3].rstrip().endswith("?") or re.search(r"[.?!]\s|\s{2}|\t", name) or len(name.split()) > 7:
            continue  # a sentence or a question, not a line of a list
        if conclusion and name and not re.search(r"\b(?:rule|must|require[sd]?|overall|note)\b", name, re.I):
            out.append((name, conclusion, "as written"))
    return out if len(out) >= least else []


def _cell(text):
    """The outcome in a table cell: one word, a mark with a word ("✅ passed"), or a check that has not run."""
    return larian.conclusion_of(text) or ci_records()["cells"].get(text.lower()) or next((c for part in text.split() if (c := larian.conclusion_of(part.strip(".,()")))), None)


def from_table(text):
    """A table with a result column and perhaps an attempt column, of which the last attempt counts."""
    out, head = {}, None  # head: width, column of the result, of the attempt, of "required"
    for line in text.split("\n"):
        cells = [c.strip(" `*") for c in line.strip().strip("|").split("|")] if "|" in line else []
        if len(cells) < 2:
            head = None
        elif head is None:
            words = [c.lower() for c in cells]
            column = next((i for i, w in enumerate(words) if re.search(r"result|status|conclusion|outcome|state", w)), None)
            tries = next((i for i, w in enumerate(words) if re.search(r"attempt|try|run #|retry", w)), None)
            needed = next((i for i, w in enumerate(words) if re.fullmatch(r"required\??|mandatory\??|blocking\??", w)), None)
            head = (len(cells), column, tries, needed) if column else None
        elif len(cells) == head[0] and (conclusion := _cell(cells[head[1]])) and cells[0]:
            if head[3] is not None and cells[head[3]].lower() in ("no", "false", "optional", "✗", "❌", "n"):
                conclusion = "neutral" if conclusion != "success" else conclusion
            order = int(cells[head[2]]) if head[2] and cells[head[2]].isdigit() else 0
            if cells[0] not in out or out[cells[0]][0] <= order:
                out[cells[0]] = (order, conclusion)
    return [(name, conclusion, "as written" if not order else f"attempt {order}") for name, (order, conclusion) in out.items()]


SAID = re.compile(r"\s*(?:and\s+|but\s+)?([A-Za-z][\w./-]*(?: [\w./-]+)?)\s+(?:is\s+|was\s+|has\s+)?([A-Za-z]+)\s*")


def from_commas(text):
    """"compile passed, unit-test passed, sast failed, docs passed": three or more in a row, whatever the checks are called."""
    best, run = [], []
    for part in re.split(r"[,;:\n]|\.(?=\s|$)|(?<=\w) and (?=\w)", text):
        m = SAID.fullmatch(part)
        conclusion = m and larian.conclusion_of(m[2])
        good = conclusion and not re.match(r"(?:all|it|they|everything|nothing|the|we|i)\b", m[1], re.I)
        run = [*run, (m[1], conclusion, "as written")] if good else []
        best = max(best, run, key=len)
    if len(best) > 2:
        return best
    for line in text.split("\n"):  # "ubuntu ✅ macos ✅ windows ❌": the mark follows its name
        marks = TICKS.findall(line)
        if len(marks) > 1 and re.match(r"\s*\w", line):
            return [(name, "success" if mark[0] in "✅✔" else "failure", "as written") for name, mark in marks]
    return []


RUNNER = re.compile(r"^\s*(PASS|FAIL)\s+([\w./-]*[./]\w[\w./-]*)", re.M)


def from_log(text):
    """stage=test status=success, one per line; the last line of a stage counts."""
    files = {m[2]: "success" if m[1] == "PASS" else "failure" for m in RUNNER.finditer(text)}
    if len(files) > 1:
        return [(name, c, "as written") for name, c in files.items()]
    found = {m[1]: c for m in STAGE.finditer(text) if (c := larian.conclusion_of(m[2]))}
    return [(name, c, "as written") for name, c in found.items()]


def objects(text):
    """JSON objects written in the text."""
    out, at, decoder, wrong = [], 0, json.JSONDecoder(), 0
    while wrong < 50 and (at := text.find("{", at)) >= 0:
        try:
            data, end = decoder.raw_decode(text, at)
        except (ValueError, RecursionError):
            at, wrong = at + 1, wrong + 1
            continue
        out.append(data)
        at = end
    return out


def _walk(data):
    if isinstance(data, dict):
        yield data
        for item in data.values():
            yield from _walk(item)
    elif isinstance(data, list):
        for item in data:
            yield from _walk(item)


def from_json(text):
    out, commit = [], None
    for data in objects(text):
        for item in _walk(data):
            commit = commit or item.get("head_sha") or item.get("sha")
            state = item.get("conclusion") or item.get("status") or item.get("state")
            name = str(item.get("name") or item.get("job") or item.get("context") or "check")
            if isinstance(state, str) and state.lower() in ci_records()["conclusions"]:
                out.append((name, ci.conclusion_of(state), "as written"))
            counts = item.get("tests") if isinstance(item.get("tests"), dict) else item
            failed = [counts.get(k) for k in ("failed", "failures", "errors") if isinstance(counts.get(k), int)]
            if failed and not isinstance(state, str) and counts is not item:
                out.append(
                    (name, "failure" if sum(failed) else "success", f"{sum(failed)} failed" + (f", {counts['passed']} passed" if "passed" in counts else ""))
                )
            covered, lines, floor = item.get("covered_lines"), item.get("total_lines"), item.get("fail_under")
            if covered and lines and floor:
                share = 100 * covered / lines
                out.append(("coverage", "success" if share >= floor else "failure", f"{share:.1f}% against {floor}%"))
    return out, commit


def from_suite(text):
    held = dict((k, int(v)) for k, v in SUITE.findall(text))
    if "tests" not in held or not {"failures", "errors"} & set(held):
        return []
    bad = held.get("failures", 0) + held.get("errors", 0)
    passed = held["tests"] - bad - held.get("skipped", 0)
    return [
        (
            "test suite",
            "failure" if bad else "success",
            f"{held.get('failures', 0)} failures, {held.get('errors', 0)} errors, {held.get('skipped', 0)} skipped, {passed} of {held['tests']} passed",
        )
    ]


GROUPS = re.compile(r"\b(FAIL_TO_PASS|PASS_TO_PASS)\W+(\d+)\s*/\s*(\d+)")  # an evaluation of a patch: tests it must fix, and tests it must not break
AUTOMAKE = re.compile(r"^#\s*(PASS|FAIL|ERROR|SKIP|XFAIL|XPASS):\s*(\d+)\s*$", re.M)
TICKS = re.compile(r"([\w][\w./-]*+)\s*(✅|❌|✔️?|✗|✖)")
KERNEL = re.compile(r"\b(pass|fail|skip|xfail|xpass|error):(\d+)\b")  # "# Totals: pass:5 fail:0 skip:0"
SHORT = {"pass": "passed", "fail": "failed", "error": "errors"}
RSPEC = re.compile(r"\b(\d+) examples?, (\d+) failures?, (\d+) pending\b")  # an example marked pending is one that is skipped on purpose
TOTALS = re.compile(r"\b(pass(?:ed|ing)|fail(?:ed|ing|ures)|errors|skipped|pending|ignored)\s*[:=]\s*(\d+)\b", re.I)


def from_totals(text):
    """ "Failed: 0, Passed: 176, Skipped: 0": (items, the text without them)."""
    text = KERNEL.sub(lambda m: f"{SHORT.get(m[1], 'skipped')}: {m[2]}", text)
    text = AUTOMAKE.sub(lambda m: f"{SHORT.get(m[1].lower(), 'skipped')}: {m[2]}", text)
    text = RSPEC.sub(lambda m: f"{int(m[1]) - int(m[2]) - int(m[3])} passed, {m[2]} failed, {m[3]} skipped", text)
    held = {m[1].lower(): int(m[2]) for m in TOTALS.finditer(text)}
    good = sum(n for word, n in held.items() if word.startswith("pass"))
    bad = sum(n for word, n in held.items() if word.startswith(("fail", "error")))
    if len(held) < 2 or not good + bad:
        return [], text
    return [("test totals", "failure" if bad else "success", f"{good} passed, {bad} failed")], TOTALS.sub("", text)


def from_attempt_table(text):
    """One row for each attempt and one column for each check: the last row counts."""
    rows = [[c.strip(" `*") for c in line.strip().strip("|").split("|")] for line in text.split("\n") if line.count("|") > 1]
    if len(rows) < 3 or not re.search(r"^(?:attempt|run|try)\b", rows[0][0], re.I) or {len(row) for row in rows} != {len(rows[0])}:
        return []
    numbered = [row for row in rows[1:] if re.search(r"\d", row[0])]
    if not numbered or any(re.search(r"result|status|conclusion|outcome", name, re.I) for name in rows[0]):
        return []
    last = max(numbered, key=lambda row: int(re.search(r"\d+", row[0])[0]))
    return [(name, c, f"attempt {last[0]}") for name, cell in zip(rows[0][1:], last[1:], strict=True) if (c := _cell(cell))]


def from_process(text):
    """Exit codes, a killed container, a linter that counts warnings, a cancelled run, a data race."""
    out = [(name, "success" if ok == whole else "failure", f"{ok} of {whole}") for name, ok, whole in GROUPS.findall(text)]
    if out:
        return out
    if m := re.search(r"\bOOMKilled\b", text):
        out.append(("process", "failure", "killed for running out of memory (OOMKilled, exit code 137)"))
    elif STAGED.search(text):
        out += [(name, "failure" if int(code) else "success", f"exit code {code}") for name, code in re.findall(r"([\w.-]+)\s*[:=]\s*(\d{1,3})\b", text)]
    elif codes := [int(a or b) for a, b in EXIT.findall(text) if int(a or b)]:
        why = {137: "killed, exit code 137", 143: "terminated, exit code 143", 124: "timed out, exit code 124"}
        out.append(("process", "timed_out" if codes[-1] == 124 else "failure", why.get(codes[-1], f"exit code {codes[-1]}")))
    if m := re.search(r"(\d+) problems? \((\d+) errors?, (\d+) warnings?\)", text):
        most = re.search(r"max-warnings[ =](\d+)", text)
        over = int(m[2]) or most and int(m[3]) > int(most[1])
        out.append(("lint", "failure" if over else "success", f"{m[2]} errors, {m[3]} warnings{f' with at most {most[1]} allowed' if most else ''}"))
    if re.search(r"\bCancell?ing since a higher priority\b", text):
        out.append(("run", "cancelled", "cancelled because a newer run was waiting"))
    if (m := LINES.search(text)) and (floor := re.search(r"(\d{1,3}(?:\.\d+)?)\s?%", text)) and num(m[2]):
        share = 100 * num(m[1]) / num(m[2])
        out.append(("coverage", "success" if share >= float(floor[1]) else "failure", f"{share:.1f}% against {floor[1]}%"))
    if re.search(r"^Ran \d+ tests? in [\d.]+s\s*\n\s*OK\b", text, re.M):
        out.append(("unittest", "success", f"{re.search(r'Ran (.*?) in', text)[1]}, OK"))
    if len(tap := re.findall(r"^(not ok|ok) \d+\b", text, re.M)) > 1:  # Test Anything Protocol
        out.append(("test output", "failure" if "not ok" in tap else "success", f"{tap.count('ok')} ok, {tap.count('not ok')} not ok"))
    if m := re.search(r"^OK \((\d+) tests?, \d+ assertions?\)", text, re.M):
        out.append(("phpunit", "success", f"OK, {m[1]} tests"))
    if re.search(r"WARNING: DATA RACE", text):
        out.append(("race detector", "failure", "data race reported"))
    if (cover := COVER.search(text)) and (gate := next((g for g in GATE.finditer(text) if g[1] != cover[1]), None)):
        out.append(("coverage", "success" if float(cover[1]) >= float(gate[1]) else "failure", f"{cover[1]}% against {gate[1]}%"))
    return out


AFTER = re.compile(r"^\W*before\b[^:\n]{0,40}:[^\n]*\d+ (?:failed|passed)[^\n]*\n+(\W*after\b[^:\n]{0,40}:)[^\n]*\d+ (?:failed|passed)", re.I | re.M)


def attempts(text):
    """The text with only the last attempt's results, when the attempts of one run are listed."""
    if m := AFTER.search(text):
        return text[: m.start()] + text[m.end(1) :], "the results after the patch count"
    found = list(ATTEMPT.finditer(text))
    found = found if len(found) > 1 else list(NUMBERED.finditer(text))
    if len(found) < 2:
        return text, None
    last = max(found, key=lambda m: int(m[1]))
    for m in sorted(found, key=lambda m: -m.start()):
        if m is not last:
            text = text[: m.start()] + " " * (m.end() - m.start()) + text[m.end() :]
        else:
            text = text[: m.start()] + " " * (m.start(2) - m.start()) + text[m.start(2) :]
    return re.sub(r"\ball other (?:jobs|checks)\s*:?\s*success[^.\n]*", "", text, flags=re.I), f"attempt {last[1]} is the latest and counts"


def excused(text, names):
    """Names of checks whose failure does not count: marked 'not required', 'continue-on-error' or 'allowed to fail', or left out of the list of required checks."""
    out = set()
    listed = REQUIRED.search(text)
    wanted = {w.strip(" `'\"").lower() for w in re.split(r",|\band\b", listed[1])} if listed else set()
    for name in names:
        line = next(
            (row for row in text.split("\n") if re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", row) and re.search(r"fail|error|cancel|time", row, re.I)),
            "",
        )
        if (
            re.search(r"not required|optional|non-?blocking|continue-on-error:?\s*true|allowed? (?:to )?fail", line, re.I)
            or wanted
            and wanted & {n.lower() for n in names}
            and name.lower() not in wanted
        ):
            out.add(name)
    return out
