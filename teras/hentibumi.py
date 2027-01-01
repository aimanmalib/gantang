"""A ground stop that the question itself reports, with the time it ends, set against the planned departure of one flight. No status is read.
What does not fit together (another airport, two time zones, a stop without an end) is named, never passed over."""
import re

from teras import perjalanan
from teras.jadualterbang import Told
from teras.laporanlapangan import NOT, sentence_of
from teras.tetapan import travel

CLOCK = r"(?<![\d:])(?P<{0}h>\d{{1,2}}):(?P<{0}m>[0-5]\d)(?::[0-5]\d)?\s*(?P<{0}x>[ap]\.?m\b\.?)?"
STOP = re.compile(r"\bground[- ]stop(?:s|ped)?\b", re.I)
END = re.compile(r"\b(?:until|till|through|thru|end(?:s|ed)?(?:\s+at)?|ending(?:\s+at)?|expires?(?:\s+at)?"
                 r"|(?:was\s+|were\s+)?lift(?:s|ed)?\s+at)\s+(?:about\s+|at\s+least\s+)?" + CLOCK.format("e"), re.I)
ANY = re.compile(CLOCK.format("a"), re.I)
ZONE = re.compile(r"\b(?:UTC|GMT|Zulu|[ECMPAH][SD]T|AKST|AKDT|CET|CEST|BST)\b|(?<=\d)Z\b")
LEAVES = re.compile(r"\b(?:fl(?:y|ies|ying|ight)|depart\w*|leav\w+|take\w*\s+off|scheduled|planned|due|to\s+[A-Z][\w ]{2,25}\s+at)\b", re.I)
ARRIVES = re.compile(r"\b(?:arriv\w+|land(?:s|ing|ed)?|issued|published|updated|sent|as\s+of)\b[^.;?\d]{0,25}$", re.I)
ROUTE = re.compile(r"\bto\b", re.I)
WHY = re.compile(r"\b(?:because\s+of|due\s+to|caused\s+by|owing\s+to|reason\s*[:=])\s*(?:the\s+)?([a-z][a-z /-]{2,40}?)(?=[.,;?!)]|$)", re.I)
LONGER = re.compile(r"\b(?:probability|chance|likelihood)\s+of\s+(?:an?\s+)?extension\s*(?:is\s+|:\s*|=\s*)?(high|medium|moderate|low)\b"
                    r"|\b(high|medium|moderate|low)\s+(?:probability|chance|likelihood)\s+of\s+(?:an?\s+)?extension\b", re.I)
PARTLY = re.compile(r"\b(?:might|may|could|would|possible|possibly|likely|expected|rumou?red"
                    r"|except\w*|only|exclud\w+|exempt\w*|other\s+than|unless|if|private|cargo|some|most)\b", re.I)
STILL = re.compile(r"\b(?:has|was|is)\s+not\s+(?:yet\s+)?(?:been\s+)?(?:lifted|over|ended|cancel+ed|released)\b(?:\s+(?:yet|so\s+far))?", re.I)
OTHER_DAY = re.compile(r"\b(?:yesterday|tomorrow|last\s+(?:night|week|month)|next\s+(?:day|week|month)|earlier\s+today"
                       r"|(?:mon|tues|wednes|thurs|fri|satur|sun)day"
                       r"|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2}"
                       r"|\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*|\d{4}-\d\d-\d\d)\b", re.I)
BESIDE = re.compile(r"\b(?:ground\s+delay|delay\s+program\w*|gdp|clos(?:ed|ure)|cancel\w*|average\s+delays?)\b", re.I)
ASKS = re.compile(r"\b(?:disrupt\w*|delay\w*|affect\w*|on\s+time|held|hold|late|normal\w*|leave|depart\w*|impact\w*|wait)\b[^.!]*\?", re.I)


def minute(match, name):
    hour, part, half = int(match[f"{name}h"]), int(match[f"{name}m"]), (match[f"{name}x"] or "").lower()
    if hour > 23 or half and not 1 <= hour <= 12:
        return None
    return (hour % 12 + 12 * half.startswith("p") if half else hour) * 60 + part


def clock(code):
    """The row of config/perjalanan.yaml whose airports share one clock."""
    return next((name for name, held in travel()["clocks"].items() if code in held), None)


