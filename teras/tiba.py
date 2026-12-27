"""The figures a question about a journey brings with it: times that are stated, stops and delays, a distance and a speed, the hour of departure.

Narrow reading (KG12): each time in the question must be recognised as the journey itself, as something added to it or taken from it, or as the limit
that is asked about. One that is none of these is named in `unread`, and then no figure of the question is used.
"""
import re
from dataclasses import dataclass

MILE = 1.609344  # km
KNOT = 1.852     # km/h
SPEED = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(km/h|kmh|kph|km per hour|kilomet(?:er|re)s (?:per|an) hour|mph|mi/h|miles (?:per|an) hour|knots?|kn)\b", re.I)
LENGTH = re.compile(r"(\d[\d,]*(?:\.\d+)?)[\s-]*(nautical miles?|nmi|km|kms|kilomet(?:er|re)s?|mi|miles?)\b", re.I)
WITHIN = re.compile(r"\b(?:in|within|under|less than)\s+(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?)\b", re.I)
YES_NO = re.compile(
    r"(?:^|[.;?!,]\s+)\W*(?:can|could|is|are|will|would|do|does)\b|(?<!when )(?<!time )(?<!long )(?<!how )\b(?:can|could|will|would)\s+(?:I|we|it|he|she|they|you)\b", re.I)
WORDS = {word: str(number) for number, word in enumerate("one two three four five six seven eight nine ten".split(), 1)}
COUNTED = re.compile(rf"\b({'|'.join(WORDS)})(?=[\s-]+(?:hours?|minutes?|and\s+a\s+half\s+hours)\b)(?!\s+hour\s+and\s+a\s+half)", re.I)
SPELLED = (
    (re.compile(r"\b(?:an|one)\s+hour\s+and\s+a\s+half\b", re.I), "90 minutes"),
    (re.compile(r"\b(?:a\s+quarter|quarter)\s+of\s+an\s+hour\b", re.I), "15 minutes"),
    (re.compile(r"\bhalf\s+(?:an|a|1)\s+hour\b|\ba?\s?half[\s-]hour\b", re.I), "30 minutes"),
    (re.compile(r"\b(\d+)\s+and\s+a\s+half\s+hours\b", re.I), r"\1.5 hours"),
    (re.compile(r"\ban\s+hour\b", re.I), "1 hour"),
)
HOUR, MINUTE = r"(?:hours?|hrs?|h)(?![a-z])", r"(?:minutes?|mins?|m)(?![a-z])"
TIME = re.compile(
    rf"(?<![\d.,:/])(\d{{1,3}}(?:\.\d+)?)[\s-]?{HOUR}(?:\s?(?:,|and)?\s?(\d{{1,2}})[\s-]?{MINUTE})?"
    rf"|(?<![\d.,:/])(\d{{1,4}}(?:\.\d+)?)[\s-]?(?:minutes?|mins?)\b", re.I)
RANGE = re.compile(rf"(?<![\d.,:])\d+(?:\.\d+)?\s?(?:-|–|to|or)\s?\d+(?:\.\d+)?[\s-]?(?:{HOUR}|{MINUTE})", re.I)
PERCENT = re.compile(r"(\d{1,3}(?:\.\d+)?)\s?(?:%|percent\b)", re.I)
MORE_AFTER = re.compile(
    r"\s*(?:of\s+)?(?:(?!with\b|plus\b|and\b|but\b)[a-z]+\s+){0,2}?"
    r"(?:delays?|stops?|stopover|breaks?|rest|pause|layover|transfer|buffer|longer|more|extra|late|slower)\b", re.I)
MORE_BEFORE = re.compile(
    r"\b(?:add(?:s|ed|ing)?|plus|extra|additional|delay(?:s|ed)?(?:\s+(?:of|by|is))?|(?:stop|break|pause|rest|layover|transfer|buffer)(?:s|ping)?(?:\s+(?:of|for|takes))?"
    r"|late\s+by)\s+(?:it\s+by\s+|about\s+|another\s+|an?\s+|an?\s+extra\s+|roughly\s+)?$", re.I)
