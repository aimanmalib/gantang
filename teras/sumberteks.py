"""One text held against several sources that the question labels ("Source A: ... Source B: ... Candidate: ..."): what each source gives, and what they give together."""
import re
from typing import NamedTuple

from teras import tindih

SOURCE = r"(?:source|reference|original|article|document|paper|passage)"
CHECKED = (r"(?:candidate|submission|submitted(?:\s+(?:text|essay|work))?|suspect(?:ed)?(?:\s+(?:text|passage))?|student(?:['’]s)?(?:\s+(?:text|essay"
        r"|paper|work))?|essay|copy|draft"
           r"|rewrite|final\s+text|text\s+to\s+check)")
MARK = re.compile(rf"(?:^|(?<=[\s.;?!\"'”’(]))(?:the\s+)?(?:(?P<source>{SOURCE})\s*(?P<which>[A-H]|[1-9])"
                  rf"|(?P<checked>{CHECKED})(?:\s+(?:text|passage))?)\s*(?:\([^)\n]{{0,40}}\)\s*)?[:=]\s*", re.I)
OPEN = {'"': '"', "“": "”", "'": "'", "‘": "’"}


class Told(NamedTuple):
    names: list      # as the question labels them
    sources: list    # their texts
    checked: str


def bare(part):
    """The words of a labelled part: what stands in its quotation marks, or all of it."""
    part = part.strip()
    if part[:1] in OPEN:
        close = OPEN[part[0]]
        ends = [m.start() for m in re.finditer(rf"{re.escape(close)}(?!\w)", part[1:])]
        if ends:
            return part[1:ends[0] + 1]
    return re.sub(r"[\s;,]+$", "", part)


def read(text):
    """The Told of a question with two or more labelled sources and one text to check, or None."""
    marks = list(MARK.finditer(text))
    sources, checked = [m for m in marks if m["source"]], [m for m in marks if m["checked"]]
    if len(sources) < 2 or len(checked) != 1 or len({m["which"].upper() for m in sources}) != len(sources):
        return None
    ends = [m.start() for m in marks[1:]] + [len(text)]
    parts = {m.start(): bare(text[m.end():end]) for m, end in zip(marks, ends, strict=True)}
    return Told([f"{m['source'].capitalize()} {m['which'].upper()}" for m in sources], [parts[m.start()] for m in sources], parts[checked[0].start()])


def covered(checked, sources, least):
    """(places of the checked words found in any source, [the places found in each])"""
    each = []
    for source in sources:
        pieces = {tuple(source[at:at + least]) for at in range(len(source) - least + 1)}
        each.append({place for at in range(len(checked) - least + 1) if tuple(checked[at:at + least]) in pieces for place in range(at, at + least)})
    return set().union(*each), each


def measured(told, least):
    """(share in %, copied, checked words, [(name, share in %)], the longest passage of each source that gave one)"""
    ours, rows = tindih.words(told.checked), [[word for word, _, _ in tindih.words(source)] for source in told.sources]
    plain = [word for word, _, _ in ours]
    whole, each = covered(plain, rows, least)
    passages = []
    for source in rows:
        runs = tindih.shared_runs(plain, source, least)
        if runs:
            at, _, length = max(runs, key=lambda run: run[2])
            passages.append(told.checked[ours[at][1]:ours[at + length - 1][2]])
    share = [round(len(places) * 100 / len(ours), 1) for places in each]
    return round(len(whole) * 100 / len(ours), 1), len(whole), len(ours), list(zip(told.names, share, strict=True)), passages
