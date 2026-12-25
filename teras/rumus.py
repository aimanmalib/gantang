"""The formulas that answer a question from figures in prose: amps x volts, kVA x power factor, BTU/h, DCiE, efficiency, energy over time, cost, redundancy,
a limit. Each formula applies only when every figure it needs is there; otherwise it says nothing and the next one is tried.
"""

import re
from decimal import Decimal

from teras import prosa, telemetri
from teras.elektrik import against, ammeter, apparent, breaker_share, circuit, heat, rating_share
from teras.soalan import WORDS
from teras.tetapan import telemetry
from teras.ukuran import NUM, PUE, Result, agree, num, polarity, pue_stated, quantities, question, show, yes_no

PRICE = re.compile(rf"([$€£])\s?({NUM})\s*(?:/|per|a)\s*kWh|({NUM})\s*(?:c|cents?|p|pence|¢)\s*(?:/|per|a)\s*kWh", re.I)
COUNT = re.compile(
    rf"\b({NUM}|{'|'.join(WORDS)})\s+(?:[a-z-]+\s+){{0,3}}?(?:[A-Z]{{2,5}}s?\s+)?(?:units?|modules?|CRAHs?|CRACs?|chillers?|UPS(?:es)?|generators?|gensets?|pumps?|racks?|"
    r"servers?|nodes?|circuits?|feeds?|supplies|PSUs?|fans?|cabinets?|GPUs?|hosts?|blades?|switches)\b",
    re.I,
)
RANGE = re.compile(rf"(-?(?:{NUM}))\s?(?:°\s?C|C)?\s?(?:-|–|to|and)\s?(-?(?:{NUM}))\s?(°\s?C|C|°\s?F|F|%|kW|V)(?!\w)")


def solve(text, name, first=False):
    """The first formula whose figures are all there, as a Result, or None. `first`: only the rules about the data itself, tried before its rows are read."""
    held = quantities(text)
    by = {}
    for q in held:
        by.setdefault(q.kind, []).append(q)
    asked = question(text)
    if first and (result := prosa.solve(text, asked, by, name)):
        return result
    for rule in (
        (stale, no_proof, change, too_long)
        if first
        else (
            no_reading_then,
            per_unit,
            tolerance,
            adding,
            two_sensors,
            convert,
            meter_steps,
            apparent,
            breaker_share,
            ammeter,
            circuit,
            heat,
            dcie,
            pue_change,
            energy_pair,
            metered_average,
            unmetered,
            cost,
            redundancy,
            efficiency,
            rate,
            stages,
            energy_time,
            share_limit,
            utilisation,
            against_limit,
        )
    ):
        if result := rule(text, asked, by, name):
            return result
    return None


def electrical(text):
    """A voltage and the currents of one supply: a formula, not a table."""
    kinds = [q.kind for q in quantities(text)]
    return kinds.count("volts") == 1 and 1 <= kinds.count("amps") <= 3




def stale(text, asked, by, name):
    if not re.search(r"\b(?:stale|fresh|too old|up to date|out of date|how old|older than|age of)\b", text, re.I):
        return None
    stamps = [(m, telemetri.moment(m.group())) for m in telemetri.STAMP.finditer(text)]
    stamps = [(m, at) for m, at in stamps if at]
    allowed = next((q for q in by.get("hours", ()) if re.search(telemetry()["limit"] + r"|older|every|interval|fresh|stale", q.before + q.after, re.I)), None)
    if len({m.group() for m, _ in stamps}) != 2 or (stamps[0][1].tzinfo is None) != (stamps[1][1].tzinfo is None):
        return None
    stamps.sort(key=lambda s: s[1])
    (early, first), (late, second) = stamps[0], stamps[-1]
    age = Decimal((second - first).total_seconds()) / 60
    said = f"the reading was taken at {early.group()} and is {show(age, 1)} minutes old at {late.group()}"
    if not allowed:
        return Result(f"{said[0].upper()}{said[1:]}.", at=early.group())
    limit, old = allowed.value * 60, age > allowed.value * 60
    stale_asked = not re.search(r"\b(?:fresh|up to date|valid|recent|current|within)\b", asked, re.I)
    return Result(
        f"{'Yes' if old == stale_asked else 'No'}, the {name or 'device'} reading is {'stale' if old else 'fresh'}: {said}, "
        f"{'over' if old else 'inside'} the {show(limit, 1)}-minute limit.",
        "stale" if old else "fresh",
        at=early.group(),
    )


