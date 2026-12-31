"""A period given in hours ("744 December hours", "a 720-hour month") and downtime in hours: written again as a period in days for the usual arithmetic."""
import re
from dataclasses import replace
from decimal import Decimal
from typing import NamedTuple

MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
SIZE = r"(?<![\w.,-])(?P<{0}>\d{{3}}|\d,?\d{{3}})"
WHOLE = re.compile(rf"{SIZE.format('a')}\s+(?:{MONTHS})\s+hours\b|{SIZE.format('b')}[- ]hours?\s+(?:month|period|quarter|year|window|week|cycle)\b"
                   rf"|{SIZE.format('c')}\s+hours\s+(?:in|of|over|during)\s+(?:the|that|a|this)\s+(?:\w+\s+)?(?:month|period|quarter|year|window|week)\b"
                   rf"|\b(?:during|over|out\s+of|in\s+a\s+total\s+of|across)\s+(?:the\s+)?{SIZE.format('d')}\s+(?:\w+\s+)?hours\b", re.I)
DOWN = re.compile(r"\b(?:below|under|lost|down\w*|outages?|unavailable|offline|no\s+power|without\s+power|dark|failed|fault\w*|missed|stopped|interrupt\w+"
                  r"|not\s+(?:available|running))\b", re.I)
SPAN = re.compile(r"(?<![\w.,-])(\d{1,3}(?:\.\d+)?)\s*(?:(?:separate|other|further|more|full|additional)\s+)?(hours?|hrs?|h|minutes?|mins?)\b", re.I)
APART = re.compile(r"\b(?:separate\w*|distinct|different\s+hours|(?:not|n['’]t|no|never)\s+overlap\w*|in\s+addition|further|additional|another"
                   r"|on\s+top)\b", re.I)
TOGETHER = re.compile(r"(?<!not )(?<!n't )(?<!n’t )(?<!no )\b(?:overlap\w*|of\s+which|of\s+those|same\s+hours?|includ\w+|excus\w+|exclud\w+"
                      r"|exempt\w*|planned|scheduled|maintenance|between|each|per)\b", re.I)


class Hours(NamedTuple):
    text: str
    period: Decimal
    down: Decimal

    async def through(self, answer, ask, client):
        """The usual reply for the text written again, with the hours in the words of the question instead of minutes."""
        body = await answer(replace(ask, question=self.text, params={name: value for name, value in ask.params.items() if name != "period"}), client)
        return body | {"answer": re.sub(r"[\d,.]+ minutes down out of [\d,.]+", f"{self.down.normalize():f} hours down out of {self.period:f}", body["answer"])}


def read(question):
    """The Hours, or None when the period is no whole number of days or a figure is left without a place."""
    held = list(WHOLE.finditer(question))
    if len(held) != 1:
        return None
    size = Decimal(next(part for part in held[0].groups() if part).replace(",", ""))
    if size % 24 or not 168 <= size <= 8784:
        return None
    rest = question[:held[0].start()] + " . " + question[held[0].end():]
    down, spans = Decimal(0), list(SPAN.finditer(rest))
    for at, m in enumerate(spans):
        end = spans[at + 1].start() if at + 1 < len(spans) else len(rest)
        if not DOWN.search(re.split(r"[.;?]", rest[m.end():end])[0]) and not DOWN.search(re.split(r"[.;?,]", rest[(spans[at - 1].end() if at else 0):m.start()])[-1]):
            return None
        down += Decimal(m[1]) / (1 if m[2][0].lower() == "h" else 60)
    left = SPAN.sub(" ", rest)
    if not spans or down > size or TOGETHER.search(left) or len(spans) > 1 and not APART.search(rest):
        return None
    targets = re.findall(r"(?<![\w.,])(\d{2,3}(?:\.\d+)?)\s*(?:%|percent\b)", left)
    if len(targets) != 1 or re.search(r"\d", re.sub(rf"(?<![\w.,]){re.escape(targets[0])}\s*(?:%|percent\b)|\b(?:19|20)\d\d\b", " ", left)):
        return None
    minutes = (down * 60).normalize()
    return Hours(f"Downtime was {minutes:f} minutes in a {size / 24:f}-day period. The SLA target is {targets[0]}%. Was the SLA met?", size, down)
