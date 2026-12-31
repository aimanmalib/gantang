"""Test results written as a change of state: "login: P>F", "test_a pass -> fail". Each row holds one test before and after; a row that cannot be read stops the reading."""
import re
from typing import NamedTuple

STATE = r"(?:pass(?:ed|es|ing)?|fail(?:ed|s|ing|ure)?|ok|green|red|error(?:ed)?|skip(?:ped)?|P|F|S)"
ARROW = r"(?:->|=>|→|➔|>|\bto\b)"
NAME = r"(?P<name>[A-Za-z_][\w./\[\]-]*+(?:::[\w\[\]-]++)*+)"   # never given back letter by letter: a long run of them took seconds
GAP = r"(?:\s*+[:=|(,]\s*+|\s++(?:(?:went|goes|from)\s++)*+)"
ROW = re.compile(rf"(?<![\w>-]){NAME}[`\"']?{GAP}(?P<old>{STATE})\s*(?P<arrow>{ARROW})\s*(?P<new>{STATE})(?![\w>-])", re.I)
ARROWS = re.compile(rf"(?<![\w-]){STATE}\s*{ARROW}\s*{STATE}(?![\w>-])", re.I)
SIGNS = re.compile(r"->|=>|→|➔|(?<=\w)>(?=\w)")
LEGEND = re.compile(r"\b(?P<first>baseline|before|old|previous|main|base|current|after|new|candidate|head)\s*(?:->|=>|→|>|to|/)\s*"
                    r"(?P<then>baseline|before|old|previous|main|base|current|after|new|candidate|head)\b", re.I)
EARLIER = {"baseline", "before", "old", "previous", "main", "base"}


class Row(NamedTuple):
    name: str
    before: str   # pass, fail or skip
    after: str


def state(word):
    first = word.lower()
    return "skip" if first.startswith("s") else "pass" if first in ("p", "ok", "green") or first.startswith("pass") else "fail"


def read(text):
    """[Row] of a question that writes at least two results this way, or None."""
    turned, legend = False, LEGEND.search(text)
    if legend:
        first, then = (legend[side].lower() in EARLIER for side in ("first", "then"))
        if first == then:
            return None
        turned = then
        text = text[:legend.start()] + " " * len(legend[0]) + text[legend.end():]
    rows = [m for m in ROW.finditer(text)]
    if len(rows) < 2 or len(rows) != len(ARROWS.findall(text)) or len(SIGNS.findall(text)) > len(rows) or len({m["name"] for m in rows}) != len(rows):
        return None
    if any(len(m[side]) == 1 and not m[side].isupper() for m in rows for side in ("old", "new")):
        return None
    return [Row(m["name"], *((state(m["new"]), state(m["old"])) if turned else (state(m["old"]), state(m["new"])))) for m in rows]


def listed(names):
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def told(rows):
    """(sentence, whether something regressed, {regressed, fixed, still, stopped}, passing now, run now)"""
    kinds = {"regressed": [row.name for row in rows if (row.before, row.after) == ("pass", "fail")],
             "fixed": [row.name for row in rows if (row.before, row.after) == ("fail", "pass")],
             "still": [row.name for row in rows if row.before == row.after == "fail"],
             "stopped": [row.name for row in rows if row.after == "skip" != row.before],
             "new": [row.name for row in rows if (row.before, row.after) == ("skip", "fail")]}
    ran, passing = [[row for row in rows if getattr(row, side) != "skip"] for side in ("before", "after")], []
    for side, held in zip(("before", "after"), ran, strict=True):
        passing.append(sum(getattr(row, side) == "pass" for row in held))
    broke, many = kinds["regressed"], len(kinds["regressed"])
    text = f"Yes, {many} test{'s' * (many != 1)} regressed: {listed(broke)}." if broke else "No regression: no test that passed before fails now."
    text += f" Fixed: {listed(kinds['fixed']) if kinds['fixed'] else 'none'}."
    text += f" Pass rate: {rate(passing[1], len(ran[1]))}, against {rate(passing[0], len(ran[0]))} before." if all(ran) else ""
    text += f" Failing before and after: {listed(kinds['still'])}." if kinds["still"] else ""
    text += f" Failing now, not run before: {listed(kinds['new'])}." if kinds["new"] else ""
    text += f" No longer run: {listed(kinds['stopped'])}." if kinds["stopped"] else ""
    return text, bool(broke), kinds, passing[1], len(ran[1])


def rate(good, every):
    return f"{good} of {every} ({good * 100 / every:.1f}%)".replace(".0%", "%")
