"""How value locked moved over a day, a week or a month, and the chains that hold most of it."""
import datetime as dt
import re

from teras import llama

MOVES = re.compile(r"\b(?:chang\w*|swings?|mov(?:e[sd]?|ement|ing)|delta|differ\w*|gr(?:ew|own?|owth)"
                   r"|r(?:ise|ose|isen)|f[ae]ll\w*|drop\w*|up or down|performance|trend\w*)\b|%", re.I)
SPANS = {1: re.compile(r"\b(?:1|one)[- ]?d(?:ay)?\b|\b24[- ]?h(?:(?:ou)?rs?)?\b|\bdaily\b|\bday[- ](?:over|on)[- ]day\b|\b(?:past|last) day\b|\bsince yesterday\b", re.I),
         7: re.compile(r"\b(?:7|seven)[- ]?d(?:ays?)?\b|\b(?:1|one)[- ]?w(?:eek)?\b|\bweekly\b|\bweek[- ](?:over|on)[- ]week\b|\b(?:past|last|this) week\b", re.I),
         30: re.compile(r"\b(?:30|thirty)[- ]?d(?:ays?)?\b|\b(?:1|one)[- ]?m(?:onth)\b|\bmonthly\b|\bmonth[- ](?:over|on)[- ]month\b|\b(?:past|last|this) month\b", re.I)}
TOP = re.compile(r"\b(?:top|largest|biggest|main|leading)\s+(?:\w+\s+){0,2}chains\b|\bchain (?:breakdown|split)\b"
                 r"|\b(?:split|broken down|breakdown|breaks? down)\s+(?:by|per|across)\s+(?:\w+\s+)?chains?\b"
                 r"|\b(?:which|what|list\s+the|name\s+the|every|each)\s+(?:block)?(?:chains|networks)\b", re.I)
EACH = re.compile(r"\b(?:which|what|list\s+the|name\s+the|every|each)\s+(?:block)?(?:chains|networks)\b", re.I)
SHOWN = 8   # chains named when all are asked
HOW_MANY = re.compile(r"\b(?:top|largest|biggest)\s+(\d|two|three|four|five)\b", re.I)
WORDS = {"two": 2, "three": 3, "four": 4, "five": 5}


def spans(question):
    """The days over which a change is asked, shortest first; [] when none is."""
    return [days for days, words in SPANS.items() if words.search(question)] if MOVES.search(question) else []


def moved(now, before):
    return None if not before else (now / before - 1) * 100


def listed(item, days):
    """The change in per cent that the list gives for a protocol, or of a family from what each member had before; None when one of them has no figure."""
    rows = item.moves if item.kind == "family" else ((item.tvl, item.change),)
    before = 0
    for value, change in rows:
        if not value:
            continue
        if change.get(days) is None or change[days] <= -100:
            return None
        before += value / (1 + change[days] / 100)
    return moved(item.tvl, before)


def from_days(rows, moment, value, asked):
    """{days: change in per cent} against the readings of the days before `moment`."""
    held = {days: llama.on_day(rows, moment - dt.timedelta(days=days)) for days in asked}
    return {days: moved(value, found[0]) if found else None for days, found in held.items()}


def words(changes):
    """"down 1.20% over 1 day and up 3.41% over 7 days"; a change without a figure is named."""
    said = [f"{'up' if change >= 0 else 'down'} {abs(change):.2f}% over {days} day{'s' if days > 1 else ''}" if change is not None else
            f"no figure for the change over {days} day{'s' if days > 1 else ''}" for days, change in changes.items()]
    return " and ".join(part for part in (", ".join(said[:-1]), said[-1]) if part)


def fields(changes):
    """The first change asked, and all of them by the number of days."""
    held = {str(days): round(change, 2) for days, change in changes.items() if change is not None}
    return {"change_pct": next(iter(held.values())), "changes_pct": held} if held else {}


def largest(chains, question, whole, money):
    """The sentence with the chains that hold most, each with its share."""
    many = HOW_MANY.search(question)
    every = not many and EACH.search(question)
    many = int(WORDS.get(many[1].lower(), many[1])) if many else SHOWN if every else 3
    held = sorted(((value, name) for name, value in chains.items() if value > 0), reverse=True)
    rows = held[:many]
    if not rows or not whole:
        return ""
    if every:
        more = f" and {len(held) - many} more with less" if len(held) > many else ""
        return f"It is held on {len(held)} chain{'s' * (len(held) != 1)}: " + ", ".join(f"{name} {money(value)}" for value, name in rows) + f"{more}."
    return "Largest chains: " + ", ".join(f"{name} {money(value)} ({value / whole * 100:.1f}%)" for value, name in rows) + "."