def shown(at):
    return f"{at // 60 % 24:02d}:{at % 60:02d}"


def unclear(what, why=None):
    return Told(f"Cannot tell for certain: the question reports a ground stop, but {what}. The airport's live status was not used in its place.", None, None, why)


def read(question, route=""):
    """The Told of a flight held, or not held, by a stop that the question states; one with `disrupted` None when a part is unclear; None for other questions."""
    found = [m for m in STOP.finditer(question) if not sentence_of(question, m.start()).rstrip().endswith("?")]
    if not found or not ASKS.search(question):
        return None
    line = sentence_of(question, found[0].start())
    if NOT.search(STILL.sub(" ", line)):
        return None
    way = route if ROUTE.search(route or "") else next((part for part in re.split(r"[.;:?]\s", question) if re.search(r"\b[A-Z]\w+\s+to\s+[A-Z]", part)), "")
    partly = PARTLY.search(line)
    places, held = perjalanan.airports_in(way), perjalanan.airports_in(line[line.lower().index("ground"):]) or perjalanan.airports_in(line)
    cause = WHY.search(line)
    why = cause[1].strip().lower() if cause else None
    if len(places) < 2:
        return None
    if OTHER_DAY.search(question):
        return unclear("a day is named beside it, and whether the stop and the flight fall on the same one is not clear", why)
    if partly:
        return unclear(f"“{partly[0].lower()}” leaves open whether it holds this flight", why)
    if len(held) != 1 or len({sentence_of(question, m.start()) for m in found}) > 1:
        return unclear("not for which one airport it holds the traffic", why)
    start, goal = places[0], held[0] if held[0] in places[1:] else places[-1]   # "Houston" is two airports
    if held[0] not in (goal, start):
        return unclear(f"it is for {held[0]}, which is not on the route {start} to {goal}", why)
    if held[0] == start:
        return unclear(f"it holds flights on their way to {start}, and nothing is said of those that leave it", why)
    ends = {minute(m, "e") for m in END.finditer(question)}
    others = [m for m in ANY.finditer(question) if not any(e.start("eh") == m.start("ah") for e in END.finditer(question))]
    if len(ends) != 1 or None in ends:
        return Told(f"Yes, the flight to {goal} is disrupted: a ground stop holds traffic to {goal} at its origin{f' because of {why}' if why else ''}. "
                    "No single end of the stop was understood, so no delay is worked out.", True, None, why)
    leaves = {minute(m, "a") for m in others if not ARRIVES.search(question[:m.start()]) and LEAVES.search(sentence_of(question, m.start()))}
    if len(leaves) != 1 or None in leaves or len({minute(m, "a") for m in others}) != 1:
        return unclear("the one planned departure time was not understood", why)
    if len({bool(m["ex"]) for m in END.finditer(question)} | {bool(m["ax"]) for m in others}) > 1:
        return unclear("only one of its times says am or pm", why)
    if len({zone.upper() for zone in ZONE.findall(question)}) > 1:
        return unclear("its times are given in more than one time zone", why)
    if clock(start) != clock(goal) or clock(start) is None:
        return unclear(f"{start} and {goal} keep different clocks, and it is not said which clock each time follows", why)
    end, leave = ends.pop(), leaves.pop()
    more = LONGER.search(question)
    grade = next((part.lower() for part in more.groups() if part), None) if more else None
    wider = f" The stop may last longer: the chance of an extension is {grade}." if grade else ""
    because = f", because of {why}" if why else ""
    end += 1440 if leave - end >= 720 else 0   # a stop that ends after midnight
    if end <= leave and BESIDE.search(question):
        return unclear("something else is reported beside it that may still hold the flight", why)
    if end > leave:
        return Told(f"Yes, the flight is disrupted: the FAA ground stop holds traffic to {goal} at its origin until {shown(end)}{because}, "
                    f"so the {shown(leave)} departure from {start} cannot leave before then, at least {end - leave} minutes late.{wider}",
                    True, end - leave, why, {"extension": grade})
    return Told(f"Not by the stop as it stands: the ground stop for {goal} ends at {shown(end)}, and the flight is planned for {shown(leave)}.{wider}",
                False, 0, why, {"extension": grade})
