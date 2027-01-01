"""Rates of pools in a table that the question brings, one row a day: the row of the pool and day asked, in whole basis points. No pool is read.
A table that holds no single row for the question is said to hold none; the live rate never takes its place."""
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import NamedTuple

from teras.tarikh import dates

DAY = r"\d{4}-\d\d-\d\d"
HEADER = re.compile(r"\b(?:utc_)?date\s*,\s*pool\s*,(?:\s*\w{1,30}\s*,){0,12}\s*\w{1,30}(?=\s+\d{4}-\d\d-\d\d\s*,)", re.I)
ROW = re.compile(rf"(?<![\d-])({DAY})\s*([,|])\s*(.*?)(?=\s+{DAY}\s*[,|]|$)", re.S)
NAMES = {"total": ("apy", "apy_pct", "total"), "base": ("base", "apybase", "apy_base", "apy_base_pct"), "reward": ("reward", "apyreward", "apy_reward", "apy_reward_pct")}
ASKS = (("gap", r"\b(?:gap|spread|difference|minus|less)\b"), ("base", r"\bapy_?base\b|\bbase\s+(?:apy|rate|yield|and|or|plus)\b|\bsupply\s+apy\b"),
        ("reward", r"\bapy_?reward\b|\breward\s+(?:apy|rate|yield)\b|\brewards?\b"), ("total", r"\btotal\s+(?:apy|yield)\b|\bapy\s?%"))
FIELDS = re.compile(r"\[[^\[\]]*\bfields\s*:", re.I)   # names the columns, it asks nothing
WORD = {"total": "total APY", "base": "base APY", "reward": "reward APY"}


class Told(NamedTuple):
    text: str
    points: int | None
    more: dict


def whole(percent):
    return int((percent * 100).quantize(Decimal(1), ROUND_HALF_UP))


def decimal(text):
    try:
        return Decimal(text.strip().rstrip("%").strip()) if text.strip() else None
    except InvalidOperation:
        return None


def rows(question):
    """([(day, pool, chain, {kind: per cent or None})], the question around the table) or ([], question)."""
    found, head = [], HEADER.search(question)
    marks = list(ROW.finditer(question, head.end() if head else 0))
    columns = [name.strip().lower() for name in re.split(r"[,\s]+", head[0].strip()) if name.strip()] if head else []
    end = len(question)
    while columns and len(marks) > 1 and marks[-1][2] == "," and marks[-1][3].count(",") < len(columns) - 2:   # a day in the question after the table, no row
        end = marks.pop().start()
    tail = question[end:]
    for m in marks:
        day, sign, body = m.groups()
        if sign == "," and columns:
            cells = [part.strip() for part in body.split(",", len(columns) - 2 if m is marks[-1] else -1)]
            cells[-1], _, rest = cells[-1].partition(" ")
            tail = f"{rest} {tail}"
            if len(cells) != len(columns) - 1:
                return [], question
            row = dict(zip(columns[1:], cells, strict=True))
            pool, chain = row["pool"], row.get("chain", "")
        elif sign == "|" and "|" in body:
            pool, *cells = [part.strip() for part in body.split("|")]
            if cells and (last := re.match(r"(\w+=\s?[\d.]+\s?%?)(?:\s+(.*))?$", cells[-1], re.S)):
                cells[-1], tail = last[1], f"{last[2] or ''} {tail}"
            row, chain = {key.strip().lower(): value for key, _, value in (cell.partition("=") for cell in cells) if value}, ""
        else:
            continue
        found.append((day, pool, chain, {kind: next((decimal(row[name]) for name in names if name in row), None) for kind, names in NAMES.items()}))
    before = question[:head.start() if head else marks[0].start()] if found else question
    return found, f"{before} {tail}".strip() if found else question


def fold(text):
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def asked_kinds(text):
    hits = sorted((m.start(), name) for name, form in ASKS if (m := re.search(form, text, re.I)))
    return [name for _, name in hits]


def read(question, today):
    """The Told of the row asked; one without figures when the table has no single row for it; None when there is no table."""
    table, head = rows(question)
    if not table:
        return None
    head = FIELDS.split(head)[0]
    days = {day.isoformat() for _, day in dates(head, today)}
    words = f" {fold(head)} "
    held = [row for row in table if row[0] in days and f" {fold(row[1])} " in words and (not row[2] or f" {fold(row[2])} " in words)]
    longest = max((len(fold(row[1])) for row in held), default=0)
    held = [row for row in held if len(fold(row[1])) == longest]
    kinds = asked_kinds(head)
    if len(days) != 1 or len(held) != 1 or not kinds:
        why = "it does not say for which one day" if len(days) != 1 else "no single row fits that pool and day" if len(held) != 1 else "it does not say which rate"
        told = f"Cannot tell for certain: the question brings a table of rates, but {why}. No live rate was used in its place."
        return Told(told, None, {"open": not kinds} if not kinds else {})
    day, pool, _, rates = held[0]
    if "gap" in kinds:
        kinds = [kind for kind in kinds if kind != "total"]
        kinds += [kind for kind in ("base", "reward") if kind not in kinds]
    needed = [kind for kind in kinds if kind != "gap"]
    if any(rates[kind] is None for kind in needed):
        return Told(f"Cannot tell for certain: the row of {pool} on {day} gives no {' and no '.join(WORD[kind] for kind in needed if rates[kind] is None)}.", None, {})
    points, said = {kind: whole(rates[kind]) for kind in needed}, []
    for kind in sorted(needed, key=("total", "base", "reward").index):
        said.append(f"{WORD[kind]} {points[kind]} bps ({rates[kind]}%)")
    if "gap" in kinds:
        points["gap"] = points["base"] - points["reward"]
        said.append(f"gap (base minus reward) {points['gap']:+d} bps")
    first = points.get("base", points.get("total", next(iter(points.values()))))
    return Told(f"{pool} on {day}: {', '.join(said)}.", first, {f"{kind}_bps": value for kind, value in points.items()})
