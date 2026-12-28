"""What a question about papers asks for beside its topic: years, journal, author, how many, and the one fact wanted of a named paper."""

import re
from dataclasses import dataclass, replace

from teras import makalah, syarikat

DIGITS = r"(?:19|20)\d{2}"
YEAR = DIGITS + r"(?![\w-]|\.\d)"
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
MONTH = rf"(?:(?:{MONTHS}),?\s+)?"
SAID = r"(?:(?:that|which)\s+)?(?:(?:were|was|are|have been|has been)\s+)?(?:(?:first\s+)?(?:published|written|released|dated)\s+)?"
PAPERS = r"(?:papers?|articles?|studies|study|publications?|preprints?|research|reviews?|work|literature)"
NAME = r"[A-Z][\w'’.-]*(?:\s+(?:[A-Z][\w'’.-]*|van|von|de|der|den|la|el|bin)){0,4}"
TITLECASE = r"[A-Z][\w&.-]*(?:\s+(?:of|and|the|&|[A-Z][\w&.-]*)){0,9}"
NUMBERS = {word: at for at, word in enumerate("one two three four five six seven eight nine ten".split(), 1)} | {"decade": 10}

BETWEEN = re.compile(rf",?\s*\b{SAID}(?:between|from|in|during)\s+(?P<a>{DIGITS})\s*(?:and|to|until|through|or|[-–—])\s*(?P<b>{YEAR})", re.I)
SINCE = re.compile(rf",?\s*\b{SAID}(?P<w>since|after|from)\s+(?P<m>{MONTH})(?P<a>{YEAR})"
                   rf"(?P<on>\s+(?:on(?=\s*(?:[?.,!]|$))|onwards?|or later|to (?:date|now|today|the present)))?(?![\w-])", re.I)
BEFORE = re.compile(rf",?\s*\b{SAID}(?P<w>before|until|up to|by|prior to|no later than)\s+(?P<m>{MONTH})(?P<a>{YEAR})", re.I)
BARE = re.compile(rf",?\s*[(\[]?\b(?P<a>{DIGITS})\s*(?:[-–—]|to)\s*(?P<b>{YEAR})[)\]]?\s*[?.!]*$", re.I)   # "green roofs 2019-2021"
LAST = re.compile(rf",?\s*\b{SAID}(?:in|within|over|during|from)\s+the\s+(?:last|past)\s+(?:(?P<n>\d{{1,2}}|{'|'.join(NUMBERS)})\s+years?|(?P<d>decade)|years?)\b", re.I)
RELATIVE = re.compile(rf",?\s*\b{SAID}(?:in |from |during )?(?P<w>last|this) year\b", re.I)
DECADE = re.compile(rf",?\s*\b{SAID}(?:in|from|during)\s+the\s+(?P<a>(?:19|20)\d)0['’]?s\b", re.I)
PUBLISHED = re.compile(rf",?\s*\b(?:(?:that|which)\s+)?(?:(?:were|was|are|have been|has been)\s+)?(?:published|written|released|dated|appeared|came out|come out)\s+"
                       rf"(?:in\s+|during\s+|from\s+)?(?:early\s+|late\s+|mid-?\s*)?(?P<m>{MONTH})(?P<a>{YEAR})", re.I)
NOUN_YEAR = re.compile(rf"\b(?P<p>{PAPERS})\s+(?:from|in|of)\s+(?P<m>{MONTH})(?P<a>{YEAR})", re.I)
YEAR_NOUN = re.compile(rf"\b(?P<a>{YEAR})\s+(?P<p>{PAPERS})\b", re.I)
AT_END = re.compile(rf",?\s+(?:(?:in|from)\s+(?P<m>{MONTH}))?(?P<a>{YEAR})\s*[?.!]*$", re.I)

