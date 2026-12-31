"""Text overlap: how much of one text stands word for word in another, with the shared passages."""

import re

from teras import parafrasa, petikan, sumberteks, tindih
from teras.balasan import missing, reply

VERSION = "1.2.0"
METHOD = (
    "Both texts are cut into words without case and punctuation. Overlap = share of the checked text's words that lie in runs of at least four words standing in the same "
    "order in the other text. Winnowing fingerprints (hashes of 12-letter pieces) are compared as a second measure. From 50 % overlap plagiarism is "
    "likely, from 20 % the overlap is partial. When few words are copied but most content words are shared, close rewording is named as possible. "
    "Asked whether a rewording keeps the meaning, two content words that have changed places are named: the words are the same and the statement is not. "
    "With several labelled sources the copied words of all of them are counted together, and the share of each is given."
)
WHY_DISTINCT = "Shows the copied passages themselves and computes the share from them, with a second measure beside it, instead of giving a bare similarity score."
EXAMPLE = 'Is text B copied from text A? Text A: "The quick brown fox jumps over the lazy dog near the river." Text B: "A quick brown fox jumps over the lazy dog."'
LABEL = re.compile(
    r"(?:^|(?<=[\s.;?!\"”(]))(?:the\s+)?(?P<name>(?:text|passage|document|essay|paragraph|sentence|version|excerpt|sample|article|abstract|doc|post|file|answer|response|student)\s*(?P<which>[A-B1-2]|one|two)"
    r"|reference(?:\s+(?:text|passage))?|candidate(?:\s+(?:text|passage))?|paragraph|passage"
    r"|original(?:\s+(?:text|passage|source|work|article))?|source(?:\s+(?:text|passage))?|submission|submitted(?:\s+(?:text|essay|work))?|suspect(?:ed)?(?:\s+(?:text|passage))?"
    r"|student(?:'s)?(?:\s+(?:text|essay|paper|work|version))?|copy|rewrite|rewritten)\s*(?:\([^)\n]{0,40}\))?\s*(?:is|reads|says)?\s*[:=]\s*",
    re.I,
)
QUOTED = re.compile(r"\"([^\"]+)\"|“([^”]+)”|(?<![\w])'((?:[^']|'(?=\w))+)'(?!\w)")
FROM = re.compile(r"\b(?:original|source|reference)", re.I)
REPORT = re.compile(
    r"(\d{1,3}(?:\.\d+)?)\s?(?:%|percent)\s+(?:similar\w*|match\w*|overlap\w*|plagiari\w*|identical|copied)"
    r"|\b(?:similarity|overlap(?:s|ped)?|match(?:es|ed)?|plagiarism)\s+(?:score|index|rate|report)?\s*(?:of|is|was|shows|at|:)?\s*(\d{1,3}(?:\.\d+)?)\s?(?:%|percent)",
    re.I,
)
CITED = re.compile(
    r"(?<!without )(?<!no )(?<!not )(?<!never )\b(?:properly cited|with (?:a )?citations?|is cited|are cited|with attribution|in quotation marks and cited|cites the source"
    r"|(?:cites|credits) (?:the (?:source|author|original)|(?-i:[A-Z])\w+))\b",
    re.I,
)
HOW_MUCH = re.compile(r"\b(?:how much|what (?:share|percentage|percent|part|proportion|fraction)|how many words)\b", re.I)
NUMBERED = re.compile(r"(?:^|\s)\(?1[).]\s+(.+?)\s+\(?2[).]\s+(.+)$", re.S)


# Which text is the one checked, when the question says so: "how much of A was taken from B", "compare it with this older article".
AGE = r"(?:older|earlier|previous|prior|existing|published|original|source|reference|first published)"
OLDER = re.compile(rf"\b{AGE}(?:\s+\w+){{0,3}}\W*$|\bcompare\s+(?:it|this|that|them)\s+(?:with|to|against)\b[^\"“”]{{0,60}}$"
                   r"|\b(?:taken|copied|lifted)\s+from\b[^\"“”]{0,40}$", re.I)
NEWER = re.compile(r"\b(?:newer|later|new|draft|submitted|submission|freelancer(?:['’]s)?|student(?:['’]s)?|suspect(?:ed)?)(?:\s+\w+){0,5}\W*$", re.I)
SORT = r"(?:text|passage|document|essay|paragraph|version|article|excerpt|sample|doc|post)"
TAKEN = re.compile(rf"\b(?:{SORT}\s+(?P<a>[AB12]|one|two)|(?P<b>first|second)(?:\s+\w+)?)\b[^.?!:\"“”]{{0,60}}?"
                   rf"\b(?:from|in|of|plagiari[sz]es?|copies|copy)\s+(?:the\s+)?(?:{SORT}\s+)?(?P<c>[AB12]|one|two|first|second)\b", re.I)
