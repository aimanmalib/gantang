"""Results of checks told in ordinary sentences: "went through without errors", "the re-run passed", "3 of 4 jobs passed".

The phrases are in config/ci-ayat.yaml. Each is replaced by one word that teras/larian.py knows, so there is still a single reader of outcomes.
"""
import re
from functools import cache

from teras import larian
from teras.soalan import sentences
from teras.tetapan import ci_phrases, runs

CLAUSE = re.compile(r"[,;]\s+|\.\s+|\n|\s(?=(?:but|then|and\s+then|although|though|whereas|while|after)\b)|\s(?=and\s+(?:the\s+)?(?:\w+\s+){0,3}?(?:passed|failed)\b)", re.I)
COUNTED = r"(?:\d{1,6}|one|two|three|four|five|six|seven|eight|nine|ten)"
WORD = dict(zip("one two three four five six seven eight nine ten".split(), range(1, 11), strict=True))
SHARE = re.compile(rf"\b({COUNTED})\s*(?:of|/|out\s+of)\s*(?:the\s+|its\s+|all\s+)?({COUNTED})\b(?!\s?%)"
                   r"((?:\s+(?!and\b|but\b)[a-z-]+){0,3}?)\s+(?:(?:have|has|are|were|was)\s+)?"
                   r"(passed|pass|succeeded|green|successful|ok|failed|fail)\b", re.I)
MACHINE = re.compile(r"\b(?:CI|log|GitHub|GitLab|pipeline|report|dashboard)\W*$", re.I)  # "CI says" is no opinion
WORDED = {"success": "passed", "failure": "failed"}  # "the run failure" is a noun, "the run failed" a result
TRY = re.compile(r"\b(?:attempt|try|run)\s+#?([1-9])\b", re.I)
WITHOUT = re.compile(r"^\W*(?:on\s+\w+,?\s+)?(?:before|without)\s+(?:my|the|this|our)\s+(?:patch|change|fix)(?:\s*[,:]|\s+(?=(?:the|all|we|it|our|\d+)\b))", re.I)
DAYS = r"(?:mon|tues|wednes|thurs|fri|satur|sun)day"
COUNTS = re.compile(rf"\b({DAYS})(?:'s)?\s+(?:run|one|result|build)\s+(?:is|was)\s+the\s+(?:final|latest|last|most\s+recent)\b", re.I)
CONTRARY = re.compile(r"\ball\s+(?:of\s+(?:the|its)\s+)?(?:\d+\s+)?(?:checks|tests|jobs|specs|steps|cases)\s+"
                      r"(?:(?:have|are|were|now)\s+)?(?:passed|pass|succeeded|green|successful)\b"
                      r"|\b(?:0|no|zero)\s+fail(?:ed|ing|ures?)\b(?!\s*,?\s*[1-9]\d*\s+(?:errors?|broken))"
, re.I)
RECORDED = re.compile(r"\b(?:job|run|build|pipeline)\s+(?:is\s+|was\s+)?marked\s+(?:as\s+)?(?:passed|green|successful)\b"
                      r"|\b(?:build|workflow|pipeline|overall|final|run)\s+(?:(?:state|status|result|conclusion|verdict)|finished)\s*(?:[:=]|is|was)?\s*[\"'“]?"
                      r"(?:passed|success\w*|green)\b|\ball\s+\d+\s+(?:succeeded|passed|green)\b|\bexit(?:ed|s)?\s+(?:code|status|with)\s*(?:was|is|:|=|code)?\s*0\b", re.I)
SHARD = re.compile(r"(?<![\d/])([1-9]\d?)/([1-9]\d?)(?![\d/])")
MEANS = re.compile(r"\bmeans?\b.*\b(?:0|zero|else|otherwise|any)\b|\b(?:0|zero|else|otherwise)\b.*\bmeans?\b", re.I | re.S)
HEARSAY = re.compile(r"\b(?:pretty\s+sure|i\s+think|thought|thinks?|probably|guess|apparently|swears?|insists?|believes?)\b", re.I)
TURN = re.compile(r"\b(?:(?:fix|patch|change|commit)\s+(?:was|is|got|has\s+been|had\s+been)\s+(?:pushed|merged|applied|committed|landed)|"
                  r"pushed\s+(?:a|the)\s+(?:\w+\s+)?(?:fix|commit)|then\s+(?:i\s+)?(?:applied|pushed)|(?:new|latest)\s+(?:run|head\s+commit|commit))\b", re.I)
