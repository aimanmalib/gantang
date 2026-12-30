"""The past: the block or moment a question names, the block of a moment, and a chain's state at an old block. Read only.

Narrow reading (KG12): "block 21,000,000", a calendar date with or without a time, a Unix time, "3 days ago", "yesterday", "end of 2024".
"""

import datetime as dt
import re
from dataclasses import dataclass
from functools import cache

import yaml

from teras import evm, tarikh
from teras.klien import SourceDown
from teras.tempoh import MONTH, MONTHS, NAME, UNITS, WORDS, month_end
from teras.tetapan import ROOT

NUMBER = r"\d{1,3}(?:[,_ ]\d{3})+(?!\d)|\d+"
BLOCK = re.compile(
    rf"\bblock(?:[\s_-]*(?:number|height|no\.?|num|tag))?\s*(?:is|was|of|at)?\s*[:=#(]?\s*(0x[0-9a-f]+|{NUMBER})(?!\w|\.\d|\s*(?:confirmations?|blocks?|ago|seconds?|minutes?|gwei|wei)\b)"
    rf"|\bheight\s*(?:of\s*)?[:=#]?\s*({NUMBER})\b|(?<![\w&])#\s?(\d{{5,}}|\d{{1,3}}(?:,\d{{3}})+)\b",
    re.I,
)
CLOCK = re.compile(r"^\s*(?:T|,|at|@|-)?\s*(\d{1,2})(?::(\d{2}))?(?::(\d{2}))?(?:\.\d+)?\s*(am|pm|a\.m\.|p\.m\.)?\s*(Z|UTC|GMT|[+-]\d{2}:?\d{2})?(?![\w%])", re.I)
BEFORE = re.compile(r"\b(\d{1,2}):(\d{2})(?::(\d{2}))?\s*(am|pm)?\s*(?:UTC|GMT)?\s*(?:,\s*)?(?:on\s+)?(?:the\s+)?$", re.I)
UNIX = re.compile(r"(?<![\w.,$#])1[3-9]\d{8}(?![\w.,]*\d)")
AGO = re.compile(r"\b(\d{1,4}|" + "|".join(WORDS) + r")\s+(day|week|month|year)s?\s+(?:ago|earlier)\b", re.I)
HOURS = re.compile(r"\b(\d{1,3}|an?|" + "|".join(WORDS) + r")\s+hours?\s+(?:ago|earlier)\b", re.I)
WEEKDAY = re.compile(r"\blast\s+(mon|tues|wednes|thurs|fri|satur|sun)day\b", re.I)
ISO = re.compile(r"\b(\d{4})[-/](\d{2})[-/](\d{2})(T(?=\d))?", re.I)
SLASHED = re.compile(r"(?<![\d/.])(\d{1,2})/(\d{1,2})/((?:19|20)\d\d)(?![\d/])")
IN_YEAR = re.compile(r"\b(?:in|during|for|of|throughout)\s+((?:19|20)\d\d)\b(?!-)", re.I)
TODAY_AT = re.compile(r"\bat\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?(?!\w)", re.I)
END = re.compile(rf"\b(end|start|beginning|close|turn)\s+of\s+(?:the\s+year\s+)?(?:{NAME}\s+)?((?:19|20)\d\d)\b", re.I)


@cache
def settings():
    return yaml.safe_load((ROOT / "config" / "nod.yaml").read_text(encoding="utf-8"))


def label(chain):
    return settings()["chains"][chain]["label"]


def native(chain):
    return settings()["chains"][chain]["native"]


def labels():
    return ", ".join(entry["label"] for entry in settings()["chains"].values())


def tokens(chain):
    return evm.listed(chain) | {symbol.upper(): address for symbol, address in settings()["tokens"].get(chain, {}).items()}


def readable(text):
    """The text without the names of networks that no node here reads: "Base Sepolia" is not Base."""
    return evm.without_elsewhere(text, {alias for entry in settings()["chains"].values() for alias in entry["aliases"]})


def chain_in(text, given=""):
    """The chain of the parameter (a name, a coin's symbol or a chain id), else the one with the longest alias in the text, or None."""
    text, given = readable(text), readable(given)
    word = re.sub(r"\s*\(.*\)|\s+(?:mainnet|network|chain)$", "", given.strip().lower()).strip()
    for name, entry in settings()["chains"].items():
        if word and word in (name, *(str(one) for one in entry["ids"])):
            return name
    found = [
        (-len(alias), match.start(), name)
        for name, entry in settings()["chains"].items()
        for alias in entry["aliases"]
        if (match := re.search(rf"(?<![\w-]){re.escape(alias)}(?![\w-])", f"{given} {text}", re.I))
    ]
    return min(found)[2] if found else None


