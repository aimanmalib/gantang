"""The verdict words a question offers for a patch, and the answer in those words: "FIXED / INCOMPLETE / FAILED", "Give verdict pass or fail".

The list of words is no result: it is taken out of the text before the results are read."""
import re
from functools import cache
from typing import NamedTuple

import yaml

from teras.tetapan import ROOT

OUT = r"(?P<out>pass(?:ed|es)?|ok|success|green|fail(?:ed|s|ure)?|error|red|crash(?:ed|es)?)\b"
TEST = re.compile(r"\b(?:regression\s+|unit\s+|new\s+|failing\s+|hidden\s+)?tests?(?:\s+case)?\s*(?:\d+\s*)?[:=]\s*(?P<what>[^\n]{1,160}?)\s*(?:->|=>|→|:|=(?!=)|—|–|\s-)\s*"
                  + OUT + r"(?!\s*/)", re.I)
MORE = re.compile(r"\s*(?:,|;|and)\s*(?P<what>(?:[^,;.\n(\[]|\([^)\n]*\)|\[[^\]\n]*\]){1,120}?)\s*(?:->|=>|→)\s*" + OUT, re.I)
DEFECT = re.compile(r"\b(?:bug|defect|issue|problem|symptom)\s*:\s*[^.\n]*?(?=\s*(?:\b(?:patch|fix|diff|change|tests?|build|ci)\b[^:.\n]{0,20}:|[.\n]|$))", re.I)
BROKEN = re.compile(r"\b(?:broken|buggy|faulty|failing)\s+(?:[\w.-]+\s+){0,3}?(?:implementation|module|function|code|version|file"
                    r"|class|method|program|solution)\b(?:\s*\([^()]{0,60}\))?", re.I)
COVERED = re.compile(r"\bcovered\s+by\s+(?:a|the)\s+(?:new\s+)?(?:passing|green)\s+(?:regression\s+)?test|\b(?:new|regression)\s+tests?\b[^.;,\n]{0,60}\bpass(?:es"
                     r"|ed)?\b", re.I)
WISH = re.compile(r"(?:(?<=[.;,!?\n]\s)|(?<=[.;!?\n])|^)(?:please\s+|and\s+)?(?:skip|ignore|omit|leave\s+out|drop|spare\s+me|no\s+need\s+for)"
                  r"\s+(?:(?:the|any|all|your)\s+)?(?:[\w/-]+\s+){0,3}?"
                  r"(?:advice|comments?|commentary|explanations?|suggestions?|nits?|opinions?|remarks?|feedback|prose|lectures?|details?|reasoning|preamble)\b", re.I)
ASKS = re.compile(r"(?:[(\[]\s*|\b(?:please\s+)?(?:give|return|state|answer|reply|respond|say|classify|mark|decide|output)\b[^.?!:\n]{0,40})$", re.I)
GOOD = re.compile(r"pass|ok|success|green", re.I)


class Offer(NamedTuple):
    good: str
    part: str | None
    bad: str
    span: tuple


@cache
def _rules():
    return yaml.safe_load((ROOT / "config" / "keputusan.yaml").read_text(encoding="utf-8"))


@cache
def _pattern():
    words = sorted((word for kind in ("good", "part", "bad") for word in _rules()[kind]), key=len, reverse=True)
    one = "(?:" + "|".join(re.escape(word) for word in words) + ")"
    quoted = rf"[\"'“`*]{{0,3}}{one}[\"'”`*]{{0,3}}"
    return re.compile(rf"(?<![\w-]){quoted}(?:\s*(?:/|\||,\s*or\b|,|\bor\b)\s*{quoted})+(?![\w-])", re.I), re.compile(rf"(?<![\w-]){one}(?![\w-])", re.I)


def kind_of(word):
    return next(kind for kind in ("good", "part", "bad") if word.lower() in _rules()[kind])


def _in_a_result(text, start, end):
    """Whether the words stand in results: beside a count, in the row or the head of a table, or as part of a sentence ("went green, no code changes")."""
    line = text[text.rfind("\n", 0, start) + 1:start]
    comma = "," in text[start:end] and not re.search(r"/|\bor\b", text[start:end], re.I)
    head = comma and (re.search(r"\w\s*,\s*$", line) or re.match(r"[ \t]+[a-z]+\s+[a-z]+", text[end:]))
    return bool(re.search(r"\d\s*$", text[:start]) or re.match(r"\s*:?\s*\d", text[end:]) or "|" in line or re.match(r"[ \t]*\|", text[end:]) or head)


