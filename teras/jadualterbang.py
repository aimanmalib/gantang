"""Flights whose whole case stands in the question: an aircraft that turns round late, updates of one departure, and a log of notices for an airport.
No status is read for these. A time or a duration without a part in the sum stops the reading."""
import re
from dataclasses import dataclass, field

CLOCK = r"(?<![\d:])([01]?\d|2[0-3]):([0-5]\d)(?!\d|:\d)"
TIME = re.compile(CLOCK)
MINUTES = re.compile(r"\b(\d{1,3})[\s-]*(?:minutes?|mins?)\b", re.I)
HOURS = re.compile(r"\b\d+(?:\.\d+)?[\s-]*(?:hours?|hrs?|h)\b", re.I)
LANDS = re.compile(rf"\b(?:arriv\w+|land(?:s|ing|ed)?|inbound|due\s+(?:in|into|at))\b[^.;?]*?{CLOCK}", re.I)
LEAVES = re.compile(rf"\b(?:next\s+(?:departure|flight|leg|sector)|depart\w*|outbound|push\w*\s+back|takes?\s+off|leaves)\b[^.;?]*?{CLOCK}", re.I)
LATE = re.compile(r"\b(\d{1,3})[\s-]*(?:minutes?|mins?)\s+(?:late|behind|delayed)\b|\b(?:late|delayed|behind\s+schedule)\s+by\s+(\d{1,3})[\s-]*(?:minutes?|mins?)\b", re.I)
GROUND = re.compile(r"\b(?:turn-?\s?(?:a)?round|ground\s+time)\b[^.;?\d]{0,25}(\d{1,3})[\s-]*(?:minutes?|mins?)\b"
                    r"|\b(\d{1,3})[\s-]*(?:minutes?|mins?)\s+(?:(?:minimum|of|for|to|the|a)\s+)*"
                    r"(?:turn-?\s?(?:a)?round|ground\s+time)\b", re.I)
READY = re.compile(r"\bready\b|\bavailable\b", re.I)
KNOCK = re.compile(r"\bhow\s+(?:late|long|many\s+minutes|much)\b|\bslips?\b|\bdelay(?:ed)?\b|\bknock-?on\b|\bminutes\s+late\b", re.I)
SENT = re.compile(rf"\b(?:sent|issued|posted|received|update[d]?)\s+(?:at\s+)?{CLOCK}\s*[,:-]?\s*", re.I)
NEW = re.compile(rf"\b(?:new|revised|estimated|now|expected)\s+(?:departure|time|etd)?\s*(?:at\s+|is\s+|of\s+)?{CLOCK}", re.I)
PLANNED = re.compile(rf"\b(?:planned|scheduled|original)\s+(?:departure|time|to\s+(?:leave|depart))?\s*(?:at\s+|is\s+|of\s+|was\s+)?{CLOCK}", re.I)
GATE = re.compile(r"\bgate\s+([A-Z]?\d{1,3}[A-Z]?)\b", re.I)
NOTICE = re.compile(r"(?<!\d)([01]\d|2[0-3])([0-5]\d)Z\b[\s:,-]*((?=[A-Z]{3})(?:(?!\b\d{4}Z\b[\s:,-]*[A-Z]{3})[^'\"’”])+)")
AS_OF = re.compile(r"\b(?:as\s+of|at)\s+([01]\d|2[0-3])([0-5]\d)Z\b", re.I)
KINDS = ("ground stop", "ground delay program", "closure", "departure delay", "arrival delay")
STANDS = re.compile(r"\b(?:until|till|to|through)\s+([01]\d|2[0-3])([0-5]\d)Z\b", re.I)
OTHER = re.compile(r"(?<!until )(?<!till )(?<!to )(?<!through )\b\d{4}Z\b", re.I)
OVER = re.compile(r"(?<!not )(?<!not yet )(?<!never )\b(?:cancel+ed|lifted|expired|terminated|ended|released|re-?opened|no\s+longer)\b", re.I)


@dataclass
class Told:
    text: str
    disrupted: bool
    minutes: int | None
    reason: str | None = None
    more: dict = field(default_factory=dict)


def at(hour, minute):
    return int(hour) * 60 + int(minute)


def shown(minutes):
    return f"{minutes // 60 % 24:02d}:{minutes % 60:02d}"


def only(match):
    return next(group for group in match.groups() if group)