def chains_in(text, given=""):
    """Every chain meant, the one of the parameter first. A name inside a longer one counts for the longer one alone: "OP Mainnet" is not Ethereum, "Ethereum Sepolia"
    is the test network."""
    text = readable(text)
    hits = [(match.start(), match.end(), name, alias in settings()["loose"]) for name, entry in settings()["chains"].items() for alias in entry["aliases"]
            for match in re.finditer(rf"(?<![\w-]){re.escape(alias)}(?![\w-]|\s+(?:fees?|apy|rate)\b)", text, re.I)]
    outer = [hit for hit in hits if not any(a <= hit[0] and hit[1] <= b and b - a > hit[1] - hit[0] for a, b, _, _ in hits)]
    firm = [name for _, _, name, loose in sorted(outer) if not loose]
    first = [chain_in("", given)] if given and chain_in("", given) else []
    return list(dict.fromkeys(first + (firm or ([] if first else [name for _, _, name, _ in sorted(outer)]))))


@dataclass(frozen=True)
class Past:
    block: int | None = None
    moment: dt.datetime | None = None
    has_time: bool = True  # False = only a day, a month or a year was named
    until: dt.datetime | None = None  # end of the day, month or year named; None with a time of day
    vague: str = ""  # "month" or "year" when no day was named

    def note(self):
        return [f"Only a {self.vague} was named, so its last day is used."] if self.vague else []


def number(text):
    return int(text, 16) if text.lower().startswith("0x") else int(re.sub(r"\D", "", text))


def block_in(text):
    found = BLOCK.search(evm.ADDRESS.sub(" ", text))
    return number(next(part for part in found.groups() if part)) if found else None


def clock(hour, minute, second, half, zone=None):
    """(time, offset in minutes) or None when the figures are no time of day."""
    hour, minute, second = int(hour), int(minute or 0), int(second or 0)
    if half:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if half.lower().startswith("p") else 0)
    if hour > 23 or minute > 59 or second > 59:
        return None
    digits = zone[1:].replace(":", "") if zone and zone[0] in "+-" else "0000"
    return dt.time(hour, minute, second), (-1 if zone and zone[0] == "-" else 1) * (int(digits[:2]) * 60 + int(digits[2:]))


def in_order(match):
    """06/15/2025 and 15/06/2025 as 2025-06-15. When both numbers can be a month, the month comes first, as in the United States; the reply writes the day in words."""
    first, second = int(match[1]), int(match[2])
    month, day = (second, first) if first > 12 else (first, second)
    return f"{match[3]}-{month:02d}-{day:02d}"


def plain_dates(text):
    """The text with every date in figures written year first; dates that were so already keep their length."""
    return SLASHED.sub(in_order, ISO.sub(lambda m: f"{m[1]}-{m[2]}-{m[3]}{' ' if m[4] else ''}", text))


def moment_in(text, now):
    """(moment in UTC, whether a time of day was given) or None."""
    text = plain_dates(text)
    if found := UNIX.search(text):
        return dt.datetime.fromtimestamp(int(found.group()), dt.UTC), True
    for at, day in sorted(tarikh.dates(text, now.date())):
        written = tarikh.DATE.match(text, at)
        after, ahead = CLOCK.match(text[written.end() :]), BEFORE.search(text[:at])
        parts = None
        if after and (after[2] or after[4]):  # a bare number behind a date is no time
            parts = clock(after[1], after[2], after[3], after[4], after[5])
        elif ahead:
            parts = clock(ahead[1], ahead[2], ahead[3], ahead[4])
        time, shift = parts or (dt.time(), 0)
        return dt.datetime.combine(day, time, dt.UTC) - dt.timedelta(minutes=shift), parts is not None
    midnight = dt.datetime.combine(now.date(), dt.time(), dt.UTC)
    if found := END.search(text):
        year, month = int(found[3]), MONTHS.index(found[2].lower()[:3]) + 1 if found[2] else None
        if found[1].lower() in ("end", "close"):
            return dt.datetime.combine(month_end(year, month or 12), dt.time(23, 59, 59), dt.UTC), True
        return dt.datetime(year, month or 1, 1, tzinfo=dt.UTC), False
    if found := AGO.search(text):
        count = int(found[1]) if found[1].isdigit() else WORDS[found[1].lower()]
        return midnight - dt.timedelta(days=round(count * UNITS[found[2].lower()])), False
    if found := HOURS.search(text):
        count = int(found[1]) if found[1].isdigit() else WORDS.get(found[1].lower(), 1)
        return now - dt.timedelta(hours=count), True
    if found := WEEKDAY.search(text):
        day = ("mon", "tues", "wednes", "thurs", "fri", "satur", "sun").index(found[1].lower())
        return midnight - dt.timedelta(days=(now.weekday() - day - 1) % 7 + 1), False
    if re.search(r"\byesterday\b", text, re.I):
        return midnight - dt.timedelta(days=1), False
    return None


