"""Scholarly paper search over Crossref, Europe PMC and arXiv, merged by DOI and ranked by how high each index places a paper."""

import asyncio
import re
from urllib.parse import quote

from teras import makalah
from teras.balasan import missing, reply
from teras.klien import SourceDown

VERSION = "1.0.3"
METHOD = (
    "The query is sent to Crossref (bibliographic search), Europe PMC and arXiv (every word required); a DOI is looked up directly in Crossref and "
    "Europe PMC, and in arXiv when arXiv gave it. Records with the same DOI, or the same title once case and punctuation are set aside, are one paper; "
    "a journal DOI is kept over an arXiv one. Papers are ranked by reciprocal rank fusion: each index that lists a paper adds 1 / (60 + its place). "
    "total_matches is the largest of the three indexes' own counts, since their sets overlap."
)
WHY_DISTINCT = "Searches three open indexes at once, removes duplicates by DOI and title, and shows which index found each paper and at what place."
EXAMPLE = "Find papers on CRISPR gene editing in sickle cell disease"
TITLE = re.compile(r"[\"“]([^\"”]*\w+(?:\s+[^\"”\s]+){2,})[\"”]")  # a title in quotation marks is the query
SINGLE = re.compile(r"(?<!\w)['‘]((?:[^'‘’]|['’](?=\w)){15,300})['’](?!\w)")
CLAIMED = re.compile(r"\b(?:titled|entitled|called|named|title|paper|article|study|preprint)\s*:?\s*[\"“'‘]|\bexists?\b", re.I)   # quoted words said to be a title
ASKED_IF = re.compile(r"\W*(?:is|are|was|does|do|did|has|have)\b", re.I)
SINCE = re.compile(r",?\s*\b(?:that (?:were|are) )?(?:published |from |written )?(?:since|after) (\d{4})\b", re.I)
ASIDE = re.compile(r"(?:,?\s*\b(?:and|or)|[,;?])\s+(?:in\s+|on\s+|by\s+)?(?:what|which|when|where|who|how many)\b[^,;?]*\??$"
                   , re.I)  # "..., and in what year?" is no part of a title
AUTHORS = re.compile(r"^\s*who (?:wrote|authored|(?:is|are|was|were) the authors? of)\s+(?=(?:\S+\s+){2})", re.I)  # what follows is a title, with or without quotation marks
INDEXES = {"crossref": "Crossref", "europepmc": "Europe PMC", "arxiv": "arXiv"}


def title_in(text):
    """A title in quotation marks, double ones or, for at least four words, single ones."""
    return TITLE.search(text) or next((found for found in SINGLE.finditer(text) if len(found[1].split()) > 3), None)


def share(title, words):
    """How many of the telling words of the query a title holds, 0 to 1; endings do not count ("microplastic", "microplastics")."""
    held = makalah.title_key(title).split()
    return sum(any(have.startswith(word[: max(4, len(word) - 3)]) for have in held) for word in words) / len(words) if words else 1.0


def titled(papers, asked):
    """The papers with the title asked for; when there is none, those that differ from it by a subtitle only."""
    ours = makalah.title_key(asked)
    keys = [(makalah.title_key(paper.title), paper) for paper in papers]
    pairs = [(*sorted((ours, theirs), key=len), paper) for theirs, paper in keys]
    return [paper for theirs, paper in keys if theirs == ours] or [paper for short, long, paper in pairs if len(short.split()) > 3 and long.startswith(f"{short} ")]


def listed(papers, start=1):
    return " ".join(
        f"{place}. {paper.title}{' (' + ', '.join(about) + ')' if (about := list(filter(None, [paper.first_author, paper.venue, paper.year]))) else ''}"
        f"{'; doi:' + paper.doi if paper.doi else ''}."
        for place, paper in enumerate(papers, start)
    )


def query_of(ask, rule):
    text = ask.get("query") or ask.question
    if title := title_in(text):
        return title[1].strip(" ?.!")
    text = SINCE.sub("", text)
    text = ASIDE.sub("", text) if not ask.get("query") else text
    for lead in rule["lead_words"]:
        text = re.sub(rf"^\s*{lead}\b[\s:,-]*", "", text, flags=re.I)
    return text.strip(" ?.!\"'")


def arxiv_query(text, most):
    words = [word for word in re.findall(r"[\w-]+", text.lower()) if len(word) > 2][:most]
    return " AND ".join(f"all:{word}" for word in words)


async def read(client, index, text, rule):
    """(reading, (papers, total)) of one index; None for arXiv when the query is a DOI that arXiv did not give: it cannot search for one."""
    size, doi = rule["per_index"], makalah.doi_of(text)
    if index == "crossref":
        if doi:
            held = await client.fetch("crossref", path="/" + quote(doi, safe="/:;()"), empty=404)
        else:
            held = await client.fetch("crossref", params={"query.bibliographic": text, "rows": size, "select": "DOI,title,issued,container-title,author,type"})
        return held, makalah.crossref(held.json() if held.body.startswith(b"{") else {}, rule["skip_types"])
    if index == "europepmc":
        held = await client.fetch("europepmc", params={"query": f'DOI:"{doi}"' if doi else text, "format": "json", "pageSize": size, "resultType": "lite"})
        return held, makalah.europe_pmc(held.json())
    number = makalah.arxiv_number(doi)
    if doi and not number:
        return None
    asked = {"id_list": number} if number else {"search_query": arxiv_query(text, rule["arxiv_words"])}
    if not number and rule.get("title"):
        asked = {"search_query": f'ti:"{" ".join(re.findall(r"[\w-]+", text))}"'}
    held = await client.fetch("arxiv", params=asked | {"max_results": size})
    try:
        return held, makalah.arxiv(held.body.decode("utf-8", "replace"))
    except makalah.ET.ParseError:
        raise SourceDown("arXiv returned something that is not Atom") from None