SUBJECT = re.compile(r"\b(patch|PR|MR|commit|pull\s+request|merge\s+request)\s+#?(\d+|[A-Z]\b)", re.I)
FINAL = re.compile(r"^\W*(?:pipeline|workflow|overall|final\s+(?:result|status|conclusion))\b[^\n:]{0,20}:\s*(\w+)", re.I | re.M)
BARE_SHARE = re.compile(r"\b(tests?|checks?|specs?|jobs?)\s*[:=]?\s*(\d{1,6})\s*/\s*(\d{1,6})(?![\d/])", re.I)


@cache
def _rules():
    cfg = ci_phrases()
    phrases = [(re.compile(row["from"].replace("{what}", cfg["findings"]), re.I), row["to"]) for row in cfg["phrases"]]
    return phrases, {key: re.compile(cfg[key], re.I) for key in ("again", "first", "unreal", "since", "past", "local", "follows", "optional", "asking", "status",
                                                                         "nouns", "marks", "tries", "opinion", "runs")}


def _outcome():
    return larian._vocabulary()[1]


def asks(sentence):
    """A sentence that asks for the outcome ("Tell me whether it passes.") says nothing about it."""
    return sentence.rstrip().endswith("?") or bool(_rules()[1]["asking"].search(sentence))


def stated(text):
    """Spans of the text that state something. "Determine whether the patch passed: build ok, lint failed." states what follows the colon."""
    for start, end in sentences(text):
        if not asks(text[start:end]):
            yield start, end
        elif (colon := text.find(": ", start, end)) >= 0 and not asks(text[colon + 2:end]) and _rules()[1]["asking"].search(text[start:colon]):
            yield colon + 2, end


def _told(text, change):
    """The text with `change` applied to every part that states something."""
    out, at = [], 0
    for start, end in stated(text):
        out += [text[at:start], change(text[start:end])]
        at = end
    return "".join(out) + text[at:]


def _plain(sentence):
    phrases, rules = _rules()
    sentence = rules["marks"].sub(lambda m: f"{m[2]}: {_plain(m[1])}", sentence)
    sentence = _last_numbered(sentence, rules["tries"])
    for pattern, word in phrases:
        sentence = pattern.sub(word, sentence)
    if rules["local"].search(sentence):  # "passes on my machine, but CI failed": only the CI result counts
        sentence = re.sub(rf"{_outcome().pattern}(?=[^,;.]{{0,30}}(?:{rules['local'].pattern}))", "was run", sentence, flags=re.I)
    return sentence


def _last_numbered(sentence, tries):
    """Outcomes that carry the number of their attempt, in one sentence: only the highest number stays."""
    order = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5}
    found = [(order.get((m[1] or "").lower()) or int(m[2]), word) for word in _outcome().finditer(sentence) if (m := tries.match(sentence, word.end()))]
    if len(found) < 2:
        return sentence
    last = max(found, key=lambda item: item[0])[1]
    for _, word in sorted(found, key=lambda item: -item[1].start()):
        if word is not last:
            sentence = sentence[:word.start()] + "tried" + sentence[word.end():]
    return sentence


def _clauses(text):
    """[(start, end)] of the clauses of the sentences that state something."""
    out = []
    for start, end in stated(text):
        at = start
        for m in CLAUSE.finditer(text, start, end):
            out.append((at, m.start()))
            at = m.end()
        out.append((at, end))
    return [(a, b) for a, b in out if text[a:b].strip()]


def _names(clause):
    known = {name.rstrip("s") for name in runs()["check_names"]} - {"test", "check"}
    return {word.rstrip("s") for word in re.findall(r"[a-z0-9_]+", clause.lower())} & known


