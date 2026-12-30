"""Read the conditions and times of a ticket from a question: refundable or not, fees, when it was booked, when it departs."""

import re
from decimal import Decimal

from teras.lalu import clock
from teras.soalan import WORDS, sentences, tokens
from teras.tarikh import DATE, dates

NOT_REFUNDABLE = re.compile(
    r"\bnon[- ]?ref(?:undable)?\b|\bcancell?ations?\s+(?:is\s+|are\s+)?not\s+(?:allowed|permitted|possible)\b"
    r"|\bnot\s+(?:be\s+)?refund(?:able|ed)\b|\bno\s+refunds?\b|\brefunds?\s+(?:are\s+|is\s+)?(?:not\s+(?:allowed|permitted|possible|given)"
    r"|prohibited)\b",
    re.I,
)
REFUNDABLE = re.compile(r"(?<!non)(?<!non[- ])(?<!not )\b(?:(fully|partially|partly)\s+)?refundable\b|\brefunds?\s+(?:are\s+|is\s+)?(?:allowed|permitted|possible)\b", re.I)
AS_NOUN = re.compile(r"\s+(?:fare|ticket|economy|business|first|booking|class|rate)\b", re.I)
NO_CHANGE = re.compile(
    r"\bchanges?\s+(?:are\s+|is\s+)?(?:not\s+(?:allowed|permitted|possible)|prohibited)\b|\bno\s+changes?\s+(?:are\s+)?(?:allowed|permitted|possible)\b"
    r"|\bno\s+changes?\s*(?:[,;.]|or\b|and\b|$)|\bnon[- ]?changeable\b|\bnot\s+changeable\b",
    re.I,
)
FREE_CHANGE = re.compile(
    r"\b(?:no|zero|without\s+a?)\s*change\s+fees?\b|\bfree\s+(?:of\s+charge\s+)?changes?\b|\bchanges?\s+(?:are\s+)?(?:(?:allowed|permitted)\s+)?free\b"
    r"|\bfreely\s+changeable\b|\bchange\s+fees?\s+(?:(?:is|are)\s+)?waived\b",
    re.I,
)
KINDS = {
    "no_show_fee": r"no[- ]?show\s+(?:fee|penalty|charge)s?",
    "change_fee": r"(?:change|changes|rebooking|reissue|exchange|modification)\s+(?:fee|fees|penalty|charge|cost)s?|(?:fee|penalty|charge)\s+(?:for|to"
    r"|per)\s+(?:a\s+)?chang\w*|changes?\s+(?:cost|for)|to\s+change|for\s+(?:re-?issue|rebooking|exchange)\b|changing\s+(?:(?:the|my|your|a|this)\s+)?(?:\w+\s+)?costs?|changes?\s+(?:are\s+)?(?:permitted|allowed)\s+(?:for|at|with)",
    "cancel_fee": r"(?:cancel\w*|refund)\s+(?:fee|fees|penalty|charge|cost)s?|(?:fee|penalty|charge)\s+(?:for|to|per)\s+(?:a\s+)?(?:cancel\w*|refund\w*)"
    r"|cancell?ations?\s+costs?|to\s+cancel|(?:charge|fee|penalty)\s+for\s+cancel|for\s+(?:a\s+)?(?:cancel\w*|refund\w*)|refunds?\s+(?:is\s+|are\s+)?(?:allowed"
    r"|permitted|possible)\s+(?:less|minus|with|for|at)|refundable\s+(?:\w+\s+){0,3}(?:with|for|less|minus)",
    "difference": r"more|extra|higher|fare\s+difference|difference\s+in\s+fare|price\s+difference",
    "new_fare": r"new\s+(?:fare|flight|ticket)",
    "fare": r"fare|ticket|paid|price|booked|bought|purchased|costs?",
}
NO_SHOW = re.compile(r"\b(?:is|was|were|am|are)\s+a\s+no[- ]?show\b|\b(?:did\s+not|didn't)\s+(?:show\s+up|board)\b|\bmissed\s+(?:the|my|their)\s+flight\b", re.I)
PRICED = re.compile(r"\s*(?:(?:(?:non[- ]?)?refundable|economy|saver)\s+)?(?:ticket|fare)\b(?!\s+difference)", re.I)  # "to cancel my $500 ticket"
COUNT = rf"(\d{{1,4}}(?:\.\d+)?|(?i:{'|'.join(sorted(WORDS, key=len, reverse=True))}|an?))"
UNIT_H = {"minute": 1 / 60, "hour": 1, "day": 24, "week": 168, "month": 720}
SPAN = rf"{COUNT}[\s-]*(minute|hour|day|week|month)s?"
BOOKED = re.compile(
    rf"\b(?:book\w*|bought|purchas\w*|made|reserved|issued|within|only|just)\b[^.?!]{{0,40}}?\b{SPAN}\s+(?:ago|earlier)\b|\b{SPAN}\s+(?:after|of)\s+(?:the\s+"
    rf"|my\s+)?(?:booking|purchase|buying|i\s+booked|i\s+bought)"
    rf"|\bcancel\w*\s+(?:it\s+)?(?:within\s+)?{SPAN}\s+(?:after|of)\b",
    re.I,
)
JUST = re.compile(r"\b(?:just\s+(?:booked|bought|purchased)|(?:booked|bought|purchased)[^.?!]{0,20}\b(?:today|this\s+morning|an?\s+hour\s+ago))\b", re.I)
YESTERDAY = re.compile(r"\b(?:booked|bought|purchased)\b[^.?!]{0,20}\b(?:yesterday|last\s+night)\b", re.I)
DOMESTIC = re.compile(r"\bdomestic\b", re.I)
LEAVES = re.compile(
    rf"\b(?:depart\w*|leav\w*|flight|travel\w*|fly\w*|trip)\b[^.?!]{{0,40}}?\b(?:in|is|within)\s+{SPAN}\b(?!\s+(?:late|delay))|\b{SPAN}\s+(?:before|prior\s+to|until"
    rf"|ahead\s+of)\s+(?:the\s+)?(?:departure|flight|travel)"
    rf"|\b{SPAN}\s+(?:away|from\s+now)\b",
    re.I,
)
CANCELLED = re.compile(
    r"\b(?:airlines?|airways|carrier|they|flight|(?-i:(?!You\b|She\b|Passenger|Travell?er|Customer|Who\b)[A-Z][a-z]{2,}))\s+(?:has\s+|have\s+|was\s+|is\s+|been\s+)*cancel+ed\b|\bcancel+ed\s+by\s+the\s+(?:airline|carrier)\b",
    re.I,
)
AIRLINE_ONLY = re.compile(r"\s+(?:only|solely|just)\s+(?:if|when|in\s+case)\s+(?:the\s+)?(?:airline|carrier|flight)\b", re.I)
SUPPOSED = re.compile(   # "a refund if the airline cancels?"; not "refundable only if the airline cancels"
    r"(?<!only )\b(?:if|when|once|in\s+case)\s+(?:the\s+|my\s+|an?\s+|your\s+)?(?:airline|carrier|flight)\s+(?:is\s+|gets\s+|has\s+|was\s+|has\s+been\s+)?"
    r"cancel(?:s|led|ed)\b", re.I
)
AFTER_BOOKING = r"(?!\s+(?:after|before|of)\s+(?:the\s+|my\s+|their\s+)?(?:booking|purchase|buying|departure))"
MOVED = re.compile(rf"\b(?:delayed|moved|changed(?!\s+(?:my|our|his|her|their|your)\s+(?:minds?|plans?)\b)|rescheduled|postponed|late|delay)\b"
                   rf"[^.?!]{{0,45}}?\b{SPAN}{AFTER_BOOKING}"
                   rf"|\b{SPAN}\s+(?:delay|late|later|earlier\s+than)", re.I)
