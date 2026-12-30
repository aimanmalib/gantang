"""Return terms that a question states itself, applied to the case it tells: which of several windows fits the goods, how many days are used, whether the goods are in the
condition asked for, and who pays. What the terms leave open is named; a question without terms is not answered here."""

import datetime as dt
import re
from dataclasses import dataclass, field
from decimal import Decimal
from fractions import Fraction
from functools import cache

import yaml

from teras import tarikh
from teras.tetapan import ROOT

SPELLED = {word: value for value, word in enumerate("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen".split(), 1)} | {
    "twenty": 20, "thirty": 30, "sixty": 60, "ninety": 90, "a": 1, "an": 1}
COUNT = rf"(?<![\w.,#-])(\d{{1,3}}|{'|'.join(sorted(SPELLED, key=len, reverse=True))})"
LENGTH = {"hour": Fraction(1, 24), "d": 1, "day": 1, "night": 1, "week": 7, "wk": 7, "month": 30, "year": 365}
SPAN = rf"{COUNT}[- ]?(?:calendar[- ]|full[- ])?(hours?|days?|nights?|weeks?|months?|years?|d)\b"
WINDOW = re.compile(SPAN, re.I)
ELAPSED = re.compile(   # how long ago the goods came: never a window
    rf"\b(?:on\s+|at\s+|now\s+|it\s+is\s+|is\s+)*day\s+(?:(?:number|no\.?)\s+)?{COUNT}\b(?:\s+(?:post|after|since|from)[- ]\w+)?"
    rf"|\b(?:it\s+has|it['’]s|has|have)\s+(?:now\s+)?been\s+{SPAN}|\bhad\s+(?:it|them)\s+(?:for\s+)?{SPAN}"
    rf"|{SPAN}\s+(?:back\b|ago\b|later\b|old\b|have\s+passed|(?:since|after|post)[- ](?:the\s+|my\s+|receiving\s+|I\s+)?(?:receipt|receiving|delivery|purchase|buying|getting"
    rf"|it\s+arrived|them|it|got|received|bought)\b)|\bafter\s+{SPAN}(?!\s+(?:the|no|only|store))", re.I)
CLAUSE = re.compile(r"[;\n]|(?<!\d)[.,](?=\s)|[.,](?=\s+\D)|\s(?:and|but|while|then)\s|[!?]", re.I)
SENTENCE = re.compile(r"[;\n]|[.!?](?=\s|$)")
FEE = re.compile(r"(\d{1,2}(?:\.\d+)?)\s*(?:%|percent)\s+(?:restocking|return|handling)\s+(?:fee|charge)", re.I)
FEE_FLAT = re.compile(r"([$€£])\s?(\d{1,4}(?:\.\d\d)?)\s+(?:(?:restocking|return|handling|pickup|pick-up|collection|shipping)\s+)+(?:fee|charge)", re.I)
NOW = re.compile(r"\b(?:it\s+is|is|it's|now|today|been)\b", re.I)
YESTERDAY = re.compile(r"\b(?:came|arrived|delivered|received|got)\b[^.;?]{0,20}\b(today|yesterday)\b", re.I)
STAGES = {"order": re.compile(r"\b(?:order\w*|bought|purchas\w*|paid)\b", re.I), "came": re.compile(r"\b(?:deliver\w*|arriv\w*|came|comes|receiv\w*|got)\b", re.I),
          "back": re.compile(r"\b(?:sent\s+back|send\w*|return\w*|report\w*|asks?|asked|today|now|posted|request\w*)\b", re.I)}
BY_ORDER = re.compile(r"\bday\w*\s+(?:of|from|after)\s+(?:the\s+|your\s+)?(?:purchase|order|buying)", re.I)
PRICE = re.compile(r"([$€£])\s?(\d{1,6}(?:,\d{3})*(?:\.\d\d)?)")
TERMS = re.compile(r"\b(?:returns?|returned|returnable|refunds?|exchanges?|trial|policy|terms|rules?|window|accept\w*|allow\w*|report\w*|store\s+credit|goods|items?"
                   r"|final\s+sale|send\s+back|free|replacement|warranty|money[- ]back|guarantee\w*)\b", re.I)
