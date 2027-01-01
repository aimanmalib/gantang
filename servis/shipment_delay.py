"""Shipment delay risk: the chance a shipment misses its deadline, from the time buffer, the carrier's on-time rate and named risk factors."""
import datetime as dt
import math
import re

from teras import arah, kakihantar, pelabuhan, pembawa, stokpenampan
from teras.balasan import missing, reply
from teras.klien import SourceDown
from teras.soalan import WORDS
from teras.tarikh import DATE, dates

VERSION = "1.2.0"
METHOD = ("P(late) starts at 1 − the on-time rate (the carrier's when the question gives one, else the configured default for the mode). Each risk "
          "factor multiplies the odds of a late arrival by its configured factor: words in the question (customs inspection, transshipment, strike, "
          "peak season, low water, a reported transport problem, ...; under 1 for what is said to be in order, such as a calm sea or cleared papers), "
          "a PortWatch disruption event near a named port, and a forecast gust at the destination port above the configured limit "
          "(Open-Meteo). Lateness is taken as exponential with the configured mean delay for the mode, so P(miss) = P(late) × exp(−buffer / mean delay), "
          "where buffer = deadline − ETA. Points or per cent that a scenario in the question adds to the late share are added to it. "
          "An ETA after the deadline gives 1. Grades come from fixed thresholds.")
WHY_DISTINCT = "States the model behind the probability and every factor in it, and checks the destination port against live disruption and gust data."
EXAMPLE = "Container shipment to Rotterdam, ETA 2027-01-05, must arrive by 2027-01-08. Carrier on-time rate 60 %. What is the delay risk?"
COUNT = "|".join(sorted(WORDS | {"a": 1, "an": 1}, key=len, reverse=True))
DAYS = rf"(\d{{1,3}}(?:\.\d+)?|(?i:{COUNT}))\s*(?:-\s*)?(?:calendar\s+|business\s+)?days?"
BUFFER = re.compile(rf"\b{DAYS}\s+(?:of\s+)?(?:buffer|slack|float|margin|leeway|cushion)|\b(?:buffer|slack|float|margin|leeway|cushion)\s+(?:of\s+|is\s+)?{DAYS}", re.I)
SPAN = rf"(?P<count>\d{{1,3}}(?:\.\d+)?|(?i:{COUNT}))\s*(?:-\s*)?(?:(?:single|calendar|business|working|full)\s+)?(?P<unit>day|week)s?"
ARRIVAL = r"(?:arriv\w+|eta|landing|delivery)"
LIMIT = r"(?:deadline|due\s+date|cut-?off|required\s+date)"
OWNER = r"(?:(?:the|our|its|their|my|agreed|contract|customer['’]s)\s+){0,2}"
APART = [   # (pattern, sign): days between the arrival and the deadline, written without a word such as buffer
    (re.compile(rf"\b{SPAN}\s+(?:is\s+|are\s+|left\s+)?between\s+[^.?!]{{0,40}}?\b(?:{ARRIVAL}\b[^.?!]{{0,50}}?\b{LIMIT}|{LIMIT}\b[^.?!]{{0,50}}?\b{ARRIVAL})\b", re.I), 1),
    (re.compile(rf"\b{SPAN}\s+(?:before|ahead\s+of|earlier\s+than|prior\s+to)\s+{OWNER}{LIMIT}\b", re.I), 1),
    (re.compile(rf"\b{LIMIT}\s+(?:that\s+)?(?:is|falls|comes|lies)\s+(?:only\s+|just\s+)?{SPAN}\s+(?:after|later\s+than|beyond|past)\b", re.I), 1),
    (re.compile(rf"\b{SPAN}\s+(?:to\s+spare|in\s+hand|of\s+(?:room|spare\s+time|reserve))\b", re.I), 1),
    (re.compile(rf"\b{SPAN}\s+(?:after|past|beyond)\s+{OWNER}{LIMIT}\b", re.I), -1)]
