"""Formulas about PUE, energy and evidence that need the words of the question as well as its figures. teras/rumus.py asks them before the simpler ones."""

import re
from decimal import Decimal

from teras import pusatdata
from teras.ukuran import NUM, Result, agree, num, show, yes_no

IT = r"\bIT\b|\bservers?\b|\bcritical\b|\bcompute\b"
SITE = re.compile(
    rf"([A-Z][\w -]{{1,30}}?)\s*(?::|-|–|has|uses|draws|=)\s*(?:a |the )?({NUM})\s?(kW|MW)\s+(?:in )?(total|IT|facility|overall)\b[^.;\d]{{0,20}}?"
    rf"({NUM})\s?(kW|MW)\s+(?:of |for |to |goes to )?"
    r"(total|IT|facility|overall)\b"
)


def solve(text, asked, by, name):
    for rule in (
        availability,
        water,
        fuel,
        sites,
        conflict,
        blank_entry,
        between_readings,
        feeds,
        overhead,
        total_from_pue,
        pue_saving,
        energy_claim,
        share_claim,
    ):
        if found := rule(text, asked, by, name):
            return found
    return pusatdata.solve(text, asked, by, name)


def availability(text, asked, by, name):
    """Downtime against a promised availability."""
    said = next((q for q in by.get("percent", []) if 99 <= q.value < 100), None)
    down = [q for q in by.get("hours", []) if re.search(r"outage|down|interrupt|without power|lost|unavailable|offline", q.before + q.after, re.I)]
    if not said or len(down) != 1 or not re.search(r"availab|uptime|SLA", text, re.I):
        return None
    days = next((q.value for q in by.get("hours", []) if q is not down[0] and q.value >= 24), None)
    span = days or (Decimal(8760) if re.search(r"\byear|annual", text, re.I) else Decimal(720) if re.search(r"\bmonth", text, re.I) else None)
    if not span:
        return None
    real, allowed = (1 - down[0].value / span) * 100, span * (100 - said.value) / 100 * 60
    met = real >= said.value
    asks_breach = re.search(r"breach|break|broke|violat|miss|fail", asked, re.I)
    lead = f"{'Yes' if met != bool(asks_breach) else 'No'}, the" if yes_no(text) else "The"
    return Result(
        f"{lead} availability was {show(real, 3)}% ({show(down[0].value * 60)} minutes down in {show(span)} hours), "
        f"{'at or above' if met else 'below'} the {said.value}% promised, "
        f"which allows {show(allowed, 1)} minutes.",
        "within_limit" if met else "over_limit",
    )


def water(text, asked, by, name):
    """WUE: litres of water per kWh of IT energy."""
    m = re.search(rf"({NUM})\s*(cubic met(?:re|er)s|m3|m³|megalit(?:re|er)s|ML|lit(?:re|er)s|L)\b", text)
    energy = by.get("energy", [])
    if not m or len(energy) != 1 or not re.search(r"\bWUE\b|water usage", text, re.I) or not energy[0].value:
        return None
    unit = m[2].lower()
    litres = num(m[1]) * (1000 if unit.startswith(("cubic", "m3", "m³")) else 10**6 if unit.startswith(("mega", "ml")) else 1)
    return Result(
        f"The WUE of {name or 'the site'} is {show(litres / energy[0].value)} L/kWh ({show(litres)} L / {show(energy[0].value)} kWh of IT energy)."
    )


