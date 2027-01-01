"""A service promise that is no uptime, with its figures in the question: a share of counted things ("188 of 200 on time"), a percentile of listed samples, limits of
measured quantities (packet loss, latency), and the time between two stamps. A figure without a part in the sum stops the reading; nothing is guessed."""

import datetime as dt
import math
import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from functools import cache

import yaml

from teras import tarikh
from teras.tetapan import ROOT

NUMBER = r"(?<![\w.,-])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
SPELLED = {word: value for value, word in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}
COUNT = rf"(\d+(?:\.\d+)?|{'|'.join(SPELLED)})"
UNITS = {"ms": Decimal(1) / 1000, "millisecond": Decimal(1) / 1000, "s": 1, "sec": 1, "second": 1, "min": 60, "minute": 60, "h": 3600, "hr": 3600, "hour": 3600, "day": 86400}
UNIT = r"(ms|milliseconds?|secs?|seconds?|s|mins?|minutes?|hours?|hrs?|h|days?)\b"
MOST = r"(?:no\s+more\s+than|not\s+more\s+than|at\s+most|up\s+to|max(?:imum)?(?:\s+of)?|within|<=|≤)"
UNDER = r"(?:less\s+than|lower\s+than|under|below|<)"
LEAST = r"(?:at\s+least|no\s+less\s+than|min(?:imum)?(?:\s+of)?|>=|≥)"
PERCENTILE = re.compile(r"\b(?:(\d{1,2}(?:\.\d+)?)(?:st|nd|rd|th)?[- ]?percentile|p(\d{2}(?:\.\d+)?)\b)", re.I)
LIMIT = re.compile(rf"({MOST}|{UNDER})\s*(\d+(?:\.\d+)?)\s*{UNIT}", re.I)
SAMPLES = re.compile(r"(?<![\w.,])\d+(?:\.\d+)?(?:\s*,\s*(?:and\s+)?\d+(?:\.\d+)?){3,}(?![\w%]|\.\d|,\d)")
SAMPLE_COUNT = re.compile(r"\b(\d+)\s+(?:sampled?|measured|timed)?\s*(?:requests?|samples?|calls?|responses?|measurements?|probes?)\b", re.I)
SHARE = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*(?:%|percent\b)", re.I)
CEILING = re.compile(rf"(?:{MOST}|{UNDER})\s*$", re.I)
SMALL_LIMIT = re.compile(rf"\b(?:{MOST}|{UNDER}|in)\s*(?:the\s+)?{COUNT}\s*(?:calendar\s+|business\s+|working\s+)?{UNIT}"
                         rf"|\b{COUNT}[- ](?:minute|hour|day|second|min)s?\b", re.I)
SHARE_OF = re.compile(r"(?:%|percent)\s+of\s+(?:the\s+|our\s+)?(\d{1,3}(?:,\d{3})+|\d+)\b(?!\s*%)", re.I)   # "98% of 700 samples": the whole
MIXED = re.compile(r"(?:%|percent)\s+of\s+(?:the\s+|our\s+|all\s+)?(?:\w+\s+)?(?:tickets|cases|calls|orders|deliveries|shipments"
                   r"|incidents|claims|invoices|jobs|visits)\b", re.I)
LABEL = re.compile(r"\b(?:P|SEV|S|Q|H|FY|Tier|Level|Priority|Severity|Week|Phase|Version|v)[- ]?\d{1,4}\b", re.I)
OF = re.compile(rf"{NUMBER}\s+(?:[a-z][a-z-]*\s+){{0,6}}?(?:out\s+)?of\s+(?:(?:the|our|a\s+total\s+of|its)\s+)?{NUMBER}", re.I)
CLAUSE = re.compile(r"[;:()\n]|(?<!\d)[,.]|[,.](?!\d)|\s(?:and|but|while|plus|of\s+which|\+)\s", re.I)
STAMP = re.compile(r"(?:(\d{4}-\d\d-\d\d)[ T]+)?(?<![\d:])([01]?\d|2[0-3]):([0-5]\d)(?::[0-5]\d)?(?![\d:])\s*(?:Z|UTC|GMT)?", re.I)
WHAT = r"(first\s+response|first\s+reply|response|reply|resolution|resolve|restore|restoration|repair|fix)"
PROMISE = [re.compile(rf"\b{COUNT}[- ]?{UNIT}[- ]*(?:for\s+(?:the\s+|a\s+)?)?{WHAT}\b", re.I),
           re.compile(rf"\b{WHAT}(?:\s+time)?(?:\s+(?:sla|slo|target))?\s*(?:is|of|in|:|=)?\s*(?:{MOST}|{UNDER})?\s*{COUNT}[- ]?{UNIT}", re.I)]
