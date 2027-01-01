"""SLA arithmetic: uptime from downtime or failed requests, the error budget and the miss; without figures, a named service's downtime from its status page."""
import datetime as dt
import re
from decimal import Decimal

from teras import duasyarat, gangguan, jamtempoh, janji, kreditsla, notisselenggara, sla, tempohsetara, turunatas
from teras.balasan import missing, reply
from teras.soalan import SCALE

VERSION = "1.2.1"
METHOD = ("With figures in the question: uptime = 1 - downtime / length of the period (or 1 - failed / total requests); the error budget = (1 - target) x "
          "the period; the SLA is met when uptime is at or above the target. Without figures, for a service with a public status page: downtime = the "
          "union of the windows of its major and critical incidents inside the period, from the page's incident history (Atlassian Statuspage API). A promise that is no "
          "uptime is worked out from its own figures: the share of counted things that kept it, a percentile of the listed samples (nearest rank), a measured quantity "
          "against its limit, or the time between two stamps.")
WHY_DISTINCT = "Does the SLA arithmetic exactly (uptime, error budget, minutes over), and for a named service counts real incident windows from its own status page."
EXAMPLE = "Our SLA is 99.9% for a 30-day month and we had 50 minutes of downtime. What was our uptime, and did we meet the SLA?"
window = sla.window
PERCENT = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d+)?)\s*%")
UNITS = rf"(?:{'|'.join(sorted(SCALE, key=len, reverse=True))})\b"
COUNT = rf"(?<![\d,.])(\d[\d,]{{0,24}}(?:\.\d+)?(?:\s*{UNITS})?)(?![\d,.]*\d|\s*{UNITS})"   # "5 million" is not 5
CALLS = r"(?:(?:API|HTTP|web)\s+)?(?:requests?|calls?|checks?|probes?|orders?|transactions?|messages?|queries|logins?|payments?)"
FAILS = r"(?:failed|failing|errored|unsuccessful|returned\s+(?:an\s+)?errors?|errors?|5xx|were\s+errors)"
REQUESTS = re.compile(rf"{COUNT}\s+{CALLS}\b", re.I)
FAILED_SHARE = re.compile(rf"\s*%\s+(?:of\s+(?:(?:the|our|all)\s+)?{CALLS}\s+)?{FAILS}\b", re.I)
ALLOWED = re.compile(r"\bhow\s+many\b[^?]*\b(?:fail\w*|errors?)\b|\b(?:allow\w*|budget|permit\w*)\b", re.I)
MORE_FAILURES = re.compile(rf"\bhow\s+many\s+(?:more|further|additional|other|extra)\s+(?:failures|failed|errors?|{CALLS})\b"
                           rf"|\bhow\s+many\b[^?]*\b(?:fail\w*|errors?|{CALLS})\b[^?]*"
                           rf"\b(?:left|remain\w*|still|more|allow\w*|before)\b|\b(?:error\s+)?budget\b", re.I)
LEFT = re.compile(r"\bhow\s+(?:much|many)\b[^?]*\b(?:left|remain\w*|(?:can|may|could)\s+(?:we|i|they|it)\s+still)\b", re.I)
OVER = re.compile(r"\bby\s+how\s+(?:much|many)\b|\bhow\s+far\s+(?:over|above|past|beyond)\b|\bhow\s+(?:much|many)\b[^?]{0,40}\b(?:over|exceed\w*|too\s+much)\b", re.I)
OF = r"(?:out\s+)?of\s+(?:(?:the|our|a\s+total\s+of)\s+)?"
FAILED = [re.compile(rf"{COUNT}\s+(?:{FAILS}\s*{CALLS}?|{CALLS}\s+{FAILS})\s*{OF}{COUNT}", re.I),
          re.compile(rf"{COUNT}\s+{OF}{COUNT}\s+{CALLS}\s+{FAILS}", re.I)]
TOTAL_FIRST = re.compile(rf"{COUNT}\s+{CALLS}\b(?!\s+{FAILS})([^\d?!;]{{0,40}}?)\b{COUNT}\s+(?:(?:of\s+(?:them|these|those)|{CALLS})\s+)?{FAILS}\b", re.I)
GOOD = r"(?:success\w*|correctly|succeeded|ok|without\s+(?:an?\s+)?errors?)"
WENT_WELL = [re.compile(rf"\b(?:answered|served|handled|completed|processed)\s+{COUNT}\s+{OF}{COUNT}\s+{CALLS}(?!\s+{FAILS})", re.I),
             re.compile(rf"(?P<all>{COUNT})\s+{CALLS}\b[^\d?!;]{{0,60}}?\b(?P<good>{COUNT})\s+(?:(?:of\s+them|were|was|went|completed|processed|answered"
                 rf"|served)\s+)*{GOOD}\b", re.I),
             re.compile(rf"{COUNT}\s+(?:{CALLS}\s+)?{OF}{COUNT}\s+(?:{CALLS}\s+)?(?:(?:were|was|completed|returned)\s+)?{GOOD}\b", re.I)]
