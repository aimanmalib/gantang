"""The first and the last delivery day of a window that the question states, with its collection time, its cut-off and its signature rule."""
import datetime as dt
import re

CUT_OFF = re.compile(r"\bcut-?\s?off\b[^.;\d]{0,20}(?P<h>\d{1,2}):(?P<m>\d\d)|(?<![\d:])(?P<h2>\d{1,2}):(?P<m2>\d\d)\s+cut-?\s?off\b", re.I)
CLOCK = re.compile(r"(?<![\d:])(\d{1,2}):(\d\d)(?![\d:])")
BOTH = re.compile(r"\b(?:first|earliest)\b[^.?;]{0,30}\b(?:last|latest)\b|\bdelivery\s+dates\b|\bdate\s+range\b|\bbetween\s+which\s+dates\b", re.I)
SIGN = re.compile(r"\bsignature\b(?:\s+(?:on|at|upon)\s+delivery)?(?:\s+(?:rule|required))?\s*(?::|=|\bis\b)?\s*"
                  r"(no|yes|not\s+(?:required|needed)|required|needed|none)\b", re.I)


def shown(day):
    return f"{day:%A} {day.day} {day:%B %Y}"


def ahead(day, count, weekdays):
    while count > 0:
        day += dt.timedelta(days=1)
        count -= not weekdays or day.weekday() < 5
    return day


def read(question, own, days):
    """(sentence, {shipped, earliest, latest}) for a question that asks for both days, or None. `own` = (fewest, most, only weekdays), `days` = the dates it names."""
    low, high, weekdays = own
    if low is None or len(set(days)) != 1 or not BOTH.search(question):
        return None
    cut, clocks = CUT_OFF.search(question), []
    for m in CLOCK.finditer(question):
        if not cut or not cut.start() <= m.start() < cut.end():
            clocks.append((int(m[1]), int(m[2])))
    if cut and len(clocks) != 1:
        return None
    start, why = days[0], ""
    if cut:
        hour, minute = int(cut["h"] or cut["h2"]), cut["m"] or cut["m2"]
        late = clocks[0] > (hour, int(minute))
        why = f", collected at {clocks[0][0]:02d}:{clocks[0][1]:02d}, {'after' if late else 'before'} the {hour:02d}:{minute} cut-off"
        start = ahead(start, 1, weekdays) if late else start
    elif weekdays and start.weekday() > 4:
        start = ahead(start, 1, True)
    window = {"shipped": days[0], "counted_from": start, "earliest": ahead(start, low, weekdays), "latest": ahead(start, high, weekdays)}
    text = (f"First delivery date {shown(window['earliest'])}, last {shown(window['latest'])}: {low} to {high} {'business ' if weekdays else ''}days from "
            f"{shown(start)}{why}.")
    if sign := SIGN.search(question):
        text += " No signature is required." if sign[1].lower() in ("no", "none", "not required", "not needed") else " A signature is required on delivery."
    return text, window