WINDOW = re.compile(rf"\b{DAYS}\s+(?:arrival|delivery)\s+window\b", re.I)
SOON = re.compile(r"\b(?:due|needed|required|expected|arriv\w+|deliver\w*)\b[^.?!]{0,40}?\b(today|tonight|tomorrow)\b", re.I)
WORRY = re.compile(r"\b(?:should\s+(?:i|we)\s+(?:be\s+)?(?:worr\w+|concern\w+)|worried|concerned|at\s+risk"
                    r"|is\s+(?:it|this|the\s+\w+)\s+likely\s+to\s+be\s+(?:late|delayed))\b", re.I)
ANY_SPAN = re.compile(rf"\b{SPAN}\b", re.I)
LATE = re.compile(rf"\b(?:delayed|running|behind|late)\s+(?:by\s+)?{DAYS}|\b{DAYS}\s+(?:late|behind|delayed|of\s+delay)", re.I)
ON_TIME = re.compile(r"\b(?:on[- ]time(?:\s+(?:rate|performance|record|delivery))?|schedule\s+reliability|reliability)\b[^.%\d]{0,25}?(\d{1,3}(?:\.\d+)?)\s?%"
                     r"|(\d{1,3}(?:\.\d+)?)\s?%\s+(?:on[- ]time|schedule\s+reliability|reliab)", re.I)
SPARE = r"(?:buffer|slack|float|margin|leeway|cushion)"
NO_SPARE = re.compile(rf"\b(?:no|zero|without(?:\s+any)?)\s+(?:time\s+)?{SPARE}\b(?!\s+(?:(?:is|was)\s+)?(?:given|stated|known|mentioned))"
                      r"|\b(?:due|arriv\w+|expected)\s+(?:exactly\s+|right\s+)?on\s+(?:its|the|our|their)\s+deadline\b", re.I)
LOADS = r"(?:\s+of\s+(?:(?:its|their|the|all|our)\s+)?\w+(?:\s+(?:are|arrive|run|is|come|delivered|in))?(?:\s+(?:delivered|in))?)"
SHARE_ON_TIME = re.compile(rf"(\d{{1,3}}(?:\.\d+)?)\s?%{LOADS}\s+on[- ]time\b", re.I)   # "97% of loads on time", "90% of flights arrive on time"
SHARE_LATE = re.compile(rf"\blate\s+(?:on|in|for|with)\s+(\d{{1,3}}(?:\.\d+)?)\s?%|(\d{{1,3}}(?:\.\d+)?)\s?%{LOADS}\s+late\b", re.I)
CHANCE = re.compile(r"\b(?:what|how)\b[^?]*\b(?:probability|chance|likely|likelihood|odds)\b", re.I)
PAST = re.compile(r"\W*(?:was|were|did|when\s+did|why\s+(?:was|did)|how\s+late\s+was)\b", re.I)
PORT = re.compile(r"\b(?:(to|into|bound\s+for|destined\s+for|destination|arriving\s+(?:at|in)|arrives?\s+(?:at|in)|discharg\w*\s+(?:at|in)|POD:?|port\s+of"
                  r"|from|departing|loaded\s+(?:at|in)|via|through|POL:?|transship\w*\s+(?:at|in))\s+(?:the\s+)?(?:port\s+of\s+)?)"
                  r"([A-Z][a-zA-Z.'-]+(?:\s+[A-Z][a-zA-Z.'-]+){0,2})")
ETA_WORDS = r"(?:eta|arriv\w*|expected|lands?|due\s+to\s+arrive|delivery\s+(?:is\s+)?(?:expected|scheduled))"
DEADLINE_WORDS = (r"(?:deadline|due|required|requires|needed|needs?(?:\s+(?:it|them))?|must\s+be\s+(?:there|here|in)"
                  r"|must\s+(?:arrive|be\s+delivered|reach)|delivery\s+date|no\s+later\s+than|by|cut-?off|promised|latest)")


