"""Downtime over a stated number of days: "3 minutes unavailable over a span of 28 days, floor 99.99 %". Every figure of the question needs its part, or nothing is read."""
import re
from decimal import Decimal

from teras import janji

COUNT = r"(\d+(?:,\d{3})*(?:\.\d+)?)"
DOWN = re.compile(rf"\b{COUNT}\s*[- ]?(minutes?|mins?|hours?|hrs?|h|seconds?|secs?)\s+(?:of\s+)?(?:total\s+|unplanned\s+)?(?:unavailable"
        rf"|unavailability|downtime|down|offline|outage)\b", re.I)
OVER = re.compile(rf"\b(?:over|in|during|across|within)\s+(?:an?\s+|the\s+)?(?:[a-z-]+\s+){{0,2}}(?:(?:span|period|window|month|stretch)\s+of\s+)?"
                  rf"{COUNT}[- ]days?\b(?:\s+(?:span|period|window|month|stretch))?"
                  rf"(?:\s*\(\s*(?:=\s*)?{COUNT}\s*(?:min|mins|minutes)\s*\))?", re.I)
GOAL = re.compile(r"(\d{2,3}(?:\.\d+)?)\s*(?:%|percent\b)", re.I)
NINES = {"two": "99", "three": "99.9", "four": "99.99", "five": "99.999"}
WORDS = re.compile(rf"\b({'|'.join(NINES)})[- ]nines?\b", re.I)
LABEL = re.compile(r"\b(?=[\w-]*\d)(?=[\w-]*[A-Za-z])[\w-]+\b")
UPKEEP = re.compile(r"\b(?:planned|scheduled|maintenance|excluded|excluding|not\s+counted)\b", re.I)


def read(question):
    """The janji.Told of one downtime over one stretch of days, or None."""
    down, over, goals = list(DOWN.finditer(question)), list(OVER.finditer(question)), {Decimal(m[1]) for m in GOAL.finditer(question)}
    words = {Decimal(NINES[m[1].lower()]) for m in WORDS.finditer(question)}
    if len(down) != 1 or len(over) != 1 or len(goals | words) != 1 or UPKEEP.search(question):
        return None
    text = question
    for form in (DOWN, OVER, GOAL, WORDS, LABEL):
        text = form.sub(" ", text)
    target, days = (goals | words).pop(), Decimal(over[0][1].replace(",", ""))
    whole = days * 1440
    if re.search(r"\d", text) or not whole or not 0 < target <= 100 or (over[0][2] and Decimal(over[0][2].replace(",", "")) != whole):
        return None
    lost = janji.seconds(down[0][1], down[0][2]) / 60
    if lost > whole:
        return None
    up, allowed = 100 * (1 - lost / whole), (100 - target) / 100 * whole
    kept = up >= target
    text = (f"{janji.verdict(kept, question)}: uptime was {janji.shown(up, 4)}% over {janji.shown(days)} days ({janji.shown(lost)} of {janji.shown(whole)} minutes down), "
            f"{'at or above' if kept else 'below'} the {janji.shown(target, 4)}% target, which allows {janji.shown(allowed)} minutes.")
    return janji.Told(text, kept, up, "percent", target, [], {"downtime_minutes": lost, "allowed_minutes": allowed, "period_minutes": whole})