HOURS_ASKED = re.compile(r"\bhow\s+many\s+hours\b", re.I)
MINUTES_ASKED = re.compile(r"\bhow\s+(?:many\s+(?:\w+\s+)?(?:minutes|hours)|much\s+(?:down)?time|long)\b", re.I)
SUCCEEDED = re.compile(r"\b(?:succe\w+|ok|passed|good|completed)\b", re.I)
FAILURE_RATE = re.compile(r"\b(?:error|failure)\s+rate\b[^%]{0,40}%", re.I)
ASKED = re.compile(r"\b(?:did|do|does|have|has)\b[^.?!]*$", re.I)   # "did we hit 99.9%?" asks about a target; it does not state a measurement


def number(text):
    """"7,912" or "18.4 million"."""
    figure, unit = re.fullmatch(r"([\d,.]+)\s*([a-z]*)", text, re.I).groups()
    return Decimal(figure.replace(",", "")) * SCALE.get(unit.lower(), 1)


def show(value, places=4):
    text = f"{value:,.{places}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def percents(text, rule):
    """(measured uptime, target) read from the percentages: a figure after a target word is the target, one after an uptime word is measured."""
    measured = target = asked = None
    for m in PERCENT.finditer(text):
        before = text[max(0, m.start() - 45):m.start()]
        value = Decimal(m[1])
        if (kind := sla.of_downtime(text, m)) and value <= 100:
            measured, target = (measured, target or 100 - value) if kind == "target" else (100 - value, target)
        elif FAILED_SHARE.match(text, m.end() - 1) and measured is None and value <= 100:   # "0.02% of requests failed"
            measured = 100 - value
        elif target is None and sla.is_target(text, m):
            target = value
        elif measured is None and sla.is_measured(text, m):
            measured = value
        elif re.search(rule["target_words"], before, re.I) and target is None:
            target = value
        elif re.search(rule["measured_words"], before, re.I) and measured is None:
            measured, asked = value, ASKED.search(text[:m.start()]) or sla.WHAT_WAS.search(text[:m.start()])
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
    if not found and (m := next((m for pattern in WENT_WELL if (m := pattern.search(text))), None)):
        good, every = (m["good"], m["all"]) if "all" in m.re.groupindex else (m[1], m[2])
        found.append((m, f"{number(every) - number(good)}", every))
    for m, failed, total in found:
        failed, total = number(failed), number(total)
        if 0 < total and 0 <= failed <= total:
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


MET_ASKED = re.compile(r"(?:^|[.?!:;,]\s+|\band\s+)(?:did|does|do|was|were|have|has|are|is)\s+(?!there\b)(?:[^.?!]|\.(?=\d)){0,120}?\b"
                       r"(?:meet|met|compliant|in\s+compliance|within|breach(?:ed)?|violat\w+|miss(?:ed)?|kept|keep|achieved?)\b[^?!]{0,160}\?", re.I)


def allowed_requests(ask, target, total, label):
    """The reply when a number of requests is given and no number of failures: how many may fail when that is asked, else what is missing."""
    if not ALLOWED.search(ask.question):
        return missing(["the number of failed requests"], EXAMPLE, METHOD)
    budget = (100 - target) / 100 * total
    return reply(f"A {show(target)}% SLA allows {show(budget, 2)} failed requests out of {show(total, 0)}.", value=float(round(budget, 4)), unit="requests",
                 method=METHOD, confidence="computed", fields={"service": ask.get("service") or None, "uptime_pct": None, "sla_target_pct": float(target),
                                                               "compliant": None, "period": ask.get("period") or label},
                 limitations=["No failed requests were given, so only the allowance is computed."])


