"""SLA arithmetic: uptime from downtime or failed requests, the error budget a target allows, and by how much it was missed. Without figures, a named
service's downtime is taken from the incidents on its public status page."""
import calendar
import datetime as dt
import re
from decimal import Decimal

from teras import gangguan, tarikh, tempoh
from teras.balasan import missing, reply
from teras.soalan import SCALE

VERSION = "1.0.1"
METHOD = ("With figures in the question: uptime = 1 - downtime / length of the period (or 1 - failed / total requests); the error budget = (1 - target) x "
          "the period; the SLA is met when uptime is at or above the target. Without figures, for a service with a public status page: downtime = the "
          "union of the windows of its major and critical incidents inside the period, from the page's incident history (Atlassian Statuspage API).")
WHY_DISTINCT = "Does the SLA arithmetic exactly (uptime, error budget, minutes over), and for a named service counts real incident windows from its own status page."
EXAMPLE = "Our SLA is 99.9% for a 30-day month and we had 50 minutes of downtime. What was our uptime, and did we meet the SLA?"
PERIOD_DAYS = re.compile(r"\b(\d{1,4})[- ]?(day|week)s?\b", re.I)
PERIOD_WORDS = {r"\b(?:month|monthly)\b": "month_days", r"\b(?:quarter|quarterly)\b": "quarter_days", r"\b(?:year|annual|yearly)\b": "year_days"}
MONTH = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?(?:\s+((?:19|20)\d\d))?\b", re.I)
PERCENT = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d+)?)\s*%")
UNITS = rf"(?:{'|'.join(sorted(SCALE, key=len, reverse=True))})\b"
COUNT = rf"(?<![\d,.])(\d[\d,]*(?:\.\d+)?(?:\s*{UNITS})?)(?![\d,.]*\d|\s*{UNITS})"   # "5 million" is not 5
CALLS = r"(?:(?:API|HTTP|web)\s+)?(?:requests?|calls?|checks?|probes?)"
FAILS = r"(?:failed|failing|errored|unsuccessful|returned\s+(?:an\s+)?errors?|errors?|5xx|were\s+errors)"
REQUESTS = re.compile(rf"{COUNT}\s+{CALLS}\b", re.I)
FAILED_SHARE = re.compile(rf"\s*%\s+(?:of\s+(?:(?:the|our|all)\s+)?{CALLS}\s+)?{FAILS}\b", re.I)
ALLOWED = re.compile(r"\bhow\s+many\b[^?]*\b(?:fail\w*|errors?)\b|\b(?:allow\w*|budget|permit\w*)\b", re.I)
LEFT = re.compile(r"\bhow\s+(?:much|many)\b[^?]*\b(?:left|remain\w*)\b", re.I)
OVER = re.compile(r"\bby\s+how\s+(?:much|many)\b|\bhow\s+(?:much|many)\b[^?]{0,40}\b(?:over|exceed\w*|too\s+much)\b", re.I)
PARTS = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4}
PART = re.compile(rf"\b(?:(Q)([1-4])|({'|'.join(PARTS)})\s+(quarter|half))\b(?:,?\s+(?:of\s+)?(?:FY\s*)?((?:19|20)\d\d)\b)?", re.I)
OF = r"(?:out\s+)?of\s+(?:(?:the|our|a\s+total\s+of)\s+)?"
FAILED = [re.compile(rf"{COUNT}\s+(?:{FAILS}\s*{CALLS}?|{CALLS}\s+{FAILS})\s*{OF}{COUNT}", re.I),
          re.compile(rf"{COUNT}\s+{OF}{COUNT}\s+{CALLS}\s+{FAILS}", re.I)]
TOTAL_FIRST = re.compile(rf"{COUNT}\s+{CALLS}\b(?!\s+{FAILS})([^\d?!;]{{0,40}}?)\b{COUNT}\s+(?:(?:of\s+(?:them|these|those)|{CALLS})\s+)?{FAILS}\b", re.I)
SUCCEEDED = re.compile(r"\b(?:succe\w+|ok|passed|good|completed)\b", re.I)
FAILURE_RATE = re.compile(r"\b(?:error|failure)\s+rate\b[^%]{0,40}%", re.I)
ASKED = re.compile(r"\b(?:did|do|does|have|has)\b[^.?!]*$", re.I)   # "did we hit 99.9%?" asks about a target; it does not state a measurement
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


