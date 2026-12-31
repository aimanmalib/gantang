"""What a question about a company asks (which companies, years and place, and whether the facts are among those that are read), and the sentence that tells it.

Used by company-enrich. Narrow reading by pattern; the words that are no names and the facts that are not given are listed in config/servis.yaml."""
import datetime as dt
import re

from teras import sebutan, tarikh
from teras.arah import asked
from teras.soalan import MONTH

DOMAIN = re.compile(r"(?<![\w@.-])(?:https?://)?(?:www\.)?((?:[a-z0-9-]+\.)+[a-z]{2,})(?:/\S*)?", re.I)
SECOND_LEVEL = frozenset(("co", "com", "org", "net", "ac", "gov"))   # "acme.co.uk" is acme
FIRST = "[A-Z0-9À-ÖØ-ÞČĐİŁŚŠŻŽ]"   # Ørsted, Škoda and Électricité begin with a capital too
RUN = re.compile(rf"(?<![\w'’.-]){FIRST}[\w&'’.-]*(?:\s(?:(?:of|and|de|the|&)\s){{0,2}}{FIRST}[\w&'’.-]*)*")
YEAR = r"(?:19|20)\d\d"
WHEN = re.compile(rf"{tarikh.DATE.pattern}|\b{MONTH}\.?\s+{YEAR}\b|(?<![\w.,-])(?:Q[1-4]\s+|FY\s?)?{YEAR}\b(?![\w-])", re.I)
MORE = re.compile(r"\b(more than|over|above|at least|at most|fewer than|less than|under|below)\s+"
                  r"(\d[\d,]*(?:\.\d+)?)\s?(k|thousand|million)?\s+(?:employees|people|staff|workers)\b", re.I)
AN_AMOUNT = re.compile(r"(?<![\d,.])\d[\d,.]*\s?(?:k|thousand|million)?\s+(?:employees|people|staff|workers)\b", re.I)
STARTED = re.compile(rf"\b(?:founded|established|started|incorporated|created)\s+(?:in\s+)?{YEAR}\b", re.I)
A_YEAR = re.compile(rf"(?<![\w.,-])(?:FY\s?)?({YEAR})(?!\w|[.,]\d)", re.I)
BESIDE = re.compile(r"\b(?:(last|next|this)\s+year|(\d{1,2}|one|two|three|four|five|ten)\s+years?\s+ago)\b", re.I)
SMALL = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "ten": 10}
SINCE = re.compile(rf"\bsince\s+(?:\w+\s+){{0,3}}{YEAR}\b", re.I)
STAFF = re.compile(r"\b(?:employ\w*|staff|headcount|people|workers|workforce|how (?:big|large)|size)\b", re.I)
A_FIGURE = re.compile(r"\b(?:figures?|counts?|numbers?|data)\b", re.I)
COUNTED = re.compile(r"\bhow\s+(?:many|big|large)\b|\b(?:head\s?count|workforce|size|number\s+of\s+(?:employees|people|staff|workers))\b", re.I)
LISTED = re.compile(r"\b(?:stock\s+)?exchanges?\b|\bwhere\b[^?]{0,40}\b(?:listed|traded)\b|\bstock\s+listing\b", re.I)
SEAT = re.compile(r"\b(?:headquarter\w*|head office|based|where|city|country)\b", re.I)
SITED = re.compile(r"\b(?:headquartered|based|where|city|country)\b", re.I)
TRADE = re.compile(r"\b(?:industry|industries|sector|line of business|kind of (?:company|business)|what does [^?]{1,60} (?:do|make))\b", re.I)
OTHERWISE = re.compile(r"\b(?:websites?|domain|web address|profile|about|info(?:rmation)?|details|who (?:owns|uses|runs|is behind)|wh(?:ich|at) (?:company|firm))\b", re.I)
IN_PLACE = re.compile(r"(?<!based )(?<!headquartered )(?<!located )(?<!office )(?<!headquarters )(?<!company )(?<!firm )"
                      r"\b(?:in|within)\s+(?:the\s+)?([A-Z][\w-]+(?:\s[A-Z][a-z]+){0,2})")