def no_proof(text, asked, by, name):
    """A question about evidence that has no time on it, or no reading: nothing can be confirmed."""
    gap = re.search(
        r"\b(?:no|without(?: any| a)?|lacks?(?: a)?|missing(?: a)?)\s+(?:visible\s+)?(?:date|time ?stamp|time|date or time|timestamps?)\b", text, re.I
    )
    if not gap or not yes_no(text) or not re.search(r"\bprov|\bconfirm|\bverif|\bevidence|\bclaim|\bshow that", asked, re.I):
        return None
    seen = next((q for kind in ("temp", "power") for q in reversed(by.get(kind, []))), None)
    return Result(
        f"No, the claim is unverified: the evidence{f' shows {seen.raw} but' if seen else ''} has no timestamp, so it cannot be tied to the time claimed. "
        "It is not disproved either.",
        "unverified",
        temp=seen.value if seen and seen.kind == "temp" else None,
        sure=False,
    )


def no_reading_then(text, asked, by, name):
    """The reading at a time for which the question itself says there is none."""
    m = re.search(r"\bat\s+(\d{1,2}:\d{2})", asked)
    if not m or not re.search(rf"\b(?:no|without a|missing|lost)\s+(?:\w+\s+)?(?:reading|data|value|sample)s?\s+(?:at|for)\s+{re.escape(m[1])}", text, re.I):
        return None
    near = [
        f"{q.raw} at {at[1]}" for q in [*by.get("temp", []), *by.get("power", [])] if (at := re.match(r"\s*at\s+(\d{1,2}:\d{2})", q.after)) and at[1] != m[1]
    ]
    return Result(
        f"The reading of {name or 'the device'} at {m[1]} is unknown: none was recorded.{f' The nearest ones are {" and ".join(near[:2])}.' if near else ''}",
        "no_reading",
        at=m[1],
    )


def _pair(by):
    """The two figures of one kind, when the question holds exactly two."""
    return next(((kind, by[kind]) for kind in ("power", "energy", "temp") if len(by.get(kind, [])) == 2), (None, None))


SIGN = {"power": "kW", "energy": "kWh", "temp": "°C"}


def change(text, asked, by, name):
    """A drop or rise in percent between two figures."""
    kind, two = _pair(by)
    if (
        not two
        or not two[0].value
        or not re.search(r"\b(?:drop\w*|fell|fall\w*|decreas\w*|reduc\w*|rose|ris\w+|increas\w*|grew|grow\w*|chang\w*|sav\w*|cut)\b", text, re.I)
        or not (by.get("percent") or re.search(r"percent|%", asked))
        or two[0].near(LIMIT)
        or two[1].near(LIMIT)
    ):
        return None
    a, b = two[0].value, two[1].value
    share = (b - a) / a * 100
    stated = next(iter(by.get("percent", [])), None)
    said, lead, tail = stated and stated.value, "", ""
    bound = stated and re.search(r"\b(?:(more than|over|above|exceed\w*|at least)|(less than|under|below|within|at most|up to))\s*$", stated.before, re.I)
    if bound and yes_no(text):
        held = abs(share) >= said if bound[1] and "least" in bound[1] else abs(share) > said if bound[1] else abs(share) <= said
        lead = "Yes, " if held else "No, "
    elif said is not None and yes_no(text):
        lead = "Yes, " if abs(abs(share) - said) < Decimal("0.6") else "No, "
        tail = "" if lead == "Yes, " else f", not {show(said)}%"
    body = f"{'the' if lead else 'The'} figure {'fell' if share < 0 else 'rose'} from {show(a)} to {show(b)} {SIGN[kind]}, {show(abs(share), 1)}%"
    return Result(
        f"{lead}{body}{tail}.",
        "computed" if not lead else "supported" if lead == "Yes, " else "not_supported",
        power=b if kind == "power" else None,
        temp=b if kind == "temp" else None,
    )


def tolerance(text, asked, by, name):
    """Two readings of the same thing and the mismatch that is allowed."""
    kind, two = _pair(by)
    if not two or not re.search(r"mismatch|toleran|discrepan|differ\w*|deviat\w*|agree|variance|margin|within", text, re.I):
        return None
    allowed = next(
        (q for q in by.get("percent", []) if re.search(r"mismatch|toleran|allow|within|margin|discrepan|deviat|differ|variance", q.before + q.after, re.I)),
        None,
    )
    if not allowed or any(q.near(r"\blimit\b|rated|capacity") for q in two):
        return None
    named = [(q, re.findall(r"\b[A-Z]{2,}\b", q.before)[:1]) for q in two]
    base = next((q for q, w in named if w and re.search(rf"(?:against|of|versus|vs\.?|relative to)\s+(?:the\s+)?{w[0]}", text, re.I)), two[0])
    gap = abs(two[0].value - two[1].value)
    share = gap / base.value * 100 if base.value else Decimal(0)
    ok = share <= allowed.value
    return Result(
        f"{'Yes' if ok == (polarity(asked) != 'over') else 'No'}, the two differ by {show(gap)} {SIGN[kind]}, {show(share, 1)}% of {base.raw}, "
        f"{'inside' if ok else 'over'} the {show(allowed.value)}% tolerance.",
        "within_limit" if ok else "over_limit",
        power=base.value if kind == "power" else None,
    )


