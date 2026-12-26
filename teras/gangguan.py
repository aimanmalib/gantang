"""Downtime durations written in a question: "12, 9 and 20 minutes", "1h 30m", "3 outages of 20 minutes each".

Narrow reading: what is understood is added up, and every figure or wording left over is named as a doubt. The caller lowers its confidence for a doubt."""
import re
from decimal import Decimal
from typing import NamedTuple

from teras import tarikh, tempoh

FIGURE = r"(?:\d{1,3}(?:,\d{3})+(?![\d,])|\d+(?:\.\d+)?)"
UNIT = r"(?:hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b"
JOIN = r"(?:\s*,\s*(?:and\s+)?|\s+and\s+|\s*[&+]\s*|\s+plus\s+)"
SECONDS = {"h": 3600, "m": 60, "s": 1}
WORDS = {word: value for value, word in enumerate("two three four five six seven eight nine ten eleven twelve".split(), 2)}
WORD = r"(?:" + "|".join(WORDS) + r"|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|ninety|hundred)"
DAYS = r"\b\d{1,4}[- ]?(?:day|week)s?\b"
MONTH_YEAR = r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(?:19|20)\d\d\b"
KNOWN = [tarikh.DATE, tempoh.QUARTER, tempoh.LAST, re.compile(MONTH_YEAR, re.I), re.compile(r"(?<![\w.,])(?:19|20)\d\d(?![\w.,]*\d|\s*" + UNIT + ")", re.I),
         re.compile(r"\d+(?:\.\d+)?\s*%"), re.compile(rf"\b{WORD}\s+nines\b", re.I), re.compile(DAYS, re.I)]   # read elsewhere: dates, periods, targets
NEAR = r"(?:\s+(?!(?:in|over|during|within|for)\b)\w+)"   # "50 minutes over a 30-day month" is a total, not a rate
RATE = re.compile(rf"\b{UNIT}(?:{NEAR}{{0,2}}\s+(?:every|each|daily|weekly|hourly|(?:a|an)\s+(?:day|week|hour|night|month))|{NEAR}?\s+per)\b", re.I)
EACH = re.compile(r"\b(?:each|apiece)\b", re.I)


class Reading(NamedTuple):
    minutes: Decimal | None
    seen: list
    doubts: list


def downtime(text, rule):
    """Minutes of the durations the text states, the durations as read, and what was not understood. `rule` = the word lists of options.reading."""
    nouns = rf"(?:{rule['outage_nouns']})"
    doubts = [f'"{m.group().strip()}" may be downtime or a period'
              for m in re.finditer(rf"\b(?:{rule['down_words']})\s+(?:for\s+|of\s+)?(?:{DAYS})", text, re.I)]
    rest = text
    for pattern in KNOWN:
        rest = pattern.sub(" | ", rest)
    counts = []

    def counted(m):
        counts.append(WORDS.get(m[1].lower()) or int(m[1]))
        return f" {m[2]}"
    rest = re.sub(rf"(?<![\w.,-])(\d{{1,3}}|{'|'.join(WORDS)})(?:\s+(?!(?:and|or|{UNIT}))[a-z-]+){{0,2}}\s+({nouns})\b", counted, rest, flags=re.I)
    series = re.compile(rf"(?<![\w,.-])({FIGURE}(?:{JOIN}{FIGURE})*)(?:\s*|-(?={UNIT}\s+(?:[a-z]+\s+)?{nouns}))({UNIT})(?!\s*(?:period|window|month|day)\b)", re.I)
    total, seen = Decimal(0), []
    for m in series.finditer(rest):
        figures = re.findall(FIGURE, m[1])
        before = rest[:m.start()]
        if len(figures) > 1 and not re.search(rf"(?:\b(?:{rule['list_leads']}|{nouns})|[:(.?!]|^)\s*$", before, re.I):
            doubts.append(f'"{m.group()}" was read as {len(figures)} durations')
        if re.search(rf"\b(?:{rule['span_leads']})\s*$", before, re.I):
            doubts.append(f'"{m.group()}" may be a period or a limit, not downtime')
        for figure in figures:
            total += Decimal(figure.replace(",", "")) * SECONDS[m[2][0].lower()] / 60
            seen.append(f"{figure} {m[2]}")
    if seen and EACH.search(rest):
        if len(seen) == 1 and len(counts) == 1:
            total, seen = total * counts[0], [f"{counts[0]} x {seen[0]}"]
        else:
            doubts.append('"each" was not applied')
    elif RATE.search(rest):
        doubts.append(f'"{RATE.search(rest).group()}" is a rate and was counted once')
    elif seen and max(counts, default=1) > len(seen) and not re.search(rf"\b(?:{rule['total_words']})\b", rest, re.I):
        doubts.append(f"{max(counts)} outages are named and {len(seen)} durations were read")
    if m := re.search(rf"\b(?:{rule['excluded_words']})\b", rest, re.I):
        doubts.append(f'"{m.group()}" may leave time out')
    if len(seen) > 1 and (m := re.search(rf"\b(?:{rule['total_words']}|{rule['allowance_words']})\b", rest, re.I)):
        doubts.append(f'with "{m.group()}", one of the durations may not be downtime of its own')
    left = re.findall(rf"(?<![\w-])\d[\d,.:]*\d|(?<![\w-])\d|\b(?:{WORD}|{rule['vague_words']})\b", series.sub(" | ", rest), re.I)
    doubts += [f'"{part}" was not read' for part in dict.fromkeys(left)]
    return Reading(total if seen else None, seen, doubts)
