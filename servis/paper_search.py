"""Scholarly paper search over Crossref, Europe PMC and arXiv, merged by DOI and ranked by how high each index places a paper."""

import asyncio
import re
from types import SimpleNamespace
from urllib.parse import quote

from teras import carian, makalah, makalahrekod
from teras.balasan import missing, reply
from teras.klien import SourceDown

VERSION = "1.2.1"
METHOD = (
    "The query is sent to Crossref (bibliographic search), Europe PMC and arXiv (every word required); a DOI is looked up directly in Crossref and Europe "
    'PMC, and in arXiv when arXiv gave it. Records with the same DOI, or the same title once case, punctuation and a leading "RETRACTED:" are set aside, '
    "are one paper; a journal DOI is kept over an arXiv one. Papers are ranked by reciprocal rank fusion: each index that lists a paper adds 1 / (60 + its "
    "place). total_matches is the largest of the three indexes' own counts, since their sets overlap. Retractions are read from the notices that Crossref "
    "ties to a paper and from the publication type in Europe PMC."
)
WHY_DISTINCT = "Searches three open indexes at once, removes duplicates by DOI and title, and shows which index found each paper and at what place."
EXAMPLE = "Find papers on CRISPR gene editing in sickle cell disease"
TITLE = re.compile(r"[\"“]([^\"”]*\w+(?:\s+[^\"”\s]+){2,})[\"”]")  # a title in quotation marks is the query
SHORT = re.compile(r"[\"“]([^\"”]{3,300})[\"”]")  # words in quotation marks that a question calls a title, however few
SINGLE = re.compile(r"(?<!\w)['‘]((?:[^'‘’]|['’](?=\w)){15,300})['’](?!\w)")
CLAIMED = re.compile(r"\b(?:titled|entitled|called|named|title|paper|article|study|preprint)\s*:?\s*[\"“'‘]|\bexists?\b", re.I)   # quoted words said to be a title
ASKED_IF = re.compile(r"\W*(?:is|are|was|does|do|did|has|have)\b", re.I)
ASIDE = re.compile(r"(?:,?\s*\b(?:and|or)|[,;?])\s+(?:in\s+|on\s+|by\s+)?(?:what|which|when|where|who|how many)\b[^,;?]*\??$", re.I)  # "..., and in what year?" is no title
AUTHORS = re.compile(r"^\s*who (?:wrote|authored|(?:is|are|was|were) the authors? of)\s+"
                     r"(?!(?:the|that|this|a) (?:\S+ ){0,2}(?:paper|study|article)\b)(?=(?:\S+\s+){2})", re.I)  # what follows is a title, with or without quotation marks
INDEXES = {"crossref": "Crossref", "europepmc": "Europe PMC", "arxiv": "arXiv"}


def title_in(text):
    """A title in quotation marks, double ones or, for at least four words, single ones."""
    return TITLE.search(text) or next((found for found in SINGLE.finditer(text) if len(found[1].split()) > 3), None)


def titled(papers, asked):
    """The papers with the title asked for, marked as retracted or not; when there is none, those that differ from it by a subtitle only."""
    ours = makalah.paper_key(asked)
    keys = [(makalah.paper_key(paper.title), paper) for paper in papers]
    pairs = [(*sorted((ours, theirs), key=len), paper) for theirs, paper in keys]
    return [paper for theirs, paper in keys if theirs == ours] or [paper for short, long, paper in pairs if len(short.split()) > 3 and long.startswith(f"{short} ")]


def share(title, asked):
    words = [word for word in makalah.title_key(asked).split() if len(word) > 3]
    return 1 - len(carian.lacking(title, words)) / len(words) if words else 1.0


def about(paper):
    named = ", ".join(filter(None, [paper.first_author, paper.venue, paper.year]))
    return f" ({named})" if named else ""