LINKED = re.compile(r"\s*,?\s*(?:or|and|versus|vs\.?|against|with|to)(?:\s+(?:at|the))?\s*|[^.?!]*\bthan(?:\s+(?:at|does|the))?\s*", re.I)
TOGETHER = re.compile(r"\b(?:both|each|between|respectively|combined|compar\w+|together|which\s+(?:of|has|is|employs))\b", re.I)
SUMMED = re.compile(r"\b(?:combined|together|in total|altogether)\b", re.I)


BRANCH = re.compile(r"\s*(.{2,80}?)\s*\(\s*([A-Z][A-Za-z .'-]{3,40})\s*\)\s*")   # "GSMA (France)": a name and the country it is asked for


def label_of(host):
    """The name in a web host: "fanuc" of www.fanuc.co.jp."""
    labels = host.lower().split(".")
    return (labels[-3] if len(labels) > 2 and labels[-2] in SECOND_LEVEL else labels[-2]) if len(labels) > 1 else host


def undated(text):
    """A date is no part of a name: "Nokia's headcount as of 31 December 2018"."""
    return WHEN.sub(" , ", text)


def runs(text, rule):
    """[(start, end, name, stands after "in" or "from")]; a comma or a word in small letters ends a name: "Acme Group, the Swiss maker" is Acme Group."""
    dropped, names = set(rule["not_names"]) - {"of", "and"}, []
    for run in RUN.finditer(text):
        part, placed = [], bool(re.search(r"\b(?:in|from)\s+$", text[max(0, run.start() - 8): run.start()]))
        for word in [*run.group().split(), ""]:
            if word and word.lower().strip("?.,'’") not in dropped:
                part.append(word)
                continue
            name = re.sub(r"(?:'s|’s)$", "", " ".join(part).strip(" ?.,")).strip()
            if name and name.lower() not in sebutan.countries():
                names.append((run.start(), run.end(), name, placed))
            part = []
    return names


def halves(name):
    """"Nokia and Ericsson" as two names; "Marks and Spencer" looks the same, so the caller asks for the whole first unless the question speaks of two."""
    parts = re.split(r"\s+and\s+", name)
    return parts if len(parts) == 2 and all(parts) else [name]


def linked(text, names):
    """The names that the question sets beside each other ("Nokia or Ericsson", "more than Ericsson"), in its order; empty when there is one."""
    chain = []
    for before, after in zip(names, names[1:], strict=False):
        if not before[3] and not after[3] and before[1] < after[0] and LINKED.fullmatch(text[before[1]:after[0]]):
            chain += [name for name in (before[2], after[2]) if name not in chain]
    if chain:   # "A, B or C": what stands before a comma belongs to them
        first = next(at for at, name in enumerate(names) if name[2] == chain[0])
        while first and not names[first - 1][3] and re.fullmatch(r"\s*,\s*", text[names[first - 1][1]:names[first][0]]):
            first -= 1
            chain.insert(0, names[first][2])
    return chain


def subjects(ask, rule):
    """([name, ...], domain or None). A domain is looked up by the name in it; a question names a company with a capital letter ("does it have" names none)."""
    given = (ask.get("company") or "").strip()
    domain = DOMAIN.search(given or ask.question)
    if domain and not domain[1][0].isdigit():
        return [label_of(domain[1])], domain[1].lower().removeprefix("www.")
    if (part := BRANCH.fullmatch(given)) and part[2].lower() in sebutan.countries():
        return [part[1]], None
    text = undated(AN_AMOUNT.sub(" , ", sebutan.without_adjectives(ask.question)))
    names = runs(text, rule)
    several = linked(text, names)
    if not several and names and TOGETHER.search(text):
        several = halves(max(names, key=lambda row: (not row[3], len(row[2])))[2])
    if len(several) > 1 and (not given or given.lower() in [name.lower() for name in several]):
        return several, None
    if given or not names:
        return [given] if given else [], None
    return [max(names, key=lambda row: (not row[3], len(row[2])))[2]], None


