"""Transfers listed without their amounts, which the question gives once for all: "P -> Q at 09:05, Q -> R at 09:07, both 350 TOKEN each"."""
import re

CUT = re.compile(r"(?<![\w-])([A-Z][\w-]{0,20})\s*=\s*0x[0-9a-fA-F]{2,40}(?:\s*(?:\.{2,}|…)\s*[0-9a-fA-F]{0,40})?")   # "A=0xaaaa...aaaa": the letter is the name
NAME = r"[A-Z][\w-]{0,20}|0x[0-9a-fA-F]{4,40}"
ARROW = re.compile(rf"(?<![\w-])({NAME})\s*(?:->|→|=>)\s*({NAME})(?![\w-])")
EACH = re.compile(r"\b(?:each|all|every\s+(?:one|leg|transfer|trade))\b(?:\s+(?:of|for|was|is|being|were|at|transfer(?:red|ring)?|moving))*\s+(?:exactly\s+|for\s+"
                  r"|precisely\s+)?"
                  r"[$€£]?(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*(?:[A-Z][A-Za-z]{1,10}|tokens?|coins?|units?)\b")


def written(question):
    """The transfers as sentences with their amount, or None when an arrow has an amount of its own or the common amount is missing."""
    text = CUT.sub(r"\1", question)
    arrows, common = list(ARROW.finditer(text)), {m[1] for m in EACH.finditer(text)}
    if len(arrows) < 2 or len(common) != 1 or any(re.match(r"\s*[:,=]?\s*(?:for\s+)?[$€£]?\d(?![\d]*:)", text[m.end():]) for m in arrows):
        return None
    size = common.pop()
    return " ".join(f"{m[1]} sold {size} to {m[2]}." for m in arrows)
