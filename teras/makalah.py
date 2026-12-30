"""Scholarly records from three indexes in one shape, and their merge by DOI and by title."""

import html
import re
import unicodedata
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field, replace

from teras import makalahrekod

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
    authors: list = field(default_factory=list)  # (family name, given names or initials)
    kind: str | None = None   # "journal article", "preprint" and so on, as the index has it
    abstract: str = ""
    cited: dict = field(default_factory=dict)  # index -> how many citations it counts
    notices: list = field(default_factory=list)   # [{"kind": "retraction", "on": date, "doi": of the notice}]
    pmid: str | None = None
    open_access: bool | None = None
    others: list = field(default_factory=list)  # records of the same title that have a DOI of their own

    def families(self):
        return [family for family, _ in self.authors] or ([self.first_author] if self.first_author else [])

    def by(self, name):
        """Whether an author has this family name and, when both give one, the same first initial."""
        asked = title_key(name).split()
        for family, given in self.authors or [(self.first_author or "", "")]:
            words, first = title_key(family).split(), title_key(given)[:1]
            if words and asked[-len(words):] == words and (len(asked) == len(words) or not first or asked[0][0] == first):
                return True
        return False


def clean(text):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text or "")).split()).rstrip(".")


def title_key(title):
    plain = "".join(c for c in unicodedata.normalize("NFKD", title.lower()) if not unicodedata.combining(c))
    return " ".join(re.findall(r"[^\W_]+", plain))


def paper_key(title):
    """The key under which records are one paper: "RETRACTED: ..." is the title that it was before."""
    return title_key(makalahrekod.bare(title))


def venue_key(venue):
    """"Science (New York, N.Y.)" and "The Science" are "science"."""
    return re.sub(r"^the ", "", title_key(re.sub(r"\([^)]*\)", " ", (venue or "").replace("&", " and "))))


def same_venue(venue, name):
    held, asked = venue_key(venue), venue_key(name)
    return bool(held) and (held == asked or (len(asked.split()) > 2 and held.startswith(f"{asked} ")))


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


def notice(row):
    """A correction or retraction that Crossref ties to a paper."""
    day = (row.get("updated", {}).get("date-parts") or [[]])[0]
    return {"kind": (row.get("type") or "").replace("_", " "), "on": "-".join(f"{part:02d}" for part in day) or None, "doi": doi_of(row.get("DOI"))}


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
                authors=[(name, one.get("given") or "") for one in row.get("author") or []
                         if (name := one.get("family") or one.get("name") or "").strip(" .").lower() != "et al"],
                kind={"journal-article": "journal article", "posted-content": "preprint"}.get(row.get("type"), (row.get("type") or "").replace("-", " ") or None),
                abstract=clean(row.get("abstract")),
                cited={"Crossref": row["is-referenced-by-count"]} if "is-referenced-by-count" in row else {},
                notices=[notice(one) for one in row.get("updated-by") or []],
            )
        )
    return papers, int(message.get("total-results", len(papers)))