def role(text, at):
    before = text[max(0, at - 45):at]
    if re.match(r"\s+(?:deadline|cut-?off|due\s+date)\b", text[DATE.match(text, at).end():], re.I):   # "the 9 January deadline"
        return "deadline"
    marks = [(m.end(), kind) for kind, words in (("eta", ETA_WORDS), ("deadline", DEADLINE_WORDS)) for m in re.finditer(rf"\b{words}\b", before, re.I)]
    return max(marks)[1] if marks else None


def apart(text):
    """(days from the arrival to the deadline, where) in words like "one day between the arrival and our deadline"."""
    for pattern, sign in APART:
        if m := pattern.search(text):
            return sign * days_in(m["count"]) * (7 if m["unit"].lower() == "week" else 1), m.span()
    return None, None


def left_over(text, spans):
    """Numbers of days that stand in one sentence with a deadline and were not read."""
    out = []
    for m in ANY_SPAN.finditer(text):
        near = re.split(r"[.?!]\s", text[max(0, m.start() - 80):m.start()])[-1] + "|" + re.split(r"[.?!](?:\s|$)", text[m.end():m.end() + 80])[0]
        if not any(a < m.end() and m.start() < b for a, b in spans) and re.search(rf"\b(?:{LIMIT}|spare)\b", near, re.I):
            out.append(m.group())
    return out


def days_in(written):
    return float(WORDS.get(written.lower(), 1) if written.isalpha() else written)


def understand(text, today, opts):
    found = {"factors": [], "ports": [], "unread": []}
    named = [(at, day, role(text, at)) for at, day in dates(text, today)]
    ends = [index for index, (_, _, kind) in enumerate(named) if kind == "deadline"]
    if len(ends) == 2 and all(kind != "eta" for _, _, kind in named) and re.search(r"\b(?:is|are)\s+due\b(?:(?!\bby\b)[^.;,?]){0,30}$", text[:named[ends[0]][0]], re.I):
        named[ends[0]] = (*named[ends[0]][:2], "eta")   # "is due on the 13th and must be there by the 15th"
    for _, day, kind in named:
        if kind and kind not in found:
            found[kind] = day
        else:
            found["unread"].append(day.isoformat())
    between, where = apart(text)
    if m := BUFFER.search(text):
        found["buffer"], where = days_in(m[1] or m[2]), m.span()
    elif between is not None and not {"eta", "deadline"} <= set(found):
        found["buffer"] = between
    elif NO_SPARE.search(text):
        found["buffer"] = 0.0
    elif m := WINDOW.search(text):
        found["buffer"] = days_in(m[1])
    if m := LATE.search(text):
        found["already_late"] = days_in(m[1] or m[2])
    found["left_over"] = left_over(text, [span for span in (where, m and m.span()) if span])
    if (rate := pembawa.of_carrier(text)) is not None:
        found["on_time"] = rate
    elif m := ON_TIME.search(text):
        found["on_time"] = min(float(m[1] or m[2]), 100) / 100
    elif m := SHARE_ON_TIME.search(text):
        found["on_time"] = min(float(m[1]), 100) / 100
    elif m := SHARE_LATE.search(text):
        found["on_time"] = 1 - min(float(m[1] or m[2]), 100) / 100
    if (more := pembawa.added(text)) is not None:
        found["added"] = more
    if m := SOON.search(text):
        found["soon"] = m[1].lower()
    lowered = text.lower()
    plain = re.sub(r"\b\d+(?:\.\d+)?\s?(?:m|ft|metres?|meters?|knots?)\s", "", lowered)   # "normal 0.8 m sea state"
    found["eases"] = [(name, ease["odds"], word) for name, ease in opts["eases"].items()
                      if (word := next((w for w in ease["words"] if re.search(rf"(?<![\w-]){re.escape(w)}(?![\w-])", plain)), None))]
    for name, factor in opts["factors"].items():
        for word in factor["words"]:
            hit = re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", lowered)
            if hit and not re.search(r"\b(?:no|not|without|never|none|zero)\s+(?:\w+\s+)?$", lowered[max(0, hit.start() - 20):hit.start()]):
                found["factors"].append((name, factor["odds"], word))
                break
    if "added" in found:   # the scenario says itself what its event does
        found["factors"] = []
    named = sorted((m.start(), mode) for mode, words in opts["modes"].items() for w in words
                   if (m := re.search(rf"(?<![\w-]){re.escape(w)}(?![\w-])", lowered)))
    modes = list(dict.fromkeys(mode for _, mode in named))
    hinted = [mode for mode, words in opts["mode_hints"].items() if any(re.search(rf"(?<![\w-]){re.escape(w)}(?![\w-])", lowered) for w in words)]
    found["mode"] = (modes or hinted or [None])[0]  # a mode named outright ('rail') wins over a word that only suggests one ('container')
    if len(modes) > 1:
        found["mode_clash"] = modes
    for m in PORT.finditer(text):
        name = re.split(r"\s+(?:on|by|in|at|with|and|for|ETA|ETD)\b", m[2])[0].rstrip(".")
        if name.upper() in opts["not_ports"] or len(name) < 3:
            continue
        kind = "origin" if re.match(r"from|departing|loaded|POL", m[1], re.I) else "via" if re.match(r"via|through|transship", m[1], re.I) else "destination"
        if all(name != n for _, n in found["ports"]):
            found["ports"].append((kind, name))
    return found


