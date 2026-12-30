"""Fare rules that depend on the day: a fee schedule by days before departure, an advance purchase, a minimum and a maximum stay.

A schedule is read only when every price has one condition beside it and every condition one price; anything else is left alone."""
import datetime as dt
import re
from decimal import Decimal
from typing import NamedTuple

from teras.soalan import WORDS, sentences
from teras.tarikh import DATE, dates

MONEY = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
N = rf"(\d{{1,3}}|{'|'.join(sorted(WORDS, key=len, reverse=True))})"
UNIT = r"[\s-]*(hours?|days?|weeks?)"
SIZE = {"h": 1, "d": 24, "w": 168}
TAIL = r"(?:\s+(?:before|prior\s+to|ahead\s+of|of)\s+(?:the\s+)?(?:scheduled\s+)?(?:departure|flight|travel))?"
CONDITIONS = [   # (pattern, how its numbers bound the time before departure)
    (rf"(?:from\s+|between\s+)?{N}(?:{UNIT})?\s*(?:to|and|-|–)\s*{N}{UNIT}{TAIL}", "between"),
    (rf"(?:at\s+least|no\s+less\s+than|not\s+less\s+than|minimum(?:\s+of)?|up\s+to|until)\s+{N}{UNIT}{TAIL}|{N}{UNIT}?\s+or\s+(?:more"
     rf"|earlier){UNIT}?{TAIL}|{N}\+{UNIT}{TAIL}", "from"),
    (rf"(?:more|earlier|longer)\s+than\s+{N}{UNIT}{TAIL}|over\s+{N}{UNIT}{TAIL}", "above"),
    (rf"(?:less|fewer|later)\s+than\s+{N}{UNIT}{TAIL}|under\s+{N}{UNIT}{TAIL}", "below"),
    (rf"(?:within|inside)\s+{N}{UNIT}{TAIL}", "inside"),
    (rf"{N}{UNIT}?\s+or\s+(?:less|fewer|later){UNIT}?{TAIL}", "to"),
    (r"otherwise|after\s+that|thereafter|any\s+later|later\s+changes?|closer\s+to\s+departure|in\s+all\s+other\s+cases", "else"),
]
CONDITION = re.compile(r"\b(?:" + "|".join(f"(?P<{kind}>{re.sub(r'\((?!\?)', '(?:', form)})" for form, kind in CONDITIONS) + r")", re.I)
PRICE = re.compile(rf"(?P<code>[$€£]|\b(?-i:[A-Z]{{3}})\s)\s?(?P<sum>{MONEY})|(?P<sum2>{MONEY})\s?(?P<code2>€|(?-i:[A-Z]{{3}})\b)|(?P<share>\d{{1,3}}(?:\.\d+)?)\s?%"
                   r"|(?P<none>\b(?:free(?:\s+of\s+charge)?|no\s+(?:fee|charge|penalty)|without\s+(?:a\s+)?(?:fee|charge))\b)|(?P<all>\bfull(?:y)?\s+refund\w*\b)"
                   r"|(?P<nothing>\b(?:nothing|no\s+refund|non-?refundable)\b)", re.I)
KEPT = re.compile(r"\b(?:penalt\w*|fees?|charges?|charged|deduct\w*|withh\w+|forfeit\w*)\b", re.I)
NOTHING_BACK = re.compile(r"\b(?:no|non|without|zero)[\s-]+(?:a\s+)?(?:refund\w*|penalt\w*|fees?|charges?)\b", re.I)   # a price of one row, not what the others mean
CHANGE, CANCEL = re.compile(r"\b(?:chang\w*|rebook\w*|reissu\w*|modif\w+)\b", re.I), re.compile(r"\b(?:cancel\w*|refund\w*)\b", re.I)
ROLES = re.compile(r"\b(?:(?P<left>depart\w*|leav\w*|travel\w*|fl(?:y|ies|ight)\w*|outbound|out)|(?P<act>chang\w*|cancel\w*|rebook\w*|call\w*)"
                   r"|(?P<issued>ticket\w*|issu\w*|book\w*|bought|purchas\w*)|(?P<back>return\w*|back|inbound))\b", re.I)
