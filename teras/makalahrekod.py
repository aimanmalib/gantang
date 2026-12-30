"""What the records say of one named paper beside its title: whether it was retracted, and the bibliographic fields a question lists."""
import re

SPOKEN_TOPIC = re.compile(r"\b(?:papers|articles|studies|publications|literature|research|preprints)\b[^\"“]{0,80}"
                          r"\b(?:on|about|regarding|concerning|for|into)\s*:?\s*[\"“]", re.I)
RETRACTION = re.compile(r"\bretract(?:ed|ions?)\b|\b(?:bibliographic|publication) status\b|\breliab(?:le|ility)\b|\bwithdrawn\b", re.I)
COUNTS = re.compile(r"\bcitation counts?\b|\bcitations?\b|\bcited\b", re.I)
FIELDS = {"journal": r"\bjournals?\b|\bvenues?\b", "year": r"\b(?:publication )?years?\b|\bpublication date\b", "PMID": r"\bPMID\b|\bPubMed id\b",
          "open": r"\bopen[- ]access\b",
          "cited": r"\bcitation counts?\b|\bnumber of citations\b|\btimes cited\b", "authors": r"\bauthors?\b", "title": r"\btitle\b", "doi": r"\bDOI\b"}
MARKED = re.compile(r"^\W*(?:(?i:retracted)|WITHDRAWN)\b(?:\s+(?i:article|paper|chapter))?\s*[:\])]")


def bare(title):
    """A title without the mark of a retraction that a publisher puts before it."""
    return MARKED.sub("", title).strip() or title


def asked(question):
    """Whether a question is about a retraction; the words of a quoted title do not count."""
    return bool(RETRACTION.search(re.sub(r"[\"“][^\"”]*[\"”]", " ", question)))


def by(paper):
    return ", ".join(filter(None, [paper.first_author, paper.venue, paper.year]))


def retraction(paper):
    """The retraction notice of a paper as {"on", "doi"}, or None. A title that opens with "RETRACTED:" is one without date."""
    found = [notice for notice in paper.notices if notice["kind"] in ("retraction", "withdrawal", "removal")]
    return max(found, key=lambda notice: bool(notice["on"]), default=None) or ({"on": None, "doi": None} if MARKED.match(paper.title) else None)


def status(paper, question, indexes):
    """The sentence about its standing: always when it was retracted; otherwise only when the question asks. "" when there is nothing to say."""
    yes_no = re.search(r"(?:^|[.!:]\s+)(?:is|was|has|have)\b[^?]{0,400}\b(?:retracted|withdrawn)\b", question, re.I)
    title = bare(paper.title)
    if notice := retraction(paper):
        told = f" was retracted on {notice['on']}" if notice["on"] else " has been retracted"
        told += f" (notice: doi:{notice['doi']})" if notice["doi"] else ""
        return f"{'Yes: ' if yes_no else ''}\"{title}\" ({by(paper)}){told}, so it is not reliable evidence and should not be cited as such."
    if not RETRACTION.search(question) or not indexes:
        return ""
    other = [notice["kind"].replace("_", " ") for notice in paper.notices]
    more = f" An {' and an '.join(dict.fromkeys(other))} is recorded." if other else ""
    return f"{'No: n' if yes_no else 'N'}o retraction of \"{title}\" ({by(paper)}) is recorded in {' or '.join(indexes)}.{more}"


def fields(paper, question):
    """The fields that a question lists for one paper ("title, journal, year, PMID, open-access flag and citation count"), or "" when it names fewer than three."""
    asked = [name for name, words in FIELDS.items() if re.search(words, question, re.I)]
    if len(asked) < 3:
        return ""
    counts = ", ".join(f"{number:,} ({index})" for index, number in sorted(paper.cited.items(), reverse=True))
    known = {"journal": ("journal", paper.venue), "year": ("publication year", paper.year), "PMID": ("PMID", paper.pmid), "authors": ("first author", paper.first_author),
             "open": ("open access", {True: "yes", False: "no"}.get(paper.open_access)), "cited": ("citation count", counts), "doi": ("DOI", paper.doi)}
    told = "; ".join(f"{label}: {value or 'not given by the records'}" for name, (label, value) in known.items() if name in asked)
    return f"\"{paper.title}\"; {told}."


def others(paper, most=3):
    """The sentence about the other records of the same title, each with its retraction, or ""."""
    if not paper.others:
        return ""
    rows = []
    for row in paper.others[:most]:
        notice = retraction(row)
        gone = f", retracted{' on ' + notice['on'] if notice['on'] else ''}" if notice else ""
        rows.append(f"{row.kind or 'record'}{f' ({by(row)})' if by(row) else ''}{', doi:' + row.doi if row.doi else ''}{gone}")
    more = f"; and {len(paper.others) - most} more" if len(paper.others) > most else ""
    return f" Other records of the same title, with a DOI of their own: {'; '.join(rows)}{more}."


def told(paper, question, indexes, now):
    """The opening about the standing and the listed fields of one named paper, or ""."""
    said = " ".join(filter(None, [status(paper, question, indexes), fields(paper, question)]))
    return f"{said} Counts and notices as read on {now:%-d %B %Y}." if said else ""


def row(paper):
    return {"retracted": bool(retraction(paper)), "pmid": paper.pmid, "open_access": paper.open_access, "cited_by": paper.cited}


def beside(paper, question):
    """What a list of papers says behind each one: a retraction always, the citations when the question asks for them."""
    told = " [RETRACTED]" if retraction(paper) and not MARKED.match(paper.title) else ""
    if COUNTS.search(question) and paper.cited:
        index, number = max(paper.cited.items(), key=lambda row: row[1])
        told += f", cited {number:,} times ({index})"
    return told
