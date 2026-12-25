"""Unified diffs written in a question: files touched, hunks that add up, whether they apply to an original that is given, and the syntax of the result.

Nothing is executed: Python is checked with `ast.parse` (it compiles to a tree and stops), JSON with the JSON reader. Decision D24.
"""
import ast
import json
import re
from dataclasses import dataclass, field

HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
FENCE = re.compile(r"```[^\n`]*\n(.*?)(?:```|\Z)", re.S)
NAMES = re.compile(r"^(?:---|\+\+\+) (?:[ab]/)?(\S+)")
GIT = re.compile(r"^diff --git a/(\S+) b/(\S+)")


@dataclass
class Hunk:
    old_start: int
    old_count: int
    new_start: int
    new_count: int
    lines: list = field(default_factory=list)  # (op, text), op in " +-"


@dataclass
class FilePatch:
    name: str = "(unnamed)"
    created: bool = False
    deleted: bool = False
    hunks: list = field(default_factory=list)
    problems: list = field(default_factory=list)
    waiting: bool = False  # opened by "diff --git", its "---" line not seen yet


def has_diff(text):
    return any(HUNK.match(line) for line in text.splitlines())


def parse(text):
    """Every file patch in the text. Prose around the diff is skipped."""
    files, current, hunk, left = [], None, None, (0, 0)

    def close():
        if hunk and left != (0, 0):
            current.problems.append(f"the hunk at old line {hunk.old_start} has {hunk.old_count - left[0]} old and {hunk.new_count - left[1]} new lines, "
                                    f"but its header says {hunk.old_count} and {hunk.new_count}")

    for line in text.splitlines():
        header, names, git = HUNK.match(line), NAMES.match(line), GIT.match(line)
        if hunk and left == (0, 0) and hunk.lines and line[:1] in (" ", "+", "-") and not names:
            current.problems.append(f"the hunk at old line {hunk.old_start} has more lines than its header says")
            hunk = None
        if hunk and left != (0, 0) and not header and line[:1] in (" ", "+", "-", "\\", ""):
            if line.startswith("\\"):
                continue
            op = line[:1] or " "  # an empty line inside a hunk is an empty context line
            hunk.lines.append((op, line[1:]))
            left = (left[0] - (op in " -"), left[1] - (op in " +"))
            if min(left) < 0:
                current.problems.append(f"the hunk at old line {hunk.old_start} has more lines than its header says")
                left = (0, 0)
            continue
        if git or (names and line.startswith("---")):
            close()
            hunk, left = None, (0, 0)
            if git or not (current and current.waiting):  # "diff --git" opens the file; its "---" line follows
                current = FilePatch(git[2] if git else names[1], waiting=bool(git))
                files.append(current)
            else:
                current.waiting = False
            if names:
                current.created = names[1] == "/dev/null"
        elif names and current:
            current.name = names[1] if names[1] != "/dev/null" else current.name
            current.deleted = names[1] == "/dev/null"
        elif header:
            close()
            if current is None:
                current = FilePatch()
                files.append(current)
            old_start, old_count, new_start, new_count = (int(g) if g is not None else 1 for g in header.groups())
            hunk = Hunk(old_start, old_count, new_start, new_count)
            current.hunks.append(hunk)
            left = (old_count, new_count)
    close()
    for patch in files:
        starts = [h.old_start for h in patch.hunks]
        if starts != sorted(starts):
            patch.problems.append("the hunks are out of order")
        if patch.created and any(h.old_count for h in patch.hunks):
            patch.problems.append("a new file cannot remove lines")
    return [patch for patch in files if patch.hunks]


def apply(original, patch, fuzz):
    """(new text, offsets used, problem). Lines are compared without trailing spaces; a hunk may sit up to `fuzz` lines from where it says."""
    lines, out, cursor, offsets = original.split("\n"), [], 0, []
    for number, hunk in enumerate(patch.hunks, 1):
        old = [text for op, text in hunk.lines if op in " -"]
        want = hunk.old_start - 1 if hunk.old_count else hunk.old_start
        place = next((want + shift for shift in sorted(range(-fuzz, fuzz + 1), key=abs)
                      if want + shift >= cursor and [x.rstrip() for x in lines[want + shift:want + shift + len(old)]] == [x.rstrip() for x in old]), None)
        if place is None:
            return None, offsets, f"hunk {number} of {patch.name} does not apply: the lines it expects at line {hunk.old_start} are not in the original"
        offsets.append(place - want)
        out += lines[cursor:place] + [text for op, text in hunk.lines if op in " +"]
        cursor = place + len(old)
    return "\n".join(out + lines[cursor:]), offsets, None


def created_text(patch):
    return "\n".join(text for hunk in patch.hunks for op, text in hunk.lines if op == "+")


def syntax(name, text):
    """None = fine or not a language that is checked; otherwise the error."""
    try:
        if name.endswith(".py"):
            ast.parse(text, filename=name)
        elif name.endswith(".json"):
            json.loads(text)
    except SyntaxError as error:
        return f"{name}: Python syntax error at line {error.lineno}: {error.msg}"
    except (ValueError, RecursionError, MemoryError) as error:
        return f"{name}: {'JSON is not valid' if name.endswith('.json') else 'cannot be parsed'}: {str(error)[:80]}"
    return None


def checked(name):
    return name.endswith((".py", ".json"))


def blocks(text):
    """(diff texts, other fenced blocks with the 120 characters before each)."""
    fenced = [(m.start(), m.group(1)) for m in FENCE.finditer(text)]
    diffs = [body for _, body in fenced if has_diff(body)]
    others = [(text[max(0, at - 120):at], body) for at, body in fenced if not has_diff(body)]
    if not diffs and has_diff(FENCE.sub("", text)):
        diffs = [FENCE.sub("", text)]
    return diffs, others


def without_code(text):
    """The prose of the question: fenced blocks and diff lines taken out, so a '+ assert passed' line is not read as a result."""
    prose = FENCE.sub(" ", text)
    if not has_diff(prose) and not re.search(r"^(?:\+|--- )", prose, re.M):
        return re.sub(r"^- ", "", prose, flags=re.M)  # a bullet list, not removed lines
    return "\n".join(line for line in prose.splitlines() if not (HUNK.match(line) or re.match(r"^(?:[+\-] |[+\-]{3} |diff --git )", line)))