PLACE = {"a": 0, "1": 0, "one": 0, "first": 0, "b": 1, "2": 1, "two": 1, "second": 1}


def checked_place(text):
    """0 or 1 when the question says that the first or the second text is the one that may be copied, else None."""
    asked = QUOTED.sub(' "" ', text)
    for found in TAKEN.finditer(asked):
        ours, theirs = PLACE[(found["a"] or found["b"]).lower()], PLACE[found["c"].lower()]
        if ours != theirs:
            return ours
    return None


BARE = re.compile(r"(?:^|(?<=[\s.;?!,(]))\(?([AB])\)?\s*[:=]\s+(?=[\"“'A-Z0-9])")
HANDED_IN = re.compile(r"\b(?:submission|submitted|candidate|student|suspect|answer|response)", re.I)
ASKS_VERDICT = re.compile(r"\s*(?:\b(?:give|state)\s+(?:a|the)\s+)?\b(?:verdict|result|plagiari[sz]ed(?:\s+or\s+original)?|original\s+or\s+plagiari[sz]ed)\s*[?.]?\s*$", re.I)


ASKED_LAST = re.compile(r"(?<=[.!\"”'])\s+[A-Z][^.?!]*\b(?:A|B|texts?|meaning|copied|copy|reword\w*|paraphras\w*|plagiari\w*|original|same)\b[^.?!]*\?\s*$")


def loosely(text):
    """(source text, checked text) with bare marks ("A: ... B: ..."), or with one mark for the text handed in and the source before it; None for anything else."""
    text = ASKED_LAST.sub("", text) if len(BARE.findall(text)) == 2 else text   # "A: ... B: ... Does B keep the meaning?"
    marks = list(BARE.finditer(text))
    if [mark[1] for mark in marks] == ["A", "B"]:
        return unquoted(text[marks[0].end():marks[1].start()]), unquoted(ASKS_VERDICT.sub("", text[marks[1].end():]))
    marks = list(LABEL.finditer(text))
    if len(marks) == 1 and HANDED_IN.match(marks[0]["name"]) and "?" not in text[:marks[0].start()]:
        before = text[:marks[0].start()].strip()
        return (unquoted(before), unquoted(ASKS_VERDICT.sub("", text[marks[0].end():]))) if before else None
    return None


KEEPS = re.compile(r"\b(?:reword\w*|rephras\w*|paraphras\w*|(?:same|keep\w*|kept|preserv\w*|chang\w*)\s+(?:its\s+|the\s+)?meaning|mean\w*\s+the\s+same)\b", re.I)


def swapped(first, second, stop):
    """The two content words that have changed places between texts of the same length and the same content words, or None."""
    if len(first) != len(second):
        return None
    apart = [(one, other) for one, other in zip(first, second, strict=True) if one != other and not (one in stop and other in stop)]
    at = [place for place, (one, other) in enumerate(zip(first, second, strict=True)) if one != other]
    if set(first[at[0] + 1:at[-1]] if at else ()) <= {"and", "or"}:   # "bread and butter" says the same as "butter and bread"
        return None
    return apart[0] if len(apart) == 2 and apart[0] == apart[1][::-1] and not set(apart[0]) & stop else None


def pair(text):
    """(source text, checked text) or None. Labels first, then the first two quoted passages; the second one is the one checked unless a label says otherwise."""
    marks = list(LABEL.finditer(text))[:2]
    if len(marks) == 2:
        parts = [(marks[0], text[marks[0].end() : marks[1].start()]), (marks[1], text[marks[1].end() :])]
        found = [(mark.group("name"), unquoted(part)) for mark, part in parts]
        if checked_place(text) == 0 and not any(FROM.match(name) for name, _ in found):
            found.reverse()
        return tuple(part for _, part in (reversed(found) if FROM.match(found[1][0]) else found))
    quotes = [next(group for group in match.groups() if group) for match in QUOTED.finditer(text)]
    quotes = [quote for quote in quotes if len(tindih.words(quote)) > 2]
    if len(quotes) < 2:
        listed = NUMBERED.search(text)
        return tuple(unquoted(part) for part in listed.groups()) if listed else None
    between = text[text.index(quotes[0]) + len(quotes[0]) : text.index(quotes[1])]
    swapped = re.search(
        r"\b(?:copied|taken|plagiari[sz]ed|lifted|derived|paraphrased)\s+(?:\w+\s+){0,3}(?:from|of)\b|\bplagiari[sz]es\b|\b(?:original|source)(?:\s+\w+)?\W*$", between, re.I
    )
    said = checked_place(text)
    before = text[: text.index(quotes[0])]
    older = OLDER.search(between.strip(' "“”')) and not OLDER.search(before.strip(' "“”'))
    first = said == 0 if said is not None else bool(swapped or older or (NEWER.search(before.strip(' "“”')) and not NEWER.search(between.strip(' "“”'))))
    return (quotes[1], quotes[0]) if first else (quotes[0], quotes[1])