def not_read(ask, doubts, seen, target, minutes, label, assumed):
    """The reply when a part of the downtime was not understood: what it is comes first, and no uptime is given."""
    budget = None if target is None else (100 - target) / 100 * minutes
    allows = "" if budget is None else f" A {show(target)}% SLA allows {show(budget, 2)} minutes of downtime over {label}."
    return reply(f"Cannot tell: {doubts[0]}, so the uptime is not worked out.{allows}", verdict="unknown", method=METHOD, confidence="unplaced",
                 fields={"service": ask.get("service") or None, "uptime_pct": None, "sla_target_pct": None if target is None else float(target),
                         "compliant": None, "period": ask.get("period") or label}, error_budget_minutes=None if budget is None else float(round(budget, 4)),
                 period_minutes=float(minutes), durations_read=seen,
                 limitations=[f"Not sure of the reading: {'; '.join(doubts)}.", *([f"No period length was given, so {label} is used."] if assumed else []),
                              "Write every outage with its own figure and unit, for example 12 minutes, 9 minutes and 1 hour 20 minutes."])


def from_promise(ask, told, label):
    """The reply for a promise that is no uptime (teras/janji.py), or for a downtime over some days (teras/turunatas.py)."""
    uptime = float(round(told.value, 6)) if "downtime_minutes" in told.parts else None
    return reply(told.text, value=float(round(told.value, 6)), unit=told.unit, method=METHOD, confidence="computed",
                 fields={"service": ask.get("service") or None, "uptime_pct": uptime, "sla_target_pct": float(told.target) if told.unit == "percent" else None,
                         "compliant": told.kept, "period": ask.get("period") or label}, promise=told.parts,
                 limitations=[*told.notes, "Worked out from the figures in the question; nothing was measured here."])