def adding(text, asked, by, name):
    """A new load on top of the present one, against the limit."""
    power = list({q.value: q for q in by.get("power", [])}.values()) if len(by.get("power", [])) > 3 else by.get("power", [])  # a limit named twice is one limit
    if len(power) != 3 or not re.search(r"\b(?:add|install|deploy|put|fit|place|move|rack)\b", asked, re.I) or re.search(r"\beach\b", text, re.I):
        return None
    size = [q for q in power if q.near(LIMIT)]
    if len(size) != 1:
        return None
    a, b = [q.value for q in power if q is not size[0]]
    limit, whole = size[0].value, a + b
    fits = whole <= limit
    yes = fits != (polarity(asked) == "over" and not re.search(r"\bwithout\b|\badd|\binstall|\bfits?\b", asked, re.I))  # "is it over its limit?"
    return Result(
        f"{'Yes' if yes else 'No'}, {show(a)} kW + {show(b)} kW = {show(whole)} kW, {show(abs(limit - whole))} kW {'under' if fits else 'over'} the {show(limit)} kW limit.",
        "within_limit" if fits else "over_limit",
        a,
    )


def two_sensors(text, asked, by, name):
    """The gap between two temperatures, and which of them is over a limit."""
    temps = by.get("temp", [])
    temps = [q for q in temps if not in_any_band(text, q)]
    limits = [q for q in temps if q.near(LIMIT) and not q.near(r"recommended")]
    held = [q for q in temps if q not in limits]
    if len(held) != 2 or len(limits) > 1 or not re.search(r"difference|apart|gap|how big|delta|temperature rise|ΔT", asked, re.I):
        return None
    a, b = held
    head = f"The difference is {show(abs(a.value - b.value))} °C ({show(a.value)} °C and {show(b.value)} °C)."
    if limits:
        over = [q for q in held if q.value > limits[0].value]
        which = " and ".join(show(q.value) + " °C" for q in over) or "Neither"
        head += f" {which} is above the {show(limits[0].value)} °C limit{'; the other is not' if len(over) == 1 else ''}."
    return Result(head, "over_limit" if limits and over else "computed", temp=max(a.value, b.value))


def convert(text, asked, by, name):
    """One temperature asked in the other unit."""
    temps = by.get("temp", [])
    if len(temps) != 1 or not (m := re.search(r"\bin (?:degrees )?(Celsius|Fahrenheit|°\s?C|°\s?F|C|F)\b", asked, re.I)):
        return None
    other = temps[0].value * 9 / 5 + 32
    to = "°F" if "f" in m[1].lower() else "°C"
    return Result(f"{temps[0].raw} is {show(other if to == '°F' else temps[0].value)} {to}.", temp=temps[0].value)


def meter_steps(text, asked, by, name):
    """A counter that went from one figure to another in a stated time."""
    energy, hours = by.get("energy", []), {q.value for q in by.get("hours", [])}
    if (
        len(energy) != 2
        or len(hours) != 1
        or energy[1].value <= energy[0].value
        or not re.search(r"\bfrom\b[^.]{0,30}\bto\b|start|end|counter|then", text, re.I)
        or re.search(r"\bIT\b|PUE", text)
    ):
        return None
    used, span = energy[1].value - energy[0].value, hours.pop()
    return Result(
        f"The average draw of {name or 'the meter'} was {show(used / span)} kW "
        f"({show(energy[1].value, 1)} − {show(energy[0].value, 1)} = {show(used)} kWh over {show(span)} h).",
        power=used / span,
    )