def brief_of(papers, most):
    if not papers:
        return "No matching papers found."
    lead = f"{len(papers)} paper{'s' if len(papers) > 1 else ''}; top: "
    title = papers[0].title
    room = most - len(lead) - 1
    return lead + (title if len(title) <= room else title[: room - 3].rstrip() + "...") + "."


async def answer(ask, client):
    rule = ask.options
    text = query_of(ask, rule)
    title = not ask.get("query") and bool(title_in(ask.question) or AUTHORS.search(ask.question))
    rule = rule | {"title": title}
    if not makalah.doi_of(text) and not [word for word in re.findall(r"[^\W\d_]{3,}", text.lower()) if word not in rule["request_words"]]:
        return missing(["the topic to search for"], EXAMPLE, METHOD)
    results = await asyncio.gather(*(read(client, index, text, rule) for index in INDEXES), return_exceptions=True)
    done = {index: result for index, result in zip(INDEXES, results, strict=True) if result is not None and not isinstance(result, BaseException)}
    for result in results:
        if isinstance(result, BaseException) and not isinstance(result, SourceDown | ValueError | KeyError):
            raise result
    if not done:
        raise SourceDown("none of Crossref, Europe PMC and arXiv answered")
    down = [INDEXES[index] for index, result in zip(INDEXES, results, strict=True) if isinstance(result, BaseException)]
    papers = makalah.merged({index: result[1][0] for index, result in done.items()}, rule["fusion_smoothing"])
    if since := SINCE.search(ask.question):
        papers = [paper for paper in papers if paper.year and int(paper.year) >= int(since[1])]
    total = max(result[1][1] for result in done.values())
    if title:  # the paper of that name comes first
        papers.sort(key=lambda paper: makalah.title_key(paper.title) != makalah.title_key(text))
    claimed = title and bool(title_in(ask.question)) and bool(CLAIMED.search(ask.question))
    telling = [word for word in makalah.title_key(text).split() if len(word) > 3 and word not in rule["request_words"] and not word.isdigit()]
    places = list(enumerate(papers[: rule["shown"]], 1))
    if claimed:
        same = titled(papers, text)
        on, off = [row for row in places if row[1] in same], [row for row in places if row[1] not in same]
    elif title or makalah.doi_of(text):
        on, off = places, []
    else:   # a paper whose title lacks a good part of the query is not passed off as an answer; when that is all of them, only a far miss is said
        off = [row for row in places if share(row[1].title, telling) < rule["on_topic"]]
        off = off if len(off) < len(places) or all(share(paper.title, telling) < 0.5 for _, paper in places) else []
        on = [row for row in places if row not in off]
    on, off = [paper for _, paper in on], [paper for _, paper in off]
    papers = on if claimed else [paper for _, paper in places]
    brief = brief_of(on, rule["brief_chars"])
    names = [INDEXES[index] for index in done]
    read_from = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    count = f"{len(on)} paper{'s' if len(on) > 1 else ''}"
    yes, no = ("Yes. ", "" if down else "No. ") if ASKED_IF.match(ask.question) and claimed else ("", "")
    if claimed:
        written = f'{yes}{count} titled "{text}" in {read_from}. {listed(on)}' if on else f'{no}No paper titled "{text}" was found in {read_from}.'
    elif on:
        written = f'{count} on "{text}" from {read_from} (up to {total:,} matches in the largest index). {listed(on)}'
    else:
        written = f'No paper on "{text}" was found in {read_from}.'
    if off:
        written += f" {'Other works, with other titles' if claimed else 'Further off, without all words of the query in the title'}: {listed(off, len(on) + 1)}"
    if down:
        written += f" Not read, because it did not answer: {', '.join(down)}."
    return reply(
        written,
        verdict="found" if on else "nearest_only" if papers else "none_found",
        method=METHOD,
        confidence="partial" if down or (off and not on and not claimed) else "agreed" if any(len(paper.found_in) > 1 for paper in papers) else "single",
        fields={"answer": written, "paper_titles": [paper.title for paper in papers], "dois": [paper.doi for paper in papers], "total_matches": total, "brief": brief},
        query=text,
        papers=[
            {
                "title": paper.title,
                "doi": paper.doi,
                "year": paper.year,
                "venue": paper.venue,
                "first_author": paper.first_author,
                "found_in": {INDEXES[index]: place for index, place in paper.found_in.items()},
                "links": paper.links,
            }
            for paper in papers
        ],
        evidence=[result[0].evidence(matches=result[1][1]) for result in done.values()],
        limitations=[
            "Relevance is each index's own; the ranking only combines their places.",
            "Abstracts and full texts are not read or repeated.",
            "Thank you to arXiv for use of its open access interoperability.",
        ],
    )