RETURNING = re.compile(r"\b(?:returns?|returned|refunds?|send\s+(?:it|them)?\s*back|go\s+back|take\s+back|approve|allowed|deny|accept\w*|applies|apply"
                       r"|still\s+get|too\s+late|in\s+time|available|rma|guarantee\w*)\b", re.I)
MOST_WINDOWS = 10   # terms with more windows are a whole policy, not a question
EXCEPT = re.compile(r"\b(?:except(?:\s+for)?|excluding|with\s+the\s+exception\s+of|none\s+(?:on|for)|but\s+not(?:\s+(?:on|for))?)\s+([^.;?()]+)", re.I)
UNKNOWN = re.compile(r"\b(?:if|only|must\s+be|are|be)\s+(?:still\s+)?(un(?!less|til|der|it)[a-z]{3,})\b", re.I)   # "if unridden"
NEGATED = re.compile(r"\b(?:not|never|no|without)\s+(?:been\s+|yet\s+|any\s+|an?\s+)?$", re.I)


@cache
def rules():
    return yaml.safe_load((ROOT / "config" / "polisi.yaml").read_text(encoding="utf-8"))


@cache
def _words(kind, name=None):
    held = rules()[kind][name] if name else rules()[kind]
    return re.compile(rf"(?<![\w-])(?:{'|'.join(sorted(map(re.escape, held), key=len, reverse=True))})(?![\w-])", re.I)


@dataclass
class Window:
    days: int
    start: int
    end: int
    words: str                                  # the clause it stands in
    kind: str = "plain"                         # plain, fault, credit, exchange
    groups: frozenset = frozenset()             # the goods it is for
    rest: bool = False                          # "all other goods"


@dataclass
class Case:
    windows: list
    chosen: Window | None
    used: int
    text: str
    allowed: bool | None
    cost: str = ""
    dates: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)


def whole(count):
    return SPELLED[count.lower()] if count.lower() in SPELLED else int(count)


def length(count, unit):
    unit = unit.lower()
    return int(whole(count) * LENGTH[unit if unit in LENGTH else unit[:-1]])


def groups_in(text):
    """The kinds of goods and states that the words name; the more exact one hides the shorter ("unopened" is not "opened")."""
    return frozenset(name for name in rules()["groups"] if any(not NEGATED.search(text[:m.start()]) for m in _words("groups", name).finditer(text)))


def clause_of(text, start, end):
    left = max((m.end() for m in CLAUSE.finditer(text, 0, start)), default=0)
    right = next((m.start() for m in CLAUSE.finditer(text, end)), len(text))
    return left, right


def windows(text):
    """Every window of the terms, each with the words of its clause. What says how long ago the goods came is taken out first."""
    bare = ELAPSED.sub(lambda m: " " * len(m[0]), text)
    out, found = [], list(WINDOW.finditer(bare))
    for m in found if len(found) <= MOST_WINDOWS else []:
        if m[1].lower() in ("a", "an") and m[2].lower().startswith("d") or not length(m[1], m[2]) or re.match(r"\s+(?:late|early|behind|overdue)\b", bare[m.end():]):
            continue
        left, right = clause_of(bare, m.start(), m.end())
        words = bare[left:right]
        kind = "fault" if _words("fault").search(words) else "credit" if _words("credit").search(words) else (
            "exchange" if re.search(r"\bexchange", words, re.I) and not re.search(r"\breturn|\brefund", words, re.I) else "plain")
        out.append(Window(length(m[1], m[2]), m.start(), m.end(), words, kind, groups_in(words), bool(_words("rest").search(words))))
    return out


def told(text, held):
    """The text without the sentences of the terms: what is left tells the case. A sentence that holds a window belongs to the terms."""
    blank, starts = list(text), [0, *(m.end() for m in SENTENCE.finditer(text))]
    for left, right in zip(starts, [*starts[1:], len(text)], strict=True):
        part = text[left:right]
        inside = any(left <= window.start < right for window in held)
        if (inside or _words("barred").search(part) and not re.search(r"\b(?:I|my|we|buyer|customer)\b", part)) and not (inside and ELAPSED.search(part)):
            blank[left:right] = " " * (right - left)
    return "".join(blank)


