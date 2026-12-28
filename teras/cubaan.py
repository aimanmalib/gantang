"""The availability that a count of checks gives: "5,760 checks over 20 days, 23 of them failed", with or without a target."""
import re
from decimal import Decimal

from teras.arah import STARTS, asked

WORDS = {word: at for at, word in enumerate("no one two three four five six seven eight nine ten eleven twelve".split())} | {"none": 0, "zero": 0}
N = rf"(?<![\w.,-])(\d{{1,3}}(?:,\d{{3}})+|\d+|{'|'.join(WORDS)})(?![\w%]|[.,]\d)"
CHECKS = r"(?:checks?|probes?|pings?|polls?|heartbeats?|samples?)"
BAD = r"(?:fail\w*|timed out|time-?outs?|errors?|errored|unsuccessful|unanswered|missed|went unanswered|did not (?:answer|respond|pass|succeed))"
GOOD = r"(?:succe\w+|passed|ok|answered|good|healthy|were up|responded|came back)"
SAID = r"(?:\s+(?:of\s+(?:them|these|those|which)|have|had|has|was|were|came|back|as|an|a|returned|gave)){0,3}"
SHARE = re.compile(rf"{N}\s+(?:{BAD}\s+)?(?:{CHECKS}\s+)?(?:out\s+of|of|in)\s+(?:(?:the|our|all|a|total|of)\s+){{0,3}}{N}\s+(?:[a-z-]+\s+){{0,2}}?{CHECKS}", re.I)
TOTAL = re.compile(rf"{N}\s+(?:(?!of\b|{BAD}|{GOOD})[a-z-]+\s+){{0,2}}?{CHECKS}\b(?!{SAID}\s+(?:{BAD}|{GOOD})\b)", re.I)
LOST, WELL = (re.compile(rf"{N}{SAID}\s+(?:{CHECKS}\s+)?{SAID}\s*{word}\b", re.I) for word in (BAD, GOOD))
BOTH = re.compile(rf"{N}{SAID}\s+{BAD}(?:\s+[a-z]+){{0,3}}?,?\s+and\s+{N}(?!\s+of\b){SAID}\s*{BAD}", re.I)
MAY = re.compile(r"\bhow many\b[^?]*\b(?:may|can|could|allow\w*|permit\w*|afford)\b", re.I)
NO_LOSS = re.compile(rf"\b(?:none|not one|not a single one)\b[^.?!]{{0,30}}\b(?:{BAD})\b", re.I)
EVERY = re.compile(r"\b(?:every|each|once (?:a|per|every)|one (?:check|probe|ping) (?:a|per|every))\s+(?:(\d+)[\s-]+)?(second|minute|hour)s?\b", re.I)
LASTED = re.compile(r"\b(\d+|" + "|".join(list(WORDS)[1:-2]) + r")[\s-]+(day|week|hour)s?\b", re.I)
SECONDS = {"second": 1, "minute": 60, "hour": 3600, "day": 86400, "week": 604800}
TARGET = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*(?:%|percent\b|per cent\b)", re.I)
OTHER = re.compile(r"https?://\S+|\b\S+\.\S*[a-z]\S*|\b(?:19|20)\d\d\b|\b\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*|"
                   r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2}\b|\b\d+[\s-]+(?:second|minute|hour|day|week|month)s?\b|\d[\d.]*\s*(?:%|percent)|"
                   r"\b(?:http|status|code|error)\s+(?:an?\s+)?[1-5]\d\d\b|\bv\d\S*", re.I)
FIGURE = re.compile(r"(?<![\w.,])\d[\d,]*(?:\.\d+)?(?!\w)")
UNDER = re.compile(r"\b(?:miss\w*|below|under|breach\w*|violat\w*|short of|less than|broke\w*)\b", re.I)


def number(text):
    return WORDS[text.lower()] if text.lower() in WORDS else int(text.replace(",", ""))


def show(value):
    return f"{value:.4f}".rstrip("0").rstrip(".")