def unquoted(part):
    part = part.strip()
    quote = QUOTED.match(part)
    if quote:
        return next(group for group in quote.groups() if group)
    part = re.sub(
        r"(?:(?<=[.!?])\s+|\n+)[^.!?\n]{0,120}\b(?:plagiari\w+|copied|copying|similar\w*|overlap\w*|original)\b[^.!?\n]{0,80}\?\s*$", "", part, flags=re.I
    )  # the question itself
    return re.sub(r"\s+(?:and|vs\.?|versus)?\s*$", "", part)


def reported(text, rule):
    """An answer from a similarity figure the question gives, when there are no two texts."""
    match = REPORT.search(text)
    if not match or (share := float(match.group(1) or match.group(2))) > 100:
        return None
    verdict = grade(share, rule)
    lead = {"plagiarism_likely": "Yes, plagiarism is likely", "partial_overlap": "Partly: the overlap is worth checking", "no_significant_overlap": "No, the overlap is low"}[
        verdict
    ]
    return reply(
        f"{lead}: the question reports {share:g} % similarity (likely from {rule['high_pct']} %, partial from {rule['some_pct']} %). The texts were not given, so the "
        f"figure was "
        "not recomputed, and quoted or cited passages may be part of it.",
        verdict=verdict,
        method=METHOD,
        confidence="partial",
        overlap_pct=share,
        limitations=["This rests on the figure in the question. Send both texts to have it computed."],
    )


def grade(share, rule):
    return "plagiarism_likely" if share >= rule["high_pct"] else "partial_overlap" if share >= rule["some_pct"] else "no_significant_overlap"


def patched(ask, told, rule):
    """The reply for one text held against several sources: words copied from any of them count once."""
    share, copied, every, rows, passages = sumberteks.measured(told, rule["run_words"])
    verdict = grade(share, rule)
    used = [(name, part) for name, part in rows if part]
    lead = {"plagiarism_likely": "Yes, mosaic plagiarism is likely" if len(used) > 1 else "Yes, plagiarism is likely", "partial_overlap": "Partly: some passages are copied",
            "no_significant_overlap": "No, no significant word-for-word copying was found"}[verdict]
    text = f"{lead}: {share:g} % of the checked text ({copied} of {every} words) stands word for word in the {len(rows)} sources"
    text += f" ({', '.join(f'{name} {part:g} %' for name, part in rows)})." if used else "."
    if cited := CITED.search(ask.question):
        verdict = "cited_overlap" if verdict == "plagiarism_likely" else verdict
        text += f' The question says "{cited.group()}": a passage in quotation marks with its source is a quotation, not plagiarism.'
    return reply(text, verdict=verdict, value=share, unit="% of words copied", method=METHOD, confidence="partial" if cited else "computed", overlap_pct=share,
                 copied_words=copied, checked_words=every, shared_passages=passages[:20], sources=[{"source": name, "overlap_pct": part} for name, part in rows],
                 limitations=["Only the texts in the question are compared; no database of published work is searched.",
                              "Overlap is a measurement. Whether it is plagiarism also depends on quotation marks, citations and permission."])


