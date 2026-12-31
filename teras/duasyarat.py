"""A promise with several named limits in per cent, and the counts they are worked out from: "cache hits at least 92 %, 5xx at most 0.05 %; 20,000,000 requests, ...".
Every limit takes one count of its own, by the words they share, and one total is left. A figure without a part stops the reading."""
import re
from decimal import Decimal

from teras import janji

LEAST, MOST = r">=|≥|at\s+least|no\s+less\s+than|not\s+(?:below|under)|above|over|>", r"<=|≤|at\s+most|no\s+more\s+than|not\s+(?:above|over)|below|under|less\s+than|<"
LIMIT = re.compile(r"(?P<name>[A-Za-z][\w/ -]{2,60}?)\s*(?:must\s+(?:be|stay)\s+|should\s+(?:be|stay)\s+|is\s+to\s+be\s+|of\s+|:\s*)?"
                   rf"(?:(?P<least>{LEAST})|(?P<most>{MOST}))\s*"
                   r"(?P<bound>\d{1,3}(?:\.\d+)?)\s*(?:%|percent\b)", re.I)
SCALE = {"thousand": 10**3, "k": 10**3, "million": 10**6, "m": 10**6, "billion": 10**9, "bn": 10**9}
FIGURE = re.compile(r"(?<![\w.,-])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)(?:\s*(thousand|million|billion|bn|[kM])\b)?(?![\w%]|[.,:]\d|\s*(?:%|percent\b))")
CUT = re.compile(r"[;\n?!]|,\s|\.\s|\s(?:and|of\s+which)\s", re.I)
WHOLE = re.compile(r"\b(?:total|in\s+all|overall|altogether|served|handled|received|processed)\b", re.I)
STRICT = re.compile(r">|<|above|over|below|under|less\s+than", re.I)
CHOICE = re.compile(r"\b(?:either|any\s+(?:one\s+)?of|one\s+of|at\s+least\s+one|or|unless|if)\b", re.I)
DATED = re.compile(r"\b(?:19|20)\d\d\b(?!\s+[a-z]+s\b)|\b\d+[- ](?:day|week|month|hour)s?\b", re.I)
SAME = ((re.compile(r"\btimed?[- ]?outs?\b", re.I), "timeout"), (re.compile(r"\bsucce(?:ss\w*|ed\w*)", re.I), "success"))   # "timed out" is a timeout
MARK = re.compile(r"\(?\b[a-h1-9]\)\s*", re.I)
LEADS = re.compile(r"\b(?:both|and|requir\w+|sla|slo|needs|asks|promises|with|must|the|an?|either|or|if|enough|was|were|is|are)\b|[:(]", re.I)   # what stands before a name
PLAIN = {"rate", "ratio", "share", "percentage", "percent", "target", "the", "a", "an", "of", "sla", "slo", "must", "be",
        "both", "requiring", "requires", "require", "and", "all",
         "with", "at", "is", "are", "to", "for", "in", "stay", "should", "our", "its", "that", "min", "max", "minimum", "maximum", "http", "responses", "response", "requests",
         "request", "calls", "total", "monthly", "weekly", "daily", "needs", "asks", "promises", "contract", "keep", "keeps"}


def stems(text):
    """The words that tell one quantity from another: "Cache Hit Ratio" and "cache hits" share "cache" and "hit", "accuracy" and "accurate" their first letters."""
    for form, word in SAME:
        text = form.sub(word, text)
    return {word.rstrip("s")[:6] for word in re.findall(r"[a-z0-9]+", text.lower()) if word not in PLAIN}


def called(name):
    """The name as a sentence uses it, without what leads up to it."""
    words = re.split(r"\s+", MARK.sub("", LEADS.split(re.sub(r"\s+(?:was|were|is|are)\s*$", "", name, flags=re.I))[-1]).strip(" -"))
    text = " ".join(word if word.isupper() or any(char.isdigit() for char in word) else word.lower() for word in words)
    return text if re.search(r"\b(?:rate|ratio|share|percentage|uptime|availability)$", text) else f"{text.removesuffix('s')} rate"


def counts(text):
    """[(value, words of its clause)]"""
    figures, out = list(FIGURE.finditer(text)), []
    cuts = [0, *(m.start() for m in CUT.finditer(text)), len(text)]
    for at, m in enumerate(figures):
        left = max(max(cut for cut in cuts if cut <= m.start()), figures[at - 1].end() if at else 0)
        right = min(min(cut for cut in cuts if cut >= m.end()), figures[at + 1].start() if at + 1 < len(figures) else len(text))
        out.append((Decimal(m[1].replace(",", "")) * SCALE.get((m[2] or "").lower(), 1), text[left:m.start()] + " " + text[m.end():right]))
    return out


def paired(limits, held):
    """{place of a limit: place of its count}: the only pairing in which each limit shares more words with its own count than any other limit does."""
    out = {}
    for at, (words, *_) in enumerate(limits):
        near = [(len(words & stems(clause)), place) for place, (_, clause) in enumerate(held)]
        best = max(near)[0]
        fits = [place for shared, place in near if shared == best]
        if not best or len(fits) != 1:
            return None
        out[at] = fits[0]
    return out if len(set(out.values())) == len(limits) else None


def read(question):
    """The janji.Told of two or more limits with their counts, or None."""
    found = list(LIMIT.finditer(question))
    if len(found) < 2 or CHOICE.search(question[max(0, found[0].start() - 40):found[-1].end()]):
        return None
    limits = [(stems(called(m["name"])), called(m["name"]), bool(m["least"]), Decimal(m["bound"]), STRICT.fullmatch(m["least"] or m["most"])) for m in found]
    held = counts(DATED.sub(" ", MARK.sub(" ", LIMIT.sub(" ; ", question))))
    if len(held) != len(limits) + 1 or not (pairs := paired(limits, held)) or re.search(r"\d\s*(?:%|percent\b)", LIMIT.sub(" ", question)):
        return None
    every, clause = next(row for place, row in enumerate(held) if place not in pairs.values())
    if not every or any(held[place][0] > every for place in pairs.values()) or not (WHOLE.search(clause) or every > max(held[place][0] for place in pairs.values())):
        return None
    rows = []
    for at, (_, name, least, bound, strict) in enumerate(limits):
        rate = held[pairs[at]][0] * 100 / every
        met = (rate > bound if strict else rate >= bound) if least else (rate < bound if strict else rate <= bound)
        rows.append((met, name, rate, bound, held[pairs[at]][0], least))
    kept = all(row[0] for row in rows)
    said = []
    for met, name, rate, bound, count, least in sorted(rows, key=lambda row: row[0]):
        side = ("at or above" if met else "below") if least else ("within" if met else "over")
        said.append(
            f"the {name} is {janji.shown(rate, 4)}% ({janji.shown(count)} of {janji.shown(every)}), {side} the {'minimum' if least else 'limit'} of {janji.shown(bound, 4)}%")
    first = next((row for row in rows if not row[0]), rows[0])
    return janji.Told(f"{janji.verdict(kept, question)}: {'; '.join(said)}.", kept, first[2], "percent", first[3], ["Every limit has to hold for the promise to be kept."],
                      {"limits": [{"quantity": name, "measured": rate, "limit": bound, "unit": "percent", "met": met} for met, name, rate, bound, _, _ in rows]})