IN_JOURNAL = re.compile(
    rf"\b(?P<v>published\s+|appeared\s+|appearing\s+)?(?i:in|from)\s+(?i:the\s+)?"
    rf"(?:(?i:journal|magazine)\s+[\"“'‘]?(?P<j>{TITLECASE})[\"”'’]?|(?P<k>(?:[A-Z]\w+\s+){{0,4}}Journal(?:\s+of)?(?:\s+{TITLECASE})?))"
)
DOCTOR = r"(?:(?:Dr|Prof(?:essor)?)\.?\s+)?"
PUBLISHED_IN = re.compile(rf"\b(?P<v>published|appeared|appearing)\s+in\s+(?:the\s+)?(?P<j>{TITLECASE})")
TEAM = r"\s+and\s+(?:(?:his|her|their)\s+)?(?:colleagues|co-?workers|co-?authors|team)\b"
BY = re.compile(rf"\b(?P<p>(?i:{PAPERS}))\s+(?:(?:that\s+|which\s+)?(?:(?:were|was|are|have been)\s+)?(?:published|written|authored|co-?authored)\s+)?"
                rf"by\s+{DOCTOR}(?P<n>{NAME})(?:\s+et al\.?|{TEAM})?")
ET_AL = re.compile(rf"\b(?P<n>[A-Z][\w'’-]+)(?:\s+et al\.?|{TEAM})(?:['’]s)?")   # "the Ragusa et al. study of"
HAS_WRITTEN = re.compile(rf"\b(?:has|have|did|had)\s+{DOCTOR}(?P<n>{NAME})\s+(?:ever\s+)?"
                         rf"(?:published|written|authored|publish|write|author)\b\s*(?:any(?:thing)?\s*)?(?:{PAPERS}\s*)?")
HOW_MANY = re.compile(rf"\bhow many\s+(?:[\w-]+\s+){{0,3}}?{PAPERS}\b", re.I)
COUNT = re.compile(rf"(?<![\w.-])(?P<n>\d{{1,2}}|{'|'.join(list(NUMBERS)[:10])})\s+(?:[a-z][\w-]*\s+){{0,3}}?{PAPERS}\b", re.I)
TAIL = re.compile(r"[\s,]+(?:(?:that|which)\s+)?(?:(?:were|was|are|have been|has been|had been|is|did|do)\s+)?"
                  r"(?:there|preferably|ideally|mainly|published|written|released|available|exist|come out|came out|out there)$|\s+(?:were|was|are|have been)$", re.I)

ENDS = r"\s*[?.!]*$"
FACTS = {   # the fact asked of one named paper
    "cited": re.compile(r"\bhow (?:many|often|much)\b[^?]{0,400}\b(?:cited|citations?)\b|\bcitation count\b|\bnumber of (?:citations|times)\b|\btimes cited\b", re.I),
    "doi": re.compile(r"\bDOI\b", re.I),
    "authors": re.compile(r"\bwho (?:wrote|authored|(?:is|are|was|were) the (?:\w+ )?authors?)\b|\bauthors of\b", re.I),
    "venue": re.compile(r"\b(?:which|what) (?:journal|conference|magazine)\b|\bwhere (?:was|is|did)\b", re.I),
    "year": re.compile(r"\bwhen\b|\b(?:which|what) year\b|\byear of publication\b|\bpublication (?:date|year)\b", re.I),
}
LEAD = r"(?:(?:the|a|this)\s+)?(?:(?:[A-Z][\w&.-]*\s+){0,4}(?:paper|article|study|preprint)\s+(?:(?:titled|entitled|called|named)\s+)?)?"
NAMED = [re.compile(pattern) for pattern in (   # a title without quotation marks, by the words around it
    rf"(?i:\b(?:doi|citation count|number of citations|abstract|full text|pdf|peer[- ]review status|journal|publication (?:date|year)|year of publication))"
    rf"\s+(?:of|for)\s+{LEAD}(?P<t>[A-Z].{{8,300}}?){ENDS}",
    rf"(?i:\bhow many (?:times (?:has|was|is)|citations (?:does|has|did)))\s+{LEAD}(?P<t>[A-Z].{{8,300}}?)\s+(?:been cited|cited|have|had|received|got|get)\b",
    rf"(?i:\b(?:when|where|in (?:which|what) (?:year|journal)) (?:was|is|did))\s+{LEAD}(?P<t>[A-Z].{{8,300}}?)\s+(?:first\s+)?(?:published|appear|come out){ENDS}",
    rf"(?i:\b(?:which|what) journal published)\s+{LEAD}(?P<t>[A-Z].{{8,300}}?){ENDS}",
    rf"(?i:^\W*(?:is|was|has))\s+{LEAD}(?P<t>[A-Z].{{8,300}}?)\s+(?:been\s+)?(?i:peer[- ]reviewed|retracted){ENDS}",
)]
NAMED_PAPER = re.compile(r"\b(?:the|this|that|a)\s+(?:\d{4}\s+)?(?P<j>(?!DOI\b)[A-Z][\w&.-]*(?:\s+(?:of|and|the|&|[A-Z][\w&.-]*)){0,8})(?:\s+(?i:journal))?"
                         r"\s+(?:paper|article|study|preprint|review)\b")