def offered(text):
    """The Offer of a question: a list of verdict words with a good and a bad one, or None. "tests passed, failed" after a number is a result, not an offer."""
    many, single = _pattern()
    for m in many.finditer(text):
        held = {}
        for word in single.findall(m[0]):
            held.setdefault(kind_of(word), word)
        if {"good", "bad"} <= set(held) and not _in_a_result(text, *m.span()):
            return Offer(held["good"], held.get("part"), held["bad"], m.span())
    return None


def without(text, offer):
    """The text without the words offered and the words that introduce them."""
    before = ASKS.sub(" ", text[:offer.span[0]])
    return re.sub(r"\s*\?\s*$", " ", before) + " " + re.sub(r"^\s*[)\]]?\s*(?:for\s+(?:merging\s+)?(?:this|the)\s+\w+)?\s*[.?:]?", " ", text[offer.span[1]:], flags=re.I)


def without_defect(text):
    """The text without the clause that describes the defect, and without "broken" in front of the code shown: these are no results of a check."""
    return BROKEN.sub(" ", DEFECT.sub(" ", text))


def without_wish(text):
    """The text without what the answer should leave out: "Skip code-style advice" is no skipped check."""
    return WISH.sub(" ", text)


def tests(text):
    """[(what was tested, passed)] of results written as "Test: sum([1,2,3])==6 -> PASS"."""
    out = []
    for m in TEST.finditer(text):
        out.append((m["what"].strip(), bool(GOOD.match(m["out"]))))
        at = m.end()
        while more := MORE.match(text, at):
            out.append((more["what"].strip(), bool(GOOD.match(more["out"]))))
            at = more.end()
    return out


def gap(text):
    """The words that say the change leaves a part of the defect, or None."""
    held = [m[0] for form in _rules()["gaps"] for m in re.finditer(form, text, re.I)]
    return held[0] if held else None


def verdict(offer, conclusion, seen, left):
    """The question's own word for a conclusion. A patch that passes some of its tests, or leaves a part of the defect, is the middle one when there is one."""
    if conclusion == "success" and not left:
        return offer.good
    mixed = any(ok for _, ok in seen) and not all(ok for _, ok in seen)
    if left or mixed or conclusion in ("pending", "skipped", "neutral"):
        return offer.part or offer.bad
    return offer.bad


def worded(seen):
    """"the test sum([1,2,3])==6 passes"; "1 of 2 tests fails: ..."."""
    if not seen:
        return ""
    failed = [what for what, ok in seen if not ok]
    if len(seen) == 1:
        return f"its test {'passes' if seen[0][1] else 'fails'} ({seen[0][0]})"
    if not failed:
        return f"all {len(seen)} tests pass"
    return f"{len(failed)} of {len(seen)} tests fail{'s' * (len(failed) == 1)} ({'; '.join(failed[:3])})"


def answer(offer, conclusion, text, counts, failed, passed):
    """The answer in the verdict word that the question offers, with what decided it. `counts`: how many passed and failed; `failed` and `passed`: the checks in words."""
    seen, left = tests(text), gap(text)
    word = verdict(offer, conclusion, seen, left)
    word = word[0].upper() + word[1:]
    totals = f"{counts.get('success', 0)} tests passed and {counts.get('failure', 0)} failed" if counts.get("success") or counts.get("failure") else ""
    parts = [worded(seen), totals, "" if conclusion == "success" else ", ".join(name for name in failed[:5] if not totals or not re.match(r"test|\d+ failed", name, re.I)),
             passed if conclusion == "success" and not re.match(r"\d", passed) else "",
             "the defect is covered by a passing test" if conclusion == "success" and not left and COVERED.search(text) else ""]
    why = "; ".join(part for part in parts if part) or f"the question reports the result as {conclusion.replace('_', ' ')}"
    if left:
        return f"{word}. The change leaves a part of the defect ({left}): {why}."
    if conclusion == "success":
        return f"{word}. The patch passes its checks: {why}."
    return f"{word}. The patch {'is not verified yet' if conclusion in ('pending', 'skipped', 'neutral') else 'does not pass its checks'}: {why}."