MANY = re.compile(rf"(?<![\d.,:])({'|'.join(WORDS)}|[1-9])\s+(?:x\s+)?$", re.I)
LESS_AFTER = re.compile(r"\s*(?:faster|shorter|less|quicker)\b", re.I)
LESS_BEFORE = re.compile(r"\b(?:saves?|saving|cuts?|shortens?\s+it\s+by)\s+(?:about\s+)?$", re.I)
NOT_THE_WAY = re.compile(r"\s*(?:ago|already|so\s+far|earlier|before|after|every|notice|window|late\s+last)\b", re.I)
EVERY = re.compile(r"\b(?:every|each|after|for\s+the\s+(?:last|past)|already(?:\s+\w+){0,2})\s+$", re.I)
JOURNEY = re.compile(
    r"\b(?:tak(?:e|es|ing)|took|drives?|driving|trips?|journeys?|routes?|travel\w*|eta|duration|shows?|estimat\w+|normal(?:ly)?|typical(?:ly)?|usual(?:ly)?|average|legs?|segments?"
    r"|covers?|away|ride|flight|walk|free[\s-]flow|traffic)\b", re.I)
PARTS = re.compile(r"\b(?:legs?|segments?|then|first|second|followed\s+by|stages?|parts?)\b", re.I)
AT_PRESENT = re.compile(r"\b(?:now|current(?:ly)?|today|live|right\s+now|heavy|rush|peak|(?<!no )(?<!without )(?<!light )traffic)\b", re.I)
AS_A_RULE = re.compile(r"\b(?:normal(?:ly)?|typical(?:ly)?|usual(?:ly)?|without|no\s+traffic|light|free[\s-]flow)\b", re.I)
AVERAGE = re.compile(r"\b(?:averag\w+|steady|constant|(?:driv\w+|travel\w*|moving|going)\s+at)\b", re.I)
AHEAD = re.compile(r"\s*(?:remaining|remain|left|to\s+go|away|from|out)\b", re.I)
BEHIND = re.compile(r"\b(?:covered|driven|travel(?:l)?ed|gone|completed)\s+(?:about\s+)?$", re.I)
WHEN = re.compile(r"\b(?:when|what\s+time|arrival|arrive|eta)\b", re.I)
HOW_LONG = re.compile(r"\b(?:how\s+long|duration|(?:travel|driving|journey)\s+time|how\s+many\s+(?:hours|minutes|seconds))\b", re.I)
O_CLOCK = r"(\d{1,2})(?::([0-5]\d))?\s*([ap]\.?m\b\.?)?(?!\s*(?:%|km|mi|hours?|minutes?|mins?|/|\d))"
CLOCK = rf"(?:at|by|around|before)\s+{O_CLOCK}"
SET_OFF = re.compile(rf"\b(?:leav\w+|left|depart\w*|start\w*|set(?:ting)?\s+off)\b(?:(?!\b(?:arriv|reach|be|get)\w*)[^.?!]){{0,60}}?\b{CLOCK}", re.I)
BE_THERE = re.compile(rf"\b(?:arriv\w+|reach|be|get|make\s+it)\b[^.?!]{{0,60}}?\b{CLOCK}", re.I)
NOW = re.compile(rf"\b(?:it\s?(?:['\u2019]s|is)(?:\s+(?:now|currently))?|now|current(?:\s+local)?\s+time(?:\s+is)?|as\s+of)\s*:?\s+{O_CLOCK}", re.I)


@dataclass(frozen=True)
class Own:
    base: int | None = None      # seconds of the journey itself
    told: str = ""               # how the question gave it
    km: float | None = None
    extra: int = 0               # stops and delays, in seconds
    factor: float = 1.0          # "20% longer"
    speed: float | None = None   # km/h without a distance
    ahead: bool = False          # the figures tell what is left of the way
    unread: tuple = ()

    @property
    def changes(self):
        return bool(self.extra or self.factor != 1 or self.speed)

    def total(self, seconds):
        return round(seconds * self.factor) + self.extra

    def added(self):
        """", 20% more, plus 25 min": what the question adds to the journey."""
        share = f", {abs(self.factor - 1) * 100:g}% {'more' if self.factor > 1 else 'less'}" if self.factor != 1 else ""
        return share + (f", {'plus' if self.extra > 0 else 'less'} {spell(abs(self.extra))}" if self.extra else "")


def spell(seconds):
    hours, minutes = divmod(round(seconds / 60), 60)
    return " ".join(part for part in (f"{hours} h" if hours else "", f"{minutes} min" if minutes or not hours else "") if part)


def in_words(seconds, question=""):
    """"4 hours 8 minutes (14,902 seconds)". The hours come first, as people say it, unless the question asks for seconds (D65)."""
    hours, minutes = divmod(round(seconds / 60), 60)
    parts = [f"{count} {unit}{'' if count == 1 else 's'}" for count, unit in ((hours, "hour"), (minutes, "minute")) if count or (unit == "minute" and not hours)]
    told, exact = " ".join(parts), f"{seconds:,} seconds"
    return f"{exact} (about {told})" if re.search(r"\bin\s+seconds\b|\bhow\s+many\s+seconds\b", question, re.I) else f"{'' if seconds % 60 == 0 else 'about '}{told} ({exact})"


