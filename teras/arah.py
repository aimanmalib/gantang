"""Yes and no in the direction of the question.

A service opens with yes or no for the question it is made for ("did the checks pass?"). "Is the patch broken?" asks the opposite, and the same
opening word would then say the reverse of the finding. The words that turn a question round are listed per service (`asks_opposite` in
config/servis.yaml); with one of them in the question sentence the opening word is dropped and the finding stands alone.
"""
import re
from functools import cache

from teras.soalan import sentences

LEAD = re.compile(r"(?:Yes|No)(?:[,.:] )(?=\S)")
OVER = re.compile(r"(?<!\bno )(?<!\bnot )\b(above|over|exceed\w*|(?:greater|higher|more|worse) than|below|under|(?:less|lower|better) than)\s+(\d+(?:\.\d+)?)", re.I)


STARTS = re.compile(r"\W*(?:is|are|was|were|does|do|did|has|have|can|could|will|would|should|\w+n['’]t)\b", re.I)


@cache
def turning(words):
    return re.compile(r"(?<![\w-])(?:" + "|".join(words) + r")(?![\w-]|\.\w)", re.I)


def asked(question):
    """The sentences that ask something, empty when none does."""
    return " ".join(question[a:b] for a, b in sentences(question) if question[a:b].rstrip().endswith("?"))


def plain_lead(answer):
    rest = answer[LEAD.match(answer).end():] if LEAD.match(answer) else answer
    return rest if "." in rest.split()[0].rstrip(".") else rest[0].upper() + rest[1:]  # a domain name keeps its small letter


def led(question, text):
    """`text` without its yes or no when the question is a what, which or how question ("What is the reputation of ...")."""
    return plain_lead(text) if re.match(r"\W*(?:what|which|how|who|when|where|show|give|tell)\b", asked(question) or question, re.I) else text


def facing(body, question, words):
    """The reply with its opening yes or no dropped when the question asks the opposite."""
    first = body.get("answer") or ""
    put = asked(question) or (question if STARTS.match(question) else "")   # "is this link safe" is often typed without its question mark
    if not words or not LEAD.match(first) or not turning(tuple(words)).search(put):
        return body
    return {key: plain_lead(value) if isinstance(value, str) and value == first else value for key, value in body.items()}


def only_first(checked, others):
    """What to say, first in the limits, when a question names more subjects than the one that was checked."""
    return [f"Only {checked} was checked. Ask separately about {', '.join(others[:5])}."] if others else []


def compared(question, value):
    """'Yes' or 'No' for "is it above 1.4?", None when the question has no such comparison."""
    m = OVER.search(question)
    if not m or value is None:
        return None
    more = re.match(r"above|over|exceed|greater|higher|more|worse", m[1], re.I)
    return "Yes" if (float(value) > float(m[2]) if more else float(value) < float(m[2])) else "No"