def number(text):
    """"7,912" or "18.4 million"."""
    figure, unit = re.fullmatch(r"([\d,.]+)\s*([a-z]*)", text, re.I).groups()
    return Decimal(figure.replace(",", "")) * SCALE.get(unit.lower(), 1)


def show(value, places=4):
    text = f"{value:,.{places}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def part_of_year(text, today):
    """The same as `window` for "the third quarter of 2026", "Q3" or "the first half of 2026"; the latest one that has begun when no year is given."""
    m = PART.search(text)
    if not m or tempoh.QUARTER.search(text) or len(tarikh.dates(text, today)) > 1:
        return None
    place, months = (int(m[2]), 3) if m[1] else (PARTS[m[3].lower()], 6 if m[4].lower() == "half" else 3)
    if place * months > 12 or (months == 6 and not m[5]):   # "the second half" can be of anything
        return None
    first = place * months - months + 1
    year = int(m[5]) if m[5] else today.year - (first > today.month)
    start, last = dt.date(year, first, 1), min(tempoh.month_end(year, place * months), today)
    if start > last:
        return None
    days = (last - start).days + 1
    return start, last + dt.timedelta(days=1), days, f"{f'Q{place}' if months == 3 else ('the first half of', 'the second half of')[place - 1]} {year} ({days} days)", False


def window(text, today, rule):
    """(first day, day after the last, days, label, assumed) of the period the text names; the default number of days up to today when it names none."""
    if m := PERIOD_DAYS.search(text):
        days = int(m[1]) * (7 if m[2].lower() == "week" else 1)
        return today - dt.timedelta(days=days), today + dt.timedelta(days=1), days, f"{days} days", False
    if part := part_of_year(text, today):
        return part
    found = tempoh.period(text, today)
    month = MONTH.search(text)
    if found and (tarikh.dates(text, today) or not month):
        days = (found.end - found.start).days + (not tempoh.LAST.search(text))   # "last week" ends now: 7 days, not 8 calendar dates
        return found.start, found.end + dt.timedelta(days=1), days, f"{found.label} ({days} days)", False
    if month:
        number = MONTHS.index(month[1].lower()) + 1
        year = int(month[2]) if month[2] else today.year - (number > today.month)
        days = calendar.monthrange(year, number)[1]
        first = dt.date(year, number, 1)
        return first, first + dt.timedelta(days=days), days, f"{calendar.month_name[number]} {year} ({days} days)", False
    for pattern, key in PERIOD_WORDS.items():
        if re.search(pattern, text, re.I):
            return today - dt.timedelta(days=rule[key]), today + dt.timedelta(days=1), rule[key], f"{rule[key]} days", False
    days = rule["default_days"]
    return today - dt.timedelta(days=days), today + dt.timedelta(days=1), days, f"{days} days", True


def percents(text, rule):
    """(measured uptime, target) read from the percentages: a figure after a target word is the target, one after an uptime word is measured."""
    measured = target = asked = None
    for m in PERCENT.finditer(text):
        before = text[max(0, m.start() - 45):m.start()]
        value = Decimal(m[1])
        if FAILED_SHARE.match(text, m.end() - 1) and measured is None and value <= 100:   # "0.02% of requests failed"
            measured = 100 - value
        elif re.search(rule["target_words"], before, re.I) and target is None:
            target = value
        elif re.search(rule["measured_words"], before, re.I) and measured is None:
            measured, asked = value, ASKED.search(text[:m.start()])
        elif target is None:
            target = value
    for word, value in rule["nines"].items():
        if target is None and re.search(rf"\b{word} nines\b", text, re.I):
            target = Decimal(str(value))
    return (None, measured) if asked and target is None else (measured, target)


def failed_share(text):
    """(failed, total, the words read) of a count of failed requests, or None."""
    found = [(m, m[1], m[2]) for pattern in FAILED if (m := pattern.search(text))]
    if (m := TOTAL_FIRST.search(text)) and not SUCCEEDED.search(m[2]):
        found.append((m, m[3], m[1]))
    for m, failed, total in found:
        failed, total = number(failed), number(total)
        if 0 < total and failed <= total:
            return failed, total, m.group()
    return None


def named_page(text, rule):
    for key, names in rule["status_pages"].items():
        if any(re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w-])", text, re.I) for name in names):
            return key, names[0]
    return None, None


