"""Read the conditions and times of a ticket from a question: refundable or not, fees, when it was booked, when it departs."""

import re
from decimal import Decimal

from teras.soalan import WORDS, sentences, tokens
from teras.tarikh import dates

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
    r"\b(?:no|zero|without\s+a?)\s*change\s+fees?\b|\bfree\s+(?:of\s+charge\s+)?changes?\b|\bchanges?\s+(?:are\s+)?(?:(?:allowed|permitted)\s+)?free\b|\bfreely\s+changeable\b|\bchange\s+fees?\s+(?:(?:is|are)\s+)?waived\b",
    re.I,
)
KINDS = {
    "no_show_fee": r"no[- ]?show\s+(?:fee|penalty|charge)s?",
    "change_fee": r"(?:change|changes|rebooking|reissue|exchange|modification)\s+(?:fee|fees|penalty|charge|cost)s?|(?:fee|penalty|charge)\s+(?:for|to"
    r"|per)\s+(?:a\s+)?chang\w*|changes?\s+(?:cost|for)|to\s+change|changes?\s+(?:are\s+)?(?:permitted|allowed)\s+(?:for|at|with)",
    "cancel_fee": r"(?:cancel\w*|refund)\s+(?:fee|fees|penalty|charge|cost)s?|(?:fee|penalty|charge)\s+(?:for|to|per)\s+(?:a\s+)?(?:cancel\w*|refund\w*)"
    r"|cancell?ations?\s+costs?|to\s+cancel|(?:charge|fee|penalty)\s+for\s+cancel|for\s+(?:a\s+)?(?:cancel\w*|refund\w*)|refunds?\s+(?:is\s+|are\s+)?(?:allowed|permitted|possible)\s+(?:less|minus|with|for|at)|refundable\s+(?:\w+\s+){0,3}(?:with|for|less|minus)",
    "difference": r"more|extra|fare\s+difference|difference\s+in\s+fare|price\s+difference",
    "new_fare": r"new\s+(?:fare|flight|ticket)",
    "fare": r"fare|ticket|paid|price|booked|bought|purchased|costs?",
}
NO_SHOW = re.compile(r"\b(?:is|was|were|am|are)\s+a\s+no[- ]?show\b|\b(?:did\s+not|didn't)\s+(?:show\s+up|board)\b|\bmissed\s+(?:the|my|their)\s+flight\b", re.I)
PRICED = re.compile(r"\s*(?:(?:(?:non[- ]?)?refundable|economy|saver)\s+)?(?:ticket|fare)\b(?!\s+difference)", re.I)  # "to cancel my $500 ticket"
COUNT = rf"(\d{{1,4}}(?:\.\d+)?|(?i:{'|'.join(sorted(WORDS, key=len, reverse=True))}|an?))"
UNIT_H = {"minute": 1 / 60, "hour": 1, "day": 24, "week": 168, "month": 720}
SPAN = rf"{COUNT}[\s-]*(minute|hour|day|week|month)s?"
BOOKED = re.compile(
    rf"\b(?:book\w*|bought|purchas\w*|made|reserved|issued|within|only|just)\b[^.?!]{{0,40}}?\b{SPAN}\s+(?:ago|earlier)\b|\b{SPAN}\s+(?:after|of)\s+(?:the\s+|my\s+)?(?:booking|purchase|buying|i\s+booked|i\s+bought)"
    rf"|\bcancel\w*\s+(?:it\s+)?(?:within\s+)?{SPAN}\s+(?:after|of)\b",
    re.I,
)
JUST = re.compile(r"\b(?:just\s+(?:booked|bought|purchased)|(?:booked|bought|purchased)[^.?!]{0,20}\b(?:today|this\s+morning|an?\s+hour\s+ago))\b", re.I)
YESTERDAY = re.compile(r"\b(?:booked|bought|purchased)\b[^.?!]{0,20}\b(?:yesterday|last\s+night)\b", re.I)
DOMESTIC = re.compile(r"\bdomestic\b", re.I)
LEAVES = re.compile(
    rf"\b(?:depart\w*|leav\w*|flight|travel\w*|fly\w*|trip)\b[^.?!]{{0,40}}?\b(?:in|is|within)\s+{SPAN}\b(?!\s+(?:late|delay))|\b{SPAN}\s+(?:before|prior\s+to|until|ahead\s+of)\s+(?:the\s+)?(?:departure|flight|travel)"
    rf"|\b{SPAN}\s+(?:away|from\s+now)\b",
    re.I,
)
CANCELLED = re.compile(
    r"\b(?:airlines?|airways|carrier|they|flight|(?-i:[A-Z][a-z]{2,}))\s+(?:has\s+|have\s+|was\s+|is\s+|been\s+)*cancel+ed\b|\bcancel+ed\s+by\s+the\s+(?:airline|carrier)\b",
    re.I,
)
AIRLINE_ONLY = re.compile(r"\s+(?:only|solely|just)\s+(?:if|when|in\s+case)\s+(?:the\s+)?(?:airline|carrier|flight)\b", re.I)
SUPPOSED = re.compile(   # "a refund if the airline cancels?"; not "refundable only if the airline cancels"
    r"(?<!only )\b(?:if|when|once|in\s+case)\s+(?:the\s+|my\s+|an?\s+|your\s+)?(?:airline|carrier|flight)\s+(?:is\s+|gets\s+|has\s+|was\s+|has\s+been\s+)?"
    r"cancel(?:s|led|ed)\b", re.I
)
MOVED = re.compile(rf"\b(?:delayed|moved|changed|rescheduled|postponed|late|delay)\b[^.?!]{{0,45}}?\b{SPAN}|\b{SPAN}\s+(?:delay|late|later|earlier\s+than)", re.I)
NOTICED = re.compile(r"\binternational\b", re.I)
SUBJECT = re.compile(
    r"\b(?:[A-Z][\w-]+\s+){0,3}(?:[Bb]asic|[Ee]conomy|[Bb]usiness|[Ff]irst|[Ff]lex\w*|[Ss]aver|[Ll]ight|[Aa]nytime|[Rr]efundable|[Nn]on-?refundable)(?:\s+(?:[Ee]conomy|[Cc]lass|[Ff]lex|[Ll]ight|[Ss]aver|[Ff]are|[Tt]icket))*"
)
BASIS = re.compile(r"\bfare\s+basis(?:\s+code)?\s*(?:is|of|:)?\s*([A-Z][A-Z0-9]{2,14})\b", re.I)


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
        before = re.split(r"[;.?!]\s|,\s", text[left : token.start])[-1]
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
    return found, currency, loose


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
    days = [(at, day) for at, day in dates(text, today)]
    for at, day in days:
        near = text[max(0, at - 40) : at].lower()
        if found["until"] is None and re.search(r"depart|leav|flight|travel|fly", near):
            found["until"] = float((day - today).days)
    found["cancelled"] = bool(CANCELLED.search(text)) and not re.search(r"\bif\s+(?:the\s+)?(?:airline|flight)\b", text, re.I)
    found["supposed"] = not found["cancelled"] and any(SUPPOSED.search(text, start, end) for start, end in sentences(text) if text[start:end].rstrip().endswith("?"))
    found["cancelled"] = found["cancelled"] or found["supposed"]
    moved = MOVED.search(text)
    found["moved_h"] = hours(moved) if moved and not found["cancelled"] else None
    low = text.lower()
    found["usual"] = next(((name, kind == "yes") for kind in ("no", "yes") for name in rule["usual"][kind] if re.search(rf"\b{re.escape(name)}\b", low)), None)
    return found