HOURS_ONLY = re.compile(r"\b(?:business|working|office|opening|service)\s+(?:hours?|days?)\b|\bMon(?:day)?\s*(?:-|–|to)\s*Fri", re.I)
UPKEEP_OF = re.compile(r"(\d+(?:\.\d+)?)\s*(minutes?|mins?|hours?)\b([^.?!;\d]{0,24}?),?\s*(?:of\s+which\s+)?(\d+(?:\.\d+)?)\s+(?:of\s+(?:them|those|these|which)\s+)?"
                       r"(?:were\s+|was\s+|for\s+)?(?:planned|scheduled)(?:\s+maintenance)?\b", re.I)
UPKEEP_FREE = re.compile(r"\b((?:planned|scheduled|(?:pre-?)?announced)\s+maintenance)\s*,?\s*(?:is\s+)?(excluded|exempt|not\s+counted)\b", re.I)
INSIDE_WINDOW = re.compile(r"\bmaintenance\s+(?:inside|within|in)\s+(?:the\s+|its\s+|our\s+)?(?:contract\w*|agreed|permitted|allowed"
                           r"|approved)\s+(?:maintenance\s+)?window", re.I)
PROMISED = re.compile(r"\buptime\s+(?:of\s+)?(\d{2,3}(?:\.\d+)?)\s*%\s+(?:is\s+|was\s+)?(?:promised|guaranteed|agreed|required|contracted)\b", re.I)
UNSCHEDULED = re.compile(r"\b(?:unscheduled|unplanned)\s+(?:downtime|outages?)\b", re.I)
WORKED_OUT = re.compile(r"(?:\s*(?:->|=>|→|,|so)\s*)?\bmax(?:imum)?\s+\d[\d,.]*\s*(?:min\w*|hours?|h)\b(?:\s+(?:of\s+)?(?:unscheduled\s+|unplanned\s+|allowed\s+)?downtime)?"
                        r"|(?<=month)\s*=\s*\d[\d,]*\s*min\w*|(?<=days)\s*=\s*\d[\d,]*\s*min\w*", re.I)


@cache
def words():
    return yaml.safe_load((ROOT / "config" / "janji.yaml").read_text(encoding="utf-8"))


@cache
def _any(kind, name=None):
    held = words()[kind][name] if name else words()[kind]
    return re.compile(rf"(?<![\w-])(?:{'|'.join(sorted(map(re.escape, held), key=len, reverse=True))})(?![\w-])", re.I)


@dataclass
class Told:
    """What was worked out: the sentence, whether the promise was kept, the figure with its unit, and the parts."""
    text: str
    kept: bool | None
    value: Decimal
    unit: str
    target: Decimal | None = None
    notes: list = field(default_factory=list)
    parts: dict = field(default_factory=dict)


def number(text):
    return Decimal(SPELLED[text.lower()]) if text.lower() in SPELLED else Decimal(text.replace(",", ""))


def shown(value, places=2):
    text = f"{Decimal(value).quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP):,f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def seconds(count, unit):
    unit = unit.lower()
    return number(count) * UNITS[unit if unit in UNITS else unit[:-1]]


