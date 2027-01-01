"""Filings a company made with the US SEC in a period, read from EDGAR: how many, which forms, when, and the link to each."""
import datetime as dt
import re

from teras import failan, sebutan, tempoh
from teras.balasan import missing, reply
from teras.klien import SourceDown

VERSION = "1.2.0"
METHOD = ("The company is found with EDGAR's own company search (name or ticker), or by its CIK number. Its filings are read from the EDGAR submissions "
          "record and counted when the filing date falls inside the period (both ends included). A form named in the question (8-K, 10-K, Form 4 ...) "
          "or a listed word for one (annual report, insider) narrows the count to that form and its amendments (/A). "
          "Asked for the latest filing, for its date, accession number or period, or whether the report for a period was filed, the reply opens with that filing.")
WHY_DISTINCT = "Counts EDGAR filings by filing date over the exact period, names each form with its date, and links every document."
EXAMPLE = "How many SEC filings did Tesla make in the last 12 months?"
SHORT = {"company": "Co", "corporation": "Corp", "incorporated": "Inc", "limited": "Ltd"}   # EDGAR writes the short form and finds nothing for the long one
FORMS = {"co", "corp", "inc", "ltd", "plc", "llc", "lp", "sa", "ag", "nv", "the", *SHORT}
DID = re.compile(r"^\W*(?:did|has|have)\b(?!.*\b(?:late|on time|more|fewer|less|than|before|after|first|only|new|why|when|how)\b)", re.I | re.S)
LATEST = re.compile(r"(?:^\W*|[.?!:]\s+)(?:when|(?:on |in )?what (?:date|day|month))\b", re.I)
TICKER = re.compile(r"^\s*(?:ticker|symbol|stock)\s*:?\s+(?=[A-Z]{1,5}\b)", re.I)
WITHIN = re.compile(r"\b(?!(?:Number|List|Count|Filings?|Reports?|Forms?|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec))([A-Z][a-z]+) (of|and) (?=[A-Z][a-z])")
HOLD = "ǁ"   # a letter that no name has: "Bank of America" stays one name while "of" is taken out of the question
TICKER_FIRST = re.compile(r"\s*(?-i:[A-Z][A-Z.]{0,5})\s*\(([^()]{3,})\)\s*")   # "CB (Chubb Ltd)"
LAG = re.compile(r"\bhow\s+(?:long|many\s+days|soon|late)\b[^.?!]{0,30}\bafter\b", re.I)
CIK = re.compile(r"\bCIK\s*:?\s*0*(\d{1,10})\b", re.I)


def forms_in(text, rule):
    """The forms the text asks for, by their names or listed words; [] = all forms."""
    def named(form):
        said = r"forms?\s+" if len(form) < 3 or form.isdigit() else ""   # "5" or "D" is a form only when the word stands before it
        return re.search(rf"(?<![\w-]){said}{re.escape(form)}s?(?![\w-])", text, re.I)

    found = [form for form in rule["forms"] if named(form)]
    found += [form for word, form in rule["form_words"].items() if re.search(rf"\b{re.escape(word)}s?\b", text, re.I)]
    found = list(dict.fromkeys(found))
    changed = [form for form in found if re.search(rf"(?<![\w-]){re.escape(form)}/A(?![\w-])", text, re.I)] or (found if re.search(r"\bamended\b", text, re.I) else [])
    return [f"{form}/A" for form in changed] or found


def entity_text(ask, rule):
    """The words that name the company: the parameter, else the question without the words of the period, the forms and the frame."""
    if ask.get("entity"):
        given = TICKER.sub("", ask.get("entity"))
        return m[1].strip() if (m := TICKER_FIRST.fullmatch(given)) else given
    text = WITHIN.sub(rf"\1{HOLD}\2{HOLD}", sebutan.without_adjectives(ask.question))
    for pattern in rule["frame_words"]:
        text = re.sub(pattern, " ", text, flags=re.I)
    words = re.sub(r"\s+", " ", text).strip(" ?.,").split()
    runs, run = [], []
    for word in words:  # the longest run of capitalised words: "at Meta Platforms" is "Meta Platforms"
        if word[:1].isupper() or word[:1].isdigit():
            run.append(word)
        else:
            runs, run = [*runs, run], []
    runs = [part for part in [*runs, run] if part]
    return (" ".join(max(runs, key=len)) if runs else " ".join(words)).replace(HOLD, " ")


