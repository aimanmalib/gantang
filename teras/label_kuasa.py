"""What a power figure in a sentence measures: total, IT, cooling or a rating, told by the nearest word of the configuration (labels of datacenter-pue)."""
import re

from teras.soalan import sentences


def label(before, labels, after=""):
    """The label whose word stands nearest before the figure; else the first one right after it. Used for the question sentence."""
    near = words(before, labels)
    if near:
        return max(near)[1]
    later = words(after, labels)
    return min(later)[1] if later else None


def words(text, labels, offset=0):
    """[(start, kind, end)] of every label word in text, positions shifted by offset."""
    out = []
    for kind, names in labels.items():
        for word in names:
            for m in re.finditer(rf"(?<![\w-]){re.escape(word)}(?![\w-])", text, 0 if word.isupper() else re.I):
                out.append((m.start() + offset, kind, m.end() + offset))
    return out


def breaks(opts):
    """A full stop, semicolon or comma, a joining word from the configuration ('and', 'against', 'of which' …), or a digit."""
    joins = "|".join(re.escape(word) for word in opts["label_breaks"])
    return re.compile(rf"[.;,](?:\s|$)|(?<![\w-])(?:{joins})(?![\w-])|\d", re.I)


def clause_end(text, end, limit, cut):
    """Where the clause after a figure stops."""
    m = cut.search(text, end, end + limit)
    return m.start() if m else min(len(text), end + limit)


def place(text, spans, opts):
    """For each figure span, (kind or None, doubt or None). The search never passes another figure.

    Words before a figure count from the last break (comma, 'and', 'against' …) after the previous figure, or from the sentence start; words
    after it only to the end of its clause.
    When the nearest word before and the nearest word after name different things, the nearer one is used and the clash is named."""
    starts = [start for start, _ in sentences(text)] or [0]
    labels, cut = opts["labels"], breaks(opts)
    out = []
    for i, (at, end) in enumerate(spans):
        prev_end = spans[i - 1][1] if i else 0
        sentence = max((s for s in starts if s <= at), default=0)
        low = max(prev_end, sentence, at - opts["label_reach"])
        if i and prev_end >= sentence:  # another figure earlier in the sentence: look back only to the last break between them
            low = max([low] + [m.end() for m in cut.finditer(text, low, at)])
        high = clause_end(text, end, opts["label_reach_after"], cut)  # the clause stops at a digit, so never at the next figure
        before = [(at - stop, kind) for _, kind, stop in words(text[low:at], labels, low)]
        after = [(begin - end, kind) for begin, kind, _ in words(text[end:high], labels, end)]
        if any(kind == "rating" for _, kind in before):  # "the rack is rated 10 kW": the qualifier decides
            before = [(gap, kind) for gap, kind in before if kind == "rating"]
        if len({kind for _, kind in before}) > 1 and (colon := text.rfind(": ", low, at)) >= 0:  # "Data centre in Phoenix: IT load 4 MW"
            before = [(gap, kind) for gap, kind in before if at - gap > colon] or before
        joined = re.match(r"\s*(?:(?:of|in|for|on)\s+)?(?:the\s+)?", text[end:])
        close = [kind for gap, kind in after if gap <= joined.end()]
        if close and len({kind for _, kind in before}) == 1 and not re.search(r"\bis|was|=|:\s*$", text[low:at]):
            out.append((close[0], None))  # "site Oslo runs 1.1 MW IT", "64 kW in total": the word joined to the figure names it
            continue
        b, a = min(before, default=None), min(after, default=None)
        mixed = sorted({kind for _, kind in before})
        tied = [kind for gap, kind in before if re.fullmatch(r"\s*(?:load|power|draw|equipment)?\s*(?:is|was|of|at|=|:)\s*", text[at - gap:at], re.I)]
        if tied and (len(mixed) == 1 or tied[0] == b[1] and (b[1] == "it" or re.search(r"\b(?:if|when|with|given|where)\b", text[low:at]))):
            # "the IT load is 1,600 kW at DC-3": the words are joined, so what follows cannot contradict them
            out.append((tied[0], None))
        elif len(mixed) > 1:
            out.append((b[1], f"{text[at:end]} has both {' and '.join(mixed)} words before it; read as {b[1]}"))
        elif b and a and b[1] != a[1]:
            pick = b if b[0] <= a[0] else a
            out.append((pick[1], f"{text[at:end]} has '{b[1]}' before it and '{a[1]}' after it; read as {pick[1]}"))
        else:
            out.append(((b or a or (0, None))[1], None))
    return out