def merged_minutes(windows, start, end):
    """Minutes covered by the union of the windows, clipped to [start, end)."""
    total, reach = Decimal(0), start
    for low, high in sorted(windows):
        low, high = max(low, reach), min(high, end)
        if high > low:
            total += Decimal(int((high - low).total_seconds())) / 60
            reach = high
    return total


async def from_status_page(key, label, text, client, rule):
    today = client.now()
    first, after, _, span, _ = window(text, today.date(), rule)
    start = dt.datetime.combine(first, dt.time(), dt.UTC)
    end = min(dt.datetime.combine(after, dt.time(), dt.UTC), today)
    reading = await client.fetch(f"status-{key}")
    incidents = reading.json().get("incidents") or []

    def moment(value):
        return dt.datetime.fromisoformat(value.replace("Z", "+00:00")) if value else today
    counted = [(row, moment(row.get("started_at") or row["created_at"]), moment(row.get("resolved_at"))) for row in incidents
               if row.get("impact") in rule["counted_impacts"]]
    counted = [(row, low, high) for row, low, high in counted if high > start and low < end]
    windows = [(low, high) for _, low, high in counted]
    down = merged_minutes(windows, start, end)
    length = Decimal(int((end - start).total_seconds())) / 60
    uptime = (1 - down / length) * 100
    oldest = min((moment(row["created_at"]) for row in incidents), default=today)
    notes = []
    if len(incidents) >= rule["feed_size"] and oldest > start:
        notes.append(f"The page lists its newest {len(incidents)} incidents only, back to {oldest.date().isoformat()}; earlier ones in the period are not counted.")
    _, target = percents(text, rule)
    sentence = (f"{label} uptime was {show(uptime)}% over {span}, counting {len(windows)} major or critical incident"
                f"{'' if len(windows) == 1 else 's'} on its status page ({show(down, 1)} minutes).")
    compliant = None if target is None else uptime >= target
    if target is not None:
        sentence += f" The {show(target)}% target was {'met' if compliant else 'not met'}."
    return reply(sentence, value=float(round(uptime, 6)), unit="percent", method=METHOD, confidence="partial" if notes else "single",
                 fields={"service": label, "uptime_pct": float(round(uptime, 6)), "sla_target_pct": None if target is None else float(target),
                         "compliant": compliant, "period": span},
                 downtime_minutes=float(round(down, 2)), incidents_counted=[
                     {"impact": row["impact"], "started_at": row.get("started_at") or row["created_at"], "resolved_at": row.get("resolved_at")}
                     for row, _, _ in counted],
                 evidence=[reading.evidence()],
                 limitations=[*notes, "An incident window is counted as downtime of the whole service, although many incidents touch one part "
                              "of it; minor incidents are not counted.", "This is the provider's own record, not an outside measurement."])


def allowed_requests(ask, target, total, label):
    """The reply when a number of requests is given and no number of failures: how many may fail when that is asked, else what is missing."""
    if not ALLOWED.search(ask.question):
        return missing(["the number of failed requests"], EXAMPLE, METHOD)
    budget = (100 - target) / 100 * total
    return reply(f"A {show(target)}% SLA allows {show(budget, 2)} failed requests out of {show(total, 0)}.", value=float(round(budget, 4)), unit="requests",
                 method=METHOD, confidence="computed", fields={"service": ask.get("service") or None, "uptime_pct": None, "sla_target_pct": float(target),
                                                               "compliant": None, "period": ask.get("period") or label},
                 limitations=["No failed requests were given, so only the allowance is computed."])


