"""Outcomes of tests and CI checks written in a question: `test_login fails`, `FAILED tests/a.py::b`, `build: success`, `12 passed, 2 failed`.

Pure text rules (decision D24). Only the outcome words in config/larian.yaml are read. A name is something written like code (an underscore, a dot,
`::`, a slash, a dash or backticks), or a plain check name from the list when the caller reads CI checks. Everything is found with one linear pass per
pattern and then linked token by token, so a long question costs the same as a short one.
"""
import re
from dataclasses import dataclass, field
from functools import cache

from teras.soalan import sentences
from teras.tetapan import runs

NAME = re.compile(r"`([^`\n]{1,120})`|(?<![\w./:-])([A-Za-z_][\w./:-]{0,150}(?:\[[^\]\s]{0,60}\])?(?: \([\w .,-]{1,40}\))?)")  # "test (ubuntu-latest)"
FILLER = re.compile(r"[\s,&:=—–.()-]*(?:(?:and|is|was|were|are|has|have|now|still|also|then|both|all|tests?|checks?|jobs?|steps?|each)\b[\s,&:=—–.()-]*)*")
NUMBER_WORDS = {"no": 0, "zero": 0, "none": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
NEAR = 60  # characters allowed between a name and its outcome
EXCEPT = re.compile(r"\s*,?\s*(?:except|apart\s+from|other\s+than|but\s+not|save)\s+(?:for\s+)?[^.;:]{1,120}?(?=,\s*(?:which|that|who)\b|[.;:]|$)", re.I)
NEGATED = re.compile(r"\b(?:not|never|no longer|cannot|n't|nor)\s+(?:\w+\s+)?$", re.I)


@dataclass(frozen=True)
class Outcome:
    name: str
    conclusion: str
    start: int


@dataclass
class Reading:
    outcomes: list = field(default_factory=list)   # Outcome, in the order of the text; one per name
    counts: dict = field(default_factory=dict)      # conclusion -> number stated, "12 passed"
    all_pass: bool = False                          # "all tests pass", "everything is green"
    conflicts: list = field(default_factory=list)   # names given two different outcomes
    loose: list = field(default_factory=list)       # outcome words tied to no name, or negated ("did not pass"): read as unknown

    free: list = field(default_factory=list)        # (start, end) of the outcome words tied to no name, without the negated ones

    told: list = field(default_factory=list)        # (sentence, conclusion) for the free ones that report a result (teras/ci_ayat.py)

    def named(self):
        return {o.name: o.conclusion for o in self.outcomes}

    def read_anything(self):
        return bool(self.outcomes or self.counts or self.all_pass)

    def empty(self):
        return not (self.read_anything() or self.loose)


@cache
def _vocabulary():
    words = {word.lower(): conclusion for conclusion, listed in runs()["outcomes"].items() for word in listed}
    alternation = "|".join(re.escape(word).replace(r"\ ", r"[\s_-]") for word in sorted(words, key=len, reverse=True))
    outcome = re.compile(rf"(?<![\w-])(?:{alternation})(?![\w-])", re.I)
    success = "|".join(re.escape(w) for w in runs()["outcomes"]["success"] if w.isalpha())
    every = re.compile(rf"(?<!not )(?<!n't )\b(?:all(?:\s+(?:of\s+(?:the|them)\s+)?\d+)?(?:\s+(?:the\s+)?(?:tests?|checks?|jobs?|specs?))?|everything(?:\s+else)?)\s+"
                       rf"(?:(?:have|has|are|is|were|was)\s+)?(?:{success})\b", re.I)
    count = re.compile(r"(?<!build )(?<!run )(?<!job )(?<!pipeline )(?<!workflow )(?<!PR )(?<!request )(?<!number )(?<!#)"  # "build 88 passed" counts nothing
                       rf"\b(\d{{1,6}}|{'|'.join(NUMBER_WORDS)})\s+(?:(?:tests?|checks?|jobs?|specs?)\s+)?(?:(?:also|all|have|had|were|are|now|still)\s+)?"
                       rf"({alternation})(?![\w-])", re.I)
    return words, outcome, every, count


def conclusion_of(word):
    words = _vocabulary()[0]
    return words.get(re.sub(r"[\s_-]+", " ", word.lower())) or words.get(word.lower())


def _names(text, taken, checks):
    cfg, out = runs(), []
    plain_checks, never = set(cfg["check_names"]) if checks else set(), set(cfg["not_names"])
    for match in NAME.finditer(text):
        if any(taken[match.start():match.end()]):
            continue
        quoted, raw = match.group(1), match.group(2)
        name = (quoted or raw).rstrip(".:-/")
        if not name:
            continue
        codelike = quoted or re.search(r"[_.:/-]", name) and re.search(r"[A-Za-z]", name)
        if conclusion_of(name) or (not codelike and (name.lower() not in plain_checks)) or (not quoted and name.lower() in never - plain_checks):
            continue
        out.append(("name", match.start(), match.start() + len(match.group(0).rstrip(".:-/")), name))
    return out


def _linked(text, left, right):
    gap = text[left:right]
    return len(gap) <= NEAR and FILLER.fullmatch(gap) is not None


def read(text, checks=False):
    """Every name with the outcome written next to it. `checks` = plain check names (build, lint) count as names too."""
    _, outcome, every, count = _vocabulary()
    found, taken = Reading(), [False] * len(text)
    asking = re.compile(rf"\s*(?:{'|'.join(runs()['asking'])})\b", re.I)
    for start, end in sentences(text):
        first = outcome.search(text, start, end)
        if text[start:end].rstrip().endswith("?") and asking.match(text, start) and first:
            taken[start:first.end()] = [True] * (first.end() - start)
    exceptions = []
    for match in every.finditer(text):
        found.all_pass = True
        taken[match.start():match.end()] = [True] * (match.end() - match.start())
        rest = EXCEPT.match(text, match.end())  # "all checks passed except codeql": the names after it did not pass
        if rest:
            exceptions.append((match.end(), rest.end()))
    for match in count.finditer(text):
        if any(taken[match.start():match.end()]):
            continue
        amount = NUMBER_WORDS.get(match.group(1).lower(), None)
        amount = int(match.group(1)) if amount is None else amount
        kind = conclusion_of(match.group(2))
        found.counts[kind] = found.counts.get(kind, 0) + amount
        taken[match.start():match.end()] = [True] * (match.end() - match.start())
    given = {}
    for start, end in exceptions:
        for _, at, _, name in _names(text[:end], [False] * end, checks):
            if at >= start:
                given[name] = ("failure", at)
        tail = re.match(r",\s*(?:which|that|who)\s+[^.;]{0,30}", text[end:])  # ", which failed" restates it
        stop = end + (tail.end() if tail else 0)
        taken[start:stop] = [True] * (stop - start)
    words = [("word", m.start(), m.end(), conclusion_of(m.group())) for m in outcome.finditer(text) if not any(taken[m.start():m.end()])]
    for _, start, end, _ in words:
        taken[start:end] = [True] * (end - start)
    tokens = sorted(words + _names(text, taken, checks), key=lambda token: token[1])
    for index, (kind, start, end, value) in enumerate(tokens):
        if kind != "word":
            continue
        if NEGATED.search(text[max(0, start - 24):start]):
            found.loose.append(re.sub(r"^\S*\s+", "", text[start - 24:end]) if start > 24 else text[:end].strip())
            continue
        before, cursor = [], start
        for other in reversed(tokens[:index]):
            if other[0] != "name" or not _linked(text, other[2], cursor):
                break
            before.append(other)
            cursor = other[1]
        after, cursor = [], end
        if not before or all(name[3] in given for name in before):
            for other in tokens[index + 1:]:
                if other[0] != "name" or not _linked(text, cursor, other[1]):
                    break
                after.append(other)
                cursor = other[2]
        if not before and not after:
            found.loose.append(text[start:end])
            found.free.append((start, end))
        for _, at, _, name in [*before, *after]:
            if name in given and given[name][0] != value and name not in found.conflicts:
                found.conflicts.append(name)
            given[name] = (value, at)
    found.outcomes = [Outcome(name, conclusion, at) for name, (conclusion, at) in sorted(given.items(), key=lambda item: item[1][1])]
    return found


def pronoun(text, checks=False):
    """'it' / 'this test' right before an outcome word ("it still fails"), or an outcome word with its subject left out after 'and' / 'but', is given
    the test's name when the question names exactly one test."""
    names = {name for *_, name in _names(text, [False] * len(text), checks)}
    if len(names) != 1:
        return text
    name, then = next(iter(names)), rf"(?=\s+(?:(?:still|now|also|then|again|only)\s+)?{_vocabulary()[1].pattern})"
    text = re.sub(rf"\b(?:it|this\s+test|the\s+test|that\s+test)\b{then}", lambda _: name, text, flags=re.I)
    return re.sub(rf"\b(and|but|yet)\b{then}", lambda m: f"{m[1]} {name}", text, flags=re.I)  # "passed on main but fails on the PR": the subject is left out


def combined(conclusions):
    """One conclusion for several: the first in the configured precedence that is present."""
    present = set(conclusions)
    return next((c for c in runs()["precedence"] if c in present), None)
