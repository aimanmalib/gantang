"""Availability from a monitor's log that stands in the question: two servers that share a service, a rule about how many regions must fail, probes counted per place, and
an endpoint that flips between answers. A figure without a part in the sum stops the reading; the address named is then asked, or nothing is told."""
import re
from decimal import Decimal

from teras.janji import SPELLED, number, seconds, shown

TIME = r"(\d+(?:\.\d+)?)\s*(?:of\s+(?:those|these|the|them|which)\s+)?(minutes?|mins?|hours?|hrs?|h|seconds?|secs?|s)\b"
PERIOD = re.compile(r"\b(?:over|for|during|across|within|in)\s+(?:the\s+)?(?:past\s+|last\s+|previous\s+|whole\s+)?(\d+|one|a|two|three|seven)[- ]*(hours?|h|days?|weeks?)\b"
                    r"|\b(\d+)[- ](hour|day)\s+(?:window|period|log|day)\b", re.I)
GOAL = re.compile(r"(\d{2,3}(?:\.\d+)?)\s*(?:%|percent\b)", re.I)
THING = r"(?:servers?|nodes?|hosts?|instances?|sites?|replicas?|machines?|gateways?|load balancers?|datacent(?:er|re)s?|links?)"
ONE_DOWN = re.compile(rf"\b{THING}\s+([A-Z]|\d|one|two)\b(?:\s+(?!{THING})[a-z]+){{0,4}}\s+(?:for\s+)?{TIME}", re.I)
BOTH_DOWN = re.compile(rf"\b(?:both|the two|together|simultaneously|at once|overlap\w*)\b[^.;\d]{{0,60}}?{TIME}"
                       rf"|{TIME}[^.;\d]{{0,40}}?\b(?:both|overlap\w*|at once|at the same time)\b", re.I)
NEEDS_BOTH_DOWN = re.compile(r"\b(?:down|offline|unavailable|out)\s+(?:only\s+)?(?:while|when|if)\s+(?:both|the two|all|neither)\b|\bonly\s+(?:while|when|if)\s+both\b"
                             r"|\bup\s+(?:while|when|if|as long as)\s+(?:either|at least one|one|any)\b", re.I)
NEEDS_ONE_DOWN = re.compile(r"\b(?:down|offline|unavailable|out)\s+(?:while|when|if|whenever)\s+(?:either|any|at least one|one)\b|\b(?:needs|requires)\s+both\b"
                            r"|\bup\s+only\s+(?:while|when|if)\s+both\b", re.I)
PLACES = r"(?:regions?|locations?|places?|probes?|vantage points?|sites?|cities)"
SOME = rf"(?:(?P<exact>only|exactly|just)\s+)?(?P<low>\d|{'|'.join(SPELLED)}|at least (?:\d|{'|'.join(SPELLED)})|all(?: \w+)?)(?P<more>\s+or\s+more)?(?:\s+{PLACES})?"
BUCKET = re.compile(rf"(?:\b(?:in|for|during)\s+)?(\d+)\s*(?:minutes?|mins?|checks?)\s+(?:of\s+)?(?:with\s+)?{SOME}"
                    rf"\s+(?:were\s+|was\s+|had\s+)?(?:fail\w*|down|unreachable|offline)", re.I)
QUORUM = re.compile(rf"\b(?:down|failed|an outage|unavailable)\s+(?:only\s+)?(?:if|when|where)\s+(?:at\s+least\s+)?(\d|{'|'.join(SPELLED)}|any)"
                    rf"(\s+or\s+more)?(?:\s+\w+)?\s+{PLACES}", re.I)
REGIONS = re.compile(rf"\b(?:from|in|across|by)\s+(\d|{'|'.join(SPELLED)})\s+{PLACES}\b", re.I)
ROW = re.compile(r"(?:^|[:;,.?]\s*)(?:and\s+|from\s+)?([A-Z][\w'’.-]*(?:\s+[A-Z][\w'’.-]*){0,3})\s*[:,(]?\s*(\d[\d,]*)\s+(?:probes?|checks?|requests?|pings?|polls?)\s*,?\s*"
                 r"(?:of\s+which\s+|with\s+)?"
                 r"(\d[\d,]*|none|no)\s+(?:of\s+them\s+)?(?:fail\w*|errors?|timed\s+out|lost)(?:\s*,?\s*(?:and\s+)?(?:(?:median|average|mean|avg)\s+)?(handshake|latency|response\s+time|rtt|ping)?"
                 r"\s*(?:of\s+|:\s*)?(\d+(?:\.\d+)?)\s*ms)?")
COUNTED = re.compile(r"\b[A-Z][\w'’-]+[:,]?\s+\d[\d,]*\s+(?:probes|checks|requests|pings|polls)\b")
SLOWEST, FASTEST = re.compile(r"\bslowest\b|\bhighest latency\b", re.I), re.compile(r"\bfastest\b|\blowest latency\b", re.I)
FLIPS = re.compile(r"\b(?:alternat\w+|flip\w*|toggl\w+|flapp?\w*|switch\w*\s+between|oscillat\w+)\b", re.I)
CODES = re.compile(r"(?<![\d.:])([1-5]\d\d)(?!\d|[.:]\d|\s*(?:ms|min|sec|hour|check|probe))")
LEFT = re.compile(r"(?<![\w.,-])\d[\d,]*(?:\.\d+)?(?![\w%]|\.\d)")
DATED = re.compile(r"\b\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*(?:\s+\d{4})?\b"
                   r"|\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2}(?:,?\s+\d{4})?\b"
                   r"|\b\d{4}-\d\d-\d\d\b|https?://\S+|\b[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}\S*", re.I)