def days_used(text, today, terms=""):
    """(days since the goods came, {from, returned}) from "day 18", "86d back" or two dates; one date alone counts to today; None when the question gives none."""
    if told_days := list(ELAPSED.finditer(text)):   # "I opened it on day 3. It is day 8": today first, else the last one told
        m = next((m for m in told_days if NOW.search(text[max(0, m.start() - 7):m.end()])), told_days[-1])
        found = [part for part in m.groups() if part]
        return (length(*found[:2]) if len(found) > 1 else whole(found[0])), {}
    if m := YESTERDAY.search(text):
        return int(m[1].lower() == "yesterday"), {}
    named, stages, last_end = tarikh.dates(text, today), {}, 0
    for at, day in named:
        words = text[last_end:at]
        found = [(max(m.end() for m in form.finditer(words)), stage) for stage, form in STAGES.items() if form.search(words)]
        stages.setdefault(max(found)[1] if found else "", []).append(day)
        last_end = at + 1
    if any(len(days) > 1 for stage, days in stages.items() if stage) or len(named) > 3 or (len(named) == 3 and len(stages) < 3):
        return None, {}
    first = stages.get("order" if BY_ORDER.search(f"{terms} {text}") and "order" in stages else "came", [None])[0] or next((day for _, day in named), None)
    if first is None:
        return None, {}
    last = stages.get("back", [None])[0] or next((day for _, day in reversed(named) if day != first and day not in stages.get("order", []) + stages.get("came", [])), today)
    return ((last - first).days, {"from": first, "returned": last}) if last >= first else (None, {"from": first})


def broken_condition(terms, case):
    """The condition of the terms that the goods do not meet ("unworn" against "worn once"), or None; and the conditions the case says nothing about."""
    open_ones = []
    for name, sides in rules()["conditions"].items():
        asked, against, fine = (re.compile(rf"(?<![\w-])(?:{'|'.join(map(re.escape, sides[key]))})(?![\w-])", re.I) for key in ("asked", "against", "fine"))
        if not asked.search(terms):
            continue
        if any(not NEGATED.search(case[:m.start()]) for m in against.finditer(case)) and not fine.search(case):
            return name, []
        if not fine.search(case):
            open_ones.append(name)
    return None, open_ones


def barred(text, held, case):
    """The words of a clause that takes no returns of goods like these ("opened earbuds are final sale"), or ""."""
    for m in _words("barred").finditer(text):
        left, right = clause_of(text, m.start(), m.end())
        words = text[left:right]
        kinds = groups_in(words.replace(m[0], " "))   # "final sale" is no sale item
        nouns = {word for word in re.findall(r"[a-z]{4,}", words.lower()) if word not in rules()["plain_words"]}
        if (kinds and kinds <= groups_in(case)) or (not kinds and nouns and nouns & set(re.findall(r"[a-z]{4,}", case.lower()))):
            return words.strip()
    return ""


def fee_of(text, case):
    """(the fee, its words, True when it is for goods like these) or None. A fee "on opened electronics" is not kept on a sealed tablet."""
    fee = FEE.search(text) or FEE_FLAT.search(text)
    if not fee:
        return None
    left, right = clause_of(text, fee.start(), fee.end())
    lacking = groups_in(text[left:right]) - groups_in(case)
    return fee, f"a fee of {fee[1]} % is kept" if fee.re is FEE else f"a fee of {fee[1]}{fee[2]} is kept", not lacking


def excepted(terms, case):
    """(the goods of the case that the terms leave out, every exception the case does not name) from "except swimwear and gift cards"."""
    said, open_ones = set(re.findall(r"[a-z][a-z-]{3,}", case.lower())), []
    for m in EXCEPT.finditer(terms):
        for item in re.split(r",|\band\b|\bor\b", m[1]):
            nouns = [word for word in re.findall(r"[a-z][a-z-]{3,}", item.lower()) if word not in rules()["plain_words"]]
            if nouns and all(any(word[:4] == held[:4] for held in said) for word in nouns):
                return item.strip(), []
            open_ones += [item.strip()] if nouns else []
    return "", open_ones