def per_unit(text, asked, by, name):
    """A total over several racks or servers, asked about each one: only the average is known."""
    single = re.search(
        r"\b(?:no single|any (?:single|one|individual)|every|each|individual|no individual|a single)\s+(rack|server|cabinet|node|unit|circuit|device)",
        asked,
        re.I,
    )
    count, power = COUNT.search(text), by.get("power", [])
    if (
        not single
        or not count
        or not yes_no(text)
        or not 1 <= len(power) <= 2
        or re.search(r"\beach\b", text[: text.find(asked)] if asked in text else "", re.I)
    ):
        return None
    total = max(power, key=lambda q: q.value)
    units = num(count[1])
    if not units or not total.near(r"total|zone|meter|combined|overall|hall|row|pdu|feed"):
        return None
    return Result(
        f"No, that cannot be concluded: {show(total.value)} kW over {show(units)} {single[1].lower()}s is an average of {show(total.value / units)} kW each, and without a "
        f"reading per {single[1].lower()} a single one could be higher or lower.",
        "undetermined",
        total.value,
        sure=False,
    )












def share_limit(text, asked, by, name):
    """Load against a share of its rating: "no UPS may be loaded beyond 80 % of its rating"."""
    power, share = by.get("power", []), rating_share(text, by)
    size = [q for q in power if q.near(LIMIT)]
    if len(power) != 2 or len(size) != 1 or not share or not yes_no(text):
        return None
    load = next(q for q in power if q is not size[0]).value
    limit = size[0].value * share
    over = load > limit
    broken = re.search(r"\b(?:break|broke|breach|violat|exceed|over|above|beyond)", asked, re.I)
    return Result(
        f"{'Yes' if over == bool(broken) else 'No'}, {name or 'it'} carries {show(load)} kW, {show(load / size[0].value * 100, 1)}% of its {show(size[0].value)} kW rating, "
        f"{'above' if over else 'inside'} the {show(share * 100)}% limit of {show(limit)} kW.",
        "over_limit" if over else "within_limit",
        load,
    )


def metered_average(text, asked, by, name):
    """Energy between two dates or over a stated time against a stated average power."""
    energy, power = by.get("energy", []), by.get("power", [])
    if len(energy) != 1 or len(power) != 1:
        return None
    days = [at for m in telemetri.STAMP.finditer(text) if "-" in m.group() and (at := telemetri.moment(m.group()))]
    days = days or [at for m in DATE.finditer(text) if (at := _date(m))]
    if len(days) == 2:
        hours = Decimal(abs((days[1] - days[0]).total_seconds())) / 3600
    elif len({q.value for q in by.get("hours", [])}) == 1:  # "31 days (744 hours)" is one time
        hours = by["hours"][0].value
    elif re.search(r"\bannual|\byear\b|\bin 20\d\d\b", text, re.I):
        hours = Decimal(8760)
    else:
        return None
    if not hours or not (yes_no(text) and re.search(r"average|mean|consisten|constant|match", text, re.I)):
        return None
    mean = energy[0].value / hours
    same = agree(power[0].value, mean)
    return Result(
        f"{'Yes' if same else 'No'}, {energy[0].raw} over {show(hours)} h is an average of {show(mean)} kW, "
        f"{'which agrees with' if same else 'not'} the stated {show(power[0].value)} kW.",
        "supported" if same else "not_supported",
        mean,
    )


MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
DATE = re.compile(r"\b(\d{1,2})\s+(" + "|".join(MONTHS) + r")[a-z]*\.?\s+(\d{4})", re.I)


def _date(m):
    return telemetri.moment(f"{m[3]}-{MONTHS.index(m[2][:3].lower()) + 1:02}-{int(m[1]):02}")


def too_long(text, asked, by, name):
    """How long a limit was passed, against the time that is allowed."""
    allowed = [q for q in by.get("hours", []) if re.search(r"more than|longer than|exceed|at most|up to|maximum|limit", q.before, re.I)]
    stamps = {m.group(): telemetri.moment(m.group()) for m in telemetri.STAMP.finditer(text)}
    start = re.search(r"(?:rose|went|climbed|passed|crossed|exceeded|above|over|from|started)[^.;]{0,30}?\bat\s+(\d{1,2}:\d{2})", text, re.I)
    end = re.search(
        r"(?:back|below|under|dropped|fell|returned|recovered|cleared|until|ended)[^.;]{0,30}?\bat\s+(\d{1,2}:\d{2})|\buntil\s+(\d{1,2}:\d{2})", text, re.I
    )
    if len(allowed) != 1 or not start or not end or not yes_no(text):
        return None
    first, last = stamps.get(start[1]), stamps.get(end[1] or end[2])
    if not first or not last or last <= first:
        return None
    spent, limit = Decimal((last - first).total_seconds()) / 60, allowed[0].value * 60
    over = spent > limit
    broken = not re.search(r"\b(?:compl|within|met|meet|ok)", asked, re.I)
    top = max((q.value for q in by.get("temp", [])), default=None)
    return Result(
        f"{'Yes' if over == broken else 'No'}, {name or 'it'} was past the limit for {show(spent)} minutes ({start[1]} to {end[1] or end[2]}), "
        f"{show(abs(spent - limit))} minutes {'longer than' if over else 'less than'} the {show(limit)} allowed.",
        "over_limit" if over else "within_limit",
        temp=top,
    )