BROKEN = re.compile(r"\b(?:breach\w*|violat\w*|miss(?:ed)?|broken)\b[^.?!]*\?", re.I)
YES_NO = re.compile(r"(?:^|[.?!:;,]\s+|\band\s+)(?:did|does|do|was|were|has|have|had|is|are)\b[^?]*\?|\bmet\s*\?|\?\s*$", re.I)


def verdict(kept, question):
    """The first words, facing the question: "was it breached?" gets a yes when the promise was not kept."""
    if (broken := BROKEN.search(question)) and not re.search(r"\bby\s+how\b|\bhow\s+many\b", broken[0], re.I):
        return "No, the SLA was not breached" if kept else "Yes, the SLA was breached"
    text = f"the SLA was {'met' if kept else 'not met'}"
    return f"{'Yes' if kept else 'No'}, {text}" if YES_NO.search(question) else text.capitalize().replace("sla", "SLA")


def tidied(text):
    """The text in the words that the reader of outages knows: maintenance inside a stated outage, maintenance that does not count, and without the allowance that the
    question works out itself ("43,200 minutes, so max 43.2 min")."""
    text = PROMISED.sub(lambda m: f"uptime SLA of {m[1]}%", WORKED_OUT.sub(" ", text))
    text = UPKEEP_OF.sub(lambda m: f"{m[1]} {m[2]}{m[3]}, including {m[4]} {m[2]} of planned maintenance", text)
    text = UPKEEP_FREE.sub(r"\1 is \2", text)
    if UNSCHEDULED.search(text) and INSIDE_WINDOW.search(text):
        text = INSIDE_WINDOW.sub("maintenance", text) + " Planned maintenance is not counted."
    return text


# --- a percentile of listed samples ---

def percentile(question):
    asked, limit, listed = PERCENTILE.search(question), LIMIT.search(question), SAMPLES.findall(question)
    if not asked or not limit or len(listed) != 1:
        return None
    values = sorted(Decimal(figure) for figure in re.findall(r"\d+(?:\.\d+)?", listed[0]))
    if (count := SAMPLE_COUNT.search(question)) and int(count[1]) != len(values):
        return None
    share = Decimal(asked[1] or asked[2])
    if not 0 < share < 100 or re.search(r"\binterpolat", question, re.I):
        return None
    place = math.ceil(share * len(values) / 100)
    found, bound, unit = values[place - 1], Decimal(limit[2]), limit[3]
    kept = found <= bound if re.fullmatch(MOST, limit[1], re.I) else found < bound
    slow = sum(value > bound or (value == bound and not re.fullmatch(MOST, limit[1], re.I)) for value in values)
    said = f"{shown(share)}th percentile"
    text = (f"{verdict(kept, question)}: the {said} is {shown(found)} {unit} (nearest rank, value {place} of {len(values)} in order), "
            f"{'inside' if kept else 'not inside'} the {shown(bound)} {unit} limit.")
    notes = [] if re.search(r"nearest[- ]rank", question, re.I) else ["The percentile is taken by nearest rank; interpolation can differ."]
    return Told(text, kept, found, unit, bound, notes,
                {"percentile": share, "samples": len(values), "too_slow": slow})


# --- limits of measured quantities ---

FIGURE = r"(\d+(?:\.\d+)?)\s*(%|percent\b|ms\b|milliseconds?\b|seconds?\b|s\b|minutes?\b|min\b)"
MINIMUM = re.compile(rf"{LEAST}\s*\d+(?:\.\d+)?\s*(?:%|percent\b|ms\b)", re.I)
MEASURE = re.compile(rf"(?:({MOST}|{UNDER})\s*)?{FIGURE}", re.I)


def quantity(text, start, end):
    """The quantity named nearest to a figure, inside its own clause."""
    first = max((m.end() for m in CLAUSE.finditer(text[:start])), default=0)
    after = CLAUSE.search(text, end)
    near = []
    for name, spellings in words()["quantities"].items():
        for m in re.finditer(rf"\b(?:{'|'.join(map(re.escape, spellings))})\b", text[first:after.start() if after else len(text)], re.I):
            at, to = first + m.start(), first + m.end()
            near.append((min(abs(start - to), abs(at - end)), -len(m[0]), name))
    return min(near)[2] if near else None