def number(text):
    return float(text.replace(",", ""))


def in_figures(text):
    text = COUNTED.sub(lambda word: WORDS[word[1].lower()], text)
    for pattern, figure in SPELLED:
        text = pattern.sub(figure, text)
    return text


def distance_of(text):
    """(km or None, whether it is what is left of the way, how it was written). Two lengths are one when they agree ("300 miles (483 km)")."""
    nothing = None, False, ""
    held = {"left": [], "done": [], "whole": []}
    for match in LENGTH.finditer(text):
        unit = match[2].lower()
        km = number(match[1]) * (KNOT if unit[0] == "n" else MILE if unit.startswith("mi") else 1)
        kind = "left" if AHEAD.match(text, match.end()) else "done" if BEHIND.search(text[:match.start()]) else "whole"
        held[kind].append((km, match.group()))
    if any(rows and max(rows)[0] > 1.02 * min(rows)[0] for rows in held.values()) or any(km <= 0 for rows in held.values() for km, _ in rows):
        return nothing
    left, done, whole = (rows[0] if rows else None for rows in held.values())
    if left:
        return left[0], bool(done or whole or re.search(r"\b(?:now|currently|remaining|left|to\s+go)\b", text, re.I)), left[1]
    if done:
        rest = whole[0] - done[0] if whole else 0
        return (rest, True, f"{rest:,.4g} km") if rest > 0 else nothing
    return (whole[0], False, whole[1]) if whole else nothing


def speed_of(text):
    held = {round(number(match[1]) * (KNOT if match[2][:2].lower() == "kn" else MILE if match[2][0] in "mM" else 1), 6) for match in SPEED.finditer(text)}
    return held.pop() if len(held) == 1 and min(held) > 0 else None


def read(question):
    """The figures of the question as an Own. Nothing stated gives an empty one."""
    text = in_figures(question)
    if YES_NO.search(text) and "?" in text:   # "can I get there in 3 hours?" asks about the limit
        text = WITHIN.sub(" ", text)
    speed, plain = speed_of(text), SPEED.sub(" ", text)
    km, ahead, length = distance_of(plain)
    times, rates, unread = [], 1.0, [match.group() for match in RANGE.finditer(plain)]
    extra, end = 0, 0
    for match in TIME.finditer(plain):
        seconds = round((float(match[1]) * 3600 + int(match[2] or 0) * 60) if match[1] else float(match[3]) * 60)
        since = max(end, *(plain.rfind(mark, 0, match.start()) + 1 for mark in ("? ", "! ", ". ", "; ")))
        before, after = plain[since:match.start()], re.split(r"[,;?!]|\.\s|\b(?:and|but|plus)\b|\d", plain[match.end():])[0]
        end = match.end()
        if NOT_THE_WAY.match(after) or EVERY.search(before):
            unread.append(match.group())
        elif MORE_AFTER.match(after) or MORE_BEFORE.search(before):
            many = MANY.search(before)    # "two 15-minute breaks"
            extra += seconds * int(WORDS.get(many[1].lower(), many[1]) if many else 1)
        elif LESS_AFTER.match(after) or LESS_BEFORE.search(before):
            extra -= seconds
        elif JOURNEY.search(before) or JOURNEY.search(after) or (km and re.search(r"\bin\s+$", before)):
            times.append((seconds, before.rpartition(", ")[2] + " | " + after))
        else:
            unread.append(match.group())
    for match in PERCENT.finditer(plain):
        share = float(match[1]) / 100
        if re.match(r"\s*(?:longer|more\s+time|extra|slower(?!\s+speed))\b", plain[match.end():], re.I) or re.search(
                r"\b(?:adds?|adding|increas\w+\s+(?:it\s+|the\s+\w+(?:\s+time)?\s+)?by|extra)\s+(?:about\s+)?$", plain[:match.start()], re.I):
            rates *= 1 + share
        elif re.match(r"\s*(?:shorter|less\s+time)\b", plain[match.end():], re.I):
            rates *= 1 - share
        else:
            unread.append(match.group())
    base, told = whole_of(times, plain)
    if times and base is None or base and speed and km and abs(base - km / speed * 3600) > 0.05 * base:
        unread += [spell(seconds) for seconds, _ in times]
    if base is None and not times:
        if km and speed:
            base, told = round(km / speed * 3600), f"{length} at {SPEED.search(text).group()}"
        elif not unread and (seconds := between_hours(plain)):
            base, told = seconds, "from the hour of departure to the hour of arrival"
    if unread or rates <= 0 or (base and base * rates + extra <= 0):
        return Own(unread=tuple(dict.fromkeys(unread)) or (spell(abs(extra)),))
    return Own(base, told, km if base else None, extra, rates, speed if not base and AVERAGE.search(text) and "limit" not in text.lower() else None, ahead)