async def live(client, found, today, opts):
    """Factors read from PortWatch and Open-Meteo for up to the configured number of named ports."""
    factors, evidence, notes, down = [], [], [], []
    horizon = found.get("eta") or today + dt.timedelta(days=opts["window_days"])
    ordered = sorted(found["ports"], key=lambda p: ("destination", "via", "origin").index(p[0]))[:opts["max_ports"]]
    for kind, name in ordered:
        try:
            port, reading = await pelabuhan.find(client, name)
            evidence.append(reading.evidence())
            if not port:
                notes.append(f"{name} is not in the PortWatch port list, so it was not checked")
                continue
            events, reading = await pelabuhan.disruptions(client, port, today, horizon, opts["disruption_km"])
            evidence.append(reading.evidence())
            for event in events:
                factors.append(("port disruption", opts["disruption_odds"], f"{event['event']} near {port['portname']} ({event['from']} to {event['to']})"))
            if not events:
                notes.append(f"no PortWatch disruption event near {port['portname']} up to {horizon.isoformat()}")
            if kind == "destination" and found.get("eta") and found["eta"] >= today:
                peak, covered, reading = await pelabuhan.gusts(client, port, today, found["eta"])
                evidence.append(reading.evidence())
                if peak is None:
                    notes.append(f"the ETA is past the 16-day forecast, so weather at {port['portname']} was not checked")
                elif peak >= opts["gust_kmh"]:
                    factors.append(("high winds", opts["gust_odds"], f"gusts up to {peak:g} km/h forecast at {port['portname']} before the ETA"))
                else:
                    notes.append(f"highest forecast gust at {port['portname']} before the ETA is {peak:g} km/h, under {opts['gust_kmh']} km/h")
        except SourceDown as reason:
            if str(reason) not in down:
                down.append(str(reason))
    return factors, evidence, notes, down


def days(number):
    return f"{number:g} day{'' if number == 1 else 's'}"


def why(level, factors, buffer):
    """The reason in words behind the grade: what raises the odds for a high one, what is in order for a low one."""
    if buffer is not None and buffer < 0:
        return f", because the shipment arrives {days(-buffer)} after the deadline"
    named = [name.replace("_", " ") for name, odds, _ in sorted(factors, key=lambda f: -f[1]) if (odds > 1) == (level != "low")]
    return f"{', given' if level == 'low' else ' because of'} {' and '.join(named[:2])}" if named else ""