AFTER = re.compile(r"\s+(?:is\s+(?:the\s+)?)?(?P<word>departure|flight|return)\b", re.I)
AHEAD = re.compile(rf"\b{N}{UNIT}\s+(?:before|prior\s+to|ahead\s+of)\s+(?:the\s+|my\s+|our\s+)?(?:scheduled\s+)?(?:departure|flight|travel|it\s+leaves)"
                   rf"|\b(?:depart\w*|leav\w*|flight\s+is)\s+in\s+{N}{UNIT}", re.I)
NEW = re.compile(rf"\b(?:to|for|onto)\s+(?:an?|the|another)\s+(?:new\s+|later\s+|earlier\s+|different\s+|other\s+)?(?:flight|fare|ticket)\b[^.;?\d]{{0,30}}?(?:[$€£]"
                 rf"|\b[A-Z]{{3}}\s)?\s?({MONEY})"
                 rf"|\bnew\s+(?:fare|flight|ticket)\b[^.;?\d]{{0,20}}?(?:[$€£]|\b[A-Z]{{3}}\s)?\s?({MONEY})", re.I)
MORE = re.compile(rf"\b(?:costs?|is|by)\s+(?:[$€£]|[A-Z]{{3}}\s)?\s?({MONEY})\s+(?:more|extra|higher)\b|\bfare\s+difference\s+(?:is|of)\s+(?:[$€£]"
                  rf"|[A-Z]{{3}}\s)?\s?({MONEY})", re.I)
FARE = re.compile(rf"\b(?:fare|ticket|paid|price)\b(?!\s+(?:difference|rule))[^.;?\d%]{{0,20}}?(?:[$€£]|\b[A-Z]{{3}}\s)?\s?({MONEY})(?![\d,.]*\d|\s?%|[\s-]*(?:day"
                  rf"|hour|week))",
                  re.I)   # "the fare up to 21 days" is no fare of 2
SPELL = re.compile(r"\s*(?:\+|or\s+(?:more|less|fewer)|(?:to|and|-|–)\s*\d+)[\s-]*(?:day|hour|week)", re.I)   # "30+ days", "30 to 15 days", "30 or more days"
CODED = re.compile(rf"(?:[$€£]|\b[A-Z]{{3}}\s)\s?(?:{MONEY})$")
ADVANCE = re.compile(rf"\badvance[\s-]+purchase\b[^.;?\d]{{0,30}}{N}{UNIT}|\b{N}{UNIT}[\s-]+advance[\s-]+purchase\b|\b(?:ticketed|purchased|booked|bought"
                     rf"|issued)\s+at\s+least\s+{N}{UNIT}\s+(?:before|prior)", re.I)
LONGEST = re.compile(rf"\bmax(?:imum)?\s+stay\b[^.;?\d]{{0,15}}{N}{UNIT}", re.I)
SHORTEST = re.compile(rf"\bmin(?:imum)?\s+stay\b[^.;?\d]{{0,15}}(?:{N}{UNIT}|(?P<night>saturday|sunday)[\s-]+night)", re.I)


class Tier(NamedTuple):
    low: float        # hours before departure, included unless `open`
    high: float       # hours before departure, not included unless `closed`
    said: str
    money: Decimal | None
    share: Decimal | None
    fee: bool         # the price is kept by the airline; False = it comes back
    code: str


def value(text):
    return Decimal(WORDS[text.lower()]) if text.lower() in WORDS else Decimal(text.replace(",", ""))


