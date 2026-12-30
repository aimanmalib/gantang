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
HALF_YEAR = re.compile(r"\b(?:first|second|1st|2nd)\s+half\s+of\s+(?:FY\s*)?(?:19|20)\d\d\b", re.I)
KNOWN = [tarikh.DATE, HALF_YEAR, tempoh.QUARTER, tempoh.LAST, re.compile(MONTH_YEAR, re.I), re.compile(r"(?<![\w.,])(?:19|20)\d\d(?![\w.,]*\d|\s*" + UNIT + ")", re.I),
         re.compile(r"\d+(?:\.\d+)?\s*%"), re.compile(rf"\b{WORD}\s+nines\b", re.I), re.compile(DAYS, re.I)]   # read elsewhere: dates, periods, targets
NEAR = r"(?:\s+(?!(?:in|over|during|within|for)\b)\w+)"   # "50 minutes over a 30-day month" is a total, not a rate
RATE = re.compile(rf"\b{UNIT}(?:{NEAR}{{0,2}}\s+(?:every|each|daily|weekly|hourly|(?:a|an)\s+(?:day|week|hour|night|month))|{NEAR}?\s+per)\b", re.I)
EACH = re.compile(r"\b(?:each(?!\s+(?:calendar\s+)?(?:day|week|month|quarter|year)\b)|apiece)\b", re.I)   # "uptime each week" is no count
HOURS, MINUTES = r"(?:hours?|hrs?|h)\b", r"(?:minutes?|mins?|m)\b"
SPAN = rf"(?<![\w.,-])(?:{FIGURE}\s*{HOURS}(?:\s+{FIGURE}\s*{MINUTES})?|{FIGURE}\s*{MINUTES})"
UPKEEP = r"(?:(?:(?:pre-?)?announced\s+|agreed\s+|approved\s+|routine\s+)?(?:(?:planned|scheduled)\s+(?:maintenance|downtime|work|outages?)|maintenance))"
UPKEEP_TIME = re.compile(rf"({SPAN})\s+(?:(?:of|for|was|were|during|in|due\s+to|because\s+of)\s+)?(?:(?:an?|the|our|their)\s+)?{UPKEEP}\b"
                         rf"|\b{UPKEEP}\s+(?:windows?\s+)?(?:of|took|lasted|for|was|:)\s+({SPAN})", re.I)
UPKEEP_OUT = re.compile(rf"\b{UPKEEP}[^.?!]{{0,40}}?\b(?:(?:does|do|is|are)(?:\s+not|n['’]t)\s+(?:count\w*|included)|not\s+counted|(?:is|are)\s+(?:excluded|exempt))"
                        r"(?:\s+as\s+downtime)?"
                        rf"|\b(?:exclud(?:es|ing|ed)|except(?:\s+for)?|(?:not|without)\s+counting)\s+(?:any\s+|all\s+|the\s+)?{UPKEEP}\b", re.I)
INSIDE = re.compile(r"\b(?:including|incl\.?|of\s+which|of\s+those)\s*$", re.I)
PERIOD_OF = re.compile(r"\b(?:period|window|cycle|month|quarter|year)\s+$", re.I)   # "a quarter of 92 days" is a period
SPLIT_TIME = re.compile(rf"{HOURS}\s+and\s*$", re.I)


def without_upkeep(text, rule):
    """(text, minutes left out, minutes of them that lie inside a stated total) when the text says that maintenance is no downtime: the maintenance
    times and the clause that excludes them are blanked. Otherwise the text as it is."""
    clause, times = UPKEEP_OUT.search(text), list(UPKEEP_TIME.finditer(text))
    if not clause or any(SPLIT_TIME.search(text[:m.start()]) for m in times):   # "2 hours and 30 minutes of maintenance" can be one time or two
        return text, Decimal(0), Decimal(0)
    out = inside = Decimal(0)
    for m in times:
        minutes = downtime(m[1] or m[2], rule).minutes or Decimal(0)
        out += minutes
        inside += minutes if INSIDE.search(text[:m.start()]) else 0
    blank = list(text)
    for m in (clause, *times):
        blank[m.start():m.end()] = " " * (m.end() - m.start())
    return "".join(blank), out, inside


CLOCK = re.compile(r"(?<![\d:.])([01]?\d|2[0-3])[:.]([0-5]\d)(?::[0-5]\d)?\s*(?:UTC|GMT|Z)?\s*(?:-|–|—|to|until|till)\s*([01]?\d|2[0-3])[:.]([0-5]\d)(?::[0-5]\d)?(?![\d:])"
                   r"(?:\s*(?:UTC|GMT|Z)\b)?")
CLOCK_DAY = re.compile(r"\b(?:\d{1,2}(?:st|nd|rd|th)?\s+MON|MON\s+\d{1,2}(?:st|nd|rd|th)?)\b(?!\s*(?:19|20)\d\d)(?=[^\n;]*\d\s+minutes)".replace(
    "MON", r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*"))
LEFT_OUT = re.compile(r"\b(?:planned|scheduled|maintenance)\b[^\n;]*\b(?:excluded|exempt|not\s+counted|does\s+not\s+count)\b", re.I)


def clocked(text):
    """An outage log with clock times as durations: "02:10-02:31 UTC" becomes "21 minutes", its day is dropped, and so is an entry that is marked as excluded."""
    def length(m):
        return f"{(int(m[3]) * 60 + int(m[4]) - int(m[1]) * 60 - int(m[2])) % 1440} minutes"
    if not CLOCK.search(text):
        return text
    kept = [part for part in re.split(r"(?<=[\n;])", text) if not (CLOCK.search(part) and LEFT_OUT.search(part))]
    return CLOCK_DAY.sub(" ", CLOCK.sub(length, "".join(kept)))


class Reading(NamedTuple):
    minutes: Decimal | None
    seen: list
    doubts: list


def downtime(text, rule):
    """Minutes of the durations the text states, the durations as read, and what was not understood. `rule` = the word lists of options.reading."""
    nouns = rf"(?:{rule['outage_nouns']})"
    doubts = [f'"{m.group().strip()}" may be downtime or a period'
              for m in re.finditer(rf"\b(?:{rule['down_words']})\s+(?:for\s+|of\s+)?(?:{DAYS})", text, re.I) if not PERIOD_OF.search(text[:m.start()])]
    rest = text
    for pattern in KNOWN:
        rest = pattern.sub(" | ", rest)
    counts = []

    def counted(m):
        counts.append(WORDS.get(m[1].lower()) or int(m[1]))
        return f" {m[2]}"
    rest = re.sub(rf"(?<![\w.,-])(\d{{1,3}}|{'|'.join(WORDS)})(?:\s+(?!(?:and|or|{UNIT}))[a-z-]+){{0,2}}\s+({nouns})\b", counted, rest, flags=re.I)
    series = re.compile(rf"(?<![\w,.-])({FIGURE}(?:{JOIN}{FIGURE}){{0,99}})(?:\s*|-(?={UNIT}\s+(?:[a-z]+\s+)?{nouns}))({UNIT})(?!\s*(?:period|window|month|day)\b)", re.I)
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