async def answer(ask, client):
    opts = ask.options
    text = ask.question
    if ask.get("shipment") and ask.get("shipment") not in text:
        text = f"{ask.get('shipment')}. {text}".strip(". ")
    if told := stokpenampan.read(ask.question):
        return reply(told.text, verdict=told.level, method=METHOD, confidence="computed", days_to_arrival=told.arrives, days_without_stock=max(-told.gap, 0.0) or 0,
                     fields={"risk_level": told.level, "delay_probability": 1.0, "factors": ["longer route"], "summary": told.text},
                     limitations=["Worked out from the days in the question: the longer route is taken as certain, and the stock as used from today."])
    if legs := kakihantar.read(ask.question, opts["levels"]):
        return reply(legs.text, verdict=legs.level or "unknown", method=METHOD, confidence="unplaced" if legs.level is None else "computed",
                     fields={"risk_level": legs.level, "delay_probability": legs.chance, "factors": ["legs of the trip"], "summary": legs.text},
                     limitations=["Worked out from the shares in the question; the legs are taken as independent only when the question says so."])
    today = client.now().date()
    found = understand(text, today, opts)
    have = [k for k in ("eta", "deadline", "buffer", "on_time", "already_late") if k in found] + found["factors"] + found["ports"]
    if not found["factors"] and "on_time" not in found and "buffer" not in found and not {"eta", "deadline"} <= set(found) and (
            word := next((w for w in opts["data_words"] if re.search(rf"\b{w}\b", text, re.I)), None)) and not re.search(r"\d\s?%", text):
        summary = (f"The late-arrival risk cannot be computed: the question speaks of a {word}, but no reliability figure and no scenario came with it. "
                   "The late share is 100 % minus the carrier's schedule reliability, changed as the scenario says; send both figures.")
        return reply(summary, verdict="insufficient_input", method=METHOD, confidence="unplaced",
                     fields={"risk_level": None, "delay_probability": None, "factors": [], "summary": summary},
                     limitations=["No figure was assumed in place of the missing ones."])
    if not have and not found["eases"] and "soon" not in found:
        return missing(["the ETA and the deadline (or the buffer in days)"], EXAMPLE, METHOD)
    if PAST.match(arah.asked(text)) and not {"deadline", "buffer", "on_time", "already_late"} & set(found) and found.get("eta", dt.date.min) < today:
        summary = ("Cannot tell: this service holds no tracking record of past shipments, so whether that one was late is not known here. "
                   "It works out the chance that a coming arrival misses its deadline.")
        return reply(summary, verdict="unknown", method=METHOD, confidence="unplaced",
                     fields={"risk_level": None, "delay_probability": None, "factors": [], "summary": summary},
                     limitations=["Send the ETA and the deadline of a coming shipment, or its buffer in days."])
    placed = found["ports"] or {"eta", "deadline", "buffer", "on_time", "already_late"} & set(found)
    mode = found["mode"] or opts["default_mode" if placed else "parcel_mode"]
    sea = found["ports"] and mode == "ocean"  # PortWatch and the port forecast are about seaports
    factors, evidence, notes, down = await live(client, found, today, opts) if sea else ([], [], [], [])
    factors = found["factors"] + found["eases"] + factors
    on_time = found.get("on_time", opts["on_time"][mode])
    odds = (1 - on_time) / on_time if 0 < on_time < 1 else (math.inf if on_time <= 0 else 0.0)
    for _, multiplier, _ in factors:
        odds *= multiplier
    p_late = 1.0 if odds == math.inf else odds / (1 + odds)
    if extra := found.get("added"):
        p_late = min(1.0, p_late + extra if extra > 0 else p_late * (1 - extra))
    buffer = found.get("buffer")
    if buffer is None and "eta" in found and "deadline" in found:
        buffer = (found["deadline"] - found["eta"]).days
    elif buffer is not None and "eta" in found and "deadline" in found and found["eta"] > found["deadline"]:
        buffer -= (found["eta"] - found["deadline"]).days  # "due 3 May, now 9 May, 4 days of buffer": the slip has used the buffer up
    if buffer is not None and found.get("already_late"):
        buffer -= found["already_late"]
    if buffer is None:
        probability = p_late
    elif buffer < 0:
        probability = 1.0
    else:
        probability = p_late * math.exp(-buffer / opts["mean_delay_days"][mode])
    probability = round(probability, 4)
    level = next((name for name, upper in opts["levels"] if probability < upper), "severe")
    reasons = [f"{'carrier' if 'on_time' in found else 'default ' + mode} on-time rate {on_time:.0%}"]
    reasons += [f"{name.replace('_', ' ')} (odds × {mult:g}: {why})" for name, mult, why in factors]
    if extra:
        reasons.append(f"the scenario adds {abs(extra) * 100:g} {'points' if extra > 0 else '% of itself'} to the late share")
    if buffer is None:
        reasons.append(f"it is due {found['soon']}, so there is no time to make up a delay" if "soon" in found else
                       f"no deadline or buffer {'was understood' if found['left_over'] else 'given'}, so this is the chance of any delay")
    elif buffer < 0:
        reasons.append(f"the expected arrival is {days(-buffer)} after the deadline{' and its buffer' if found.get('buffer', -1) >= 0 else ''}")
    else:
        reasons.append(f"{days(buffer)} of buffer against a mean delay of {days(opts['mean_delay_days'][mode])} when late")
    what = "a delay" if buffer is None else "missing the deadline"
    share = "Under 1%" if probability < 0.005 else f"About {probability:.0%}"
    head = f"{level.capitalize()} delay risk{why(level, factors, buffer)}: {share.lower()} chance of {what}"
    if CHANCE.search(arah.asked(text)):
        head = f"{share} chance of {what}: {level} delay risk"
    elif WORRY.search(arah.asked(text)):
        head = f"{'Yes' if level in ('high', 'severe') else 'Not much'}, {head[0].lower()}{head[1:]}"
    summary = f"{head}. Factors: " + "; ".join(reasons) + "."
    if notes:
        summary += " Checked: " + "; ".join(notes) + "."
    aside = []
    if spare := found["left_over"]:
        aside.append(f"Not read as time before the deadline: {', '.join(spare[:3])}.")
        if buffer is None:
            summary = f"Cannot tell the chance of missing the deadline: “{spare[0]}” in the question was not understood. {summary}"
    if found["unread"]:
        aside.append(f"Dates not tied to an ETA or a deadline: {', '.join(found['unread'][:3])}.")
    if down:
        summary += " Not checked because a source did not answer: " + "; ".join(down) + "."
    if clash := found.get("mode_clash"):
        aside.append(f"Not certain: more than one transport mode is named ({', '.join(clash)}); the figures use {mode}, the first named.")
    sure = buffer is not None and not found["unread"] and not found["left_over"] and not down and not clash
    limitations = [*aside, "The probability comes from a stated model with configured inputs, not from the history of this shipment or carrier.",
                   "Only the factors listed in the method are counted; a risk described in other words is not."]
    if "on_time" not in found:
        limitations.append(f"No on-time rate was given; the default for {mode} is a configured assumption.")
    return reply(summary, verdict=level, method=METHOD, confidence="computed" if sure else "partial",
                 fields={"risk_level": level, "delay_probability": probability, "factors": [why for _, _, why in factors] or ["time buffer only"], "summary": summary},
                 mode=mode, buffer_days=buffer, on_time_rate=on_time, eta=found.get("eta"), deadline=found.get("deadline"),
                 ports=[{"role": kind, "name": name} for kind, name in found["ports"]], evidence=evidence, limitations=limitations)