@dataclass
class Limits:
    first: int | None = None
    last: int | None = None
    journal: str | None = None
    author: str | None = None
    count: int | None = None
    how_many: bool = False
    note: str = ""   # what of a limit could not be used

    def years(self):
        if self.first and self.last:
            return f"published in {self.first}" if self.first == self.last else f"published from {self.first} to {self.last}"
        return f"published since {self.first}" if self.first else f"published up to {self.last}" if self.last else ""

    def said(self):
        """The limits as they stand behind the topic: `by Hinton, published in Nature from 2019 to 2021`."""
        by, journal, years = f"by {self.author}" if self.author else "", f"in {self.journal}" if self.journal else "", self.years()
        return " ".join(filter(None, [by, journal and years and years.replace("published", f"published {journal}", 1) or journal and f"published {journal}" or years]))

    def holds_year(self, year):
        if not (self.first or self.last):
            return True
        return bool(year) and (self.first or 0) <= int(year) <= (self.last or 9999)


def years_of(text, today):
    """(limits, the text without the words that set them). A year in the future, or one that stands inside the topic ("the 2008 crisis"), stays in the topic."""
    held = Limits()

    def month(match):
        named = (match.groupdict().get("m") or "").strip(" ,")
        return f"Only the year was used, not the month ({named})." if named else ""

    def cut(match, keep=""):
        return " ".join((text[: match.start()] + keep + " " + text[match.end():]).split())

    if (found := BETWEEN.search(text) or BARE.search(text)) and int(found["a"]) <= int(found["b"]):
        return replace(held, first=int(found["a"]), last=int(found["b"])), cut(found)
    if found := LAST.search(text):
        number = found["n"] or found["d"] or "1"
        span = int(number) if number.isdigit() else NUMBERS[number.lower()]
        return replace(held, first=today.year - span, last=today.year), cut(found)
    if found := RELATIVE.search(text):
        year = today.year - (found["w"].lower() == "last")
        return replace(held, first=year, last=year), cut(found)
    if found := DECADE.search(text):
        return replace(held, first=int(found["a"]) * 10, last=int(found["a"]) * 10 + 9), cut(found)
    if (found := SINCE.search(text)) and int(found["a"]) <= today.year and (found["w"].lower() != "from" or found["on"]):
        return replace(held, first=int(found["a"]) + (found["w"].lower() == "after" and not month(found)), note=month(found)), cut(found)
    if (found := BEFORE.search(text)) and int(found["a"]) <= today.year:
        return replace(held, last=int(found["a"]) - (found["w"].lower() in ("before", "prior to") and not month(found)), note=month(found)), cut(found)
    for pattern in (PUBLISHED, NOUN_YEAR, YEAR_NOUN, AT_END):
        found = pattern.search(text)
        if found and int(found["a"]) <= today.year:
            noun = found.groupdict().get("p")
            return replace(held, first=int(found["a"]), last=int(found["a"]), note=month(found)), cut(found, f" {noun}" if noun else "")
    return held, text


def journal_of(text, rule):
    """(journal, the text without it). `journals`: {name: full name} of the few whose name alone is enough ("papers in Nature on ...")."""
    journals = rule["journals"]
    names = "|".join(map(re.escape, sorted(journals, key=len, reverse=True)))
    listed = re.compile(rf"\b(?P<v>published\s+|appeared\s+)?(?i:in|from|by)\s+(?:the\s+|The\s+)?(?P<j>{names})(?!\s+[A-Z]|[\w-])")
    for pattern in (IN_JOURNAL, listed, PUBLISHED_IN):
        found = pattern.search(text)
        name = found and (found["j"] or found.groupdict().get("k"))
        if not name or re.match(rf"(?:{MONTHS})\b", name):
            continue
        name = re.sub(r"(?:\s+(?:of|and|the|&))+$", "", name).rstrip(".")
        if name not in journals and (name in rule["not_journals"] or syarikat.place(name)[2] == name):   # "published in Indonesia" is part of the topic
            continue
        end = found.start("j" if found["j"] else "k") + len(name)
        rest = f"{text[:found.start()]}{'published' if found['v'] else ''} {text[end:].lstrip(chr(34) + '”’' + chr(39))}"
        return journals.get(name, name), " ".join(rest.split())
    return None, text