def limits(question):
    """Every quantity with one limit and one measured value, or None when a figure has no partner."""
    text = question
    held = {}
    if MINIMUM.search(text):   # a lower limit is no measured value
        return None
    for m in MEASURE.finditer(text):
        name = quantity(text, m.start(), m.end())
        if name is None:
            return None
        name = "round-trip latency" if name == "latency" and "round-trip latency" in held else name
        unit = "%" if m[3] == "%" or m[3].lower() == "percent" else m[3]
        held.setdefault(name, {}).setdefault("limit" if m[1] else "measured", []).append((Decimal(m[2]), unit, m[1]))
    if not held or any(set(sides) != {"limit", "measured"} or any(len(rows) != 1 for rows in sides.values()) for sides in held.values()):
        return None
    rows = []
    for name, sides in held.items():
        (bound, unit, how), (value, own, _) = sides["limit"][0], sides["measured"][0]
        if unit != own:
            return None
        rows.append((name, value, unit, bound, value <= bound if re.fullmatch(MOST, how, re.I) else value < bound))
    kept = all(row[4] for row in rows)
    space = {"%": ""}
    parts = [f"{name} {shown(value, 3)}{space.get(unit, ' ')}{unit} is {'within' if fine else 'over'} the limit of {shown(bound, 3)}{space.get(unit, ' ')}{unit}"
             for name, value, unit, bound, fine in sorted(rows, key=lambda row: row[4])]
    first = rows[0] if kept else next(row for row in rows if not row[4])
    return Told(f"{verdict(kept, question)}: {'; '.join(parts)}.", kept, first[1], "percent" if first[2] == "%" else first[2], first[3], [],
                {"limits": [{"quantity": name, "measured": value, "limit": bound, "unit": unit, "met": fine} for name, value, unit, bound, fine in rows]})


# --- the time between two stamps ---

def event(text, start, end, before, after):
    """What the stamp stands beside: the words of its clause up to the stamps next to it, those before it first."""
    ahead, behind = re.split(r"[;,.\n]\s", text[before:start])[-1], re.split(r"[;,.\n]", text[end:after])[0]
    for part in (ahead, behind):
        for kind in words()["events"]:
            if _any("events", kind).search(part):
                return kind
    return None


def lasted(question):
    """Response and repair times against what is promised for them, or None when a stamp or a promise has no part."""
    text = question
    promised = {}
    for form in PROMISE:
        for m in form.finditer(text):
            count, unit, what = (m[1], m[2], m[3]) if form is PROMISE[0] else (m[2], m[3], m[1])
            promised.setdefault("reply" if re.search(r"respon|repl", what, re.I) else "end", set()).add(seconds(count, unit))
    stamps = list(STAMP.finditer(text))
    if not promised or any(len(times) != 1 for times in promised.values()) or not 2 <= len(stamps) <= 6 or HOURS_ONLY.search(text) or SHARE.search(text):
        return None
    held, day, last = {}, None, None
    for at, m in enumerate(stamps):
        before, after = stamps[at - 1].end() if at else 0, stamps[at + 1].start() if at + 1 < len(stamps) else len(text)
        kind = event(text, m.start(), m.end(), before, after)
        day = dt.date.fromisoformat(m[1]) if m[1] else day or dt.date(2000, 1, 1)
        moment = dt.datetime.combine(day, dt.time(int(m[2]), int(m[3])))
        if last and moment < last and not m[1]:   # the clock ran past midnight
            day += dt.timedelta(days=1)
            moment += dt.timedelta(days=1)
        if kind is None or (last and moment < last):
            return None
        last = moment
        held.setdefault(kind, moment)
    if "start" not in held or any(kind not in held for kind in promised):
        return None
    said, fine = [], []
    names = {"reply": "first response", "end": "repair"}
    for kind, (bound,) in promised.items():
        took = Decimal(int((held[kind] - held["start"]).total_seconds()))
        fine.append(took <= bound)
        gap = abs(took - bound)
        said.append((took, bound, f"the {names[kind]} took {clock(took)} against a promise of {clock(bound)}" + (f", {clock(gap)} too long" if took > bound else "")))
    kept = all(fine)
    took, bound, _ = said[fine.index(kept)] if not kept else said[0]
    notes = ["The automatic message is not counted as a response, because nobody had looked at the case."] if "automatic" in held and "reply" in promised else []
    text = f"{verdict(kept, question)}: {'; '.join(part for *_, part in said)}." + (" The automatic message does not count as a response." if notes else "")
    return Told(text, kept, took / 60, "minutes", bound / 60, notes, {"took_minutes": took / 60, "promised_minutes": bound / 60})


