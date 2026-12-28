"""Incidents on a company's public status page: which ones a past day, a past period or this moment held. Read by endpoint-health."""
import datetime as dt
import re
from urllib.parse import urlsplit

from teras import lalu, tempoh
from teras.balasan import reply
from teras.klien import SourceDown
from teras.tetapan import sources

INCIDENT = re.compile(r"\bincidents?\b", re.I)
TROUBLE = re.compile(r"\b(?:incidents?|outages?|disruptions?|down|offline|problems?|issues?)\b", re.I)
PERCENTAGE = re.compile(r"\bup-?time\b|\bdowntime\b|\bavailability\b|%|\bsla\b", re.I)
GRADED = re.compile(r"\b(critical|major|minor)(?:\s+(?:or|and)\s+(critical|major|minor))?\s+(?:incident|outage|disruption)s?\b", re.I)
NAMED_MAX = 3


def page_of(text, pages):
    """(key, label) of the status page of the service a text names, by its name or by the address of the page; (None, None) without one."""
    for key, names in pages.items():
        host = urlsplit(sources()[f"status-{key}"]["url"]).hostname
        if re.search(rf"(?<![\w.-]){re.escape(host.removeprefix('www.'))}(?![\w-])", text.replace("www.", ""), re.I) or any(
                re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w-]|\.\w)", text, re.I) for name in names):
            return key, names[0]
    return None, None


def stretch(text, now):
    """(start, end, words for it) of the past time a question about trouble names, or None."""
    past = lalu.asked(text, now)
    if past and past.moment:
        if past.vague:
            first, after, _ = lalu.stretch(text)
            start = dt.datetime.combine(first, dt.time(), dt.UTC)
            return start, past.until, f"in {first:%B %Y}" if past.vague == "month" else f"in {first.year}"
        if past.until is None:
            return past.moment, past.moment, f"at {past.moment:%H:%M} UTC on {past.moment.day} {past.moment:%B %Y}"
        return past.moment, past.until, f"on {past.moment.day} {past.moment:%B %Y} (UTC)"
    if re.search(r"\btoday\b", text, re.I):
        return dt.datetime.combine(now.date(), dt.time(), dt.UTC), now, f"so far on {now.day} {now:%B %Y} (UTC)"
    if found := tempoh.period(text, now.date()):
        end = min(dt.datetime.combine(found.end + dt.timedelta(days=1), dt.time(), dt.UTC), now)
        return dt.datetime.combine(found.start, dt.time(), dt.UTC), end, found.label if found.label.startswith(("from", "since", "on")) else f"in {found.label}"
    return None


def moment(value):
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def spell(row, low, high, day):
    """One incident in words: its title, its times and the grade the page gives it. `day` is the one day asked, or None."""
    one_day = low.date() == high.date() == day
    form = "%H:%M" if one_day else "%d %b %H:%M"
    return f"{row['name'].strip()[:80]} ({low:{form}} to {f'{high:{form}} UTC' if row.get('resolved_at') else 'now'}, impact {row.get('impact') or 'not given'})"


async def incidents(question, client, pages, method):
    """The reply for a question whether a named service had incidents, from its own status page; None when the question is about something else."""
    now, (key, label) = client.now(), page_of(question, pages)
    if not key or not TROUBLE.search(question) or PERCENTAGE.search(question):
        return None
    span = stretch(question, now)
    if span is None and not INCIDENT.search(question):
        return None   # "is it down?" is measured, not looked up
    start, end, when = span or (now, now, "that is still open")
    empty = dict.fromkeys(("up", "healthy", "status_code", "latency_ms", "json_valid"))
    try:
        reading = await client.fetch(f"status-{key}")
    except SourceDown:
        return reply(f"Cannot tell: the status page of {label} could not be read, so its incidents are not known.", verdict="source_unavailable", method=method,
                     confidence="none", fields=empty, limitations=["No measurement of now is given in its place."])
    listed, found = reading.json().get("incidents") or [], []
    grade = GRADED.search(question)
    only = [part.lower() for part in grade.groups() if part] if grade else []
    kind = f"{' or '.join(only)} incident".strip()
    for row in listed:
        if only and row.get("impact") not in only:
            continue
        low, high = sorted((moment(row.get("started_at") or row["created_at"]), moment(row["resolved_at"]) if row.get("resolved_at") else now))
        if (low < end and high > start) or (start == end and low <= start <= high and (span or not row.get("resolved_at"))) or start <= low < end:
            found.append((row, low, high))
    oldest = min((moment(row["created_at"]) for row in listed), default=None)
    unseen = bool(span) and (oldest is None or oldest > start)
    limitations = ["This is the company's own record, with the impact it gives; an outside measurement can differ.", "Times are UTC."]
    rows = [{"name": row["name"], "impact": row.get("impact"), "started_at": low, "resolved_at": high if row.get("resolved_at") else None} for row, low, high in found]
    more = {"incidents": rows, "evidence": [reading.evidence()], "fields": empty, "method": method}
    if not found and unseen:
        since = f"goes back to {oldest.day} {oldest:%B %Y} only" if oldest else "is empty"
        return reply(f"Cannot tell: the incident list on {label}'s status page {since}, so it does not cover the time asked ({when}).", verdict="not_covered",
                     confidence="none", limitations=limitations, **more)
    if not found:
        return reply(f"No, {label}'s status page lists no {kind} {when}.", verdict="no_incident", confidence="single", limitations=limitations, **more)
    grades = [row.get("impact") for row, _, _ in found]
    found.sort(key=lambda item: (["critical", "major", "minor"].index(item[0].get("impact")) if item[0].get("impact") in ("critical", "major", "minor") else 3, item[1]))
    told = "; ".join(spell(*item, start.date() if end - start <= dt.timedelta(days=1) else None) for item in found[:NAMED_MAX])
    rest = f"; and {len(found) - NAMED_MAX} more" if len(found) > NAMED_MAX else ""
    count = f"{len(found)} {kind}{'s' * (len(found) != 1)}"
    if unseen:
        limitations.insert(0, f"The list goes back to {oldest.date()} only; earlier incidents of the time asked are not counted.")
    return reply(f"Yes, {label}'s status page lists {count} {when}: {told}{rest}.", verdict="incidents_found", confidence="partial" if unseen else "single",
                 impacts={grade: grades.count(grade) for grade in dict.fromkeys(grades) if grade}, limitations=limitations, **more)