BY_TRAVELLER = re.compile(r"\b(?:i|we|you|he|she|passenger|traveller|traveler)\s+(?:(?:have|has|had|just)\s+)?$", re.I)   # "I moved my flight by 3 hours"
AT = re.compile(r"\s*(?:,|at|around)?\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b", re.I)
WENT = re.compile(r"\bcancel\w*\b[^.?!]{0,30}?\bat(?=\s+\d)", re.I)   # "If I cancel at 20:00 on the same day"
SAME_DAY = re.compile(r"\b(?:the\s+|that\s+)?same\s+(?:day|evening|afternoon|night)\b|\blater\s+that\s+day\b", re.I)
NEXT_DAY = re.compile(r"\b(?:the\s+)?(?:next|following)\s+(?:day|morning)\b|\bthe\s+day\s+after\b", re.I)
NOTICED = re.compile(r"\binternational\b", re.I)
SUBJECT = re.compile(
    r"\b(?:[A-Z][\w-]+\s+){0,3}(?:[Bb]asic|[Ee]conomy|[Bb]usiness|[Ff]irst|[Ff]lex\w*|[Ss]aver|[Ll]ight|[Aa]nytime|[Rr]efundable|[Nn]on-?refundable)(?:\s+(?:[Ee]conomy"
    r"|[Cc]lass|[Ff]lex|[Ll]ight|[Ss]aver|[Ff]are|[Tt]icket))*"
)
BASIS = re.compile(r"\bfare\s+basis(?:\s+code)?\s*(?:is|of|:)?\s*[`'\"‘“]?([A-Z][A-Z0-9]{2,14})\b", re.I)


