"""Filings a company made with the US SEC in a period, read from EDGAR: how many, which forms, when, and the link to each."""
import datetime as dt
import re

from teras import tempoh
from teras.balasan import missing, reply
from teras.klien import SourceDown

VERSION = "1.1.1"
METHOD = ("The company is found with EDGAR's own company search (name or ticker), or by its CIK number. Its filings are read from the EDGAR submissions "
          "record and counted when the filing date falls inside the period (both ends included). A form named in the question (8-K, 10-K, Form 4 ...) "
          "or a listed word for one (annual report, insider) narrows the count to that form and its amendments (/A).")
WHY_DISTINCT = "Counts EDGAR filings by filing date over the exact period, names each form with its date, and links every document."
EXAMPLE = "How many SEC filings did Tesla make in the last 12 months?"
CIK = re.compile(r"\bCIK\s*:?\s*0*(\d{1,10})\b", re.I)


def forms_in(text, rule):
    """The forms the text asks for, by their names or listed words; [] = all forms."""
    def named(form):
        said = r"forms?\s+" if len(form) < 3 or form.isdigit() else ""   # "5" or "D" is a form only when the word stands before it
        return re.search(rf"(?<![\w-]){said}{re.escape(form)}s?(?![\w-])", text, re.I)

    found = [form for form in rule["forms"] if named(form)]
    found += [form for word, form in rule["form_words"].items() if re.search(rf"\b{re.escape(word)}s?\b", text, re.I)]
    return list(dict.fromkeys(found))


def entity_text(ask, rule):
    """The words that name the company: the parameter, else the question without the words of the period, the forms and the frame."""
    if ask.get("entity"):
        return ask.get("entity")
    text = ask.question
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
    return " ".join(max(runs, key=len)) if runs else " ".join(words)


async def company(client, text, rule):
    """(cik, EDGAR name, reading, other candidates) or None."""
    if m := CIK.search(text):
        return int(m[1]), None, None, []
    if not text or len(text) > rule["name_max_chars"]:
        return None
    held = await client.fetch("edgar-search", params={"keysTyped": text})
    hits = [row for row in held.json().get("hits", {}).get("hits", []) if row.get("_id", "").isdigit()]
    if not hits:
        return None
    ticker = text.strip().upper()
    best = next((row for row in hits if ticker in (row["_source"].get("tickers") or "").split(", ")), hits[0])
    return int(best["_id"]), best["_source"]["entity"], held, [row["_source"]["entity"] for row in hits[1:4] if row is not best]


def rows(record):
    recent = record.get("filings", {}).get("recent", {})
    keys = ("form", "filingDate", "accessionNumber", "primaryDocument")
    return [dict(zip(keys, values, strict=True)) for values in zip(*(recent.get(key, []) for key in keys), strict=True)]


def link(cik, row):
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{row['accessionNumber'].replace('-', '')}/{row['primaryDocument']}"


async def answer(ask, client):
    rule = ask.options
    text = f"{ask.get('entity') or ''} {ask.get('period') or ''} {ask.question}"
    found = await company(client, entity_text(ask, rule), rule)
    if found is None:
        return missing(["the company (its name as filed with the SEC, its ticker, or its CIK number)"], EXAMPLE, METHOD)
    cik, name, search_reading, others = found
    today, notes = client.now().date(), []
    span = tempoh.period(f"{ask.get('period') or ''} {ask.question}", today, one_day=True)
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
    wanted = forms_in(text, rule)
    every = rows(record)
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
    shown = picked[:rule["max_listed"]]
    evidence = [held.evidence()] + ([search_reading.evidence()] if search_reading else [])
    return reply(text, method=METHOD, value=len(picked), unit="filings", confidence="partial" if notes else "single",
                 fields={"entity": name, "filing_count": len(picked), "filings": [f"{row['form']} {row['filingDate']}" for row in shown],
                         "urls": [link(cik, row) for row in shown]},
                 cik=cik, period={"start": span.start, "end": span.end}, forms=wanted or None, evidence=evidence,
                 limitations=[*notes, *([f"Only the newest {rule['max_listed']} filings are listed; all are counted."] if len(picked) > rule["max_listed"] else []),
                              "Filings are counted by the date EDGAR received them, in US Eastern time.",
                              "Only filings with the US SEC are read; other regulators are not."])