def plain(name):
    """The words of a company name without its legal form, its tickers and the marks EDGAR adds: "TORO CO (TTC)" and "The Toro Company" are both ["toro"]."""
    bare = re.sub(r"\s*/[A-Z]{2,3}/?$", "", re.sub(r"\s\([A-Z0-9, .-]+\)$", "", name))
    words = re.sub(r"[^\w\s]", " ", bare.lower().replace("&", " and ").replace("'", "").replace("’", "")).split()
    return [word for word in words if word not in FORMS] or words


def form_of(name):
    found = [word for word in re.sub(r"[^\w\s]", " ", re.sub(r"\s\(.*", "", name).lower()).split() if word in FORMS and word != "the"]
    return SHORT.get(found[-1], found[-1]).lower() if found else ""


def spellings(text):
    """The name as written, then the ways EDGAR may hold it."""
    words = re.sub(r"^the\s+", "", text, flags=re.I).replace(" and ", " & ").replace("'", "").replace("’", "").split()
    out = [text, " ".join(words)]
    if len(words) > 1 and (short := SHORT.get(words[-1].lower().strip(".,"))):
        out += [" ".join([*words[:-1], short]), " ".join(words[:-1]).rstrip(",")]
    out += [re.sub(r"(?<=\w)\.(?=\w)", " ", name).rstrip(".,") for name in out if re.search(r"\w\w\.\w\w", name)][-1:]   # "Amazon.com" is "AMAZON COM INC" there
    return list(dict.fromkeys(filter(None, out)))


def rows_of(reading):
    return [row for row in reading.json().get("hits", {}).get("hits", []) if row.get("_id", "").isdigit()]


def matching(hits, text):
    """The row that is the company asked for, or None: EDGAR's search returns the nearest names, whatever they are."""
    asked, ticker = plain(text), text.strip()
    if ticker.isupper() and (row := next((row for row in hits if ticker in (row["_source"].get("tickers") or "").split(", ")), None)):
        return row
    named = [(plain(row["_source"]["entity"]), row) for row in hits]
    same = [row for words, row in named if words == asked]
    same = same or [row for words, row in named if words[:len(asked)] == asked and row["_source"].get("tickers")]
    kind = form_of(text)
    return min(same, key=lambda row: (bool(kind) and form_of(row["_source"]["entity"]) != kind, not row["_source"].get("tickers")), default=None)


async def searched(client, name):
    """EDGAR's search fails now and then the first time a name is asked, and answers the second time."""
    try:
        return await client.fetch("edgar-search", params={"keysTyped": name})
    except SourceDown:
        return await client.fetch("edgar-search", params={"keysTyped": name})


async def company(client, text, rule):
    """(cik, EDGAR name, reading, other candidates). The cik is None when EDGAR's search holds no company of that name; None alone when no name was read."""
    if m := CIK.search(text):
        return int(m[1]), None, None, []
    if not text or len(text) > rule["name_max_chars"]:
        return None
    seen, held, down = [], None, None
    for name in spellings(text):
        try:
            held = await searched(client, name)
        except SourceDown as problem:
            down = problem
            continue
        hits = rows_of(held)
        seen += hits
        best = matching(hits, text)
        if best and not best["_source"].get("tickers") and not form_of(text):   # "Bank of America" finds its shells first; the listed company is named with its form
            try:
                more = await client.fetch("edgar-search", params={"keysTyped": f"{text} Corp"})
                listed = matching([row for row in rows_of(more) if row["_source"].get("tickers")], text)
            except SourceDown:   # the first match stands; the similar names are in the limits
                listed = None
            best, held = (listed, more) if listed else (best, held)
        if best:
            return int(best["_id"]), best["_source"]["entity"], held, [row["_source"]["entity"] for row in hits[1:4] if row is not best]
    if down:   # one spelling was never answered, so the company is not known to be missing
        raise down
    return None, text, held, list(dict.fromkeys(row["_source"]["entity"] for row in seen))[:3]


def rows(record):
    recent = record.get("filings", {}).get("recent", {})
    keys = [key for key in ("form", "filingDate", "accessionNumber", "primaryDocument", "reportDate") if key in recent]
    return [dict(zip(keys, values, strict=True)) for values in zip(*(recent[key] for key in keys), strict=True)]


