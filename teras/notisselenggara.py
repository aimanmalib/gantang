"""Planned maintenance counts as downtime unless the notice given was long enough: "exempt when tenants hear of it two days before".
The question is written again with each maintenance either as an outage or not at all, and the usual arithmetic does the rest."""
import re
from dataclasses import replace
from decimal import Decimal
from typing import NamedTuple

from teras.soalan import WORDS, sentences

COUNT = rf"(\d{{1,4}}(?:\.\d+)?|{'|'.join(word for word, value in WORDS.items() if value)})"
SPAN = rf"{COUNT}[\s-]*(business\s+days?|days?|hours?|h|weeks?)\b"
UPKEEP = r"(?:maintenance|planned\s+work|scheduled\s+work|planned\s+downtime|scheduled\s+downtime)"
OUT = re.compile(r"\b(?:left\s+out|exclud\w+|exempt\w*|(?:not|n['’]t|never)\s+(?:be\s+)?count\w*|ignored|disregarded)\b", re.I)
COUNTS = re.compile(r"(?<!not )(?<!n't )\bcounts?\b", re.I)
IF = re.compile(r"\b(?:only\s+(?:if|when)|if|when|provided|as\s+long\s+as|where)\b", re.I)
UNLESS = re.compile(r"\bunless\b", re.I)
TOLD = r"(?:announc\w+|notif\w+|notice|told|informed|warned|communicated|published|advised)"
EARLY = r"(?:ahead|in\s+advance|before(?:hand)?|earlier|prior|notice|of\s+notice|advance)"
LENGTH = r"(?<![\w.,])(\d{1,4}(?:\.\d+)?)[\s-]*(minutes?|mins?|hours?|hrs?|h)\b"
LATE = re.compile(r"\b(?:no|without(?:\s+any)?)\s+(?:advance\s+|prior\s+)?(?:notice|announcement|warning)\b|\bunannounced\b"
                  rf"|\b(?:nobody|no\s*-?one|no\s+customers?|not|never)\s+(?:(?:was|were|been|being)\s+)?{TOLD}\b", re.I)
EVENT = re.compile(rf"{LENGTH}(?:\s+(?:long|of))?\s+(?:(?:planned|scheduled|routine|a|the)\s+){{0,2}}{UPKEEP}\b"
                   rf"(?P<told>(?:(?!{LENGTH})[^.;?])*(?:{SPAN}(?:(?!{LENGTH})[^.;?])*)?)", re.I)
HOURS = {"h": 1, "d": 24, "w": 168, "b": 24}


def hours(m):
    figure = WORDS.get(m[1].lower()) or m[1]
    return Decimal(str(figure)) * HOURS[m[2][0].lower()]


class Noticed(NamedTuple):
    text: str
    why: str

    async def through(self, answer, ask, client):
        """The usual reply for the text written again, with the reason why the maintenance counts or not."""
        body = await answer(replace(ask, question=self.text), client)
        return body | {"answer": f"{body['answer']} {self.why}", "maintenance": self.why} if body.get("value") is not None else body


def rule_in(text):
    """(start, end, match of the notice that is needed) of the one sentence that sets the condition, or None."""
    found = []
    for a, b in sentences(text):
        part = text[a:b]
        need = re.search(rf"{SPAN}(?=[^.;?]{{0,30}}\b{EARLY}\b)|\b(?:notice\s+of|at\s+least)\s+{SPAN}", part, re.I)
        kept = OUT.search(part) and IF.search(part) and not UNLESS.search(part) or COUNTS.search(part) and UNLESS.search(part) and not OUT.search(part)
        if need and kept and re.search(UPKEEP, part, re.I) and re.search(rf"\b(?:{TOLD}|{EARLY})\b", part, re.I) and not re.search(rf"{LENGTH}\s+of\b", part, re.I):
            found.append((a, b, re.search(SPAN, need[0], re.I)))
    return found[0] if len(found) == 1 else None


def read(question):
    """The Noticed of a question that gives the rule and, for every maintenance, how early it was announced; else None."""
    if not re.search(UPKEEP, question, re.I) or not (rule := rule_in(question)):
        return None
    a, b, need = rule
    rest, why, wrong = f"{question[:a]} {question[b:]}", [], []

    def judged(m):
        early = [span for span in re.finditer(SPAN, m["told"], re.I) if re.match(rf"[^.;?,]{{0,25}}\b{EARLY}\b", m["told"][span.end():], re.I)
                 or re.search(r"\bnotice\s+of\s+$", m["told"][:span.start()], re.I)]
        if len(early) != 1 and not LATE.search(m["told"]) or len(early) > 1:
            wrong.append(m[0])
            return m[0]
        given, size = hours(early[0]) if early else Decimal(0), f"{m[1]} {m[2]}"
        said = f"{early[0][0]} of notice" if early else "no notice"
        left = m["told"][early[0].end():] if early else ""
        left = re.sub(rf"^[^.;?,]{{0,25}}?\b{EARLY}\b", "", left, flags=re.I)
        fine = given >= hours(need)
        why.append(f"The {size} of maintenance {'are left out' if fine else 'count as downtime'}: {said} {'meets' if fine else 'is less than'} the {need[0]} required.")
        return left if fine else f"{size} of outage{left}"
    text = EVENT.sub(judged, rest)
    return Noticed(text, " ".join(why)) if why and not wrong and not re.search(UPKEEP, text, re.I) else None