async def answer(ask, client):
    if several := sumberteks.read(ask.question):
        if min(len(tindih.words(part)) for part in (*several.sources, several.checked)) >= ask.options["min_words"]:
            return patched(ask, several, ask.options)
    rule, texts = ask.options, pair(ask.question) or loosely(ask.question)
    if not texts and (told := petikan.read(ask.question)):
        return reply(told.text, verdict=told.verdict, method=METHOD, confidence="partial",
                     limitations=["Judged from the description by the common rules of quoting; no text was compared."])
    if not texts:
        return reported(ask.question, rule) or missing(["two texts to compare (label them Text A: and Text B:, or put both in quotes)"], EXAMPLE, METHOD)
    source, checked = (tindih.words(text) for text in texts)
    if min(len(source), len(checked)) < rule["min_words"]:
        return missing([f"a longer text (each needs at least {rule['min_words']} words)"], EXAMPLE, METHOD)
    ours, theirs = [w for w, _, _ in checked], [w for w, _, _ in source]
    runs = tindih.shared_runs(ours, theirs, rule["run_words"])
    copied = tindih.covered(ours, theirs, rule["run_words"])
    share = round(copied * 100 / len(ours), 1)
    prints = [tindih.fingerprints(text, rule["gram_chars"], rule["window"]) for text in texts]
    common = round(len(prints[0] & prints[1]) * 100 / len(prints[1]), 1) if prints[1] else 0.0
    stop = set(rule["stop"])
    content = [{w for w in side if w not in stop} for side in (theirs, ours)]
    vocabulary = round(len(content[0] & content[1]) * 100 / len(content[1]), 1) if content[1] else 0.0
    verdict = grade(share, rule)
    reworded = verdict != "plagiarism_likely" and vocabulary >= rule["reworded_pct"]
    passages = [texts[1][checked[at][1] : checked[at + length - 1][2]] for at, _, length in sorted(runs, key=lambda run: (-run[2], run[0]))]
    lead = {
        "plagiarism_likely": "Yes, plagiarism is likely" if ours != theirs else "Yes, the two texts are the same word for word",
        "partial_overlap": "Partly: some passages are copied",
        "no_significant_overlap": "No, no significant word-for-word copying was found",
    }[verdict]
    amount = HOW_MUCH.search(ask.question)
    moved = swapped(theirs, ours, stop) if KEEPS.search(ask.question) else None
    if moved:
        first, second = (next(texts[0][at:to] for word, at, to in source if word == one) for one in moved)
        return reply(f'No, the meaning is not kept: "{first}" and "{second}" have changed places, so the second text says something else with the same words.',
                     verdict="meaning_changed", value=share, unit="% of words copied", method=METHOD, confidence="computed", overlap_pct=share,
                     fingerprint_overlap_pct=common, content_words_shared_pct=vocabulary, copied_words=copied, checked_words=len(ours), shared_passages=passages[:20],
                     limitations=["The order of the words is compared, not their sense.", "Only the two texts in the question are compared."])
    cited = CITED.search(ask.question)
    if cited and verdict == "plagiarism_likely":
        verdict = "cited_overlap"
        lead = "Not by itself plagiarism, because the question says the source is cited; the overlap is high"
    if not cited and verdict != "plagiarism_likely" and parafrasa.found(ask.question, ours, theirs, vocabulary, rule["rewording"]):
        verdict, reworded = "paraphrase_plagiarism", False
        lead = ("Yes, this is plagiarism by paraphrase: the second text keeps the idea and the order of the first and only exchanges words, and no source is named. "
                "Word for word less is copied")
    if reworded:
        verdict = "possible_paraphrase"
        lead = "Possibly: the text looks like a close rewording"
    figure = f"{share:g} % of the checked text ({copied} of {len(ours)} words) stands in the other text in runs of {rule['run_words']} words or more."
    text = f"{figure} {lead}." if amount else f"{lead}: {figure}"   # "how much" is asked: the share stands first
    if passages:
        shown = passages[: rule["passages_shown"]]
        text += " Longest shared " + ("passage: " if len(shown) == 1 else "passages: ") + "; ".join(f'"{p if len(p) < 160 else p[:157] + "..."}"' for p in shown) + "."
    text += f" Fingerprints in common: {common:g} %; content words in common: {vocabulary:g} %."
    if cited:
        text += f' The question says "{cited.group()}": a passage in quotation marks with its source is a quotation, not plagiarism.'
    return reply(
        text,
        verdict=verdict,
        value=share,
        unit="% of words copied",
        method=METHOD,
        confidence="partial" if cited or reworded else "computed",
        overlap_pct=share,
        fingerprint_overlap_pct=common,
        content_words_shared_pct=vocabulary,
        copied_words=copied,
        checked_words=len(ours),
        shared_passages=passages[:20],
        limitations=[
            "Only the two texts in the question are compared; no database of published work is searched.",
            "Overlap is a measurement. Whether it is plagiarism also depends on quotation marks, citations and permission.",
            "Translations and thorough rewording are not detected.",
        ],
    )