def planned(text):
    """The number of checks that a fixed pace over a named time gives ("every 5 minutes for 30 days"), or None."""
    pace, length = EVERY.search(text), LASTED.search(EVERY.sub(" ", text))
    if not pace or not length:
        return None
    return number(length[1]) * SECONDS[length[2].lower()] // (int(pace[1] or 1) * SECONDS[pace[2].lower()] or 1)


def counts(text):
    """(checks that failed, all checks, how the total was found), or None when one of the two is not there."""
    if m := SHARE.search(text):
        one, all_ = number(m[1]), number(m[2])
        after = text[m.end():m.end() + 40]
        well = re.search(rf"\b{GOOD}\b", after, re.I) and not re.search(rf"\b{BAD}\b", after + m.group(), re.I)
        lost = re.search(rf"\b{BAD}\b", m.group() + after, re.I)
        return (all_ - one if well else one, all_, "") if well or lost else None
    total, how = TOTAL.search(text), ""
    all_ = number(total[1]) if total else planned(text)
    if not all_:
        return None
    if not total:
        how = f"{all_:,} checks follow from the pace and the time in the question"
    rest = text[:total.start()] + " ; " + text[total.end():] if total else text
    lost, well = [number(m[1]) for m in LOST.finditer(rest)], [number(m[1]) for m in WELL.finditer(rest)]
    if len(lost) == 2 and BOTH.search(rest):   # "three timed out and two returned an error"
        return sum(lost), all_, "; ".join(filter(None, [how, f"{lost[0]:,} and {lost[1]:,} failures are added"]))
    if len(lost) == 1 or (not lost and NO_LOSS.search(rest)):
        return (lost or [0])[0], all_, how
    return (all_ - well[0], all_, how) if len(well) == 1 and not lost else None


def allowance(text):
    """(checks that may fail, all checks, target) for "how many of 5,760 checks may fail at 99.5%?", or None."""
    total, targets = TOTAL.search(text), [Decimal(m[1]) for m in TARGET.finditer(text) if Decimal(m[1]) <= 100]
    all_ = number(total[1]) if total else planned(text)
    return (int(all_ * (100 - targets[0]) / 100), all_, targets[0]) if all_ and len(targets) == 1 and MAY.search(text) else None


def availability(text):
    """{sentence, uptime, failed, checks, target, met, notes, unread} from a question that counts its checks, or None."""
    if not (held := counts(text)):
        return None
    failed, checks, how = held
    if not 0 <= failed <= checks:
        return None
    uptime = Decimal(100) * (checks - failed) / checks
    targets = [Decimal(m[1]) for m in TARGET.finditer(text) if Decimal(m[1]) <= 100]
    used = {failed, checks, checks - failed}
    unread = [m.group() for m in FIGURE.finditer(OTHER.sub(" ", text)) if Decimal(m.group().replace(",", "").rstrip(".")) not in used]
    said = f"{failed:,} of {checks:,} checks failed"
    put = asked(text)
    if len(targets) != 1:
        judged = [f"{'meets' if uptime >= t else 'misses'} the {show(t)}% target" for t in targets]
        sentence = f"The availability is {show(uptime)}%{', which ' + ' and '.join(judged) if judged else ''}: {said}."
        return {"sentence": sentence, "uptime": uptime, "failed": failed, "checks": checks, "target": None, "met": None, "notes": [how] if how else [], "unread": unread}
    target, met = targets[0], uptime >= targets[0]
    allowed = int(checks * (100 - target) / 100)
    lead = f"{'Yes' if met != bool(UNDER.search(put)) else 'No'}, the" if STARTS.match(put) else "The"
    sentence = f"{lead} availability is {show(uptime)}%, which {'meets' if met else 'misses'} the {show(target)}% target: {said}, and the target allows {allowed:,}."
    return {"sentence": sentence, "uptime": uptime, "failed": failed, "checks": checks, "target": target, "met": met, "notes": [how] if how else [], "unread": unread}