def europe_pmc(body):
    papers = []
    for row in body.get("resultList", {}).get("result", []):
        title = clean(row.get("title"))
        if not title:
            continue
        listed = [one for one in row.get("authorList", {}).get("author", []) if one.get("lastName")]
        author = listed[0]["lastName"] if listed else (row.get("authorString") or "").split(",")[0].strip() or None
        venue = row.get("journalTitle") or row.get("journalInfo", {}).get("journal", {}).get("title") or row.get("bookOrReportDetails", {}).get("publisher")
        link = f"https://europepmc.org/article/{row.get('source')}/{row.get('id')}"
        papers.append(
            Paper(
                title,
                doi_of(row.get("doi")),
                row.get("pubYear"),
                venue,
                author,
                links=[link],
                authors=[(one["lastName"], one.get("firstName") or one.get("initials") or "") for one in listed],
                kind="preprint" if row.get("source") == "PPR" else "journal article" if row.get("journalInfo") else None,
                abstract=clean(row.get("abstractText")),
                cited={"Europe PMC": row["citedByCount"]} if "citedByCount" in row else {},
                notices=[{"kind": "retraction", "on": None, "doi": None}] if "Retracted Publication" in row.get("pubTypeList", {}).get("pubType", []) else [],
                pmid=row.get("pmid"),
                open_access={"Y": True, "N": False}.get(row.get("isOpenAccess")),
            )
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
        authors = [(name.split()[-1], " ".join(name.split()[:-1])) for one in entry.findall("a:author", ATOM) if (name := one.findtext("a:name", "", ATOM)).strip()]
        papers.append(
            Paper(
                title,
                doi,
                entry.findtext("a:published", "", ATOM)[:4] or None,
                "arXiv",
                authors[0][0] if authors else None,
                links=[link],
                authors=authors,
                kind="preprint",
                abstract=clean(entry.findtext("a:summary", "", ATOM)),
            )
        )
    total = root.findtext("os:totalResults", "0", ATOM)
    return papers, int(total) if total.isdigit() else 0


def one_record(rows):
    """The readings of one DOI by several indexes as one record: the first reading, with what it lacks taken from the others."""
    held = replace(rows[0], links=list(rows[0].links), cited=dict(rows[0].cited))
    for row in rows[1:]:
        held.year, held.venue, held.kind, held.abstract = held.year or row.year, held.venue or row.venue, held.kind or row.kind, held.abstract or row.abstract
        held.doi, held.first_author, held.authors = held.doi or row.doi, held.first_author or row.first_author, held.authors or row.authors
        held.cited |= row.cited
        held.notices, held.pmid = held.notices + row.notices, held.pmid or row.pmid
        held.open_access = row.open_access if held.open_access is None else held.open_access
        held.links += [link for link in row.links if link not in held.links]
    return held


def merged(lists, smoothing, fits=None, retracted_first=False):
    """Reciprocal rank fusion: a paper scores 1 / (smoothing + place) in every index that lists it; same DOI or same title = same paper.

    The records of one title keep their own DOI, venue and year. The one that stands for the paper is the record that fits the question best (`fits`), then the journal
    article, the meeting paper, and anything else (an arXiv paper, a reprint) last, the oldest first; the rest are its `others`.
    Between records that fit alike, a retracted one stands first among its kind, and before every kind when the question is about that (`retracted_first`)."""
    groups, by_doi, by_title = [], {}, {}
    for index, papers in lists.items():
        for place, paper in enumerate(papers, 1):
            group = (by_doi.get(paper.doi) if paper.doi else None) or by_title.get(paper_key(paper.title))
            if group is None:
                group = {"found_in": {}, "records": {}}
                groups.append(group)
            group["found_in"].setdefault(index, place)
            group["records"].setdefault(paper.doi or "", []).append(paper)
            if paper.doi:
                by_doi[paper.doi] = group
            by_title[paper_key(paper.title)] = group
    joined, order = [], {"journal article": 0, "proceedings article": 1}
    for group in groups:
        for paper in group["records"].pop("", []):   # a reading without a DOI belongs to the record of its year, of the same author if there is one
            years = {doi: paper.first_author == rows[0].first_author for doi, rows in group["records"].items() if paper.year == rows[0].year}
            same_year = max(years, key=years.get, default=paper.links[0] if paper.links else "?")
            group["records"].setdefault(same_year, []).append(paper)
        records = [one_record(rows) for rows in group["records"].values()]
        rank = {id(row): order.get(row.kind, 2 if row.kind or arxiv_number(row.doi) else 1) for row in records}
        sound = {id(row): not makalahrekod.retraction(row) for row in records}
        records.sort(key=lambda row: (tuple(-part for part in fits(row)) if fits else (), retracted_first and sound[id(row)], rank[id(row)], sound[id(row)],
                                      row.year or "9999" if rank[id(row)] == 2 else ""))
        joined.append(replace(records[0], found_in=group["found_in"], others=records[1:]))
    return sorted(joined, key=lambda paper: -sum(1 / (smoothing + place) for place in paper.found_in.values()))