REQUEST = re.compile(rf"(?:(?:which|what|that|should|could|would|can|do|i|we|you|me|us|my|our|a|an|the|to|of|on|in|for|with|it|is|are|be|there|please|thanks?|any|some|few|"
                     rf"good|best|key|relevant|useful|important|main|top|recent|read|reading|recommend|suggest|start|begin|look|at|find|show|list|give|tell|help|know|need|want|cite|see|exist|doi|dois|title|"
                     rf"titles|{PAPERS})\b[\W_]*)+", re.I)
A_FACT = r"(?:doi|title|name|citation|reference|authors?|journal|year|publication\s+(?:date|year))"
OF_THE_PAPER = re.compile(rf"^\W*(?:(?:(?:what|which)\s+(?:is|are|was|were)|(?:give|tell|find|show|send)\s+(?:me|us)|find|i\s+need)\s+the\s+(?:full\s+)?{A_FACT}\s+(?:of|for)"
                          rf"|(?:when|where)\s+(?:was|were|is)|(?:which|what)\s+(?:journal|magazine|conference)\s+(?:published|printed|carried)"
                          rf"|who\s+(?:wrote|authored|published|(?:is|are|was|were)\s+the\s+authors?\s+of))\s+(?:the|a|that)\s+(?:[\w-]+\s+){{0,2}}?{PAPERS}\b", re.I)
REPORTED = re.compile(rf"\b(?P<p>{PAPERS})\s*,?\s+(?:that|which|who)\s+(?:first\s+)?"
                      rf"(?:reported|showed|shows|described|found|introduced|presented|demonstrated|proposed|documented|measured|studied|examined|tested)\b"
                      r"(?:\s+that\b)?", re.I)
PURPOSE = re.compile(r"\W*(?:i|we|it|this|these|they)\b[^.?!]*\bfor\s+(?:a|an|my|our|the)\s+(?:[\w-]+\s+)?(?:review|thesis|report|talk|course|class|project|paper|grant|"
                     r"presentation|dissertation|proposal|assignment)\b", re.I)


def topic_only(text):
    """The question without the sentences and openings that only ask for papers: "... Which papers should I read?", "What is the DOI of the study that reported ..."."""
    parts = [part for part in re.split(r"(?<=[.?!;])\s+(?=[A-Z])", text) if part]
    kept = [part for part in parts if not REQUEST.fullmatch(part.strip())]
    kept = [part for part in kept if not PURPOSE.match(part)] or kept
    text = " ".join(kept) if kept else text
    return " ".join(OF_THE_PAPER.sub(lambda m: "papers" + (f" from {year[0]}" if (year := re.search(YEAR, m[0])) else ""), REPORTED.sub(r"\g<p> on", text)).split())


def without_name(topic, author):
    """The topic without the family name of the author the search is limited to ("Doudna Cas9" with papers by Jennifer Doudna)."""
    return " ".join(re.sub(rf"\b{re.escape(author.split()[-1])}\b(?:['’]s)?", " ", topic).split()) if author else topic


def described(question, papers, topic, rule):
    """The one paper a question describes without its title ("the study by X that reported ..."), by the words its title shares with the topic; None when several are asked."""
    if not papers or not re.search(r"\b(?:the|that)\s+(?:[\w-]+\s+){0,3}?(?:paper|study|article|trial|preprint)\b", question, re.I):
        return None
    words = words_of(topic, rule["joining_words"])
    ranked = sorted(papers, key=lambda paper: (makalah.title_key(paper.title) != makalah.title_key(topic), len(lacking(paper.title, words, rule["same_words"]))))
    gone = [len(lacking(paper.title, words, rule["same_words"])) for paper in ranked[:2]]
    if makalah.title_key(ranked[0].title) == makalah.title_key(topic):
        return ranked[0]
    return ranked[0] if gone[0] <= len(words) / 2 and (len(gone) < 2 or gone[0] < gone[1]) else None   # two that fit as well: neither is said to be the one


