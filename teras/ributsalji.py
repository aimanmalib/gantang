"""Winter figures and listed warnings that a question states: "Winter storm warning, 30 cm of snow, visibility 500 m". They count beside gusts and rain (teras/ribut.py)."""
import re
from dataclasses import dataclass

from teras import ribut

SNOW = re.compile(rf"\b(?:snow(?:fall)?|accumulations?)\b[^.?!;,\d]{{0,30}}{ribut.FIGURE}(?:\s*(?:-|to)\s*{ribut.FIGURE})?{ribut.DEPTH}"
                  rf"|{ribut.FIGURE}(?:\s*(?:-|to)\s*{ribut.FIGURE})?{ribut.DEPTH}\s+(?:of\s+)?(?:\w+\s+)?snow", re.I)
SEES = re.compile(rf"\bvisibilit\w+\b[^.?!;,\d]{{0,30}}{ribut.FIGURE}\s*(km|kilomet(?:er|re)s?|m|met(?:er|re)s?|mi|miles?|ft|feet)\b", re.I)
PART = re.compile(r"\bvisibilit\w+\b[^.?!;,\d]{0,30}?(?:(1/4|quarter|quarter\s+of\s+a)|(1/2|half\s+a|half))[\s-]+(?:an?\s+)?miles?\b", re.I)
METRES = {"km": 1000, "ki": 1000, "mi": 1609.344, "m": 1, "f": 0.3048}
KINDS = (r"(?:blizzard|winter\s+storm|ice\s+storm|high\s+wind|extreme\s+wind|severe\s+thunderstorm|thunderstorm|tornado|hurricane|tropical\s+storm|typhoon|cyclone"
         r"|storm\s+surge|storm|flash\s+flood|flood|gale|snow\s+squall)")
LISTED = re.compile(rf"\b({KINDS}\s+(?:warning|watch|advisory))\b(?=\s*(?:[,;.(]|in\s+(?:effect|force)|is\s+(?:active|in\s+)|active|issued"
                    r"|until|$))", re.I)
NONE = re.compile(r"\b(?:no|not|without|never|lifted|cancel+ed|expired|ended|if|once|unless|whether|any)\b[^.;:]{0,30}$", re.I)
GIVEN = re.compile(r"\b(?:with|given)\b[^.?!]*$", re.I)
GONE = re.compile(r"^[^.;]{0,25}\b(?:none|if|lifted|cancel+ed|expired|ended|not\s+in\s+(?:effect|force))\b", re.I)


@dataclass(frozen=True)
class Winter:
    snow_cm: float | None = None
    visibility_m: float | None = None
    warning: str = ""


def is_asked(text, at):
    """Whether a figure is what the question asks for; "a risk with a visibility of 200 m?" gives it as a fact."""
    return ribut.is_question(text, at) and not GIVEN.search(text[:at])


def seen(text):
    """The shortest visibility stated as a fact, in metres."""
    found = [float(m[1]) * next(rate for start, rate in METRES.items() if m[2].lower().startswith(start)) for m in SEES.finditer(text)
             if not is_asked(text, m.start())]
    found += [1609.344 / (4 if m[1] else 2) for m in PART.finditer(text) if not is_asked(text, m.start())]
    return round(min(found)) if found else None


def warned(text):
    """A warning that is listed as a fact, without a verb of its own ("Winter storm warning, 30 cm of snow")."""
    for m in LISTED.finditer(text):
        if not ribut.is_question(text, m.start()) and not NONE.search(text[:m.start()]) and not GONE.search(text[m.end():]):
            return " ".join(word.capitalize() for word in m[1].split())
    return ""


def stated(text):
    depth = ribut.figure(SNOW, ribut.MM, text, max)
    return Winter(None if depth is None else round(depth / 10, 1), seen(text), warned(text))


def blizzard(gust, sight, rule):
    """Whether gusts and visibility reach the limits of the US National Weather Service for a blizzard; None when one of them is not given."""
    return None if gust is None or sight is None else gust >= rule["gust_kmh"] and sight <= rule["visibility_m"]