def last_tries(text):
    """(text, note): the outcome of a re-run put in the place of the outcome it replaces."""
    rules = _rules()[1]
    first = re.compile(f"{rules['first'].pattern}|{rules['past'].pattern}", re.I)
    spans, edits = _clauses(text), []
    if len(spans) > 80:  # a long log, not a story; every clause is compared with every other
        return text, None
    for i, (start, end) in enumerate(spans):
        for _, later in spans[i + 1:i + 3]:  # "the second attempt was run on the same commit, and every check passed"
            if not rules["again"].search(text, start, end) or _outcome().search(text, start, end) or re.search(r"[.?!]\s|\n", text[end:later]):
                break
            end = later
        clause = text[start:end]
        strong = rules["again"].search(clause)
        marker, words = strong or rules["since"].search(clause), list(_outcome().finditer(clause))
        if not marker or not words or rules["unreal"].search(clause[:marker.start()]) or first.search(clause):
            continue
        near = min(words, key=lambda m: min(abs(m.start() - marker.end()), abs(marker.start() - m.end())))
        final = larian.conclusion_of(near.group())
        held = [(a, b) for a, b in spans if (a, b) != (start, end) and _outcome().search(text, a, b) and not any(a <= e[0] < b for e in edits)]
        marked = [span for span in held if first.search(text[slice(*span)])]
        before = [span for span in held if span[1] <= start]
        mine = _names(clause)
        same = [span for span in before if mine & _names(text[slice(*span)])]
        if mine and not same and not marked:
            continue  # it names a check that had no earlier result: an ordinary result of its own
        if not strong and not same and not marked:
            continue
        target = (same or marked or before or [None])[-1]
        if target is None:
            continue
        old = _outcome().search(text, *target)
        edits += [(old.start(), old.end(), WORDED.get(final, final).replace("_", " ")), (start, end, "." if text[:end].rstrip().endswith((".", "!")) else "")]
    for start, end, new in sorted(edits, reverse=True):
        text = text[:start] + new + text[end:]
    return text, "the last attempt counts, not the earlier one" if edits else None


def _shares(text):
    """"3 of 4 jobs passed" leaves one that did not, unless the question says what happened to it."""
    def write(m):
        part, whole = (WORD.get(m[i].lower()) or int(m[i]) for i in (1, 2))
        word = m[4]
        if part > whole or not whole:
            return m.group()
        good = larian.conclusion_of(word) == "success"
        rest = whole - part
        if not good:
            return f"{part} failed" + (f", {rest} passed" if rest else "")
        around = larian.read(text[:m.start()] + " ; " + text[m.end():], checks=True)
        others = sum(count for kind, count in around.counts.items() if kind != "success")
        if not others and (around.free or around.outcomes):
            return f"{part} passed"  # what happened to the others is told in words
        return f"{part} passed" + (f", {rest - others} failed" if rest > others else "")
    text = SHARE.sub(write, text)
    return BARE_SHARE.sub(lambda m: f"{m[2]} passed" + (f", {int(m[3]) - int(m[2])} failed" if int(m[3]) > int(m[2]) else "") if int(m[2]) <= int(m[3]) else m.group(), text)


def told(text, reading):
    """[(the clause as the readers saw it, conclusion)] of outcome words without the name of a check: "The CI run timed out after 60 minutes"."""
    rules, out, spans = _rules()[1], [], _clauses(text)
    for start, end in reading.free:
        clause = next(((a, b) for a, b in spans if a <= start < b), None)
        if clause is None or not rules["follows"].match(text, end) or rules["unreal"].search(text[clause[0]:start]):
            continue
        who = rules["opinion"].search(text[clause[0]:start])
        if who and not MACHINE.search(text[clause[0]:clause[0] + who.start()]):
            continue
        if re.search(r"\b(?:link|url|page|badge|screenshot)s?\b", text[clause[0]:start], re.I):
            continue  # "the link to the results is broken"
        noun = re.match(r"\s+(?:conclusion|result|status|outcome)\b", text[end:], re.I)
        if not noun and re.search(r"\b(?:an?|any|fix(?:es|ed)?|of)\s+$", text[clause[0]:start], re.I):
            continue
        if not noun and rules["nouns"].search(text[start:end]) and not rules["status"].search(text[clause[0]:start]):
            continue
        if len(text[clause[0]:clause[1]].split()) < 3 or re.match(r"(?:and|but)?\s*(?:it|they)\b", text[clause[0]:clause[1]], re.I):  # "..., and they did fail"
            clause = next(((a, clause[1]) for a, b in stated(text) if a <= start < b), clause)
        kind = larian.conclusion_of(text[start:end])
        said = " ".join(text[clause[0]:clause[1]].split()).strip(" .")
        out.append((said[:80], "neutral" if kind != "success" and rules["optional"].search(said) else kind))
    return out