def span(match):
    """(hours at least, hours below) of a condition; None for "otherwise"."""
    kind, said = next((kind, match[kind]) for _, kind in CONDITIONS if match[kind])
    if kind == "else":
        return None
    figures = [float(value(n)) for n in re.findall(rf"\b{N}\b", said, re.I)]
    units = [SIZE[u[0].lower()] for u in re.findall(r"(hour|day|week)", said, re.I)]
    if not figures or not units:
        return None
    unit = units[-1]
    low, high = min(figures) * unit, max(figures) * unit
    step = unit   # "29 to 7 days" covers the whole of day 29
    return {"between": (low, high + step), "from": (low, float("inf")), "above": (low + .01, float("inf")), "below": (0, low), "to": (0, low + .01),
            "inside": (0, low + .01)}[kind]


def schedule(text):
    """(kind, [Tier]) of a fee schedule in the text; (None, []) when it has none that can be read whole."""
    held = [(a, b) for a, b in sentences(text) if CONDITION.search(text, a, b) and not text[a:b].rstrip().endswith("?")]
    for a, b in held:
        part = text[a:b]
        marks = sorted([(m.start(), "when", m) for m in CONDITION.finditer(part)] + [(m.start(), "price", m) for m in PRICE.finditer(part)], key=lambda item: item[0])
        marks = [mark for i, mark in enumerate(marks) if not (mark[1] == "price" and any(o[1] == "when" and o[2].start() <= mark[0] < o[2].end() for o in marks))]
        pairs = [sorted(pair, key=lambda mark: mark[1], reverse=True) for pair in zip(marks[::2], marks[1::2], strict=False)]   # (when, price)
        if len(marks) < 4 or len(marks) % 2 or any((x[1], y[1]) != ("when", "price") for x, y in pairs):
            continue
        opening = part[:marks[0][0]] or part
        kind = "change" if CHANGE.search(opening) or CHANGE.search(part) and not CANCEL.search(part) else "cancel" if CANCEL.search(part) else None
        if kind is None and KEPT.search(opening) and CANCEL.search(text) and not CHANGE.search(text):   # "Penalty: 20% ...", and the question says "cancelled"
            kind = "cancel"
        if kind is None:
            continue
        plain, tiers = NOTHING_BACK.sub(" ", part), []
        kept, back = bool(KEPT.search(plain)), bool(re.search(r"\brefund", plain, re.I)) and not re.search(r"\b(?:refund|cancel\w*)\s+(?:fee|penalt|charge)", plain, re.I)
        for (_, _, when), (_, _, price) in pairs:
            limits, code = span(when), (price["code"] or price["code2"] or "").strip()
            money = value(price["sum"] or price["sum2"]) if price["sum"] or price["sum2"] else Decimal(0) if price["none"] else None
            share = value(price["share"]) if price["share"] else Decimal(100) if price["all"] else Decimal(0) if price["nothing"] else None
            tiers.append((limits, " ".join(when[0].split()), money, share, None if not (price["all"] or price["nothing"]) else False, code))
        known = [limits for limits, *_ in tiers if limits]
        rest = (0.0, min(low for low, _ in known)) if known and min(low for low, _ in known) > 0 else (max(high for _, high in known), float("inf")) if known else None
        if rest is None or sum(limits is None for limits, *_ in tiers) > 1:
            continue
        read = {fee: [Tier(*(limits or rest), said, money, share, fee if held is None else held, code) for limits, said, money, share, held, code in tiers]
                for fee in (True, False)}
        if kept != back:   # the words say what a price is: kept by the airline, or paid back
            return kind, read[kept]
        return kind, read[dearer_later(read[True]) or not dearer_later(read[False])]
    return None, []


def dearer_later(tiers):
    """True when cancelling never gets cheaper as the departure comes nearer, which is what every schedule does."""
    lost = [tier.share if tier.fee else 100 - tier.share if tier.share is not None else -tier.money for tier in sorted(tiers, key=lambda tier: -tier.low)
            if tier.share is not None or not tier.fee]
    paid = [tier.money for tier in sorted(tiers, key=lambda tier: -tier.low) if tier.fee and tier.money is not None]
    return all(row == sorted(row) for row in (lost, paid))