def period(text):
    """The length of the log in seconds, or None without exactly one."""
    held = {number({"a": "one"}.get((m[1] or m[3]).lower(), m[1] or m[3])) * {"h": 3600, "d": 86400, "w": 604800}[(m[2] or m[4])[0].lower()] for m in PERIOD.finditer(text)}
    return held.pop() if len(held) == 1 else None


def goal(text):
    held = {Decimal(m[1]) for m in GOAL.finditer(text) if Decimal(m[1]) <= 100}
    return held.pop() if len(held) == 1 else None


def unused(text, *patterns):
    """True when a figure is left that none of the patterns takes: the log then says something that was not read."""
    text = DATED.sub(" ", text)
    for pattern in patterns:
        text = pattern.sub(" ", text)
    return bool(LEFT.search(text))


def judged(up, down, whole, target, how):
    """(sentence, uptime, target, met or None)"""
    met = None if target is None else up >= target
    side = "" if met is None else f", which {'meets' if met else 'misses'} the {shown(target, 4)}% target"
    return f"{'' if met is None else 'Yes, the ' if met else 'No, the '}{'The ' if met is None else ''}uptime is {shown(up, 4)}%{side}: {how}.", up, target, met


def two_servers(text):
    held, both, whole = {m[1].upper(): seconds(m[2], m[3]) for m in ONE_DOWN.finditer(text)}, BOTH_DOWN.search(PERIOD.sub(" ", ONE_DOWN.sub(" ", text))), period(text)
    apart, either = bool(NEEDS_BOTH_DOWN.search(text)), bool(NEEDS_ONE_DOWN.search(text))
    if len(held) != 2 or not both or not whole or apart == either or unused(text, ONE_DOWN, BOTH_DOWN, PERIOD, GOAL):
        return None
    shared = seconds(both[1] or both[3], both[2] or both[4])
    if shared > min(held.values()) or max(held.values()) > whole:
        return None
    down = shared if apart else sum(held.values()) - shared
    why = "only the time when both were offline counts" if apart else "the time when either was offline counts, the shared part once"
    return judged(100 * (1 - Decimal(down) / Decimal(whole)), down, whole, goal(text),
                  f"{shown(Decimal(down) / 60)} of {shown(Decimal(whole) / 60)} minutes were down, because {why}")


def by_quorum(text):
    rule, whole, found = QUORUM.search(text), period(text), list(BUCKET.finditer(QUORUM.sub(" ", text)))
    if not rule or not whole or not found or not re.search(r"\b(?:each|every|once a|per)\s+minute\b", text, re.I) or unused(text, BUCKET, QUORUM, PERIOD, GOAL, REGIONS):
        return None
    least, regions, down = 1 if rule[1].lower() == "any" else int(number(rule[1])), REGIONS.search(text), 0
    for m in found:
        word = m["low"].lower().removeprefix("at least ")
        low = int(number(regions[1])) if word.startswith("all") and regions else None if word.startswith("all") else int(number(word))
        open_top = bool(m["more"]) or m["low"].lower().startswith("at least")
        if low is None or (open_top and low < least):   # "one or more failed" does not say in how many minutes two did
            return None
        down += int(m[1]) if low >= least else 0
    if down * 60 > whole:
        return None
    how = f"{down:,} of {int(whole // 60):,} minutes were down, counting only minutes in which at least {least} region{'s' * (least > 1)} failed"
    return judged(100 * (1 - Decimal(down) * 60 / Decimal(whole)), down, whole, goal(text), how)


def by_place(text):
    rows = [(re.sub(r"^(?:From|And|In)\s+", "", m[1]), int(m[2].replace(",", "")),
             0 if m[3].lower() in ("no", "none") else int(m[3].replace(",", "")), m[5] and Decimal(m[5])) for m in ROW.finditer(text)]
    if len(rows) < 2 or any(lost > every or not every for _, every, lost, _ in rows) or unused(text, ROW, PERIOD, GOAL):
        return None
    every, lost = sum(row[1] for row in rows), sum(row[2] for row in rows)
    sentence, up, target, met = judged(100 * (1 - Decimal(lost) / every), lost, every, goal(text), f"{lost:,} of {every:,} probes failed over {len(rows)} places")
    for asked, pick, word in ((SLOWEST, max, "slowest"), (FASTEST, min, "fastest")):
        if asked.search(text):
            if any(row[3] is None for row in rows):
                return None
            place = pick(rows, key=lambda row: row[3])
            sentence += f" The {word} place is {place[0]} at {shown(place[3])} ms."
    return sentence, up, target, met


def flipping(text):
    codes = CODES.findall(text)
    if not FLIPS.search(text) or len(set(codes)) != 2 or not any(code < "400" for code in codes) or not any(code >= "500" for code in codes):
        return None
    good, bad = sorted(set(codes))
    return (f"Degraded: the endpoint is flapping. It answers every other probe with HTTP {bad}, so about 50% of the probes fail; it is neither up nor fully down. The same "
            f"pattern in every region points to the service itself, for example one of two backends that returns {bad} while the other returns "
            f"{good}."), Decimal(50), None, None


def half_read(text):
    """True when checks are counted for several places but not all of them fit the form of a row: the count of one place is not the whole."""
    return len(COUNTED.findall(text)) > 1 and not by_place(text)


def read(text):
    """(sentence, uptime in percent, target or None, whether it is met or None) from the log in the question, or None."""
    return two_servers(text) or by_quorum(text) or by_place(text) or flipping(text)
