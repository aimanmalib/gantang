"""Quotation or plagiarism, for a case that is described and not shown: were the words copied, do they stand in quotation marks, is the source named?"""
import re
from typing import NamedTuple

NOT = r"(?:no|not|without(?:\s+any)?|missing|lacks?|lacking|omits?|omitted|omitting|never|neither|nor|forgot(?:ten)?|absent)"
MARKS = re.compile(r"\b(?:quotation\s+marks|quote\s+marks|inverted\s+commas|(?:in|inside|within|between)\s+quotes"
                   r"|quotes(?=\s+(?:but|and|or)\b|\s*[.,;?])|block\s?quote|quoted)\b", re.I)
SOURCE = re.compile(r"\b(?:cit(?:es|ed|ing|ation|ations)|footnote[ds]?|attribut\w+|bibliograph\w+|reference\s+list|references?|credits?|credited|acknowledg\w+"
                    r"|nam(?:e|es|ed|ing)\s+(?:the|its|his|her|their|a|any)\s+source)\b", re.I)
COPIED = re.compile(r"\b(?:verbatim|word[- ]for[- ]word|reproduc\w+|cop(?:y|ies|ied)|exact\s+(?:words|wording|sentence)|identical|pastes?|pasted|\d+[- ]word\s+\w+)\b", re.I)
REWORDED = re.compile(r"\b(?:paraphras\w+|rewrit\w+|reword\w+|own\s+words|rephras\w+|summari[sz]\w+)\b", re.I)
ASKS = re.compile(r"\b(?:plagiari\w+|flag\w*|proper(?:ly)?\s+(?:quot\w+|cit\w+)|academic\s+(?:misconduct|integrity))\b", re.I)


class Told(NamedTuple):
    text: str
    verdict: str


def given(form, text):
    """True when the text says the thing is there, False when it says it is missing, None when it says neither or both."""
    said = {not re.search(rf"\b{NOT}\b(?:\s+[\w-]+){{0,3}}\s*$", text[max(0, m.start() - 45):m.start()], re.I)
            and not re.match(r"\s*(?:is|are|was|were)?\s*(?:missing|absent|omitted|left\s+out)\b", text[m.end():], re.I) for m in form.finditer(text)}
    return said.pop() if len(said) == 1 else None


def read(question):
    """The Told of a case in words, or None when a part of it is not said."""
    if not ASKS.search(question):
        return None
    text = re.sub(r"\b(?:proper\s+|correct\s+)?quot(?:ation|ing|e)\s+(?:vs\.?|versus|or|from)\s+plagiari\w+|\bproper(?:ly)?\s+(?:quot|cit)\w+", " ", question, flags=re.I)
    marks, source, reworded = given(MARKS, text), given(SOURCE, text), REWORDED.search(text)
    copied = COPIED.search(text) or marks
    if source is None or bool(copied) == bool(reworded):
        return None
    if reworded:
        if source:
            return Told("No, not plagiarism: the idea is put in other words and its source is cited. The wording and the structure must really differ from the source.",
                        "cited_paraphrase")
        return Told("Yes, flag it: rewording does not make an idea one's own, so a paraphrase without its source is plagiarism. Cite the source.", "plagiarism_likely")
    if marks is None:
        return None
    if marks and source:
        return Told("No, do not flag it: words in quotation marks with a citation of their source are a proper quotation, not plagiarism. "
                    "A similarity checker may still mark the passage; that match can be excluded.", "proper_quotation")
    if source:
        return Told("Yes, flag it: the source is cited, but copied words without quotation marks look like the writer's own. Add quotation marks or put it in other words.",
                    "missing_quotation_marks")
    if marks:
        return Told("Yes, flag it: the words are in quotation marks, but no source is named. Add the citation.", "missing_citation")
    return Told("Yes, this is plagiarism: the words are copied without quotation marks and without a source.", "plagiarism_likely")