def limits_of(text, today, rule):
    """(limits, the topic with the limits taken out)."""
    journal, text = journal_of(" ".join(text.split()), rule)
    if not journal and (found := NAMED_PAPER.search(text)) and found["j"] in rule["journals"]:   # "the 2017 Nature paper on ..."
        journal, text = rule["journals"][found["j"]], text[:found.start("j")] + text[found.end("j"):].lstrip()
    held, text = years_of(topic_only(text), today)
    held.journal, held.how_many = journal, bool(HOW_MANY.search(text))
    if not held.how_many and (found := COUNT.search(text)):
        number = found["n"].lower()
        held.count = int(number) if number.isdigit() else NUMBERS[number]
        text = text[: found.start()] + text[found.end("n"):]
    if found := HAS_WRITTEN.search(text) or BY.search(text) or ET_AL.search(text):
        held.author = re.sub(r"['’]s$", "", found["n"]).rstrip(".")
        text = f"{text[:found.start()]} {found.groupdict().get('p') or 'papers'} {text[found.end():]}"
    text = REPORTED.sub(r"\g<p> on", text)
    while (shorter := TAIL.sub("", text.strip(" ?.!,"))) != text:
        text = shorter
    return held, " ".join(text.split())


def around_title(words, today, rule):
    """The limits that the words around a short title set ("the 2015 Nature review ... by LeCun"); a title of one or two words alone finds thousands of papers."""
    held, _ = limits_of(re.sub(r"[\"“”]", " ", words), today, rule)
    named, year = NAMED_PAPER.search(words), re.search(rf"\b{YEAR}", words)
    journal = held.journal or (named and rule["journals"].get(named["j"]))
    return Limits(held.first or (year and int(year[0])), held.last or (year and int(year[0])), journal or None, held.author)


def facts_of(question):
    """The facts asked of a paper."""
    return [name for name, words in FACTS.items() if words.search(question)]


def named_title(question):
    """A title written without quotation marks where the question asks one fact of it, else None."""
    for pattern in NAMED:
        if (found := pattern.search(question)) and len(found["t"].split()) > 2 and not re.match(rf"(?i:{PAPERS})\b", found["t"]) and not ET_AL.match(found["t"]):
            return found["t"].strip(" ?.!\"'")
    return None


def asked_of(paper, words):
    """How well a record fits the words of the question around the title: the journal (the longest name wins), the year, an author."""
    written, venue = f" {makalah.title_key(words)} ", makalah.venue_key(paper.venue)
    journal = 0
    if venue and f" {venue} " in written:   # a name of one word ("Nature") counts in capitals, or beside the word paper
        name = re.escape(venue)
        journal = len(venue) if " " in venue or re.search(rf"\b{name[:1].upper()}(?i:{name[1:]})\b|\b{name.upper()}\b|\b{name} (?:paper|article|journal)", words) else 0
    author = any(f" {makalah.title_key(name)} " in written for name in paper.families() if len(name) > 2)
    return journal, bool(paper.year and paper.year in written.split()), author


def unmet(papers, words):
    """The journal or author that the question puts before the word "paper" and that no record fits ("the Science paper"), else None."""
    found = NAMED_PAPER.search(words)
    if not found:
        return None
    name = makalah.title_key(found["j"])
    fits = any(makalah.same_venue(paper.venue, name) or name in list(map(makalah.title_key, paper.families())) or paper.year == name for paper in papers)
    return None if fits else found["j"]


def words_of(topic, passed):
    """The words of the topic that a paper has to hold: no joining words (`passed`); of the words of two letters only capitals (UK) are kept."""
    short = {makalah.title_key(word) for word in re.findall(r"\b[A-Z][A-Z\d]{1,2}\b", topic)}
    return list(dict.fromkeys(word for word in makalah.title_key(topic).split() if (len(word) > 2 or word.isdigit() or word in short) and word not in passed))


def same_spelling(text):
    """British and American spellings in one form."""
    return re.sub(r"our\b", "or", re.sub(r"is(?=ation|e[ds]?\b|ing\b)", "iz", text.replace("ae", "e").replace("oe", "e")))