STAGE = re.compile(
    rf"({NUM})\s?(MW|kW|W)\b[^.;]{{0,30}}?(?:from\s+(\d{{1,2}}:\d{{2}})\s+(?:to|until|-|–)\s*(\d{{1,2}}:\d{{2}})|for\s+(?:the\s+\w+\s+)?({NUM})\s*(h|hours?|min|minutes?)\b)",
    re.I,
)


def stages(text, asked, by, name):
    """Constant power in stages, each with its own time: the time-weighted average, or the energy."""
    found, parts = list(STAGE.finditer(text)), []
    if len(found) < 2 or len(found) != len(by.get("power", [])):
        return None
    for m in found:
        if m[3]:
            span = Decimal((telemetri.moment(m[4]) - telemetri.moment(m[3])).total_seconds()) / 3600
            span += 24 if span < 0 else 0
        else:
            span = num(m[5]) / (60 if m[6].lower().startswith("m") else 1)
        parts.append((num(m[1]) * {"mw": 1000, "kw": 1, "w": Decimal("0.001")}[m[2].lower()], span))
    energy, hours = sum(p * h for p, h in parts), sum(h for _, h in parts)
    if not hours or not re.search(r"average|mean|energy|kWh|total", asked, re.I):
        return None
    how = " + ".join(f"{show(p)} kW × {show(h)} h" for p, h in parts)
    head = f"{name or 'It'} averaged {show(energy / hours)} kW over {show(hours)} hours ({how} = {show(energy)} kWh)."
    if not re.search(r"average|mean", asked, re.I):
        head = f"{name or 'It'} used {show(energy)} kWh ({how}), an average of {show(energy / hours)} kW."
    return Result(head, power=energy / hours)






def dcie(text, asked, by, name):
    m = re.search(rf"\bDCiE\b[^.\d]{{0,20}}({NUM})\s?(?:%|per\s?cent\b)", text, re.I)
    if not m:
        return (
            Result(f"The DCiE is {show(100 / num(p[1] or p[2]), 1)}% (1 / PUE {p[1] or p[2]}).", pue=num(p[1] or p[2]))
            if re.search(r"\bDCiE\b", text, re.I) and (p := PUE.search(text))
            else None
        )
    pue, stated = 100 / num(m[1]), PUE.search(text)
    if stated:
        other = num(stated[1] or stated[2])
        same = agree(other, pue)
        return Result(
            f"{'Yes, they agree' if same else 'No, they do not agree'}: PUE is the reciprocal of DCiE, and 1 / {show(num(m[1]) / 100, 4)} = {show(pue)}, "
            f"{'the same as' if same else 'not'} the stated PUE of {other}.",
            "consistent" if same else "inconsistent",
            pue=pue,
        )
    return Result(f"The PUE is {show(pue)} (1 / DCiE {m[1]}%).", pue=pue)


IT = r"\bIT\b|\bservers?\b|\bcritical\b|\bcompute\b|\bracks?\b"


def energy_pair(text, asked, by, name):
    """Total and IT energy over one period: a PUE."""
    held = by.get("energy", [])
    it = [q for q in held if re.search(IT, q.before[-40:]) or re.match(r"\W*(?:\w+\W+){0,3}(?:IT|servers?|critical)\b", q.after)]
    if len(held) != 2 or len(it) != 1 or not it[0].value or not re.search(r"\bPUE\b|effectiveness", text, re.I):
        return None
    total = next(q for q in held if q is not it[0])
    pue, stated = total.value / it[0].value, PUE.search(text)
    how = f"{total.raw} / {it[0].raw}"
    if not stated:
        return Result(f"The PUE of {name or 'the site'} is {show(pue)} ({how}).", pue=pue)
    said, kind = pue_stated(text)
    same = agree(said, pue) or abs(said - pue) < Decimal("0.005")
    if kind == "limit":
        over = pue > said
        yes = over == (polarity(asked) == "over")
        return Result(
            f"{'Yes' if yes else 'No'}, the PUE of {name or 'the site'} is {show(pue)} ({how}), {'over' if over else 'not over'} {said}.",
            "over_limit" if over else "within_limit",
            pue=pue,
        )
    return Result(
        f"{'Yes, the figures support' if same else 'No, the figures do not support'} a PUE of {said}: {how} gives {show(pue)}.",
        "supported" if same else "not_supported",
        pue=pue,
    )