def years(question, today):
    """([year, ...] a question about staff asks for, in its order, whether the newest count is asked for beside them). A year told in passing is left alone."""
    if not STAFF.search(question):
        return [], False
    put = asked(question) or question
    rest = [part for part in re.split(r"(?<=[.!?])\s+", question) if part not in put and (STAFF.search(part) or A_FIGURE.search(part))]
    text = STARTED.sub(" ", AN_AMOUNT.sub(" ", " ".join([put, *rest])))
    found = [int(match[1]) for match in A_YEAR.finditer(text)]
    for match in BESIDE.finditer(text):
        back = SMALL.get(match[2].lower()) or int(match[2]) if match[2] else {"last": 1, "this": 0, "next": -1}[match[1].lower()]
        found.append(today.year - back)
    return [str(year) for year in dict.fromkeys(found)], bool(SINCE.search(text))


def place(question, names):
    """The place a question about staff asks for ("in Berlin", "in Germany"), or None. A count is of the whole company."""
    if not STAFF.search(question):
        return None
    own = " ".join(names).lower()
    return next((found[1] for found in IN_PLACE.finditer(undated(question)) if found[1].lower() not in own and found[1] not in ("Wikidata", "Total")), None)


def outside(question, rule, domain):
    """([facts asked for that are not given], whether nothing else is asked)."""
    put = asked(question) or question
    other = list(dict.fromkeys(word.lower() for word in re.findall("|".join(rule["not_given"]), put, re.I)))
    if other:
        return other, not any(pattern.search(put) for pattern in (COUNTED, MORE, SITED, TRADE, LISTED))
    known = domain or any(pattern.search(question) for pattern in (STAFF, SEAT, TRADE, LISTED, OTHERWISE))
    return [], bool(asked(question)) and not known


def day(written):
    """"2019" as "in 2019", "2019-09-30" as "on 30 September 2019"."""
    parts = [int(part) for part in written.split("-")]
    if len(parts) == 1:
        return f"in {written}"
    said = dt.date(*parts, *([1] if len(parts) == 2 else []))
    return f"in {said:%B %Y}" if len(parts) == 2 else f"on {said.day} {said:%B %Y}"


def compared(question, count):
    """"Yes. " or "No. " for "does it have more than 100,000 employees?", else nothing."""
    found = MORE.search(question)
    if not found or count is None:
        return ""
    limit = float(found[2].replace(",", "")) * {"k": 1e3, "thousand": 1e3, "million": 1e6}.get((found[3] or "").lower(), 1)
    word = found[1].lower()
    held = count >= limit if word == "at least" else count <= limit if word == "at most" else count > limit if word in ("more than", "over", "above") else count < limit
    return "Yes. " if held else "No. "


def of_year(counts, year):
    """The first count of that year: (count, date), or None."""
    return next((row for row in counts if (row[1] or "").startswith(year)), None)


def said(count):
    return f"{count[0]:,} employees {day(count[1]) if count[1] else '(no date given)'}"


def named(row):
    return f"{row['company']}{' (' + row['domain'] + ')' if row['domain'] else ''}"