def moments(text, today):
    """{"left" | "act" | "issued" | "back": date}: what each date of the text is, from the word after it or the last one before it in its sentence."""
    out, last = {}, 0
    for at, day in sorted(dates(text, today)):
        end = DATE.match(text, at).end()
        named = AFTER.match(text, end)
        near = [kind for m in ROLES.finditer(re.split(r"[.?!]\s", text[last:at])[-1]) for kind, word in m.groupdict().items() if word]
        kind = {"departure": "left", "flight": "left", "return": "back"}[named["word"].lower()] if named else near[-1] if near else None
        if kind:
            out.setdefault(kind, day)
        last = end
    return out


def ahead(text, today):
    """(hours from the change or cancellation to the departure, as said), or (None, "")."""
    held = moments(text, today)
    if "left" in held and "act" in held:
        days = (held["left"] - held["act"]).days
        return days * 24.0, f"{abs(days)} day{'' if abs(days) == 1 else 's'} {'before' if days >= 0 else 'after'} departure ({held['act']:%-d %B} to {held['left']:%-d %B %Y})"
    rules = [(a, b) for a, b in sentences(text) if len(list(CONDITION.finditer(text, a, b))) > 1]
    for m in AHEAD.finditer(text):
        if not any(a <= m.start() < b for a, b in rules):
            n, unit = [g for g in m.groups() if g][:2]
            return float(value(n)) * SIZE[unit[0].lower()], f"{n} {unit} before departure"
    return None, ""


def applies(tiers, hours):
    fits = [tier for tier in tiers if tier.low <= hours < tier.high]
    if len(fits) == 2:   # "7 days or more" and "within 7 days": the edge belongs to the first
        fits = [tier for tier in fits if not tier.said.lower().startswith(("within", "inside")) or hours < tier.high - .02]
    return fits[0] if len(fits) == 1 else None


def figure(pattern, text):
    """The amount a pattern finds. One written with a currency comes first: "10% of the fare 30+ days before departure ... fare USD 400" is about 400."""
    held = [m for m in pattern.finditer(text) if not SPELL.match(text, m.end())]
    marked = [m for m in held if CODED.search(m[0]) or re.match(r"\s?(?:€|[A-Z]{3}\b)", text[m.end():])]
    m = next(iter(marked or held), None)
    return value(next(g for g in m.groups() if g)) if m else None


def conditions(text, today):
    """[(kept, sentence)] for an advance purchase, a minimum and a maximum stay that the dates of the question can decide."""
    held, out = moments(text, today), []
    hours = lambda m: float(value([g for g in m.groups() if g][0])) * SIZE[[g for g in m.groups() if g][1][0].lower()]  # noqa: E731
    if (m := ADVANCE.search(text)) and "left" in held and "issued" in held:
        days, need = (held["left"] - held["issued"]).days, hours(m) / 24
        out.append((days >= need, f"the ticket was issued {days} days before departure and the rule needs at least {need:g}"))
    if "left" in held and "back" in held:
        away = (held["back"] - held["left"]).days
        if m := SHORTEST.search(text):
            if m["night"]:
                night = {"saturday": 5, "sunday": 6}[m["night"].lower()]
                slept = any((held["left"] + dt.timedelta(days=n)).weekday() == night for n in range(away))
                out.append((slept, f"the stay from {held['left']:%A %-d %B} to {held['back']:%A %-d %B} {'includes' if slept else 'does not include'} "
                                   f"a {m['night'].capitalize()} night"))
            else:
                out.append((away * 24 >= hours(m), f"the stay is {away} days and the minimum is {hours(m) / 24:g}"))
        if m := LONGEST.search(text):
            out.append((away * 24 <= hours(m), f"the stay is {away} days and the maximum is {hours(m) / 24:g}"))
    return out