def cost_of(text, window, case):
    """Who pays, by the clause after the window or by the terms as a whole."""
    if fee := fee_of(text, case):
        return fee[1] if fee[2] else "the fee in the terms is for other goods than these"
    near = SENTENCE.split(text[window.start:])[0] if window else text
    for part in (near, text):
        if _words("buyer_pays").search(part):
            return "the buyer pays the return shipping"
        if _words("free").search(part):
            return "the return is free"
    return ""


def special(words):
    """The words of a window that can name goods this service has no group for."""
    return {word for word in re.findall(r"[a-z]{4,}", words.lower()) if word not in rules()["plain_words"] and not TERMS.fullmatch(word) and word not in SPELLED}


def choose(held, case):
    """The window of the goods: the one whose kind of goods the case names, then the one for all other goods, then a single plain window."""
    plain, kinds = [window for window in held if window.kind == "plain"], groups_in(case)
    fitting = [window for window in plain if window.groups and window.groups <= kinds]
    if fitting:
        return max(fitting, key=lambda window: len(window.groups))
    if rest := [window for window in plain if window.rest]:
        return rest[0]
    loose = [window for window in plain if not window.groups]
    if len(loose) == 1 and (len(plain) == 1 or not special(loose[0].words)):   # "clothing 60 days" beside "electronics 15 days" is for clothing only
        return loose[0]
    return plain[0] if len(plain) == 1 and not (rules()["opposite"].keys() & plain[0].groups and kinds & {
        rules()["opposite"][name] for name in plain[0].groups if name in rules()["opposite"]}) else None


def read(question, today, shop=""):
    """The case under the terms of the question, or None when it states no terms, no time, or one plain window that needs no weighing."""
    text = question.replace("’", "'")
    text = re.sub(re.escape(shop), lambda m: " " * len(m[0]), text, flags=re.I) if len(shop) > 2 else text   # "Alder Shoes" is a name, not a pair of shoes
    held = windows(text)
    if not held or not (TERMS.search(text) and RETURNING.search(text)):
        return None
    case = told(text, held)
    used, dates = days_used(case, today, text)
    if used is None:
        used, dates = days_used(text, today)
    chosen = choose(held, case)
    if used is None and dates and chosen and len(held) == 1:   # goods that come later: only the last day can be told
        return Case(held, chosen, None, f"The return window is {chosen.days} days.", None, "", dates)
    if used is None:
        return None
    faulty = bool(_words("fault").search(case)) and not re.search(r"\bno\s+(?:defects?|faults?|damage)\b", case, re.I)
    fault, credit, exchange = (next((window for window in held if window.kind == kind), None) for kind in ("fault", "credit", "exchange"))
    if faulty and fault:
        return at_fault(text, held, fault, chosen, used, dates)
    if chosen is None:
        return None if len(held) == 1 else unclear(held, used, dates)
    terms = text if len(held) == 1 else chosen.words
    if no := barred(text, held, case):
        return Case(held, chosen, used, f"No: by the terms given, no return is taken here ({no}).", False, "", dates)
    out, others = excepted(text, case)
    if out:
        return Case(held, chosen, used, f"No, the return is not allowed: the terms leave out {out}.", False, "", dates)
    failed, unsaid = broken_condition(terms, case)
    within = used <= chosen.days
    cost = cost_of(text, chosen, case)
    what = f"the {chosen.days}-day window{' for ' + label(chosen) if len(held) > 1 and (chosen.groups or chosen.rest) else ''}"
    if failed == "returned with the receipt" and credit and used <= credit.days:
        return Case(held, credit, used, f"Store credit only: a refund needs the receipt. {counted(used)} is within the {credit.days} days for store credit.", True, "", dates)
    if failed:
        return Case(held, chosen, used, f"No, the return is not allowed: the goods must be {failed}, and they are not. "
                    f"{counted(used)} is {'within' if within else 'past'} {what}.", False, "", dates)
    if not within:
        over = used - chosen.days
        ended = f"on {dates['from'] + dt.timedelta(days=chosen.days)}" if dates else f"{over} day{'' if over == 1 else 's'} earlier"
        text = f"No, the return is not allowed: {counted(used)} is past {what}, which ended {ended}."
        for other, name in ((credit, "store credit"), (exchange, "an exchange")):
            if other and used <= other.days:
                return Case(held, other, used, f"{name.capitalize()} only: day {used} is past the {chosen.days}-day window for a refund and inside "
                            f"the {other.days} days for {name}.",
                            True, "", dates)
        return Case(held, chosen, used, text, False, "", dates)
    said = f"Yes, the return is allowed: {counted(used)} is within {what}{'' if chosen.days > used else ', on its last day'}"
    said += f", and {cost}." if cost else "."
    known = [word for sides in rules()["conditions"].values() for word in sides["asked"]]
    unsaid += [m[1].lower() for m in UNKNOWN.finditer(terms) if m[1].lower() not in known]
    notes = [f"The terms ask that the goods are {' and '.join(unsaid)}; the question does not say so."] if unsaid else []
    notes += [f"The terms leave out {', '.join(others)}; the goods were not taken for one of these."] if others else []
    return Case(held, chosen, used, said, True, cost, dates, notes)