def hours(match):
    """Hours in the first "3 weeks" of a match."""
    groups = [group for group in match.groups() if group]
    count, unit = groups[0].lower(), groups[1].lower()
    return float(WORDS.get(count, 1) if count.isalpha() else count) * UNIT_H[unit]


def penalty_share(text):
    """40 from "40% cancellation penalty" or "a cancellation fee of 40 %"."""
    kind = r"(?:cancel\w*|refund)\s+(?:fee|penalty|charge)"
    match = re.search(rf"(\d{{1,3}}(?:\.\d+)?)\s?(?:%|percent)\s+{kind}|{kind}\s+(?:of\s+|is\s+)?(\d{{1,3}}(?:\.\d+)?)\s?(?:%|percent)"
        r"|cancel\w*\s+(?:[a-z]+\s+){0,3}(\d{1,3}(?:\.\d+)?)\s?(?:%|percent)\s+of\s+(?:the\s+)?(?:fare|ticket|price)", text, re.I)
    share = Decimal(next(filter(None, match.groups()))) if match else None
    return share if share is not None and share <= 100 else None


def labelled(text):
    """{kind: amount} for the amounts with a label in the same clause, the currency, and the amounts without one."""
    found, currency, loose = {}, None, []
    money = [token for token in tokens(text) if token.kind == "money"]
    for index, token in enumerate(money):
        left = max(money[index - 1].end if index else 0, token.start - 45)
        right = min(money[index + 1].start if index + 1 < len(money) else len(text), token.end + 35)
        before = re.split(r"[;.?!]\s|,\s|\s(?:if|when|while)\s", text[left : token.start])[-1]
        after = re.split(r"[:;.?!](?:\s|$)|,\s|\s(?:and|with|plus|but)\s", text[token.end : right])[0]
        kind = "fare" if PRICED.match(after) else None
        for name, words in KINDS.items():
            if kind:
                break
            if re.search(rf"\b(?:{words})\b", after, re.I) or re.search(rf"\b(?:{words})\b", before, re.I):
                kind = name
                break
        currency = currency or token.extra
        if kind and kind not in found:
            found[kind] = token.value
        else:
            loose.append(token.value)
    return found, currency, [value for value in loose if value not in found.values()]   # an amount written twice was used once


ASKED_WHETHER = re.compile(r"(?:^|[,;:]\s*)\s*(?:so\s+|and\s+)?(?:is|are|was|isn't|aren't)\b[^,;:]*$", re.I)  # "Is the ticket" before "non-refundable?"


def stated(text):
    """True / False when the conditions say so, else None. "Is it refundable?" is a question, "a refundable ticket" is not."""
    if re.search(r"\brefundable\s+or\s+non[- ]?refundable\b|\bnon[- ]?refundable\s+or\s+refundable\b", text, re.I):
        return None, False
    denied = [(start, m) for start, end in sentences(text) for m in NOT_REFUNDABLE.finditer(text, start, end)]
    if any(not ASKED_WHETHER.search(text[start:m.start()]) or AS_NOUN.match(text, m.end()) for start, m in denied):
        return False, False
    for start, end in sentences(text):
        for match in REFUNDABLE.finditer(text, start, end):
            asked = text[start:end].rstrip().endswith("?")
            if not asked and AIRLINE_ONLY.match(text, match.end()):
                return False, False
            if not asked or AS_NOUN.match(text, match.end()):
                return True, (match.group(1) or "").lower().startswith("part")
    return None, False


ROLE = re.compile(r"\b(?:(?P<booked>book(?:ed|ing)?|bought|purchas\w*|reserved|issued)"
                  r"|(?P<left>depart\w*|leav\w*|travel\w*|fly\w*)|(?P<cancelled>cancel\w*)|(?P<flight>flight))\b", re.I)


def time_at(text, at):
    """Minutes after midnight of the time of day written at this place, or None; a bare number is no time."""
    m = AT.match(text, at)
    read = clock(m[1], m[2], None, m[3]) if m and (m[2] or m[3]) else None
    return read[0].hour * 60 + read[0].minute if read else None