def fuel(text, asked, by, name):
    """Litres of fuel and litres an hour: the hours of autonomy."""
    volumes = re.findall(
        rf"({NUM})\s*(?:lit(?:re|er)s?|L|gal(?:lons?)?)\b\s*(?:of [\w ]{{1,20}}|usable|diesel|fuel)?\s*(an hour|per hour|/\s?h(?:our)?|each hour)?",
        text,
    )
    stock, burn = [num(v) for v, per in volumes if not per], [num(v) for v, per in volumes if per]
    if len(stock) != 1 or len(burn) != 1 or not burn[0]:
        return None
    hours, need = stock[0] / burn[0], by.get("hours", [])
    how = f"{show(stock[0])} / {show(burn[0])} per hour = {show(hours, 1)} hours"
    if len(need) == 1 and yes_no(text):
        met = hours >= need[0].value
        return Result(
            f"{'Yes' if met else 'No'}, the fuel lasts {show(hours, 1)} hours ({how}), {show(abs(hours - need[0].value), 1)} hours {'more' if met else 'less'} than the "
            f"{show(need[0].value)} required.",
            "within_limit" if met else "over_limit",
        )
    return Result(f"The fuel of {name or 'the generator'} lasts {show(hours, 1)} hours ({how}).")


def feeds(text, asked, by, name):
    """Two feeds, and what one of them can carry when the other is lost."""
    power = by.get("power", [])
    if (
        len(power) != 3
        or not re.search(r"\bfeeds?\b|\bPSUs?\b|\bsuppl(?:y|ies)\b|\bPDUs?\b", text, re.I)
        or not re.search(r"\blos[et]|\bfail|\bdrops?\b|\bdies|\btrips?|goes down", text, re.I)
    ):
        return None
    size = [q for q in power if re.search(r"\beach\b|at most|\bmax|\blimit|\brated|\bcapacity|\bup to|\bbreaker", q.before + q.after, re.I)]
    if len(size) != 1:
        return None
    a, b = (q.value for q in power if q is not size[0])
    limit, whole = size[0].value, a + b
    fits = whole <= limit
    return Result(
        f"{'Yes' if fits else 'No'}, one feed would carry {show(a)} + {show(b)} = {show(whole)} kW, "
        f"{show(abs(limit - whole))} kW {'under' if fits else 'over'} its {show(limit)} kW limit.",
        "within_limit" if fits else "over_limit",
        whole,
    )


def between_readings(text, asked, by, name):
    """A time for which there is no reading, only one before and one after."""
    m = re.search(r"\b(?:at|around)\s+(?:about\s+|around\s+)?(\d{1,2}:\d{2})", asked)
    held = [(q, at[1]) for q in by.get("temp", []) + by.get("power", []) if (at := re.match(r"\s*at\s+(\d{1,2}:\d{2})", q.after))]
    if not m or len(held) != 2 or any(at == m[1] for _, at in held):
        return None
    return Result(
        f"It cannot be determined: there is no reading at {m[1]}, only {held[0][0].raw} at {held[0][1]} and {held[1][0].raw} at {held[1][1]}, "
            "and they do not show what happened "
        "at other times.",
        "undetermined",
        at=m[1],
        sure=False,
    )


def overhead(text, asked, by, name):
    """The part that is not IT, from a PUE and the IT load."""
    power, pues = by.get("power", []), _pues(text)
    if (
        len(power) != 1
        or len(pues) != 1
        or not re.search(r"\boverhead|\bcooling|(?:n't|not|non)[- ]IT\b|other than IT|everything else|besides", asked, re.I) or re.search(r"\bcost|\bbill|kWh", asked, re.I)
        or re.search(r"\btotal|\bfacility|\boverall", power[0].before[-30:], re.I)
        or not re.search(r"(?<!-)" + IT, power[0].before + power[0].after)  # "data center power is 10 MW" is the total
    ):
        return None
    it, total = power[0].value, power[0].value * pues[0]
    return Result(
        f"{show(total - it)} kW goes to cooling and everything else that is not IT: {show(it)} kW × PUE {pues[0]} = {show(total)} kW in total, minus {show(it)} kW of IT.",
        power=total - it,
        pue=pues[0],
    )