def asks_for_runs(text):
    """Does the question ask about tests or CI (which a diff alone cannot answer)?"""
    return bool(_rules()[1]["runs"].search(text))


def _baseline(sentence):
    """ "Before the patch, 5 tests failed": the result of the code without the patch says nothing about the patch."""
    lead = WITHOUT.search(sentence)
    if not lead:
        return sentence
    stop = re.search(r"[;.]\s|\b(?:but|now|after|with)\b", sentence[lead.end():], re.I)
    stop = lead.end() + stop.end() if stop else len(sentence)
    return re.sub(r"\b\d+ (?:tests? |checks? )?ran\b|\bpass(?:es|ed)?\b", "ran", _outcome().sub("ran", sentence[:stop])) + sentence[stop:]


def _unasked(sentence):
    """ "could someone tell me whether the checks passed": the outcome that is asked for is no result."""
    lead = re.search(r"\bwhether\b|(?<=[,;:] )(?:did|does|do|is|are|was|were|has|have|can|could|will)\b(?=[^?]*\?)", sentence, re.I)
    word = lead and _outcome().search(sentence, lead.end())
    return f"{sentence[:lead.start()]}{' ' * (word.end() - lead.start())}{sentence[word.end():]}" if word else sentence


def words(text):
    """The text in words the readers know, without the outcome that is asked for."""
    text = superseded(of_subject(hearsay(rule_told(text))))
    parts = SHARD.findall(text)
    if len(parts) > 1 and len({whole for _, whole in parts}) == 1 and len({part for part, _ in parts}) == len(parts):
        text = SHARD.sub("", text)  # "rspec 1/3 passed, rspec 2/3 passed": the part of the suite, not a share that passed
    text, out, at = _told(text, _plain), [], 0
    for start, end in sentences(text):
        out += [text[at:start], _baseline(_unasked(text[start:end]))]
        at = end
    return "".join(out) + text[at:]


def contrary(text, counted):
    """Words that say everything passed, for a reading that ends in a failure: one of the two is an earlier state, or was misread.
    "All tests pass" is weighed only against a bare count; a recorded state of the whole run also against a named check."""
    found = next((m for a, b in stated(text) for pattern in ((CONTRARY, RECORDED) if counted else (RECORDED,)) if (m := pattern.search(text, a, b))), None)
    return " ".join(found.group().split()) if found else None


def final_line(text):
    """The result of the whole run on a line of its own, when a job was tried again: "pipeline finished: passed"."""
    found = FINAL.findall(text)
    if not found:
        return None
    settled = _rules()[1]["again"].search(text) or larian.conclusion_of(found[-1]) == "success" and not re.search(r"\bfail|\bred\b|✗|❌|\bcancel|\bnot ok\b", text, re.I)
    return larian.conclusion_of(found[-1]) if settled else None


def rule_told(text):
    """ "0 means every check passed and anything else means at least one failed" explains the codes; it is no result."""
    out, at = [], 0
    for start, end in sentences(text):
        said = text[start:end]
        out += [text[at:start], _outcome().sub("ends", said) if MEANS.search(said) else said]
        at = end
    return "".join(out) + text[at:]


def hearsay(text):
    """ "Ravi is pretty sure it failed", beside the recorded state of the run: what somebody believes is left out."""
    if not any(RECORDED.search(text, a, b) for a, b in stated(text)):
        return text
    out, at = [], 0
    for start, end in sentences(text):
        said = text[start:end]
        out += [text[at:start], _outcome().sub("ran", said) if HEARSAY.search(said) and not RECORDED.search(said) else said]
        at = end
    return "".join(out) + text[at:]