def stem(word):
    """A word without its ending; short words lose one letter at most, so that "India" is not "individual" and "child" is not "Chile"."""
    if word.isdigit() or len(word) < 4:
        return word
    if word.endswith("ies") and len(word) > 6:   # "paddies" and "paddy"
        return word[:-3]
    if len(word) < 6:
        return re.sub(r"s$" if len(word) == 4 else r"[sey]$", "", word)
    return word[: max(4, len(word) - (2 if len(word) < 8 else 3))]


def forms(word, same=()):
    """The beginnings by which a word is known in a text: its own without the ending, and those of the words that mean the same (`same_words` in config/servis.yaml)."""
    family = next((row for row in same if word in row), [word])
    return tuple(stem(same_spelling(one)) for one in family)


def places(text, word, same):
    """Where in the list of words of a text the word stands, whatever its ending."""
    return {at for at, have in enumerate(text) for start in forms(word, same) if (have == start if start.isdigit() or len(start) < 4 else have.startswith(start))}


def lacking(text, words, same=()):
    """The words that the text does not hold; endings do not count ("microplastic", "microplastics")."""
    held = same_spelling(makalah.title_key(text)).split()
    return [word for word in words if not places(held, word, same)]


def together(text, topic, words, same=()):
    """Whether the words that stand side by side in the topic ("long COVID") stand together in the text as well, in either order ("bleaching of corals"), with at most
    one word between them."""
    ours, held = makalah.title_key(topic).split(), same_spelling(makalah.title_key(text)).split()
    at = {word: places(held, word, same) for word in words}

    def near(one, two):
        return any({place - 1, place + 1, place + 2} & at[two] or (held[place - 1] in ("of", "in") and place - 2 in at[two]) for place in at[one])

    return all(near(one, two) for one, two in zip(ours, ours[1:], strict=False) if one in at and two in at)


def joined(limits, asked):
    """The limits of the query, with those that only the question states."""
    years = limits if limits.first or limits.last else asked
    return Limits(years.first, years.last, limits.journal or asked.journal, limits.author or asked.author, limits.count or asked.count, asked.how_many,
                  limits.note or asked.note)


def untold(question, rule):
    """What the question asks that no index read here holds, in the words of config/servis.yaml, else None."""
    return next((row["name"] for row in rule["not_held"] if re.search(row["words"], question, re.I)), None)


def counted_by(paper, elsewhere):
    counts = " and ".join(f"{index} counts {number:,} citation{'' if number == 1 else 's'}" for index, number in paper.cited.items())
    return f"{counts}{', which is not the count of ' + elsewhere if elsewhere else ''}." if counts else ""


def people(paper, most=8):
    names = [" ".join(filter(None, [given, family])) for family, given in paper.authors] or paper.families()
    more = f" and {len(names) - most} more" if len(names) > most else ""
    return ", ".join(names[:most]) + more if more or len(names) < 2 else f"{', '.join(names[:-1])} and {names[-1]}"


PUT_IN = re.compile(r"\b(?:published|appear(?:ed)?|printed|came\s+out)\s+in\s+(?:the\s+)?(?:journal\s+)?"
                    r"((?:19|20)\d\d|[A-Z][\w&'’-]*(?:\s+(?:(?:of|the|and|for|in|&)\s+)*[A-Z][\w&'’-]*)*)"
                    r"\s*(?:,?\s+(?:or|and)\b[^?]*)?\?")
YES_OR_NO = re.compile(r"\W*(?:is|are|was|were|did|has|have)\b", re.I)


def journal_asked(question, around):
    """The journal of "was the paper X published in the journal Y?", or None."""
    found = PUT_IN.search(around) if YES_OR_NO.match(question) else None
    return found[1] if found and not found[1].isdigit() else None


def placed(paper, question, around):
    """The opening for "was the paper X published in the journal Y (or in 2019)?": yes or no by the record of that title, or None when this is not asked."""
    found = PUT_IN.search(around) if YES_OR_NO.match(question) else None
    if not found:
        return None
    records = [paper, *paper.others]
    by_year = found[1].isdigit()
    known = [row for row in records if (row.year if by_year else row.venue)]
    if not known:
        return f"Cannot tell here whether it was published in {found[1]}: the record does not say.", False
    held = next((row for row in known if (row.year == found[1] if by_year else makalah.same_venue(row.venue, found[1]))), None)
    row = held or known[0]
    where = f"in {row.venue}{', ' + row.year if row.year else ''}" if row.venue else f"in {row.year}"
    return f'{"Yes" if held else "No"}, "{paper.title}" was published {where}{"" if held else ", not in " + found[1]}.', True