def counted(days):
    return f"{days} day{'' if days == 1 else 's'}"


def at_fault(text, held, fault, chosen, used, dates):
    """Damaged or faulty goods: the time to report comes first, then what an ordinary return still gives."""
    if used <= fault.days:
        gives = "the free replacement applies" if re.search(r"\bfree\s+replacement\b", fault.words, re.I) else "the fault return is available"
        return Case(held, fault, used, f"Yes: the fault was reported on day {used}, inside the {fault.days} days for faults or damage, so {gives}.", True, "", dates)
    late = f"the fault was reported on day {used}, after the {fault.days} days for faults or damage"
    if chosen and used <= chosen.days:
        cost = cost_of(text, chosen, told(text, held))
        return Case(held, chosen, used, f"Only an ordinary return: {late}, so no free replacement; the {chosen.days}-day window is still open"
                    + (f", and {cost}." if cost else "."), True, cost, dates)
    return Case(held, fault, used, f"No: {late}.", False, "", dates)


def label(window):
    if window.kind != "plain":
        return {"fault": "faults", "credit": "store credit", "exchange": "exchanges"}[window.kind]
    if re.search(r"\bnon-?members?\b", window.words, re.I):
        return "non-members"
    if window.rest or not window.groups:
        return "other goods" if window.rest else "goods"
    return " ".join(sorted(rules()["groups"][name][0] for name in window.groups)) + ("" if window.groups & set(rules()["own_noun"]) else " goods")


def unclear(held, used, dates):
    rows = "; ".join(f"{window.days} days for {label(window)}" for window in held)
    return Case(held, None, used, f"Cannot tell which window applies: the terms give {rows}, and the question does not say which kind of goods this is. "
                f"{used} days have passed.", None, "", dates)


def refund(question, case):
    """What is left of the price after the fee the terms keep, as a sentence, or "" when no money comes back or no fee is named."""
    fee = fee_of(question, told(question, case.windows))
    if not fee or not case.allowed or case.chosen.kind != "plain":
        return ""
    prices = PRICE.findall(FEE_FLAT.sub(" ", question))
    if len(prices) != 1 or not re.search(r"\b(?:refund|get|receive|how\s+much)\b[^.]*\?", question, re.I):
        return ""
    price = Decimal(prices[0][1].replace(",", ""))
    left = price if not fee[2] else price * (100 - Decimal(fee[0][1])) / 100 if fee[0].re is FEE else price - Decimal(fee[0][2])
    return f" The refund is {prices[0][0]}{left:,.2f} of {prices[0][0]}{price:,.2f}." if left >= 0 else ""


def last_day(case):
    return case.dates["from"] + dt.timedelta(days=case.chosen.days) if case.dates and case.chosen else None