async def answer(ask, client):
    rule, text = ask.options, " ".join(part for part in (ask.get("service"), ask.get("period"), ask.question) if part)
    _, _, days, label, assumed = window(" ".join(part for part in (ask.get("period"), ask.question) if part), client.now().date(), rule)
    minutes = Decimal(days * 1440)
    told, out, inside = gangguan.without_upkeep(ask.question, rule["reading"])   # maintenance that the text says is no downtime
    down, seen, doubts = gangguan.downtime(told, rule["reading"])
    if inside and (down or 0) >= inside:
        down -= inside
    elif out and down is None:
        down = Decimal(0)
    measured, target = percents(ask.question, rule)
    share = failed_share(ask.question)
    if measured is not None:
        doubts = []
    elif share is not None:   # the two counts are read; any other figure is not
        doubts = [doubt for doubt in gangguan.downtime(told.replace(share[2], " "), rule["reading"]).doubts if doubt.endswith("was not read")]
    if m := FAILURE_RATE.search(ask.question):
        doubts = [*doubts, f'"{m.group()}" was not read as a failure rate']
    unread = [f"Not sure of the reading: {'; '.join(doubts)}."] if doubts else []
    if down is None and share is None and measured is None and target is not None and (requests := REQUESTS.search(ask.question)):
        return allowed_requests(ask, target, number(requests[1]), label)
    if down is None and share is None and measured is None and target is not None and not named_page(text, rule)[0]:
        budget = (100 - target) / 100 * minutes
        return reply(f"A {show(target)}% SLA allows {show(budget, 2)} minutes of downtime over {label}.", value=float(round(budget, 4)), unit="minutes",
                     method=METHOD, confidence="unplaced" if unread else "partial" if assumed else "computed",
                     fields={"service": ask.get("service") or None, "uptime_pct": None, "sla_target_pct": float(target), "compliant": None,
                             "period": ask.get("period") or label}, error_budget_minutes=float(round(budget, 4)), period_minutes=float(minutes),
                     limitations=[*unread, *([f"No period length was given, so {label} is used."] if assumed else []),
                                  "No downtime or measured uptime was given, so only the allowance is computed."])
    if down is None and share is None and measured is None:
        key, name = named_page(text, rule)
        if key:
            return await from_status_page(key, name, " ".join(part for part in (ask.get("period"), ask.question) if part), client, rule)
        names = ", ".join(names[0] for names in rule["status_pages"].values())
        return missing([f"the downtime, failed requests or measured uptime (or a service with a public status page read here: {names})"], EXAMPLE, METHOD)
    notes = [f"No period length was given, so {label} is used."] if assumed and share is None and measured is None else []
    if share is not None and re.search(rf"\d\s*{UNITS}", share[2], re.I):
        notes.append("A request count is given in rounded form, so the uptime is as exact as that count.")
    if measured is not None:
        uptime, how = measured, "as stated"
    elif share is not None:
        uptime, how = (1 - share[0] / share[1]) * 100, f"{show(share[0], 0)} failed of {show(share[1], 0)} requests"
    else:
        uptime, how = (1 - down / minutes) * 100, f"{show(down, 2)} minutes down out of {show(minutes, 0)}" + (
            f", {show(out, 2)} minutes of maintenance left out" if out else "")
    if uptime < 0:
        return missing([f"a downtime shorter than the period ({show(down, 2)} minutes is more than {label})"], EXAMPLE, METHOD)
    sentence = f"Uptime was {show(uptime)}%" + ("" if measured is not None else f" over {label} ({how})" if share is None else f" ({how})")
    compliant = budget = over = None
    if target is not None:
        compliant = uptime >= target
        budget = (100 - target) / 100 * minutes
        sentence += f"; the {show(target)}% SLA was {'met' if compliant else 'not met'}"
        if share is None and measured is None:
            over = down - budget
            sentence += (f": it allows {show(budget, 2)} minutes, {show(budget - down, 2)} of them left" if compliant
                         else f": it allows {show(budget, 2)} minutes, exceeded by {show(over, 2)} minutes")
        elif measured is not None:
            sentence += f" (it allows {show(budget, 2)} minutes of downtime over {label})"
    sentence += "."
    if over is not None and (LEFT if compliant else OVER).search(ask.question):   # the figure that is asked for comes first
        lead = f"{show(-over, 2)} minutes of the error budget are left" if compliant else f"The allowance was exceeded by {show(over, 2)} minutes"
        sentence = f"{lead}: {sentence[0].lower()}{sentence[1:]}"
    return reply(sentence, value=float(round(uptime, 6)), unit="percent", method=METHOD, confidence="unplaced" if unread else "partial" if notes else "computed",
                 fields={"service": ask.get("service") or None, "uptime_pct": float(round(uptime, 6)),
                         "sla_target_pct": None if target is None else float(target), "compliant": compliant, "period": ask.get("period") or label},
                 downtime_minutes=None if down is None else float(round(down, 4)), period_minutes=float(minutes),
                 error_budget_minutes=None if budget is None else float(round(budget, 4)), minutes_over=None if over is None else float(round(max(over, 0), 4)),
                 durations_read=seen, limitations=[*unread, *notes, *([] if target is not None else ["No SLA target was given, so compliance is not judged."]),
                                                   "The durations in durations_read are added up as downtime."])
