"""A diff beside the numbered lines of the file that it changes: does the line it removes stand there? Line breaks arrive as spaces, so both are cut at their marks."""
import re

from teras.balasan import reply

LINES = re.compile(r"\b(?:hunk\s+target\s+lines|target\s+lines|current\s+lines|file\s+lines)\b[^:`]{0,60}:\s*(?:```\w*)?\s*(?P<body>\d+\s.*?)"
                   r"(?:```|\s(?:diff|patch)\s*:|\sdiff\s--git\b|\s---\s|$)", re.I | re.S)
HUNK = re.compile(r"@@ -(\d+)(?:,\d+)? \+\d+(?:,\d+)? @@(?P<body>.*?)(?=@@ -|```|$)", re.S)
FILE = re.compile(r"\+\+\+ (?:b/)?(\S+)")


def flat(text):
    return " ".join(text.split())


def numbered(body):
    """{line number: text} of "21 a = 1 22 b = 2": each mark is one more than the one before it."""
    body, held, first = flat(body), {}, re.match(r"(\d+)\s", body)
    at, number = first.end() if first else 0, int(first[1]) if first else 0
    while first:
        following = re.compile(rf"(?<!\S){number + 1}\s").search(body, at)
        held[number] = body[at:following.start() if following else len(body)].strip()
        if not following:
            return held
        at, number = following.end(), number + 1
    return held


def read(text):
    """(file, line number, what the diff removes, what stands there) when the one removed line differs from the file; None when it fits or cannot be told."""
    shown, hunks = LINES.search(text), list(HUNK.finditer(text))
    if not shown or len(hunks) != 1 or not (lines := numbered(shown["body"])):
        return None
    parts = re.split(r"(?:^|\s)([+-])\s(?=\s*\S)", f" {flat(hunks[0]['body'])} ")
    removed = [flat(body) for sign, body in zip(parts[1::2], parts[2::2], strict=True) if sign == "-"]
    if parts[1::2] != ["-", "+"] or len(removed) != 1 or removed[0] in lines.values():
        return None
    near = [(number, line) for number, line in lines.items() if line and removed[0].startswith(line) and re.match(r"\s*#", removed[0][len(line):])]
    name = FILE.search(text)
    return (name[1] if name else "the file", near[0][0], removed[0], near[0][1]) if len(near) == 1 else None


def replied(method, *texts):
    """The reply of patch-check for the first text whose diff does not fit the lines shown, or None."""
    clash = next(filter(None, map(read, texts)), None)
    if clash is None:
        return None
    name, line, removed, stands = clash
    told = f"No, the patch does not apply to {name}: it removes “{removed}”, but line {line} reads “{stands}”. The fix is not in place."
    return reply(told, verdict="failure", method=method, confidence="partial", fields={"conclusion": "failure", "passed": False, "commit": None, "pipeline": None},
                 limitations=["Judged from the lines shown in the question; no code was run."])