def clock(value):
    """1 h 5 min, 28 minutes, 45 seconds."""
    whole, rest = divmod(int(value), 60)
    if not whole:
        return f"{rest} seconds"
    hours, left = divmod(whole, 60)
    text = f"{left} minute{'' if left == 1 else 's'}" if left or not hours else ""
    text = f"{hours} hour{'' if hours == 1 else 's'}{f' {text}' if text else ''}" if hours else text
    return f"{text} {rest} seconds" if rest else text


# --- a share of counted things ---

def goal(text):
    """(target percent, True when it is a ceiling for what goes wrong, the text without it), or None without exactly one target."""
    found = [m for m in SHARE.finditer(text) if Decimal(m[1]) <= 100]
    if len({m[1] for m in found}) != 1:
        return None
    m = found[0]
    ceiling = bool(CEILING.search(text[:m.start()]))
    clause = CLAUSE.split(text[m.end():m.end() + 60])[0]
    if ceiling and not _any("bad").search(clause):
        return None
    return Decimal(m[1]), ceiling, SHARE.sub(" ", text)


def kind_of(before, after):
    """"open", "bad", "good" or "whole" for a count, from the words behind it and then those before it."""
    for part in (after, before):
        for kind in ("open", "bad", "good", "whole"):
            if _any(kind).search(part):
                return kind
    return None


def counts(text):
    """[(value, kind)] of every count in the text, each with the words of its own clause."""
    figures = list(re.finditer(NUMBER + r"(?!\s*(?::\d|[-/]\d))", text))
    cuts = [0, *(at for m in CLAUSE.finditer(text) for at in (m.start(), m.end())), len(text)]
    out = []
    for at, m in enumerate(figures):
        left = max(cut for cut in cuts if cut <= m.start())
        right = min(cut for cut in cuts if cut >= m.end())
        left = max(left, figures[at - 1].end() if at else 0)
        right = min(right, figures[at + 1].start() if at + 1 < len(figures) else len(text))
        out.append((number(m[1]), kind_of(text[left:m.start()], text[m.end():right])))
    return out


def plain(text):
    """The text without dates, periods, limits and labels: what is left are counts."""
    text = re.sub(r"\b\d{1,2}\s*(?:-|–|to)\s*(?=\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec))", " ", text)
    for m in reversed(list(tarikh.DATE.finditer(text))):
        if not re.match(r",\d{3}\b|\.\d", text[m.end():]):   # "in June 2,450 calls" is no second of June
            text = text[:m.start()] + " " + text[m.end():]
    text = re.sub(r"\bhanded\s+over\b", "handled", text, flags=re.I)   # not "over" a limit
    text = re.sub(r"\b(?:19|20)\d\d\b(?!\s+[a-z]+s\b)", " ", text)
    text = re.sub(r"\b\d+[- ](?:day|week|month)s?\b|\b24/7\b", " ", text)
    return LABEL.sub(" ", SMALL_LIMIT.sub(" within the limit ", text))


