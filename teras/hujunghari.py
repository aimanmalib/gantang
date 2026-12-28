"""The whole of a day: "by the end of 30 June 2024" is the last second of that day (UTC), and "sent on 30 June 2024" is what happened between its two ends."""
import datetime as dt
import re
from dataclasses import replace

from teras import lalu, tarikh

DAY = r"(?: (?:mon|tues|wednes|thurs|fri|satur|sun)day,?)?"
BEFORE = re.compile(rf"\b(?:(?:end|close) of(?: the)?(?: day)?,?(?: on| of)?|through){DAY}(?: the)?\s*$", re.I)
AFTER = re.compile(r"(?:\s*,?\s*\(?(?:UTC|GMT)\)?)?,?\s*(?:at |by )?(?:the )?(?:end|close) of (?:the |that )?day\b", re.I)
YESTERDAY = re.compile(r"\b(?:end|close) of (?:the day )?yesterday\b", re.I)
UP_TO = re.compile(r"\b(?:by(?! how)|before|until|till|up to|as of|as at|since|had|between|end of|start of|beginning of)\b", re.I)
DONE_IN = re.compile(r"\b(?:did|were|was)\b[^?]{0,120}\b(?:send|sent|make|made|sign|signed|submit|submitted)\b|\b(?:change|differ|gain|lose|grow|move)\w*\b", re.I)
SECOND = dt.timedelta(seconds=1)


def _ended(text, today):
    """The days of the text that are named by their end."""
    text = lalu.plain_dates(text)
    found = tarikh.dates(text, today)
    return {day for at, day in found if BEFORE.search(text[max(0, at - 60):at]) or AFTER.match(text, tarikh.DATE.match(text, at).end())}


def asked(text, now):
    """What `lalu.asked` finds; a day named by its end is read at its last second."""
    past = lalu.asked(text, now)
    if past and past.moment and past.until and not past.vague and (past.moment.date() in _ended(text, now.date()) or YESTERDAY.search(text)):
        return replace(past, moment=min(past.until - SECOND, now), has_time=True, until=None)
    return past


def two(text, now):
    """The two days a question compares, each at 00:00 UTC or, when its end is named, at its last second."""
    ended = _ended(text, now.date())
    return [day + dt.timedelta(days=1) - SECOND if day.date() in ended else day for day in lalu.two(text, now)]


def within(text, now):
    """(last second before, last second of, "on 30 June 2024") of the one day, month or year in which something was done or changed, or None."""
    past = lalu.asked(text, now)
    if not past or not past.until or past.until > now or UP_TO.search(text) or not DONE_IN.search(text) or len(tarikh.dates(lalu.plain_dates(text), now.date())) > 1:
        return None
    start, name = past.moment, f"on {past.moment:%-d %B %Y}"
    if past.vague:
        first, _, kind = lalu.stretch(text)
        start, name = dt.datetime.combine(first, dt.time(), dt.UTC), f"in {first:%B %Y}" if kind == "month" else f"in {first:%Y}"
    return start - SECOND, past.until - SECOND, name