def stretch(text):
    """(start, end, "month" | "year") of the month or year a text names without a day ("in March 2025", "during 2023"), or None."""
    if (found := MONTH.search(text)) and found[2]:
        year, month = int(found[2]), MONTHS.index(found[1].lower()[:3]) + 1
        return dt.date(year, month, 1), month_end(year, month) + dt.timedelta(days=1), "month"
    if found := IN_YEAR.search(text):
        return dt.date(int(found[1]), 1, 1), dt.date(int(found[1]) + 1, 1, 1), "year"
    return None


def asked(text, now):
    """The past point the text names, or None for the present. A moment that has not come yet is no past. For a month or a year `moment` is 00:00 UTC
    of its last day and `until` its end."""
    block = block_in(text)
    if block is not None:
        return Past(block=block)
    if found := moment_in(text, now):
        moment, timed = found
        if moment > now or (not timed and moment.date() == now.date()):
            return None
        return Past(moment=moment, has_time=timed, until=None if timed else moment + dt.timedelta(days=1))
    if found := stretch(text):
        end = dt.datetime.combine(found[1], dt.time(), dt.UTC)
        return Past(moment=end - dt.timedelta(days=1), has_time=False, until=end, vague=found[2]) if end <= now else None
    return None


def today_at(text):
    """The time of day of "at 6 am today" or "this morning at 6:30", or None."""
    found = TODAY_AT.search(text) if re.search(r"\b(?:today|this (?:morning|afternoon|evening))\b", text, re.I) else None
    held = clock(found[1], found[2], None, found[3]) if found and (found[2] or found[3]) else None
    return held[0] if held else None


def two(text, now):
    """The two different days a question compares, earlier first, or []."""
    held = plain_dates(text)
    days = sorted({day for _, day in tarikh.dates(held, now.date()) if day < now.date()})
    return [dt.datetime.combine(day, dt.time(), dt.UTC) for day in days] if len(days) == 2 else []


async def block_of(client, chain, moment):
    """(last block at or before the moment, reading)."""
    if settings()["chains"][chain]["block_api"] is None:
        raise SourceDown(f"no list of block times is read for {label(chain)}; name a block instead of a time")
    reading = await client.fetch("block-at", path=f"/{settings()['chains'][chain]['block_api']}/{int(moment.timestamp())}")
    height = reading.json().get("height")
    if not isinstance(height, int):
        raise SourceDown(f"no block of {label(chain)} is known for {moment:%Y-%m-%d %H:%M} UTC")
    return height, reading


async def head(client, chain):
    result, reading = await client.rpc(settings()["chains"][chain]["now"][0], "eth_blockNumber", [])
    return int(result, 16), reading


async def read(client, chain, method, params, past):
    """(result, reading) from the first node that has it. A null result is a node without that state, not an answer."""
    failed = None
    for source in settings()["chains"][chain]["past" if past else "now"]:
        try:
            result, reading = await client.rpc(source, method, params)
            if result is not None:
                return result, reading
            failed = "the node returned nothing for this block"
        except SourceDown as reason:
            failed = reason
    raise SourceDown(f"no node gave {method} on {label(chain)} ({failed})")


def written(past, block):
    """ "at block 21,000,000" or "on 1 January 2025 (block 21,525,890, 00:00 UTC)"."""
    if past is None or past.moment is None:
        return f"at block {block:,}"
    day = f"{past.moment.day} {past.moment:%B %Y}"
    return f"on {day} at {past.moment:%H:%M} UTC (block {block:,})"