async def answer(ask, client):
    if noticed := notisselenggara.read(ask.question) or jamtempoh.read(ask.question):
        return await noticed.through(answer, ask, client)
    _, _, days, label, assumed = window(" ".join(part for part in (ask.get("period"), ask.question) if part), client.now().date(), ask.options)
    if credited := kreditsla.body(ask, None if assumed else Decimal(days * 1440), label, METHOD):
        return credited
    if told := duasyarat.read(ask.question) or janji.read(ask.question):
        return from_promise(ask, told, None)
    rule, today, asked = ask.options, client.now().date(), sla.spelled(janji.tidied(ask.question))
    timed = " ".join(part for part in (ask.get("period"), asked) if part)
    text = f"{ask.get('service')} {timed}".strip()
    _, after, days, label, assumed = window(timed, today, rule)
    minutes = Decimal(days * 1440)
    if held := sla.service_hours(asked):
        asked, minutes, label, assumed = *held, False
    asked = tempohsetara.without(asked, minutes)
    told, out, inside = gangguan.without_upkeep(gangguan.clocked(sla.told(asked)), rule["reading"])   # maintenance that the text says is no downtime
    down, seen, doubts = gangguan.downtime(told, rule["reading"])
    if inside and (down or 0) >= inside:
        down -= inside
    elif out and down is None:
        down = Decimal(0)
    measured, target = percents(asked, rule)
    share = failed_share(sla.without_period(asked))
    if measured is not None:
        doubts = []
    elif share is not None:   # the two counts are read; any other figure is not
        doubts = [doubt for doubt in gangguan.downtime(sla.without_period(told).replace(share[2], " "), rule["reading"]).doubts if doubt.endswith("was not read")]
    if measured is None and share is None and (down is None or doubts) and (told := turunatas.read(ask.question) or janji.share(ask.question)):
        return from_promise(ask, told, label)
    if m := FAILURE_RATE.search(asked):
        doubts = [*doubts, f'"{m.group()}" was not read as a failure rate']
    unread = [f"Not sure of the reading: {'; '.join(doubts)}."] if doubts else []
    if down is None and share is None and measured is None and target is not None and (requests := REQUESTS.search(asked)):
        return allowed_requests(ask, target, number(requests[1]), label)
    if down is None and share is None and measured is None and target is not None and not named_page(text, rule)[0]:
        budget = (100 - target) / 100 * minutes
        size = f"{show(budget / 60, 2)} hours ({show(budget, 2)} minutes)" if HOURS_ASKED.search(asked) else f"{show(budget, 2)} minutes"
        asked_if = MET_ASKED.search(asked)
        cannot = "Cannot tell whether the SLA was met: no downtime is given. " if asked_if else ""
        return reply(f"{cannot}A {show(target)}% SLA allows {size} of downtime over {label}.", verdict="unknown" if asked_if else None,
                     value=float(round(budget, 4)), unit="minutes",
                     method=METHOD, confidence="unplaced" if unread or asked_if else "partial" if assumed else "computed",
                     fields={"service": ask.get("service") or None, "uptime_pct": None, "sla_target_pct": float(target), "compliant": None,
                             "period": ask.get("period") or label}, error_budget_minutes=float(round(budget, 4)), period_minutes=float(minutes),
                     limitations=[*unread, *([f"No period length was given, so {label} is used."] if assumed else []),
                                  "No downtime or measured uptime was given, so only the allowance is computed."])
    if down is None and share is None and measured is None:
        key, name = named_page(text, rule)
        if key:
            return await from_status_page(key, name, timed, client, rule)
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
    doubts = [*doubts, *(["an uptime and a share of cases are two promises"] if measured is not None and janji.MIXED.search(asked) else [])]
    if several := sla.single_months(timed, today):
        doubts = [*doubts, several] if down is not None and (target is not None or several.startswith("downtime")) else doubts
    if doubts:   # the figures would rest on something that was not understood
        return not_read(ask, doubts, seen, target, minutes, label, assumed)
    if uptime < 0:
        return missing([f"a downtime shorter than the period ({show(down, 2)} minutes is more than {label})"], EXAMPLE, METHOD)
    sentence = f"Uptime was {show(uptime)}%" + ("" if measured is not None else f" over {label} ({how})" if share is None else f" ({how})")
    if measured is not None and not assumed and MINUTES_ASKED.search(asked):   # "uptime was 99.87%: how many minutes of downtime was that?"
        down = (100 - measured) / 100 * minutes
    compliant = budget = over = None
    if target is not None:
        compliant, budget = uptime >= target, (100 - target) / 100 * minutes
        sentence += f", {'at or above' if compliant else 'below'} the {show(target)}% target, so the SLA was {'met' if compliant else 'not met'}"
        if share is None and measured is None:
            over = down - budget
    sentence += "."
    if measured is not None and down is not None:
        over = None if target is None else down - budget
        apart = "" if over is None else f", {show(abs(over), 2)} minutes {'over the allowance' if over > 0 else 'inside the allowance'} of {show(budget, 2)}"
        size = f"{show(down / 60, 2)} hours ({show(down, 2)} minutes)" if HOURS_ASKED.search(asked) else f"{show(down, 2)} minutes"
        sentence = f"That was {size} of downtime over {label}{apart}. {sentence}"
    elif share is not None and target is not None and MORE_FAILURES.search(asked):   # the budget in requests, as the question counts
        allowed = (100 - target) / 100 * share[1]
        room = int(allowed) - int(share[0])
        lead = f"{show(room, 0)} more failures fit the {show(target)}% SLA" if room >= 0 else (
            f"No more failures fit: the {show(target)}% SLA was exceeded by {show(-room, 0)} failures")
        sentence = f"{lead}: it allows {show(allowed, 0)} failed of {show(share[1], 0)} requests, and {show(share[0], 0)} failed. {sentence}"
    elif over is not None and budget and sla.USED.search(asked):
        sentence = f"{show(down * 100 / budget, 1)}% of the error budget was used, {show(down, 2)} of {show(budget, 2)} minutes. {sentence}"
    elif over is not None and (LEFT.search(asked) or OVER.search(asked)):   # the figure that is asked for comes first
        lead = f"{show(-over, 2)} minutes of the error budget are left" if compliant else (
            f"{'The allowance' if OVER.search(asked) else 'No error budget is left: the allowance'} was exceeded by {show(over, 2)} minutes")
        sentence = f"{lead}: {sentence[0].lower()}{sentence[1:]}" if lead.startswith("The") or compliant else f"{lead}. {sentence}"
    sentence = sentence.replace(" over from ", " from ")
    if target is not None and sentence.startswith("Uptime") and janji.BROKEN.search(ask.question):   # "did we breach?" gets its yes or no first
        sentence = f"{janji.verdict(compliant, ask.question)}. {sentence.rsplit(', so the SLA', 1)[0]}."
    if after > today + dt.timedelta(days=1) and share is None:
        notes.append(f"The period is not over yet; the downtime so far is set against all of {label}.")
    return reply(sentence, value=float(round(uptime, 6)), unit="percent", method=METHOD, confidence="unplaced" if unread else "partial" if notes else "computed",
                 fields={"service": ask.get("service") or None, "uptime_pct": float(round(uptime, 6)),
                         "sla_target_pct": None if target is None else float(target), "compliant": compliant, "period": ask.get("period") or label},
                 downtime_minutes=None if down is None else float(round(down, 4)), period_minutes=float(minutes),
                 error_budget_minutes=None if budget is None else float(round(budget, 4)), minutes_over=None if over is None else float(round(max(over, 0), 4)),
                 durations_read=seen, limitations=[*unread, *notes, *([] if target is not None else ["No SLA target was given, so compliance is not judged."]),
                                                   "The durations in durations_read are added up as downtime."])