def pue_change(text, asked, by, name):
    """A PUE that went from one value to another with the same IT load: the change of the total."""
    m = re.search(r"\bPUE\b[^.]{0,20}?\bfrom\s+(\d\.\d+)\s+to\s+(\d\.\d+)", text, re.I)
    if not m or not re.search(r"%|percent|sav|cut|reduc|total", text, re.I):
        return None
    before, after, it = num(m[1]), num(m[2]), by.get("power", [])
    share = (before - after) / before * 100
    how = f"from {show(it[0].value * before)} kW to {show(it[0].value * after)} kW" if len(it) == 1 else f"1 − {after} / {before}"
    said = next((q.value for q in by.get("percent", [])), None)
    lead = f"{'Yes' if abs(said - share) < Decimal('0.6') else 'No'}, " if said is not None and yes_no(text) else ""
    if len(it) == 1 and not lead and re.search(r"\bkW\b|kilowatt|\bhow much power", asked, re.I) and not re.search(r"%|percent", asked, re.I):
        gap = it[0].value * abs(before - after)
        return Result(f"{show(gap)} kW {'less' if share > 0 else 'more'}: the total power goes {how}, at the same {show(it[0].value)} kW of IT load.", power=gap, pue=after)
    return Result(
        f"{lead}{'the' if lead else 'The'} total power {'fell' if share > 0 else 'rose'} by {show(abs(share), 1)}% ({how}, at the same IT load).", pue=after
    )


def unmetered(text, asked, by, name):
    gap = re.search(telemetry()["unmetered"], text, re.I)
    if not gap or not re.search(r"\bPUE\b", text, re.I) or not by.get("power"):
        return None
    it = next((q for q in by["power"] if q.near(IT)), None)
    known = sum(q.value for q in by["power"])
    if not it or len(by["power"]) > 4 or any(q.near(r"\btotal\b|\butility\b|\bfacility\b") for q in by["power"]):
        return Result(f"The PUE of {name or 'the site'} cannot be determined: part of the figures it needs is not metered.", "undetermined", sure=False)
    return Result(
        f"The exact PUE of {name or 'the site'} cannot be determined, because part of the load is not metered. The metered part ({show(known)} kW, with "
        f"{show(it.value)} kW of IT) only shows that it is above {show(known / it.value)}.",
        "undetermined",
        it.value,
        sure=False,
    )


def cost(text, asked, by, name):
    price, hours = PRICE.search(text), by.get("hours", [])
    if not price or not re.search(r"\bcost|\bbill|\bspend|\bprice|\bpay|\bsav", asked, re.I):
        return None
    sign, rate = (price[1], num(price[2])) if price[1] else ("$", num(price[3]) / 100)
    power, pue = by.get("power", []), PUE.search(text)
    if by.get("energy") and len(by["energy"]) == 1 and not power:
        kwh, how = by["energy"][0].value, by["energy"][0].raw
        return Result(f"The cost is {sign}{show(kwh * rate)} ({how} × {sign}{rate}).")
    span = hours[0].value if len(hours) == 1 else 8760 if re.search(r"\byear|annual", text, re.I) else 24 if re.search(r"\bday|daily", text, re.I) else None
    if len(power) != 1 or not span:
        return None
    ratio = num(pue[1] or pue[2]) if pue else Decimal(1)
    total = power[0].value * ratio
    kwh = total * span
    return Result(
        f"The cost is {sign}{show(kwh * rate)}: {show(total)} kW{f' in total ({show(power[0].value)} kW × PUE {ratio})' if pue else ''} × {show(span)} h = "
        f"{show(kwh)} kWh, at {sign}{rate} per kWh.",
        power=total,
        pue=ratio if pue else None,
    )