def by_dates(text, today):
    """(hours from booking to cancelling, as said, days from booking to departure, as said) from calendar dates; None for what they do not give.
    The 24-hour rule counts both from the booking, so today plays no part once the booking has a date."""
    days, named, start = {}, sorted(dates(text, today)), 0
    for index, (at, day) in enumerate(named):
        before = re.split(r"[.?!]\s", text[max(start, at - 120):at])[-1]   # the words since the date before, in the same sentence
        near = [(m.end(), kind) for m in ROLE.finditer(before) for kind, word in m.groupdict().items() if word]
        kinds = {kind for _, kind in near}
        start = DATE.match(text, at).end()
        if "booked" in kinds and kinds <= {"booked", "flight"} and index + 1 < len(named):   # "I booked a flight with Acme on 3 May for 20 June"
            days.setdefault("booked", (day, start))
        elif near:
            kind = max(near)[1]
            days.setdefault("left" if kind == "flight" else kind, (day, start))
        elif index and "booked" in days:
            days.setdefault("left", (day, start))
    if "booked" not in days:
        return None, None, None, None
    booked, end = days["booked"]
    until = (days["left"][0] - booked).days if "left" in days else None
    until_said = f"departure was {until} days after the booking" if until is not None else None
    if "cancelled" in days:
        gone, close = days["cancelled"]
        apart, then = (gone - booked).days, time_at(text, close)
    else:
        apart, then = 0 if SAME_DAY.search(text) else 1 if NEXT_DAY.search(text) else None, None
    if apart is None:
        if (today - booked).days < 2:
            return None, None, until, until_said
        return (today - booked).days * 24.0, f"{(today - booked).days} days have passed since the booking", until, until_said
    start = time_at(text, end)
    then = time_at(text, m.end()) if then is None and (m := WENT.search(text)) else then
    if start is not None and then is not None:
        since = apart * 24 + (then - start) / 60
        return since, f"the cancellation is {since:g} hours after the booking", until, until_said
    if apart == 0:
        return 24.0, "the cancellation is on the day of the booking", until, until_said
    return (apart * 24.0, f"the cancellation is {apart} days after the booking", until, until_said) if apart > 1 else (None, None, until, until_said)


WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
WEEKDAY = r"(mon|tue|wed|thu|fri|sat|sun)[a-z]{0,6}"
BY_WEEKDAY = re.compile(rf"\b(?:booked|bought|purchased)\b[^.?!]{{0,60}}?\b(?:on\s+|this\s+|last\s+){WEEKDAY}\b[^.?!]{{0,60}}?\b(?:flight|flying|departing|departure"
    rf"|leaving|travel\w*|trip)"
                        rf"\b[^.?!]{{0,40}}?\b(?:this|the\s+same|the\s+coming|that)\s+(?:week['’]s\s+)?{WEEKDAY}\b", re.I)


def by_weekdays(text):
    """(days, as said) from "booked on Monday for a flight this Friday"; "next Friday" can be either of two and is not read."""
    if not (m := BY_WEEKDAY.search(text)):
        return None, None
    apart = (WEEKDAYS.index(m[2].lower()) - WEEKDAYS.index(m[1].lower())) % 7
    return float(apart), f"departure was {apart} day{'' if apart == 1 else 's'} after the booking"


def understand(text, today, rule):
    low = " " + re.sub(r"[^a-z.]+", " ", text.lower()) + " "
    found = {
        "text": text,
        "amounts": None,
        "us": any(f" {word} " in low.replace(". ", " ") or f" {word} " in low for word in rule["us_words"] if word != "us") or bool(re.search(r"\bUS\b", text)),
    }
    found["amounts"], found["currency"], found["loose"] = labelled(text)
    found["refundable"], found["partly"] = stated(text)
    booked = BOOKED.search(text)
    found["since"] = hours(booked) if booked else 1.0 if JUST.search(text) else None
    leaves = LEAVES.search(text)
    found["until"] = hours(leaves) / 24 if leaves else None
    since, found["since_said"], until, found["until_said"] = by_dates(text, today)
    if booked or JUST.search(text) or YESTERDAY.search(text):   # hours that are stated win over the dates
        found["since_said"] = f"the cancellation is {found['since']:g} hours after the booking" if booked and re.search(r"\b(?:after|of)\b", booked.group(), re.I) else None
    elif since is not None and since >= 0:
        found["since"] = since
    if until is not None and until >= 0:
        found["until"] = float(until)
    if found["until"] is None:
        found["until"], found["until_said"] = by_weekdays(text)
    for at, day in dates(text, today):
        near = text[max(0, at - 40) : at].lower()
        if found["until"] is None and day >= today and re.search(r"depart|leav|flight|travel|fly", near):
            found["until"] = float((day - today).days)
    found["cancelled"] = bool(CANCELLED.search(text)) and not re.search(r"\bif\s+(?:the\s+)?(?:airline|flight)\b", text, re.I)
    found["supposed"] = not found["cancelled"] and any(SUPPOSED.search(text, start, end) for start, end in sentences(text) if text[start:end].rstrip().endswith("?"))
    found["cancelled"] = found["cancelled"] or found["supposed"]
    moved = MOVED.search(text)
    found["moved_h"] = hours(moved) if moved and not BY_TRAVELLER.search(text[:moved.start()]) and not found["cancelled"] else None
    low = text.lower()
    found["usual"] = next(((name, kind == "yes") for kind in ("no", "yes") for name in rule["usual"][kind] if re.search(rf"\b{re.escape(name)}\b", low)), None)
    return found
