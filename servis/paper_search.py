"""Scholarly paper search over Crossref, Europe PMC and arXiv, merged by DOI and ranked by how high each index places a paper."""

import asyncio
import re
from urllib.parse import quote

from teras import makalah
from teras.balasan import missing, reply
from teras.klien import SourceDown

VERSION = "1.0.2"
METHOD = (
    "The query is sent to Crossref (bibliographic search), Europe PMC and arXiv (every word required); a DOI is looked up directly in Crossref and "
    "Europe PMC, and in arXiv when arXiv gave it. Records with the same DOI, or the same title once case and punctuation are set aside, are one paper; "
    "a journal DOI is kept over an arXiv one. Papers are ranked by reciprocal rank fusion: each index that lists a paper adds 1 / (60 + its place). "
    "total_matches is the largest of the three indexes' own counts, since their sets overlap."
)
WHY_DISTINCT = "Searches three open indexes at once, removes duplicates by DOI and title, and shows which index found each paper and at what place."
EXAMPLE = "Find papers on CRISPR gene editing in sickle cell disease"
TITLE = re.compile(r"[\"“]([^\"”]*\w+(?:\s+[^\"”\s]+){2,})[\"”]")  # a title in quotation marks is the query
SINCE = re.compile(r",?\s*\b(?:that (?:were|are) )?(?:published |from |written )?(?:since|after) (\d{4})\b", re.I)
ASIDE = re.compile(r"(?:,?\s*\b(?:and|or)|[,;?])\s+(?:in\s+|on\s+|by\s+)?(?:what|which|when|where|who|how many)\b[^,;?]*\??$"
                   , re.I)  # "..., and in what year?" is no part of a title
AUTHORS = re.compile(r"^\s*who (?:wrote|authored|(?:is|are|was|were) the authors? of)\s+(?=(?:\S+\s+){2})", re.I)  # what follows is a title, with or without quotation marks
INDEXES = {"crossref": "Crossref", "europepmc": "Europe PMC", "arxiv": "arXiv"}


def query_of(ask, rule):
    text = ask.get("query") or ask.question
    if title := TITLE.search(text):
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
    title = not ask.get("query") and bool(TITLE.search(ask.question) or AUTHORS.search(ask.question))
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
    papers = papers[: rule["shown"]]
    brief = brief_of(papers, rule["brief_chars"])
    listing = " ".join(
        f"{place}. {paper.title}{' (' + ', '.join(about) + ')' if (about := list(filter(None, [paper.first_author, paper.venue, paper.year]))) else ''}"
        f"{'; doi:' + paper.doi if paper.doi else ''}."
        for place, paper in enumerate(papers, 1)
    )
    names = [INDEXES[index] for index in done]
    read_from = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    count = f"{len(papers)} paper{'s' if len(papers) > 1 else ''}"
    written = (
        f'{count} on "{text}" from {read_from} (up to {total:,} matches in the largest index). {listing}' if papers else f'No paper on "{text}" was found in {read_from}.'
    )
    if down:
        written += f" Not read, because it did not answer: {', '.join(down)}."
    return reply(
        written,
        verdict="found" if papers else "none_found",
        method=METHOD,
        confidence="partial" if down else "agreed" if any(len(paper.found_in) > 1 for paper in papers) else "single",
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
