"""The state of an airport or an airline that the question itself reports: a delay in minutes with its trend and cause, a record of condition and detail, or an airline that
holds its flights. No status is read for these."""
import re

import yaml

from teras.jadualterbang import Told
from teras.tetapan import ROOT

RULE = yaml.safe_load((ROOT / "config" / "lapangan-laporan.yaml").read_text(encoding="utf-8"))
MINUTES = r"(\d{1,3})(?:\s*(?:-|–|to|and)\s*(\d{1,3}))?\s*[- ]?(?:minutes?|mins?)\b"
REPORTS = re.compile(r"\b(?:is|are|was|were|shows?|lists?|reports?|has|have|with|currently|now)\s+(?:reporting|seeing|showing|experiencing|posting|having|listing)?\s*"
                     rf"(?:general\s+|average\s+|major\s+|minor\s+)?(?P<side>departure|arrival|gate\s+hold|taxi)\s+(?:and\s+taxi\s+)?delays?\s+"
                     rf"(?:of\s+|between\s+|averaging\s+|from\s+|:\s*)?(?:about\s+|up\s+to\s+|some\s+)?{MINUTES}", re.I)
LATE = re.compile(rf"\b(?P<side>departure|arrival|flight)s\s+(?:are|were)\s+(?:now\s+|currently\s+)?(?:running\s+)?(?:delayed|late)\s+(?:by\s+)?"
                  rf"(?:about\s+|up\s+to\s+|some\s+)?{MINUTES}"
                  rf"|\b(?P<also>departure|arrival|flight)s\s+(?:are|were)\s+(?:now\s+|currently\s+)?(?:running\s+)?(?:about\s+|up\s+to\s+|some\s+)?{MINUTES}\s+late\b", re.I)
TREND = re.compile(r"(?:\btrend\w*\s*(?:is\s+|:\s*)?|\band\s+|\bnow\s+|,\s*)(increasing|decreasing|rising|falling|growing|easing|steady|stable)\b", re.I)
CAUSE = re.compile(r"\b(?:because\s+of|due\s+to|caused\s+by|reason\s*(?:is|:|=)|owing\s+to)\s+(?:the\s+)?([a-z][a-z /-]{2,40}?)(?=[.,;?!)]|\s+(?:at|in|on|and|how)\b|$)", re.I)
RECORD = re.compile(r"\b(condition|status|state|detail|advisory|advisories|remarks?|note)\s*=\s*([^,;=.?]+)", re.I)
HOLDS = re.compile(r"\b(?:airline|carrier)\b[^.?!]*\b(?:hold(?:s|ing)|suspend(?:s|ed|ing)|ground(?:s|ed|ing)|halt(?:s|ed|ing)|cancel(?:s|led|ling|ed"
        r"|ing)|stop(?:s|ped|ping))\s+"
                   r"(?:all\s+|its\s+|their\s+|the\s+){0,2}(?:departures?|flights?|operations)\b", re.I)
OWN_FLIGHT = re.compile(r"\bflights?\s+(?:with|of|on|by)\s+(?:that|this|the)\s+(?:airline|carrier)\b|\b(?:my|their|its)\s+flights?\b[^.!]*\?", re.I)
NOT = re.compile(r"\b(?:not|no|never|isn['’]t|aren['’]t|no\s+longer|has\s+ended|resumed|lifted|over)\b", re.I)
WHERE = re.compile(r"(?<![\w-])([A-Z]{3})(?![\w-])")


def sentence_of(text, at):
    left = max((m.end() for m in re.finditer(r"[.!?;]\s", text[:at])), default=0)
    right = next((m.start() + 1 for m in re.finditer(r"[.!?](?:\s|$)", text[at:])), len(text) - at) + at
    return text[left:right]


def level(minutes):
    return next(word for most, word in RULE["levels"] if minutes <= most)


def place(text):
    """The one airport code of the question, or ""."""
    held = {code for code in WHERE.findall(text) if code not in RULE["no_airport"]}
    return held.pop() if len(held) == 1 else ""


def delayed(question):
    """"Arrivals at DEN are delayed 45 to 60 minutes, easing, due to fog. How bad is it?" """
    found = list(REPORTS.finditer(question)) + list(LATE.finditer(question))
    if len(found) != 1 or sentence_of(question, found[0].start()).rstrip().endswith("?") or NOT.search(sentence_of(question, found[0].start())):
        return None
    m, rest = found[0], question[:found[0].start()] + " " + question[found[0].end():]
    if re.search(rf"{MINUTES}|\b(?:ground\s+(?:stop|delay)|clos(?:ed|ure))\b|\b(?:19|20)\d\d\b", rest, re.I) or not question.rstrip().endswith("?"):
        return None
    held = m.groupdict()
    side = " ".join((held["side"] or held["also"]).lower().split())
    figures = [int(part) for part in m.groups() if part and part.isdigit()]
    low, high = figures[0], figures[-1]
    if high < low:
        return None
    trend, cause, code = TREND.search(rest), CAUSE.search(rest), place(question)
    who = f"{ {'arrival': 'Arrivals at', 'flight': 'Flights at'}.get(side, 'Departures from')} {code or 'the airport'}"
    size = f"{low} to {high} minutes" if low != high else f"{high} minutes"
    why = cause[1].strip().lower() if cause else None
    text = f"{who} are {level(high)} disrupted: {side} delays of {size}" + (f", {trend[1].lower()}" if trend else "") + (f", because of {why}" if why else "") + "."
    return Told(text, True, high, why, {"delay_min_minutes": low, "trend": trend[1].lower() if trend else None})


def recorded(question):
    """"status=on time, advisory=none. Anything disrupted?" """
    held = {m[1].lower(): m[2].strip() for m in RECORD.finditer(question)}
    if not held or not re.search(r"\b(?:disrupt\w*|delay\w*|affected|normal|problems?)\b[^.]*\?", question, re.I):
        return None
    kinds = {bool(re.search(RULE["calm"], value, re.I)) - bool(re.search(RULE["trouble"], re.sub(RULE["calm"], " ", value, flags=re.I), re.I)) for value in held.values()}
    if len(kinds) != 1 or 0 in kinds:
        return None
    code, bad = place(question), kinds == {-1}
    shown = " and ".join(f"{name} “{value}”" for name, value in held.items())
    text = f"{'Yes, there is an' if bad else 'No, there is no'} active disruption{f' at {code}' if code else ''}: the record gives {shown}."
    return Told(text, bad, None, next(iter(held.values())) if bad else None)


def grounded(question):
    """An airline that holds its flights disrupts them, whatever the airport reports."""
    found = HOLDS.search(question)
    if not found or not (OWN_FLIGHT.search(question) or not place(question) and re.search(r"\bdisrupt\w*[^.!]*\?", question, re.I)):
        return None
    line = sentence_of(question, found.start())
    if line.rstrip().endswith("?") or NOT.search(line):
        return None
    why = next((said for words, said in RULE["airline_causes"].items() if re.search(rf"\b{words}\b", question, re.I)), None)
    calm = " The airport itself reports no delay, but that says nothing about one airline." if re.search(RULE["airport_calm"], question, re.I) else ""
    return Told(f"Yes, its flights are disrupted: the airline is holding its own departures{f' because of {why}' if why else ''}.{calm}", True, None, why)


def read(question):
    """The Told of a question that reports the state itself, or None."""
    return delayed(question) or recorded(question) or grounded(question)