def sites(text, asked, by, name):
    """ "Oslo: 1,430 kW total, 1,100 kW IT. Madrid: ...": the PUE of each site."""
    each = []
    for m in SITE.finditer(text):
        a, b = num(m[2]) * (1000 if m[3] == "MW" else 1), num(m[5]) * (1000 if m[6] == "MW" else 1)
        if (m[4] == "IT") != (m[7] == "IT"):
            total, it = (b, a) if m[4] == "IT" else (a, b)
            if it:
                each.append((total / it, m[1].strip(), total, it))
    if len(each) < 2:
        return None
    worst = bool(re.search(r"\bworse|\bworst|\bleast|\bhigher|\bhighest|less efficient", asked, re.I))
    each.sort(reverse=worst)
    first = each[0]
    others = ", ".join(f"{who} {show(pue)}" for pue, who, _, _ in each[1:6])
    return Result(
        f"{first[1]} is {'less' if worst else 'more'} efficient, with a PUE of {show(first[0])} ({show(first[2])} / {show(first[3])} kW) against {others}; lower is better.",
        pue=first[0],
    )


def conflict(text, asked, by, name):
    """Two sources give one quantity two values, and nothing says which is right."""
    two = by.get("temp", []) if len(by.get("temp", [])) == 2 else by.get("power", [])
    if len(two) != 2 or not re.search(
        r"\b(?:disagree\w*|conflict\w*|contradict\w*|for the same (?:inlet|rack|time|moment|sensor|spot|minute|point))", text, re.I
    ):
        return None
    if (
        not re.search(r"\bwhat (?:was|is)\b|\bwhich\b|\bconfirm|\bactual|\btrue\b|\breal\b", asked, re.I)
        or by.get("percent")
        or re.search(r"\blimit|\btoleran", text, re.I)
    ):
        return None
    a, b = two
    return Result(
        f"It cannot be settled from this data: the two sources conflict, {a.raw} against {b.raw}, a difference of {show(abs(a.value - b.value))} "
        f"{'°C' if a.kind == 'temp' else 'kW'}. One of them has to be checked first.",
        "undetermined",
        sure=False,
    )


def blank_entry(text, asked, by, name):
    """The reading at a time whose entry is blank."""
    m = re.search(r"\b(?:at|for)\s+(\d{1,2}:\d{2})", asked)
    if not m or not re.search(
        rf"{m[1]}[^.;?]{{0,40}}\b(?:blank|empty|missing|not (?:recorded|logged|there)|absent|lost|no (?:value|entry|reading|data))\b|"
        rf"\b(?:no|missing|blank|empty|lost)\b[^.;?]{{0,30}}{m[1]}",
        text,
        re.I,
    ):
        return None
    near = [
        f"{q.raw} at {at[1]}"
        for q in [*by.get("temp", []), *by.get("power", [])]
        if (at := re.match(r"\s*at\s+(\d{1,2}:\d{2})", q.after)) and at[1] != m[1]
    ]
    return Result(
        f"The reading of {name or 'the device'} at {m[1]} is unknown: none was recorded.{f' The nearest ones are {" and ".join(near[:2])}.' if near else ''}",
        "no_reading",
        at=m[1],
    )


def _pues(text):
    return [num(m[1]) for m in re.finditer(r"\bPUE\b(?:\s+[a-z]+){0,3}\s*[:=]?\s*(\d\.\d+)(?![\d%])", text, re.I)]


def total_from_pue(text, asked, by, name):
    """IT load and PUE given, the total asked, perhaps beside a figure that is billed or claimed."""
    power, pues = by.get("power", []), _pues(text)
    it = [q for q in power if re.search(IT, q.before + q.after)]
    if (
        len(pues) != 1
        or len(it) != 1
        or len(power) != 2
        or re.search(r"\btotal|\boverall|\bfacility|\bcooling", next(q for q in power if q is not it[0]).before[-30:], re.I)
    ):
        return None
    other = next(q for q in power if q is not it[0])
    if not re.search(r"\bbill|\bcharg|\binvoic|\bclaim|\bas if\b|\bquot", other.before + other.after, re.I):
        return None  # a claimed PUE beside two measured powers is what has to be checked, not a fact to work from
    total = it[0].value * pues[0]
    gap = other.value - total
    lead = ("Yes, " if agree(other.value, total) else "No, ") if yes_no(asked) and re.search(r"right|correct|fair|true|match", asked, re.I) else ""
    how = f"{name or 'the site'} draws {show(total)} kW in total ({show(it[0].value)} kW × PUE {pues[0]})"
    tail = "which matches" if agree(other.value, total) else f"so {other.raw} is {show(abs(gap))} kW too {'high' if gap > 0 else 'low'}"
    return Result(f"{lead}{how if lead else how[0].upper() + how[1:]}, {tail}.", power=total, pue=pues[0])


