"""Scholarly records from three indexes in one shape, and their merge by DOI and by title."""

import html
import re
import unicodedata
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

ATOM = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom", "os": "http://a9.com/-/spec/opensearch/1.1/"}

ARXIV_DOI = "10.48550/arxiv."
BRACKETS = {")": "(", "]": "[", "}": "{", ">": "<"}


@dataclass
class Paper:
    title: str
    doi: str | None
    year: str | None
    venue: str | None
    first_author: str | None
    found_in: dict = field(default_factory=dict)  # index -> place in its list, from 1
    links: list = field(default_factory=list)


def clean(text):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text or "")).split()).rstrip(".")


def title_key(title):
    plain = "".join(c for c in unicodedata.normalize("NFKD", title.lower()) if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", plain))


def doi_of(text):
    """The first DOI written in the text, without the punctuation of the sentence around it. A closing bracket stays when the DOI opens it."""
    found = re.search(r"(?<![\d.])10\.\d{4,9}/[^\s\"“”]+", text or "")
    if not found:
        return None
    doi = found[0]
    while doi[-1] in ".,;:?!'’*`" or (doi[-1] in BRACKETS and doi.count(doi[-1]) > doi.count(BRACKETS[doi[-1]])):
        doi = doi[:-1]
    return doi.lower()


def arxiv_number(doi):
    """The arXiv number inside a DOI that arXiv gave (10.48550/arXiv.1706.03762), else None."""
    return doi.removeprefix(ARXIV_DOI) if doi and doi.startswith(ARXIV_DOI) else None


def crossref(body, skip_types=()):
    """(papers, total) from a Crossref works reply, or from the reply for one DOI. Supplementary files and reviews (`skip_types`) are not papers."""
    message = body.get("message", {})
    rows = message.get("items", [message] if message.get("DOI") else [])
    papers = []
    for row in rows:
        title = clean((row.get("title") or [""])[0])
        if not title or row.get("type") in skip_types:
            continue
        parts = (row.get("issued", {}).get("date-parts") or [[None]])[0]
        author = (row.get("author") or [{}])[0]
        papers.append(
            Paper(
                title,
                doi_of(row.get("DOI")),
                str(parts[0]) if parts and parts[0] else None,
                clean((row.get("container-title") or [""])[0]) or None,
                author.get("family") or author.get("name"),
                links=[f"https://doi.org/{row['DOI']}"] if row.get("DOI") else [],
            )
        )
    return papers, int(message.get("total-results", len(papers)))


def europe_pmc(body):
    papers = []
    for row in body.get("resultList", {}).get("result", []):
        title = clean(row.get("title"))
        if not title:
            continue
        author = (row.get("authorString") or "").split(",")[0].strip() or None
        link = f"https://europepmc.org/article/{row.get('source')}/{row.get('id')}"
        papers.append(
            Paper(title, doi_of(row.get("doi")), row.get("pubYear"), row.get("journalTitle") or row.get("bookOrReportDetails", {}).get("publisher"), author, links=[link])
        )
    return papers, int(body.get("hitCount", 0))


def arxiv(text):
    root = ET.fromstring(text)
    papers = []
    for entry in root.findall("a:entry", ATOM):
        title = clean(entry.findtext("a:title", "", ATOM))
        link = entry.findtext("a:id", "", ATOM)
        if not title or "arxiv.org/abs" not in link:
            continue
        number = re.sub(r"v\d+$", "", link.rsplit("/abs/", 1)[1])
        doi = doi_of(entry.findtext("arxiv:doi", "", ATOM)) or f"{ARXIV_DOI}{number}".lower()
        author = entry.findtext("a:author/a:name", None, ATOM)
        papers.append(Paper(title, doi, entry.findtext("a:published", "", ATOM)[:4] or None, "arXiv", author.split()[-1] if author else None, links=[link]))
    total = root.findtext("os:totalResults", "0", ATOM)
    return papers, int(total) if total.isdigit() else 0


def merged(lists, smoothing):
    """Reciprocal rank fusion: a paper scores 1 / (smoothing + place) in every index that lists it; same DOI or same title = same paper."""
    joined, by_doi, by_title = [], {}, {}
    for index, papers in lists.items():
        for place, paper in enumerate(papers, 1):
            same = by_doi.get(paper.doi) if paper.doi else None
            same = same or by_title.get(title_key(paper.title))
            if same is None:
                same = Paper(paper.title, paper.doi, paper.year, paper.venue, paper.first_author)
                joined.append(same)
            if same.doi is None or (same.doi.startswith("10.48550/") and paper.doi and not paper.doi.startswith("10.48550/")):
                same.doi = paper.doi or same.doi  # a journal DOI is kept over the arXiv one
            same.year, same.venue = same.year or paper.year, same.venue if same.venue and same.venue != "arXiv" else paper.venue or same.venue
            same.found_in.setdefault(index, place)
            same.links += [link for link in paper.links if link not in same.links]
            if same.doi:
                by_doi[same.doi] = same
            by_title[title_key(same.title)] = same
    return sorted(joined, key=lambda paper: -sum(1 / (smoothing + place) for place in paper.found_in.values()))
