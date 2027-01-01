"""A citation with a DOI: is there such a work, with this title and this author? The registration agency's own record decides."""
import re
from difflib import SequenceMatcher
from urllib.parse import quote

from teras import makalah

CITED = re.compile(r"\b(?:citation|reference|paper|article|publication|cited?|bibliograph\w+|DOI)\b", re.I)
TITLE = re.compile(r"[\"“‘'](?P<title>[^\"”“]{8,300}?)[\"”’'](?=\s*[,.;]|\s+(?:DOI|by|in|doi)|\s*$)")
SAME, NEAR = 0.9, 0.6   # share of the title's letters in common


def read(question):
    """(DOI, title or None, words that stand before the title) of a question about one citation, or None."""
    doi = makalah.doi_of(question)
    if not doi or not CITED.search(question):
        return None
    m = TITLE.search(question)
    return doi, m["title"].strip(" ,.") if m else None, question[:m.start()] if m else ""


async def record(client, doi):
    """(the paper or None, reading)."""
    held = await client.fetch("crossref", path="/" + quote(doi, safe="/:;()"), empty=404)
    rows, _ = makalah.crossref(held.json() if held.body.startswith(b"{") else {})
    return rows[0] if rows else None, held


def published_in(question, doi, paper):
    """The journal of the work when the question names it ("published Science paper"), or None."""
    rest = question.replace(doi, " ")
    return paper.venue if paper.venue and re.search(rf"(?<![\w-]){re.escape(paper.venue)}(?![\w-])", rest, 0 if " " not in paper.venue else re.I) else None


def told(doi, title, before, paper, question=""):
    """(genuine or None, sentence)."""
    if paper is None:
        return None, (f"Not confirmed: Crossref holds no work with the DOI {doi}. It may be invented, or registered with another agency (DataCite); open "
            f"https://doi.org/{doi} before you use it.")
    who = f"{paper.first_author} and others" if len(paper.authors) > 1 else paper.first_author
    where = ", ".join(part for part in (paper.venue, paper.year) if part)
    is_ = f"“{paper.title}”{f' by {who}' if who else ''}{f' ({where})' if where else ''}"
    if not title and (journal := published_in(question, doi, paper)):
        return True, f"Yes, likely authentic: the DOI {doi} is registered at Crossref for {is_}, and the question names the same journal, {journal}."
    if not title:
        return None, f"The DOI {doi} exists: it belongs to {is_}. The question gives no title to compare with it."
    likeness = SequenceMatcher(None, makalah.title_key(title), makalah.title_key(paper.title), autojunk=False).ratio()
    names = [family for family in paper.families() if len(family) > 2]
    named = any(re.search(rf"(?<!\w){re.escape(name)}(?!\w)", before, re.I) for name in names)
    shown = bool(re.search(r"[A-Z][a-z]+", re.sub(r"\b(?:Is|Does|Check|Verify|Are|This|The|Citation|Reference|Genuine|Real|Please)\b", " ", before)))
    if likeness < NEAR:
        return False, f"No, the citation is wrong: the DOI {doi} belongs to another work, {is_}."
    if shown and names and not named:
        return False, f"No, not as written: the title fits the DOI {doi}, but its author is {who}, who is not named in the citation. The work is {is_}."
    if likeness < SAME:
        return None, f"Partly: the DOI {doi} exists and its title is close but not the same: {is_}."
    return True, f"Yes, the citation is genuine: Crossref registers the DOI {doi} for {is_}, the same title{' and author' if named else ''}."