def listed(papers, start=1, lacks=None, question=""):
    """Numbered titles; behind a paper that is no match stand the words of the topic it does not hold."""
    told = []
    for place, paper in enumerate(papers, start):
        gone = (lacks or {}).get(paper.title)
        where = "title and abstract do not hold" if paper.abstract else "no abstract to check, and the title does not hold"
        told.append(f"{place}. {paper.title}{about(paper)}{'; doi:' + paper.doi if paper.doi else ''}{makalahrekod.beside(paper, question)}"
                    f"{f' [{where}: ' + ', '.join(gone) + ']' if gone else ''}.")
    return " ".join(told)


def query_of(ask, rule, text=None):
    text = text or ask.get("query") or ask.question
    if title := title_in(text):
        return title[1].strip(" ?.!")
    text = carian.SINCE.sub("", " ".join(text.split()))  # one blank between words: the patterns below stay quick
    text = ASIDE.sub("", text) if not ask.get("query") else text
    text = re.sub(rule["output_words"], "", text, flags=re.I)
    for lead in rule["lead_words"]:
        text = re.sub(rf"^\s*{lead}\b[\s:,-]*", "", text, flags=re.I)
    return text.strip(" ?.!\"'")


def every_word(text, rule, most=None, field=""):
    """The words of the topic joined by AND; words that mean the same stand as one, joined by OR."""
    words = carian.words_of(text, rule["joining_words"])[:most] or re.findall(r"[^\W_]{3,}", text.lower())[:most] or [text]
    families = [next((row for row in rule["same_words"] if word in row), carian.singular_and_plural(word) if rule.get("forms") else [word]) for word in words]
    families = [[f'"{one}"' if " " in one else one for one in row] for row in families]
    return " AND ".join(field + row[0] if len(row) == 1 else f"({' OR '.join(field + one for one in row)})" for row in families)


async def read(client, index, text, rule, limits):
    """(reading, (papers, total)) of one index; None for arXiv when it cannot be asked: a DOI it did not give, or a journal."""
    size, doi = rule["per_index"], makalah.doi_of(text)
    if index == "crossref":
        if doi:
            held = await client.fetch("crossref", path="/" + quote(doi, safe="/:;()"), empty=404)
        else:
            chosen = {"container-title": limits.journal, "from-pub-date": limits.first, "until-pub-date": limits.last}
            asked = {"query.bibliographic": text, "query.author": limits.author, "filter": ",".join(f"{name}:{value}" for name, value in chosen.items() if value)}
            fields = "DOI,title,issued,container-title,author,type,abstract,is-referenced-by-count,updated-by"
            if rule.get("title"):   # reviews and supplements repeat the words of a title and fill the first places
                size, asked = rule["title_rows"], asked | {
                    "filter": ",".join(filter(None, [asked["filter"], *(f"type:{kind}" for kind in rule["paper_types"])])), "query.container-title": rule["journal"]}
                fields = fields.replace("abstract,", "")
            held = await client.fetch("crossref", params={name: value for name, value in asked.items() if value} | {"rows": size, "select": fields})
        return held, makalah.crossref(held.json() if held.body.startswith(b"{") else {}, rule["skip_types"])
    if index == "europepmc":
        parts = [f'DOI:"{doi}"' if doi else f'TITLE:"{text}"' if rule.get("title") else f"TITLE_ABS:({every_word(text, rule)})" if text else "",
                 f'AUTH:"{limits.author.split()[-1]}"' if limits.author else "",
                 f'JOURNAL:"{rule["europepmc_journals"].get(limits.journal, limits.journal)}"' if limits.journal else "",
                 f"PUB_YEAR:[{limits.first or 1500} TO {limits.last or 3000}]" if limits.first or limits.last else ""]
        held = await client.fetch("europepmc", params={"query": " AND ".join(filter(None, parts)), "format": "json", "pageSize": size, "resultType": "core"})
        found = makalah.europe_pmc(held.json())
        if text and not doi and not rule.get("title") and found[1] < rule["few"]:   # asked once more, with both forms of each word and without the general ones
            wide = every_word(text, rule | {"joining_words": [*rule["joining_words"], *rule["general_words"]], "forms": True})
            asked = {"query": " AND ".join([f"TITLE_ABS:({wide})", *filter(None, parts[1:])]), "format": "json", "pageSize": size, "resultType": "core"}
            try:
                again = await in_time(client.fetch("europepmc", params=asked), rule["again_wait_s"])
                wider = makalah.europe_pmc(again.json())
                held, found = (again, wider) if wider[1] > found[1] else (held, found)
            except SourceDown:   # what the first request found stands
                pass
        return held, found
    number = makalah.arxiv_number(doi)
    if (doi and not number) or limits.journal:
        return None
    parts = [f'ti:"{" ".join(re.findall(r"[\w-]+", text))}"' if rule.get("title") else every_word(text, rule, rule["arxiv_words"], "all:") if text else "",
             f"au:{makalah.title_key(limits.author).split()[-1]}" if limits.author else "",
             f"submittedDate:[{limits.first or 1990}01010000 TO {limits.last or 2100}12312359]" if limits.first or limits.last else ""]
    asked = {"id_list": number} if number else {"search_query": " AND ".join(filter(None, parts))}
    held = await client.fetch("arxiv", params=asked | {"max_results": size})
    try:
        return held, makalah.arxiv(held.body.decode("utf-8", "replace"))
    except makalah.ET.ParseError:
        raise SourceDown("arXiv returned something that is not Atom") from None