def redundancy(text, asked, by, name):
    if not re.search(
        r"\bN\s?\+\s?[12]\b|redundan|lose (?:any )?(?:one|a)|(?:one|a) (?:unit|module|chiller)s? (?:fails?|out|down|lost)|failure of one", text, re.I
    ):
        return None
    each = [q for q in by.get("power", []) if re.search(r"\beach\b|\bper (?:unit|module)|\bapiece\b|\bable to\b|capacity of", q.before + q.after, re.I)]
    rest = [q for q in by.get("power", []) if q not in each]
    if not each and (m := re.search(rf"({NUM}|{'|'.join(WORDS)})\s*(?:x|×)\s*$", text[: by["power"][0].start]) if by.get("power") else None):
        each, rest, units = [by["power"][0]], by["power"][1:], num(m[1])
    else:
        m = COUNT.search(text)
        units = num(m[1]) if m else None
    if len(each) != 1 or len(rest) != 1 or not units:
        return None
    spare = 2 if re.search(r"N\s?\+\s?2", text) else 1
    left, load = (units - spare) * each[0].value, rest[0].value
    holds = left >= load
    return Result(
        f"{'Yes' if holds else 'No'}, with {spare} unit{'s' if spare > 1 else ''} out the other {show(units - spare)} give {show(left)} kW against a load of {show(load)} kW, "
        f"{show(abs(left - load))} kW {'to spare' if holds else 'short'}, so {name or 'it'} is {'' if holds else 'not '}N+{spare}.",
        "within_limit" if holds else "over_limit",
        load,
    )


def efficiency(text, asked, by, name):
    into = [q for q in by.get("power", []) if q.near(r"\binput\b|\bin\b(?=\W*$)|incoming")]
    out = [q for q in by.get("power", []) if q.near(r"\boutput\b|\bout\b(?=\W*$)|deliver") and q not in into]
    if len(into) != 1 or len(out) != 1 or not into[0].value or not re.search(r"efficien|loss", text, re.I):
        return None
    a, b = into[0].value, out[0].value
    return Result(f"{name or 'It'} is {show(b / a * 100, 1)}% efficient ({show(b)} kW out / {show(a)} kW in), with {show(a - b)} kW of losses.", power=a)


def rate(text, asked, by, name):
    if not re.search(r"\brate\b|\bper (?:minute|hour)\b|how fast", asked, re.I) or len(by.get("temp", [])) != 2:
        return None
    stamps = [at for m in telemetri.STAMP.finditer(text) if (at := telemetri.moment(m.group()))]
    span = (
        Decimal(abs((stamps[1] - stamps[0]).total_seconds())) / 60 if len(stamps) == 2 else by["hours"][0].value * 60 if len(by.get("hours", [])) == 1 else None
    )
    if not span:
        return None
    low, high = by["temp"][0].value, by["temp"][1].value
    hourly = re.search(r"per hour|/h\b|an hour", asked, re.I)
    speed = (high - low) / span * (60 if hourly else 1)
    return Result(
        f"The temperature {'rose' if high > low else 'fell'} at an average of {show(abs(speed))} °C per {'hour' if hourly else 'minute'}: "
        f"{show(abs(high - low))} °C in {show(span)} minutes.",
        temp=high,
    )


def energy_time(text, asked, by, name):
    """Energy over a time, or power for a time. One figure of each."""
    energy, power, hours = by.get("energy", []), by.get("power", []), by.get("hours", [])
    if (
        len(energy) == 1
        and len(power) == 1
        and power[0].value
        and re.search(r"how long|runtime|ride[- ]through|autonomy|hold[- ]?up|time|minutes", asked, re.I)
    ):
        minutes, needed = energy[0].value / power[0].value * 60, hours[0].value * 60 if len(hours) == 1 and yes_no(text) else None
        lead = f"{'Yes' if minutes >= needed else 'No'}, {name or 'it'}" if needed else name or "It"
        return Result(
            f"{lead} can carry the load for {show(minutes, 1)} minutes ({show(energy[0].value)} kWh / {show(power[0].value)} kW)"
            f"{f', against the {show(needed)} needed' if needed else ''}.",
            power=power[0].value,
        )
    if len(hours) != 1 or re.search(r"\bPUE\b", text, re.I) or not hours[0].value:
        return None
    if len(energy) == 1 and not power and re.search(r"\bkW\b|power|load|draw|average", asked, re.I):
        mean = energy[0].value / hours[0].value
        return Result(f"The average power of {name or 'it'} was {show(mean)} kW ({show(energy[0].value)} kWh / {show(hours[0].value)} h).", power=mean)
    if len(power) == 1 and not energy and re.search(r"\bkWh|\bMWh|energy|consum", asked, re.I):
        return Result(
            f"{name or 'It'} uses {show(power[0].value * hours[0].value)} kWh ({show(power[0].value)} kW × {show(hours[0].value)} h).", power=power[0].value
        )
    return None


LIMIT = (r"allocat|rated|rating|capacity|limit|\bmax|budget|\bcap(?:ped|s)?\b|ceiling|provision|contract|"
         r"allow|nameplate|design|threshold|breaker|committed|SLA|recommended|alarm|set\s?point|target")