def superseded(text):
    """ "Monday: 5 failures. Then I pushed a fix and all checks are green": what came before the fix no longer counts, once a later state is told."""
    final = next((m for a, b in reversed(list(stated(text))) for pattern in (CONTRARY, RECORDED) if (m := pattern.search(text, a, b))), None)
    turn = final and next((m for m in reversed(list(TURN.finditer(text, 0, final.start())))), None)
    if not turn or not _outcome().search(text, 0, turn.start()):
        return text
    if _outcome().search(text, final.end()) and larian.read(text[final.end():], checks=True).counts:
        return text
    earlier = _outcome().sub("ran", text[:turn.start()])
    return re.sub(r"\b\d+ (?:tests? |checks? )?(?=ran\b|(?:errors?|failures?)\b)|\bexit (?:status|code) \d+", "", earlier) + text[turn.start():]


def of_subject(text):
    """Two patches in one text, and one of them is asked about: the results of the other are left out."""
    found = {m[2] for m in SUBJECT.finditer(text)}
    asked = " ".join(text[a:b] for a, b in sentences(text) if asks(text[a:b]) or re.search(r"\bonly\b[^.]{0,20}\b(?:asking|about|interested)\b", text[a:b], re.I))
    mine = {m[2] for m in SUBJECT.finditer(asked)}
    if len(found) < 2 or len(mine) != 1:
        return text
    out, at, keep = [], 0, True
    for start, end in sentences(text):
        here = {m[2] for m in SUBJECT.finditer(text, start, end)}
        keep = bool(here & mine) if here else keep
        out += [text[at:start], text[start:end] if keep or asks(text[start:end]) else re.sub(r"\b\d+ (?=ran\b|errors?\b)", "", _outcome().sub("ran", text[start:end]))]
        at = end
    return "".join(out) + text[at:]


def of_day(text):
    """ "Monday: 3 of 90 failed. Tuesday: 90 of 90 passed. The Tuesday run is the final one.": only that day's result stays."""
    day = COUNTS.search(text)
    if not day:
        return text
    out, at, mine = [], 0, True
    for start, end in sentences(text):
        named = re.search(rf"\b{DAYS}\b", text[start:end], re.I)
        mine = named.group().lower() == day[1].lower() if named else mine
        out += [text[at:start], text[start:end] if mine or text[start:end].rstrip().endswith("?") else re.sub(r"\d+", "", _outcome().sub("ran", text[start:end]))]
        at = end
    return "".join(out) + text[at:]


def numbered(text):
    """ "Attempt 1 failed with 4 broken tests, attempt 2 passed": the text with the last attempt only, or None."""
    marks, parts = list(TRY.finditer(text)), []
    for i, m in enumerate(marks):
        stop = marks[i + 1].start() if i + 1 < len(marks) else next((b for a, b in sentences(text) if a <= m.start() < b), len(text))
        if _outcome().search(text, m.start(), stop):  # "Run 3 is the latest one" tells no result
            parts.append((int(m[1]), m.start(), stop))
    if len(parts) < 2 or len({number for number, *_ in parts}) != len(parts):
        return None
    last = max(parts)
    told_last = text[last[1]:last[2]]
    kinds = {larian.conclusion_of(m.group()) for m in _outcome().finditer(told_last)}
    if len(kinds) == 1 and not larian.read(told_last, checks=True).outcomes:
        kind = kinds.pop()
        told_last = f". The run {WORDED.get(kind, kind).replace('_', ' ')}."  # "attempt 3 completed with 0 failures"
    return text[:parts[0][1]] + told_last + text[parts[-1][2]:], f"attempt {last[0]} is the latest and counts"


def plain(text):
    """(the text in words the readers know, a note about attempts or None)."""
    text = of_day(words(text))
    text, note = numbered(text) or last_tries(text)
    return _told(text, _shares), note


ASKING = re.compile(r"\W*(?:please\s+|can you\s+|could you\s+|i need (?:you )?to\s+)*(?:verify|confirm|check|validate|determine|find out|tell me|(?:is it|it is) true)\b",
                    re.I)
QUERY = re.compile(r"\W*(?:did|does|do|is|are|was|were|has|have|had|can|could|should|will|would)\b[^\n]*\?\s*$", re.I)


def without_asked(text):
    """The text without the sentences that ask or that hand over a claim to verify: what they say is not evidence."""
    parts = [text[a:b] for a, b in sentences(text)]
    return " ".join(part for part in parts if not ASKING.match(part) and not QUERY.match(part))