def timed(question):
    """The spans in hours as words: "at 50-61h" is "late" and "after 20h" is "on time" when the one limit is 48 hours."""
    question = re.sub(r"(?<=\d)\s?h(?:rs?)?\b", " hours", question)
    most = {int(m) for m in re.findall(r"\bwithin\s+(\d{1,3})\s+hours\b", question, re.I)}
    if len(most) != 1:
        return question
    most = most.pop()

    def told(m):
        low, high = int(m[1]), int(m[2] or m[1])
        return "late" if min(low, high) > most else "on time" if max(low, high) <= most else m[0]
    return re.sub(r"\b(?:at|after|in|took)\s+(\d{1,3})(?:\s*(?:-|–|to)\s*(\d{1,3}))?\s+hours\b", told, question, flags=re.I)


def share(question):
    """How many of the counted things kept the promise, or None when the counts do not fit together."""
    question = timed(question)
    if not (wanted := goal(question)) or _any("unsettled").search(question):
        return None
    target, ceiling, text = wanted
    if told := SHARE_OF.findall(question):
        if len(told) > 1:
            return None
        text = re.sub(rf"(?<![\d,.]){re.escape(told[0])}(?![\d,.]*\d)", " ", text, count=1)
    text = plain(text)
    if re.search(r"\b(?:down|downtime|outages?|uptime|offline|unavailable|minutes?|hours?)\b", text, re.I):
        return None
    pair, held = OF.search(text), {"good": [], "bad": [], "whole": [number(told[0])] if told else [], "open": []}
    found = counts(text)
    kinds = [kind for _, kind in found]
    if not pair and not told and kinds.count(None) == 1 and "whole" not in kinds:   # "600 pallets, 590 on time": the largest is the whole
        most = max(value for value, _ in found)
        found = [(value, "whole" if kind is None and value == most else kind) for value, kind in found]
    for value, kind in found:
        if kind is None and pair and value in (number(pair[1]), number(pair[2])):
            kind = "good" if value == number(pair[1]) else "whole"
        if kind is None or value != int(value):
            return None
        held[kind].append(int(value))
    if pair and (part := number(pair[1])) <= (every := number(pair[2])):   # "41 of the 44 closed cases": these two belong together
        after = re.split(r"[.;:?]|(?:,|\band\b|\bbut\b|\bwhile\b)\s*(?=\d)", text[pair.end():])[0]   # the words of this pair, not of the next count
        lead = kind_of("", text[pair.end(1):pair.start(2)]) or kind_of("", after)
        named = "bad" if lead == "bad" or (int(part) in held["bad"] and lead != "good") else "good"
        for rows in held.values():
            rows[:] = [value for value in rows if value not in (int(part), int(every))] if named == "good" or rows is not held["bad"] else [
                value for value in rows if value != int(part)]
        wholes, held["whole"] = held["whole"], [int(every)]
        held[named].insert(0, int(part))
        if any(value - sum(held["open"]) != every for value in wholes):
            return None
    elif held["open"]:
        return None
    if len(set(held["whole"])) != 1 or len(held["good"]) > 1:
        return None
    every, bad = held["whole"][0], sum(held["bad"])
    good = held["good"][0] if held["good"] else every - bad
    if not every or good < 0 or good > every or (held["good"] and held["bad"] and good + bad != every) or not (held["good"] or held["bad"]):
        return None
    rate = Decimal(every - good if ceiling else good) * 100 / every
    kept = rate <= target if ceiling else rate >= target
    need = every - math.floor(target * every / 100) if ceiling else math.ceil(target * every / 100)
    named, beside = (every - good, "within" if kept else "over") if ceiling else (good, "at or above" if kept else "below")
    text = (f"{verdict(kept, question)}. The {'failure ' if ceiling else ''}rate was {shown(rate)}% ({named:,} of {every:,}), "
            f"{beside} the {shown(target)}% {'limit' if ceiling else 'target'}.")
    return Told(text, kept, rate, "percent", target, [], {"kept": good, "counted": every, "missed": every - good, "needed": need})


def read(question):
    """The first of the narrow readers that has a part for every figure; a share of counts is read by `share`, after the uptime readers."""
    return percentile(question) or limits(question) or lasted(question)