async def in_time(reading, seconds):
    """An index that is too slow is one that did not answer: the other two still make an answer within the time of the request."""
    try:
        async with asyncio.timeout(seconds):
            return await reading
    except TimeoutError:
        raise SourceDown(f"no answer within {seconds} s") from None


def brief_of(papers, most, off=()):
    if not papers and not off:
        return "No matching papers found."
    lead = f"{len(papers)} paper{'s' if len(papers) > 1 else ''}; top: " if papers else "Nearest: "
    papers = papers or off
    title = papers[0].title
    room = most - len(lead) - 1
    return lead + (title if len(title) <= room else title[: room - 3].rstrip() + "...") + "."


def sorted_out(papers, topic, rule):
    """(matches, papers further off, {title: words it lacks}). A match holds every word of the topic in title and abstract, and a good part of them in the
    title; when no title does, the abstract is enough. A place or other name belongs in the title once enough titles have it.
    A paper that lacks more than half of the words is not shown."""
    words = carian.words_of(topic, rule["joining_words"])
    if not words:
        return papers, [], {}
    lacks = {paper.title: carian.lacking(f"{paper.title} {paper.abstract}", words, rule["same_words"]) for paper in papers}
    named = {paper.title: 1 - len(carian.lacking(paper.title, words, rule["same_words"])) / len(words) for paper in papers}
    whole = [paper for paper in papers if not lacks[paper.title]]
    # "long COVID" is one thing, not two words
    beside = [paper for paper in whole if carian.together(f"{paper.title} {paper.abstract}", topic, words, rule["same_words"])] or whole
    whole = beside if len(words) < rule["long_topic"] else [*beside, *[paper for paper in whole if paper not in beside]]
    on = [paper for paper in whole if named[paper.title] >= rule["on_topic"]] or whole
    if len(on) < rule["few"] and len(words) >= rule["long_topic"]:   # a long topic: a general word may be missing, and it is named behind the title
        general = set(rule["general_words"])
        near = [paper for paper in papers if paper not in on and lacks[paper.title] and set(lacks[paper.title]) <= general]
        on += [paper for paper in near if named[paper.title] >= rule["on_topic"]] or ([] if on else near)
    names = carian.words_of(" ".join(re.findall(r"(?<!^)\b[A-Z][\w-]+", topic)), rule["joining_words"])
    named_too = [paper for paper in on if names and not carian.lacking(paper.title, names)]
    on = named_too if len(named_too) >= rule["named_enough"] else on
    off = [paper for paper in papers if paper not in on and lacks[paper.title] and len(lacks[paper.title]) <= len(words) / 2]
    return on, sorted(off, key=lambda paper: len(lacks[paper.title])), lacks