def whole_of(times, text):
    """(seconds, how) of the times that tell the journey: one, the legs added up, or the present one beside the usual one."""
    held = list(dict.fromkeys(seconds for seconds, _ in times))
    if len(held) == 1 and (len(times) == 1 or not PARTS.search(text)):
        return held[0], f"{spell(held[0])} stated in the question"
    if len(times) > 1 and PARTS.search(text):
        return sum(seconds for seconds, _ in times), " plus ".join(spell(seconds) for seconds, _ in times)
    present = {seconds for seconds, words in times if AT_PRESENT.search(words) and not AS_A_RULE.search(words)}
    return (present.pop(), "the time stated for now") if len(present) == 1 else (None, "")


def minutes_of(match):
    """Minutes since midnight of a clock time, or None: a bare "at 8" does not say which half of the day."""
    hour, half = int(match[1]), (match[3] or "").lower()[:1]
    if hour > (12 if half else 23) or (half and not hour) or not (half or match[2]):
        return None
    return (hour % 12 + 12 * (half == "p") if half else hour) * 60 + int(match[2] or 0)


def between_hours(text):
    """Seconds from "leaves at 8:00" to "arrives at 12:30" when the question asks how long that is."""
    off, there = SET_OFF.search(text), re.search(rf"\barriv\w+\s+(?:\w+\s+){{0,4}}?at\s+{O_CLOCK}", text, re.I)
    if not (off and there and HOW_LONG.search(text)) or YES_NO.search(text):
        return None
    begin, end = minutes_of(off), minutes_of(there)
    return (end - begin) % 1440 * 60 or None if None not in (begin, end) else None


def hours_in(question, ahead):
    """(match of the departure, match of the arrival that is asked for)."""
    off, there, now = SET_OFF.search(question), BE_THERE.search(question), NOW.search(question)
    if now and (ahead or not off):
        off = now
    elif ahead:    # the hour at which it left does not tell when the rest of the way begins
        off = None
    return off, there if not (off and there and off.group(1, 2, 3) == there.group(1, 2, 3)) else None


def in_time(question, seconds, ahead=False):
    """"Yes, " or "No, " for "if I leave at 8 am, can I be there by 10 am?", else ""."""
    off, there = hours_in(question, ahead)
    if not (off and there and YES_NO.search(question)):
        return ""
    begin, limit = minutes_of(off), minutes_of(there)
    if None in (begin, limit):
        return ""
    return "Yes, " if begin + round(seconds / 60) <= limit + 1440 * (limit < begin) else "No, "


def clock(question, seconds, start, stop, ahead=False):
    """"; leaving at 8:00 am you arrive ..." when the question gives one hour and asks for the other, else ""."""
    off, there = hours_in(question, ahead)
    given = off or there
    if not given or (off and there and not in_time(question, seconds, ahead)) or not (WHEN.search(question) or (off and there)):
        return ""
    if (begin := minutes_of(given)) is None:
        return ""
    half = given[3]
    days, end = divmod(begin + round(seconds / 60) * (1 if off else -1), 1440)

    def told(minutes):
        return f"{(minutes // 60 - 1) % 12 + 1}:{minutes % 60:02d} {'pm' if minutes >= 720 else 'am'}" if half else f"{minutes // 60:02d}:{minutes % 60:02d}"

    day = "" if not days else f" {abs(days)} day{'s' if abs(days) > 1 else ''} {'later' if days > 0 else 'earlier'}"
    here = (start if off else stop).partition(",")[0]
    whose = f", by the clock of {here}" if here and not here[:1].isdigit() and here[:1] != "-" else ", by the clock of that place" if here else ""
    if off:
        return f"; {'counted from' if ahead else 'leaving at'} {told(begin)} you arrive at about {told(end)}{day}{whose}"
    return f"; to arrive at {told(begin)} leave at about {told(end)}{day}{whose}"