def of_the_design(papers, question, designs):
    """(papers of the kind of study that is asked for ("a randomised trial of"), the others, what these do not say). With none of that kind, comments on one come last."""
    wanted = next((row for row in designs if re.search(row["asked"], question, re.I)), None)
    if not wanted:
        return papers, [], None

    def place(paper):
        return 2 if re.search(wanted["about_one"], paper.title, re.I) else 0 if re.search(wanted["is"], f"{paper.title} {paper.abstract}", re.I) else 1
    right = [paper for paper in papers if not place(paper)]
    return (right, sorted((paper for paper in papers if place(paper)), key=place), wanted["name"]) if right else (sorted(papers, key=place), [], None)


def singular_and_plural(word):
    """The forms of a word an index may hold: "colonies" and "colony", "pesticide" and "pesticides"."""
    if word.isdigit() or len(word) < 4 or word.endswith("ss"):
        return [word]
    if word.endswith("ies"):
        return [word, word[:-3] + "y"]
    if word.endswith("s"):
        return [word, word[:-1]]
    return [word, word[:-1] + "ies" if word.endswith("y") and word[-2] not in "aeiou" else word + "s"]


def opening(question, papers, named, facts, rule, around, counted, topic):
    """(the first sentence, whether what was asked could be told). The sentence is empty when the list of papers is itself the answer."""
    paper, fact = papers[0] if papers else None, next(iter(facts), None)
    elsewhere = re.search(rule["other_indexes"], question, re.I)
    if fact == "cited" and named:
        if elsewhere:
            return f"Cannot tell here how many citations {elsewhere[0]} counts: it is not read. {counted_by(paper, elsewhere[0]) if paper else ''}".strip(), False
        held = counted_by(paper, None) if paper else ""
        return (f'"{paper.title}": {held} Other indexes count differently.', True) if held else (
            "Cannot tell here how often it was cited: no index read gives a count for it.", False)
    if cannot := untold(question, rule):
        held = f" What is held: it is listed as a {paper.kind}{' in ' + paper.venue if paper.venue else ''}." if named and paper and paper.kind else ""
        return f"Cannot tell here {cannot}.{held}", False
    if elsewhere:
        return f"Cannot tell here what {elsewhere[0]} holds: it is not read.", False
    if counted is not None:
        many = f"{counted:,} paper{'' if counted == 1 else 's'}"
        return f"Europe PMC counts {many} {topic}, with all its words in title or abstract; the other two indexes give no exact count.", True
    if not named or not paper:
        return "", True
    if told := placed(paper, question, around):
        return told
    asked = unmet([paper, *paper.others], around)
    if asked:
        return f"No record of this title fits \"{asked}\"; what was found is another record.", False
    title, where = f'"{paper.title}"', f" in {paper.venue}" if paper.venue else ""
    by = ", ".join(filter(None, [paper.first_author, paper.venue, paper.year]))
    said = {
        "doi": paper.doi and f"The DOI of {title} ({by}) is {paper.doi}.",
        "authors": paper.families() and f"{title} was written by {people(paper)}.",
        "venue": paper.venue and f"{title} was published{where}{' in ' + paper.year if paper.year else ''}.",
        "year": paper.year and f"{title} was published in {paper.year}{where and ',' + where}.",
    }
    if number := makalah.doi_of(question):   # the paper is asked by its number: all that names it
        told = ", ".join(filter(None, [paper.venue, paper.year]))
        return f"The paper with DOI {number} is {title}{f' ({told})' if told else ''}{', written by ' + people(paper) if paper.families() else ''}.", True
    if len(facts) > 1 and all(said.get(one) for one in facts):
        return " ".join(said[one] for one in facts), True
    if fact in said:
        return (said[fact], True) if said[fact] else (f"Cannot tell here the {'DOI' if fact == 'doi' else fact} of {title}: the record does not give it.", False)
    return "", True