def pue_saving(text, asked, by, name):
    """The same IT load at two PUEs: the difference in total power."""
    power, pues = by.get("power", []), _pues(text)
    if (
        len(pues) != 2
        or len(power) != 1
        or not re.search(r"\bsav|\bless\b|\breduc|\bdifference|\bmore\b|\bhow (?:much|many)", asked, re.I)
        or re.search(r"kWh|cost|\$|€", asked)
    ):
        return None
    before, after = (power[0].value * p for p in pues)
    gap = before - after
    return Result(
        f"{name or 'The site'} {'saves' if gap >= 0 else 'uses'} {show(abs(gap))} kW{'' if gap >= 0 else ' more'}: the total goes from {show(before)} kW to {show(after)} kW "
        f"at the same {show(power[0].value)} kW IT load.",
        power=abs(gap),
        pue=pues[1],
    )


def energy_claim(text, asked, by, name):
    """A steady power over a day (or a stated time) against the energy on an invoice."""
    power, energy, hours = by.get("power", []), by.get("energy", []), by.get("hours", [])
    if (
        len(power) != 1
        or len(energy) != 1
        or not yes_no(text)
        or not re.search(r"steady|constant|average|continuous|whole|flat|all day|around the clock", text, re.I)
    ):
        return None
    if re.search(r"how long|runtime|battery|average power", text, re.I):
        return None
    span = hours[0].value if len(hours) == 1 else 24 if re.search(r"\b(?:whole|full|entire|that|all|one|a)\s+day\b", text, re.I) else None
    if not span:
        return None
    used, said = power[0].value * span, energy[0].value
    same = agree(said, used)
    return Result(
        f"{'Yes' if same else 'No'}, {show(power[0].value)} kW for {show(span)} hours is {show(used)} kWh, "
        f"{'as stated' if same else f'so {energy[0].raw} is {show(abs(said - used))} kWh too {"high" if said > used else "low"}'}.",
        "supported" if same else "not_supported",
        power[0].value,
    )


def share_claim(text, asked, by, name):
    """ "Cooling is 30 % of total power", checked against the breakdown."""
    said = re.search(
        rf"\b(cooling|IT|lighting|UPS losses|losses|overhead)\b[^.;:\d]{{0,30}}?({NUM})\s?%\s+of\s+(?:the\s+)?(?:total|all|facility|overall|site)",
        text,
        re.I,
    )
    power = by.get("power", [])
    if not said or len(power) < 2 or not yes_no(text):
        return None
    part = next(
        (q for q in power if re.search(rf"\b{said[1]}\b", q.before[-30:], re.I) or re.match(rf"\W*(?:of |for )?{said[1]}\b", q.after, re.I)), None
    )
    total = next((q for q in power if re.search(r"\btotal|\bfacility|\boverall", q.before[-30:] + q.after[:12], re.I) and q is not part), None)
    if not part:
        return None
    whole = total.value if total else sum(q.value for q in power)
    share, claim = part.value / whole * 100, num(said[2])
    same = abs(share - claim) < 1
    how = f"{show(part.value)} kW of {show(whole)} kW" + ("" if total else " (the parts added up)")
    return Result(
        f"{'Yes' if same else 'No'}, {said[1]} is {show(share, 1)}% of the total: {how}{'' if same else f', not {show(claim)}%'}.",
        "supported" if same else "not_supported",
        whole,
    )