def staff_of(row, years, newest):
    """(sentence part, the count that is meant or None, what cannot be told). Without a year in the question: the count that is taken as the present one."""
    counts = row["counts"]
    if not counts:
        return "no employee count in Wikidata", None, f"Cannot tell how many employees {row['company']} has: Wikidata holds no employee count for it."
    if not years:
        return said(counts[0]), counts[0], ""
    of_years = {year: of_year(counts, year) for year in years}
    lacking = [year for year, count in of_years.items() if not count]
    told = [count for count in of_years.values() if count]
    if newest and counts[0] not in told:
        told.append(counts[0])
    doubt = ""
    if lacking:
        near = sorted({count[1][:4] for count in counts if count[1]}, key=lambda year: (abs(int(year) - int(lacking[0])), year))[:4]
        doubt = (f"Cannot tell for {' and '.join(lacking)}: Wikidata holds no usable count of {'that year' if len(lacking) == 1 else 'those years'} for {row['company']}"
                 f"{' (it has ' + ', '.join(sorted(near)) + ')' if near else ''}.")
    if not told:
        return f"{said(counts[0])} (the count taken as the present one)", counts[0], doubt
    text = "; ".join(map(said, told))
    if len(told) == 2 and not lacking:
        early, late = sorted(told, key=lambda count: count[1] or "")
        change = late[0] - early[0]
        text += f" ({'no change' if not change else f'{abs(change):,} ' + ('more' if change > 0 else 'fewer') + ' at the later date'})"
    return text, told[0], doubt


def set_beside(rows, question, years, newest):
    """(answer sentence, row that leads, whether something is missing) for a question about more than one company."""
    parts, doubts, counts = [], [], []
    on_staff = STAFF.search(question) or not (SEAT.search(question) or TRADE.search(question))
    for row in rows:
        text, count, doubt = staff_of(row, years, newest)
        counts.append((count, row))
        shown = [text] if on_staff else []
        shown += [f"industry {row['industry'] or 'not listed'}"] if TRADE.search(question) else []
        shown += [f"headquarters {row['headquarters'] or 'not listed'}"] if SEAT.search(question) else []
        doubts += [doubt] if doubt and on_staff else []
        parts.append(f"{named(row)}: {', '.join(shown)}")
    if not on_staff:
        return "; ".join(parts), rows[0], False
    if doubts:
        return f"{' '.join(doubts)} {'; '.join(parts)}", rows[0], True
    top, lead = max(counts, key=lambda pair: pair[0][0])
    apart = len({(count[1] or "")[:4] for count, _ in counts}) > 1
    first = (f"Together {sum(count[0] for count, _ in counts):,} employees" if SUMMED.search(question)
             else "The counts are equal" if len({count[0] for count, _ in counts}) == 1 else f"{lead['company']} has the most employees of the {len(rows)}")
    first += " by the counts held, which are of different years" if apart else ""
    return f"{first}: {'; '.join(parts)}", lead, apart


def one_company(row, question, years, newest):
    """(answer sentence without its source, whether something asked for is missing)."""
    text, count, doubt = staff_of(row, years, newest)
    parts = [text, f"industry {row['industry']}" if row["industry"] else "no industry listed",
             f"headquarters {row['headquarters']}" if row["headquarters"] else "no headquarters listed"]
    lead = f"{named(row)}: "
    asks = [STAFF.search(question), TRADE.search(question), SEAT.search(question)]
    if asks[0]:
        if doubt:
            lead, parts = f"{doubt} {lead}", parts if count else parts[1:]
        elif not years or len(years) == 1:
            lead = compared(question, count[0]) + lead
    else:   # the asked facts stand first, in the order of the question
        lacking = [word for word, ask in (("industry", asks[1]), ("headquarters", asks[2])) if ask and not row[word]]
        doubt = f"Cannot tell the {' or the '.join(lacking)}: Wikidata lists none for {row['company']}." if lacking else ""
        lead = f"{doubt} {lead}".lstrip()
        parts = [part for _, _, part in sorted((not ask, ask.start() if ask else at, part) for at, (ask, part) in enumerate(zip(asks, parts, strict=True)))]
    if LISTED.search(question):
        parts.append(f"listed on {row['exchange']}" if row.get("exchange") else "no stock exchange listed")
    return lead + "; ".join(parts), bool(doubt)