async def answer(ask, client):
    rule = ask.options
    limits, topic = carian.limits_of(ask.get("query") or ask.question, client.now(), rule)
    if ask.get("query") and ask.question:   # a limit that only the question states holds as well
        asked, _ = carian.limits_of(ask.question, client.now(), rule)
        limits = carian.joined(limits, asked)
    facts = carian.facts_of(ask.question)
    fact, retraction_asked = bool(facts), makalahrekod.asked(ask.question)
    of_title = retraction_asked or CLAIMED.search(ask.question)   # what is quoted is a title
    quoted = title_in(ask.question) or (SHORT.search(ask.question) if fact or of_title else None)
    quoted = None if quoted and makalahrekod.SPOKEN_TOPIC.search(ask.question[:quoted.start() + 1]) else quoted   # "literature on "X"": a topic, not a title
    name = makalahrekod.bare(quoted[1].strip(" ?.!,")) if quoted else carian.named_title(ask.question)
    if not name and AUTHORS.search(ask.question):
        name = query_of(SimpleNamespace(question=ask.question, get=lambda _: ""), rule)
    doi = makalah.doi_of(ask.get("query") or ask.question) or makalah.doi_of(ask.question)
    claimed = bool(name) and not doi and bool(not quoted or fact or of_title or len(name.split()) > 5)
    around = ask.question.replace(name, " ") if claimed else ""
    if doi or claimed:   # what stands around a title chooses between its records; only for a short title does it limit the search
        limits = carian.around_title(around, client.now(), rule) if claimed and len(name.split()) < 4 else carian.Limits()
        text = doi or name
    else:
        text = carian.without_name(query_of(ask, rule, topic), limits.author)
        text = "" if limits.author and re.fullmatch(rf"(?i:(?:what|which|any|the|all|recent|find|show|me|list|{carian.PAPERS})\s*)+", text) else text
    if not doi and not limits.author and not [word for word in re.findall(r"[^\W\d_]{3,}", text.lower()) if word not in rule["request_words"]]:
        return missing(["the topic to search for"], EXAMPLE, METHOD)
    rule = rule | {"title": claimed, "journal": carian.journal_asked(ask.question, around) if claimed and len(name.split()) < 5 else None}   # many papers share a short title
    results = await asyncio.gather(*(in_time(read(client, index, text, rule, limits), rule["index_wait_s"]) for index in INDEXES), return_exceptions=True)
    done = {index: result for index, result in zip(INDEXES, results, strict=True) if result is not None and not isinstance(result, BaseException)}
    for result in results:
        if isinstance(result, BaseException) and not isinstance(result, SourceDown | ValueError | KeyError):
            raise result
    if not done:
        raise SourceDown("none of Crossref, Europe PMC and arXiv answered")
    down = [INDEXES[index] for index, result in zip(INDEXES, results, strict=True) if isinstance(result, BaseException)]

    def fits(paper):
        return carian.asked_of(paper, around) if claimed else (limits.holds_year(paper.year), not limits.journal or makalah.same_venue(paper.venue, limits.journal))

    papers = makalah.merged({index: result[1][0] for index, result in done.items()}, rule["fusion_smoothing"], fits, retraction_asked)
    if not claimed and not doi:
        papers = [paper for paper in papers if all(fits(paper)) and (not limits.author or paper.by(limits.author))]
    total = max(result[1][1] for result in done.values())
    shown, lacks, one = min(limits.count or rule["shown"], rule["shown_most"]), {}, None
    if doi:
        on, off = papers[:shown], []
    elif claimed:
        same = sorted(titled(papers, text), key=lambda paper: retraction_asked and not makalahrekod.retraction(paper))
        on, off = same[:shown], [paper for paper in papers if paper not in same and share(paper.title, text) >= 0.5][: max(shown - len(same), 0)]
    else:
        on, off, lacks = sorted_out(papers, text, rule)
        one = carian.described(ask.question, on, text, rule) if facts else None
        on = [one, *[paper for paper in on if paper is not one]] if one else on
        on, others, design = carian.of_the_design(on, f"{ask.question} {text}", rule["designs"])
        lacks |= {paper.title: [*lacks.get(paper.title, []), design] for paper in others}
        off = [*others, *off]
        on, off = on[:shown], off[: max(shown - len(on), 0)]
    papers = on if claimed else [*on, *off]
    names = [INDEXES[index] for index in done]
    read_from = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    topic = " ".join(filter(None, [f'on "{text}"' if text else "", limits.said()]))
    count = f"{len(on)} paper{'s' if len(on) > 1 else ''}"
    yes, no = ("Yes. ", "" if down else "No. ") if ASKED_IF.match(ask.question) and claimed and not carian.untold(ask.question, rule) else ("", "")
    if claimed:
        written = f'{yes}{count} titled "{text}" in {read_from}. {listed(on, question=ask.question)}' if on else f'{no}No paper titled "{text}" was found in {read_from}.'
    elif on:
        written = f"{count} {topic} from {read_from} (up to {total:,} matches in the largest index). {listed(on, lacks=lacks, question=ask.question)}"
    else:
        written = f"No paper {topic} was found in {read_from}."
    if down and not on:   # an index that was not read may hold it
        what = f'a paper titled "{text}"' if claimed else f"a paper {topic}"
        written = f"It cannot be told whether there is {what}: {' and '.join(down)} did not answer. {written.removeprefix(yes).removeprefix(no)}"
    if claimed and on and carian.PUT_IN.search(around):
        written = written.removeprefix(yes)   # the question is about the journal or year, not whether the paper exists
    if (claimed or doi) and on:
        written += makalahrekod.others(on[0])
    if off and not on and not claimed and not down:   # the nearest are not denied: only their words were compared
        written = f"Of the papers read in {read_from}, none holds every word {topic.replace('on ', 'of ', 1)}; the nearest are: {listed(off, 1, lacks)}"
    elif off:
        written += f" {'Other works, with other titles' if claimed else 'Further off'}: {listed(off, len(on) + 1, lacks)}"
    counted = done["europepmc"][1][1] if limits.how_many and "europepmc" in done and not claimed else None
    lead, sure = carian.opening(ask.question, [one] if one else on, claimed or bool(doi or one), facts, rule, around, counted, topic)
    named = on[0] if on and (claimed or doi) else None
    held = [INDEXES[index] for index in done if index != "arxiv"]
    if named and (told := makalahrekod.told(named, ask.question, held, client.now())):
        written = written.removeprefix(yes)   # the question was not whether the paper exists
        lead, sure = told, sure or not carian.untold(ask.question, rule)
    if down and on and lead.startswith("No, ") and rule["journal"]:   # the paper of that journal may stand in the index that was not read
        lead, sure = f"It cannot be told whether {rule['journal']} has a paper of this title. The record found: {listed(on[:1])}", False
    written = " ".join(filter(None, [lead, written, limits.note]))
    if down and on:
        written += f" Not read, because it did not answer: {', '.join(down)}."
    weak = down or limits.note or not sure or (off and not on and not claimed)
    return reply(
        written,
        verdict="found" if on else "nearest_only" if papers else "none_found",
        method=METHOD,
        confidence="partial" if weak else "agreed" if any(len(paper.found_in) > 1 for paper in papers) else "single",
        fields={"answer": written, "paper_titles": [paper.title for paper in papers], "dois": [paper.doi for paper in papers], "total_matches": total,
                "brief": brief_of(on, rule["brief_chars"], () if claimed else off)},
        query=text,
        papers=[
            {
                "title": paper.title,
                "doi": paper.doi,
                "year": paper.year,
                "venue": paper.venue,
                "first_author": paper.first_author,
                "kind": paper.kind,
                **makalahrekod.row(paper),
                "match": paper in on,
                "found_in": {INDEXES[index]: place for index, place in paper.found_in.items()},
                "links": paper.links,
                "other_records": [{"doi": row.doi, "year": row.year, "venue": row.venue, "first_author": row.first_author, "links": row.links} for row in paper.others],
            }
            for paper in papers
        ],
        evidence=[result[0].evidence(matches=result[1][1]) for result in done.values()],
        limitations=[
            "Relevance is each index's own; the ranking only combines their places.",
            "Abstracts are read only to check that they hold the words of the topic; full texts are not read.",
            "Thank you to arXiv for use of its open access interoperability.",
        ],
    )