def link(cik, row):
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{row['accessionNumber'].replace('-', '')}/{row['primaryDocument']}"


HOUSE = re.compile(r"\bCompanies\s+House\b", re.I)   # the register of the United Kingdom: its filing history is not read here
OURS = re.compile(r"\b(?:SEC|EDGAR|10-?[KQ]|8-?K|20-?F|6-?K)\b")


def elsewhere(ask):
    who = ask.get("entity")[:80] or "the company"
    return reply(f"Cannot tell: the filings of {who} at Companies House are not read here, so they are not counted. Only filings with the US SEC (EDGAR) are read.",
                 verdict="not_covered", method=METHOD, confidence="none", fields={"entity": ask.get("entity") or None, "filing_count": None, "filings": [], "urls": []},
                 limitations=["A count from EDGAR would say nothing about Companies House, so none is given in its place."])


async def answer(ask, client):
    if HOUSE.search(ask.question) and not OURS.search(ask.question):
        return elsewhere(ask)
    rule = ask.options
    text = f"{ask.get('entity') or ''} {ask.get('period') or ''} {ask.question}"
    numbers = {m[1] for m in CIK.finditer(ask.question)}   # a CIK in the question decides, whatever the name beside it
    found = await company(client, f"CIK {numbers.pop()}" if len(numbers) == 1 else entity_text(ask, rule), rule)
    if found is None:
        return missing(["the company (its name as filed with the SEC, its ticker, or its CIK number)"], EXAMPLE, METHOD)
    cik, name, search_reading, others = found
    if cik is None:
        near = f" The nearest names it holds: {'; '.join(others)}." if others else ""
        return reply(f"None found: SEC EDGAR's company search holds no company named {name}, so there are no filings to count.{near}", verdict="insufficient_input",
                     method=METHOD, confidence="partial", fields={"entity": None, "filing_count": None, "filings": [], "urls": []},
                     missing=["a company known to EDGAR"], evidence=[search_reading.evidence()],
                     limitations=["A company that is not registered with the US SEC files nothing there. A former or a trading name may be missing from the search.",
                                  "Only filings with the US SEC are read; other regulators are not."])
    today, notes = client.now().date(), []
    dated = f"{ask.get('period') or ''} {ask.question}"
    until = failan.as_of(dated, today)
    span = failan.up_to(dated, today) or tempoh.period(dated, today, one_day=True)
    if span is None:
        start = today - dt.timedelta(days=rule["default_days"])
        span = tempoh.Period(start, today, f"the last {rule['default_days']} days")
        notes.append(f"No period was read, so {span.label} are counted.")
    held = await client.fetch("edgar", path=f"/CIK{cik:010d}.json", empty=404)
    try:
        record = held.json()
    except SourceDown:  # EDGAR answers an unknown CIK with a 404 page, not JSON
        return missing([f"a company known to EDGAR (CIK {cik} has no filings record)"], EXAMPLE, METHOD)
    name = record.get("name") or name
    wanted, every = forms_in(text, rule) or (["10-K", "10-Q"] if failan.PERIODIC.search(ask.question) else []), rows(record)
    leads, period = [], failan.reported(dated, today, {row.get("reportDate") for row in every if row["form"] in failan.COVERS})
    if period and span and span.start == span.end:   # the day is the end of a reporting period, not a day of filing
        span = tempoh.Period(period, today, f"since {period.isoformat()}")
    elif until and span and (span.start == span.end or failan.AS_OF_MONTH.search(dated)):   # "as of 5 May 2026": the year up to that day
        span = tempoh.Period(until - dt.timedelta(days=rule["default_days"]), until, tempoh.span(until - dt.timedelta(days=rule["default_days"]), until))
    if period and failan.wants(ask.question) and not any(row.get("reportDate", "") and row["reportDate"] < period.isoformat() for row in every):
        for path in failan.older_files(record.get("filings", {}).get("files"), period):
            every += rows({"filings": {"recent": (await client.fetch("edgar", path=path)).json()}})
    if failan.wants(ask.question):
        for form in (wanted or [None])[:rule["latest_forms"]]:
            row = failan.newest(every, [form] if form else [], until or (span.end if span and not period else today), period if form in failan.COVERS or not form else None)
            leads += [row] if row else []
    oldest = min((dt.date.fromisoformat(row["filingDate"]) for row in every), default=today)
    if record.get("filings", {}).get("files") and span.start < oldest:
        notes.append(f"Filings before {oldest.isoformat()} are in older EDGAR files that were not read, so the count may be low.")
    picked = [row for row in every if span.start <= dt.date.fromisoformat(row["filingDate"]) <= span.end
              and (not wanted or row["form"] in wanted or row["form"].removesuffix("/A") in wanted)]
    if others and not ask.get("entity"):
        notes.append(f"EDGAR also knows similar names ({'; '.join(others)}); {name} was taken as the best match.")
    kind = f"{' or '.join(('Form ' + form) if form.isdigit() else form for form in wanted)} " if wanted else ""
    noun = "filing" if len(picked) == 1 else "filings"
    words = f"in {span.label} ({tempoh.span(span.start, span.end)})" if span.label.startswith("the last") else (
        span.label if span.label.startswith(("since", "from", "on ")) else f"in {span.label}")
    text = f"{len(picked)} {kind}{noun} by {name} {words} {'was' if len(picked) == 1 else 'were'} found on SEC EDGAR."
    if leads:
        late = bool(span and not period and leads[0]["filingDate"] < span.start.isoformat())   # its newest one is older than the period asked
        first = "filed its" if period else "had filed its latest" if until and until < today else "filed its latest"
        yes = "Yes. " if period and (DID.search(ask.question) or failan.FILED.search(ask.question)) else ""
        said = "; ".join([failan.told(name, leads[0], first), *(failan.told("its latest", row, "").replace("  ", " ") for row in leads[1:])])
        named = not (notes and notes[0].startswith("No period"))
        if DID.search(ask.question) and wanted and not period:
            text = f"{'Yes' if picked else 'No'}. {text} {said}."
        else:
            if period and LAG.search(ask.question):
                said += f", {(dt.date.fromisoformat(leads[0]['filingDate']) - period).days} days after the period closed"
            if failan.WEEKDAY.search(ask.question):
                said = said.replace(f" on {leads[0]['filingDate']}", f" on {dt.date.fromisoformat(leads[0]['filingDate']):%A} {leads[0]['filingDate']}", 1)
            text = f"{yes}{said}." + (f" {text}" if named and not period and (late or len(picked) > len(leads)) else "")
    elif period and failan.wants(ask.question):
        last = failan.newest(every, wanted, until or today)
        text = f"No. {name} has filed no {kind or 'report '}for the period ended {period.isoformat()}." + (f" {failan.told(name, last)}." if last else "")
    elif DID.search(ask.question) and wanted:
        text = f"{'Yes' if picked else 'No'}. {text}"
    if every and not picked and not period and (last := max(row["filingDate"] for row in every)) < span.start.isoformat():
        text += f" Its last filing there is of {last}; it may file under another name since."
    if LATEST.search(ask.question) and not leads:   # the newest one of that form, in the period when one is named
        newest = max((row for row in (every if notes and notes[0].startswith("No period") else picked) if not wanted or row["form"] in wanted),
                     key=lambda row: row["filingDate"], default=None)
        text = f"{name} filed its latest {newest['form']} on {newest['filingDate']}. {text}" if newest else text
    shown = picked[:rule["max_listed"]]
    evidence = [held.evidence()] + ([search_reading.evidence()] if search_reading else [])
    return reply(text, method=METHOD, value=len(picked), unit="filings", confidence="partial" if notes else "single",
                 fields={"entity": name, "filing_count": len(picked), "filings": [f"{row['form']} {row['filingDate']}" for row in shown],
                         "urls": [link(cik, row) for row in [*leads, *(row for row in shown if row not in leads)]][:rule["max_listed"]]},
                 latest=[{key: row[key] for key in ("form", "filingDate", "reportDate", "accessionNumber") if row.get(key)}
                         | {"url": link(cik, row)} for row in leads] or None,
                 cik=cik, period={"start": span.start, "end": span.end}, forms=wanted or None, evidence=evidence,
                 limitations=[*notes, *([f"Only the newest {rule['max_listed']} filings are listed; all are counted."] if len(picked) > rule["max_listed"] else []),
                              "Filings are counted by the date EDGAR received them, in US Eastern time.",
                              "Only filings with the US SEC are read; other regulators are not."])