def turnaround(question):
    """The aircraft lands late, needs its time on the ground, and leaves when it is ready but never before its own time."""
    lands, leaves, late, ground = LANDS.search(question), LEAVES.search(question), LATE.search(question), GROUND.search(question)
    if not (lands and leaves and late and ground) or HOURS.search(question) or len(TIME.findall(question)) != 2 or len(MINUTES.findall(question)) != 2:
        return None
    planned, down = at(*leaves.groups()), at(*lands.groups())
    planned += 1440 if planned < down else 0   # leaves after midnight
    lost, need = int(only(late)), int(only(ground))
    ready = down + lost + need
    departs = max(planned, ready)
    behind, zone = departs - planned, " UTC" if re.search(r"\d\s?(?:UTC|GMT|Z)\b", question) else ""
    put = " ".join(part for part in re.split(r"(?<=[.?!])\s", question) if part.endswith("?"))
    steps = f"it lands at {shown(down + lost)} ({shown(down)} plus {lost} minutes) and needs {need} minutes on the ground"
    then = f"{behind} minutes after its planned {shown(planned)}" if behind else "on time"
    if READY.search(put):
        text = f"The aircraft is ready at {shown(ready)}{zone}: {steps}. It can leave at {shown(departs)}{zone}, {then}."
    elif KNOCK.search(put):
        text = f"The next departure is {behind} minutes late: it can leave at {shown(departs)}{zone} instead of {shown(planned)}, because {steps}."
        text = text if behind else f"The next departure is not delayed: the aircraft is ready at {shown(ready)}{zone}, before {shown(planned)}, because {steps}."
    else:
        text = f"The earliest next departure is {shown(departs)}{zone}, {then}: {steps}, so it is ready at {shown(ready)}{zone}."
    return Told(text, behind > 0, behind, "late arrival of the aircraft" if behind else None, {"ready_at": shown(ready), "departs_at": shown(departs)})


def updates(question):
    """The newest of several updates decides: the delay against the planned time, the reason, and the gate that was named last."""
    planned, marks = PLANNED.search(question), list(SENT.finditer(question))
    if not planned or len(marks) < 2 or any(m.start() <= planned.start() < m.end() for m in marks):
        return None
    rows = []
    for index, mark in enumerate(marks):
        stop = marks[index + 1].start() if index + 1 < len(marks) else len(question)
        part = re.split(r"[.;?!](?:\s|$)|\n", question[mark.end():stop])[0]
        new, gate = NEW.search(part), GATE.search(part)
        if not new or len(TIME.findall(part)) != 1:
            return None
        why = GATE.sub("", NEW.sub("", part)).strip(" ,.-")
        rows.append((at(mark[1], mark[2]), at(new[1], new[2]), re.sub(r"\s*,\s*,\s*", ", ", why), gate[1].upper() if gate else None))
    if len(TIME.findall(question)) != 1 + 2 * len(rows) or len({row[0] for row in rows}) != len(rows):
        return None
    rows.sort()
    sent, new, why, _ = rows[-1]
    gate = next((row[3] for row in reversed(rows) if row[3]), None)
    start = at(planned[1], planned[2])
    late = new - start if new >= start else new + 1440 - start
    if late > 720:   # half a day "earlier": an early departure is no delay
        return None
    text = f"The delay is {late} minutes: the newest update, sent at {shown(sent)}, moves the departure from {shown(start)} to {shown(new)}"
    text += "." + (f" The reason given is {why}." if why else "") + (f" The gate is now {gate}." if gate else "")
    return Told(text, late > 0, late, why or None, {"departs_at": shown(new), "gate": gate})


def notices(question):
    """Whether a stop or closure of the log is in force at the time asked: a later notice that ends it counts, one after that time does not."""
    asked = next(iter(sorted(AS_OF.finditer(question), key=lambda m: (not m[0].lower().startswith("as"), -m.start()))), None)
    kind = next((kind for kind in KINDS[:3] if re.search(rf"\b{kind}", question[asked.start():] if asked else "", re.I)), None)
    rows = [(at(m[1], m[2]), re.split(r"\b(?:as\s+of|at)\s+\d{4}Z", m[3], flags=re.I)[0]) for m in NOTICE.finditer(question) if not asked or m.start() != asked.start(1)]
    rows = sorted((when, said) for when, said in rows if kind and re.search(rf"\b{kind}", said, re.I))
    if not asked or not kind or not rows or any(OTHER.search(said) for _, said in rows) or len({when for when, _ in rows}) != len(rows):
        return None
    moment = at(asked[1], asked[2])
    known = [row for row in rows if row[0] <= moment]
    stamp = lambda when: f"{when // 60:02d}{when % 60:02d}Z"  # noqa: E731
    if not known:
        return Told(f"No, no {kind} was in force at {stamp(moment)}: the first notice came at {stamp(rows[0][0])}.", False, None)
    when, said = known[-1]
    if OVER.search(said):
        began = next((stamp(row[0]) for row in reversed(known[:-1]) if not OVER.search(row[1])), None)
        rest = re.search(r"\bresidual\s+delays?[^.;'\"]*", said, re.I)
        tail = f" {rest[0][0].upper()}{rest[0][1:].strip()} may still occur." if rest else ""
        return Told(f"No, the {kind}{f' of {began}' if began else ''} was cancelled at {stamp(when)}, so none is in force at {stamp(moment)}.{tail}", False, None)
    if (end := STANDS.search(said)) and when <= at(end[1], end[2]) < moment:
        return Told(f"No, the {kind} announced at {stamp(when)} ran until {stamp(at(end[1], end[2]))}, so none is in force at {stamp(moment)} by this log.", False, None)
    why = re.split(r"[.;]", said.split(":", 1)[-1])[0].strip()
    return Told(f"Yes, the {kind} announced at {stamp(when)} is still in force at {stamp(moment)}: {why}.", True, None, why)


def read(question):
    """The Told of a question that brings its own case, or None."""
    return turnaround(question) or notices(question) or updates(question)