def utilisation(text, asked, by, name):
    """Load against capacity: a share or the headroom."""
    power = by.get("power", [])
    if (
        len(power) == 2
        and len(size := [q for q in power if q.near(LIMIT)]) == 1
        and size[0].value
        and yes_no(text)
        and by.get("percent")
        and not polarity(asked)
    ):
        load, said = next(q for q in power if q is not size[0]).value, by["percent"][0].value
        share = load / size[0].value * 100
        same = abs(share - said) < 1
        return Result(
            f"{'Yes' if same else 'No'}, {show(load)} kW of {show(size[0].value)} kW is a load of {show(share, 1)}%, {'as stated' if same else f'not {show(said)}%'}.",
            "supported" if same else "not_supported",
            load,
        )
    if len(power) != 2 or not re.search(r"percent|%|utili[sz]|headroom|spare|share|how much (?:more|room)|remaining|left", asked, re.I):
        return None
    size = [q for q in power if q.near(LIMIT)]
    if len(size) != 1 or not size[0].value or by.get("percent") and yes_no(text):
        return None
    load = next(q for q in power if q is not size[0]).value
    room = size[0].value - load
    share = f"{show(load / size[0].value * 100, 1)}% of its {show(size[0].value)} kW capacity"
    if re.search(r"headroom|spare|more|remaining|left|room", asked, re.I):
        return Result(f"{name or 'It'} has {show(room)} kW of headroom: it draws {show(load)} kW, {share}.", "over_limit" if room < 0 else "within_limit", load)
    return Result(f"{name or 'It'} is at {share} ({show(load)} kW), with {show(room)} kW of headroom.", "over_limit" if room < 0 else "within_limit", load)


def against_limit(text, asked, by, name):
    """One measured figure and one limit or range of the same kind, and a yes/no question about them."""
    if not yes_no(text):
        return None
    side = polarity(asked)
    for kind, unit in (("temp", "°C"), ("power", "kW"), ("percent", "%"), ("volts", "V")):
        held = by.get(kind, [])
        band = band_of(text, kind, asked)
        if band:
            low, high, (start, end) = band
            left = [q for q in held if not (start - 1 <= q.start < end + 1) and not in_any_band(text, q)]
            if len(left) != 1:
                continue
            v = left[0].value
            inside = low <= v <= high
            yes = inside == (side != "over")
            where = "inside" if inside else f"{show(v - high if v > high else low - v)} {unit} {'above' if v > high else 'below'}"
            return Result(
                f"{'Yes' if yes else 'No'}, {name or 'it'} reads {show(v)} {unit}, {where} the {show(low)}–{show(high)} {unit} range.",
                "in_range" if inside else "out_of_range",
                power=v if kind == "power" else None,
                temp=v if kind == "temp" else None,
            )
        if len(held) != 2 or not side:
            continue
        limits = [q for q in held if q.near(LIMIT)] or [
            q for q in held if re.search(r"(?:over|above|below|under|exceed\w*|than|within|to)\s+(?:the\s+|our\s+)?$", q.before, re.I)
        ]
        if len(limits) != 1:
            continue
        v = next(q for q in held if q is not limits[0]).value
        result = Result("", power=v if kind == "power" else None, temp=v if kind == "temp" else None)
        return against(result, v, limits[0].value, asked, name, unit, False)
    return None


def in_any_band(text, q):
    return any(m.start() - 1 <= q.start < m.end() + 1 for m in RANGE.finditer(text))


def band_of(text, kind, asked):
    """(low, high, span) of the range the question is about: with two, the one whose name (allowable, recommended …) stands in the question."""
    unit = {"temp": r"°?\s?[CF]", "power": "kW", "percent": "%", "volts": "V"}[kind]
    found = [m for m in RANGE.finditer(text) if re.fullmatch(unit, m[3])]
    if len(found) > 1:
        found = [
            m
            for m in found
            if set(re.findall(r"allowable|recommended|warning|critical|normal", text[max(0, m.start() - 40) : m.start()].lower())[-1:])
            & set(re.findall(r"allowable|recommended|warning|critical|normal", asked.lower()))
        ]
    if len(found) != 1:
        return None
    m = found[0]
    ends = [Decimal(m[i].replace(",", "")) for i in (1, 2)]
    if m[3].endswith("F"):
        ends = [(v - 32) * 5 / 9 for v in ends]
    return (*ends, m.span()) if ends[0] < ends[1] else None
