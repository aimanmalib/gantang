"""More formulas about a data centre in prose: a PUE after a change, a share of a rating, two feeds, two sites, a derated circuit, a range in the question.

Like the ones in teras/rumus.py, each applies only when every figure it needs is there; the first that fits answers.
"""
import re
from decimal import Decimal

from teras import soalkuasa
from teras.ukuran import NUM, PUE, Result, num, show, yes_no

AVERAGE = re.compile(r"\bper\s+(?:rack|cabinet|server|node|GPU|blade)|\baverage\b|\beach\b", re.I)
SITE_LOAD = re.compile(
    rf"\b(?:[Ss]ite|[Hh]all|[Bb]uilding|[Ff]acility|[Cc]ampus|[Ii]n|[Aa]t)?\s*\b([A-Z][\w-]*)[^.;?\d]{{0,30}}?({NUM})\s?(kW|MW)\s+(?:of\s+)?IT\b"
    r"[^.;?\d]{0,30}?\bPUE\s*(?:of\s+|=\s*)?(\d\.\d+)")
TOTAL = r"\btotal|\bfacility|\bsite\b|\boverall|\butility|\bgrid"
IT = r"\bIT\b|\bservers?\b|\bcompute\b"
FROM_TO = re.compile(rf"({NUM})\s?(kW|MW)?\s+to\s+({NUM})\s?(kW|MW)\b")
KEYED = re.compile(r"\b(total|facility|it|site|utility)[_ ]?(?:power|load|kw)?(?:_kw)?\s*[=:]\s*(" + NUM + r")\s?(kW|MW)\b", re.I)
SPAN = re.compile(rf"(-?(?:{NUM}))\s?(?:°\s?)?([CF])?\s?(?:-|–|to|and)\s?(-?(?:{NUM}))\s?(?:°\s?)?([CF])\b")
# "24 racks at 7.5 kW each": the count stands right before the device, with at most two plain words between ("16 GPU servers") and never another number.
DEVICE = r"(?:servers?|nodes?|racks?|cabinets?|GPUs?|devices?|machines?|units?|blades?|hosts?|chassis|switch(?:es)?|PDUs?|modules?)"
VERB = r"(?:has|have|had|holds?|with|runs?|contains?|hosts?|houses?|and|in|of|plus)"
GAP = r"(?:(?![.;]\s)[^\d\n?])"  # up to the figure: no other number, no new sentence
EACH = re.compile(rf"(?<![\w.,-])({NUM})\s+(?:(?!{VERB}\b)[A-Za-z][\w-]*\s+){{0,2}}?{DEVICE}\b"
                  rf"({GAP}{{0,20}}?(?:\b(?:in|on|at)\s+(?:rack|row|hall|room|pod|site|cabinet)\s+[\w-]+)?{GAP}{{1,40}}?)({NUM})\s?(kW|W|kilowatts?|watts?)\b"
                  r"(\s*(?:each|apiece|on\s+average|average|avg|per\s+\w+|/\s?\w+)\b)?", re.I)
PER_DEVICE = re.compile(r"\b(?:each|every|apiece|averag\w+|at|of|rated)\b|\bper\s+(?:rack|server|node|cabinet|unit|device|machine|GPU|blade|host)", re.I)
TOGETHER = re.compile(r"\b(?:total\w*|together|combined|altogether|overall|in all|sum|collectively|shar(?:e|es|ing))\b", re.I)
PLACE = re.compile(r"\b(?:hall|room|row|pod|site|cage|zone|suite|floor|building|facility|campus|aisle|phase|block|rack|cabinet|feed|class|DC|"
                   r"data\s?cent(?:er|re)|UPS|PDU|module|unit|number|no\.?|#)\s*[-#]?\s*$", re.I)
CEILING = re.compile(r"\b(?:limit|cap|capacity|budget|maximum|ceiling|breaker)\b", re.I)
APIECE = re.compile(rf"(?<![\w.,-])({NUM})\s+(?:[a-z-]+\s+){{0,2}}?{DEVICE}\b", re.I)
ELSEWHERE = re.compile(r"\b(?:exhaust|return|outlet|outside|outdoor|ambient|hot\s?aisle)\b", re.I)  # no inlet temperature
KILO = {"kW": 1, "MW": 1000}


def multiplied(text, m):
    """Is this a number of devices and the draw of one of them? "Hall 3 racks" is a name, and "24 racks drawing 180 kW" gives the sum."""
    if PLACE.search(text[max(0, m.start() - 40):m.start()]) or TOGETHER.search(m[2]) or CEILING.search(m[2]) or TOGETHER.match(text[m.end():].lstrip(" ,(")):
        return False
    return bool(m[5] or PER_DEVICE.search(m[2]))


def apiece(text, by):
    """(count, draw of one, the other figure): "16 cabinets, limit 150 kW. The cabinets average 8.8 kW each"."""
    power = by.get("power", [])
    each = [q for q in power if re.match(r"\s*(?:each|apiece|per\s+(?:rack|cabinet|server|node))\b", q.after, re.I)]
    counts = [m for m in APIECE.finditer(text) if not PLACE.search(text[max(0, m.start() - 40):m.start()])]
    if len(power) != 2 or len(each) != 1 or len(counts) != 1:
        return None
    return num(counts[0][1]), each[0].value, next(q for q in power if q is not each[0])


def multiply(text):
    """The text with "8 racks at 9 kW each" written as "72 kW", for the formulas that compare a load with a limit; "" when there is nothing to write."""
    found = [m for m in EACH.finditer(text) if multiplied(text, m)]
    if len(found) != 1 or not yes_no(text):
        return ""
    m = found[0]
    return f"{text[:m.start()]}{num(m[1]) * num(m[3])} {m[4]}{text[m.end():]}"


def solve(text, asked, by, name):
    for rule in (impossible, changed, dropped, non_it, per_device, keyed, two_sites, share_of_rating, derated, sum_of_feeds, in_range):
        if found := rule(text, asked, by, name):
            return found
    return soalkuasa.solve(text, asked, by, name)


def impossible(text, asked, by, name):
    """A PUE below 1 with no power figures: total power includes the IT power."""
    m = PUE.search(text)
    said = num(m[1] or m[2]) if m else None
    if said is None or not 0 < said < 1 or by.get("power") or by.get("energy"):
        return None
    lead = "No, a" if yes_no(text) else "A"
    return Result(f"{lead} PUE of {said} is not possible: PUE is total facility power divided by IT power, and the total includes the IT power, so it is never below 1.",
                  "not_possible", pue=None)


def changed(text, asked, by, name):
    """IT and total each went from one figure to another: the PUE before and after."""
    if not re.search(r"\bPUE\b|effectiveness", text, re.I):
        return None
    held, last = {}, 0
    for m in FROM_TO.finditer(text):
        lead = text[last:m.start()]
        kind = "it" if re.search(IT, lead) else "total" if re.search(TOTAL, lead, re.I) else None
        last = m.end()
        if kind is None or kind in held:
            return None
        unit = KILO[m[4]]
        held[kind] = (num(m[1]) * KILO.get(m[2], unit), num(m[3]) * unit)
    if set(held) != {"it", "total"} or not all(held["it"]):
        return None
    before, after = (held["total"][i] / held["it"][i] for i in (0, 1))
    trend = "unchanged" if show(before) == show(after) else "better" if after < before else "worse"
    return Result(f"The new PUE of {name or 'the site'} is {show(after, 3)} ({show(held['total'][1])} kW / {show(held['it'][1])} kW); it was {show(before, 3)} "
                  f"({show(held['total'][0])} kW / {show(held['it'][0])} kW), so it is {trend}.", power=held["total"][1], pue=after)


def dropped(text, asked, by, name):
    """ "Before the move IT was 410 kW, afterwards 236 kW. By how many kW did it drop?" """
    power = by.get("power", [])
    if len(power) != 2 or PUE.search(text) or not re.search(r"\bby how (?:many|much)\b|\bhow (?:many kW|much power|much) (?:did|do|does|was|were|less)\b", asked, re.I):
        return None
    if not re.search(r"\bdrop|\bfall|\bfell|\bsave|\bdecreas|\breduc|\bless\b|\brise|\bincreas|\bgrow", asked, re.I) \
            or not re.search(r"\bfrom\b|\bbefore\b", text, re.I):
        return None
    gap = power[0].value - power[1].value
    return Result(f"{show(abs(gap))} kW {'less' if gap > 0 else 'more'}: from {show(power[0].value)} kW to {show(power[1].value)} kW.", power=abs(gap))


def non_it(text, asked, by, name):
    """The total and the PUE are given, and the part that is not IT is asked."""
    power, stated = by.get("power", []), PUE.findall(text)
    if len(power) != 1 or len(stated) != 1 or not re.search(r"\boverhead|\bcooling|(?:n't|not|non)[- ]IT\b|other than IT|everything else|besides", asked, re.I) \
            or yes_no(text) or re.search(r"(?<!non-)" + IT, power[0].before + power[0].after) or re.search(r"\bcost|\bbill|kWh", asked, re.I):
        return None
    total, pue = power[0].value, num(stated[0][0] or stated[0][1])
    if pue < 1:
        return None
    it = total / pue
    return Result(f"{show(total - it)} kW goes to cooling and everything else that is not IT: {show(total)} kW in total, minus {show(total)} / {pue} = {show(it)} kW of IT.",
                  power=total - it, pue=pue)


def per_device(text, asked, by, name):
    """A total for a number of racks, and the average of one is asked."""
    power = by.get("power", [])
    m = re.search(rf"(?<![\w.,-])({NUM})\s+(?:[a-z]+\s+){{0,2}}?(rack|cabinet|server|node|GPU|blade)s\b", text)
    told = text.replace(asked, " ")
    whole = re.search(r"\bper\b|\beach\b", asked) and not re.search(r"\bper\b|\beach\b|\bevery\b", told)  # "45 racks, and the meter shows 306 kW"
    if len(power) != 1 or not m or PLACE.search(text[max(0, m.start() - 40):m.start()]) or not num(m[1]) or yes_no(text) or not AVERAGE.search(asked) \
            or re.search(r"\beach\b|\bper\b", power[0].after[:12]) or not (whole or TOGETHER.search(power[0].before[-30:] + power[0].after[:20])):
        return None
    return Result(f"The average is {show(power[0].value / num(m[1]))} kW per {m[2]} ({show(power[0].value)} kW / {m[1]} {m[2]}s).", power=power[0].value / num(m[1]))


def keyed(text, asked, by, name):
    """total_power=1450kW it_power=1000kW, and the PUE is asked."""
    held = {}
    for m in KEYED.finditer(text):
        held.setdefault("it" if m[1].lower() == "it" else "total", []).append(num(m[2]) * KILO.get(m[3], KILO.get(m[3].replace("w", "W"), 1)))
    if not re.search(r"\bPUE\b|effectiveness", asked, re.I) or PUE.search(text) or [len(held.get(k, ())) for k in ("total", "it")] != [1, 1] or not held["it"][0]:
        return None
    total, it = held["total"][0], held["it"][0]
    return Result(f"The PUE of {name or 'the site'} is {show(total / it, 3)} ({show(total)} kW total / {show(it)} kW IT).", power=total, pue=total / it)


def two_sites(text, asked, by, name):
    """Two sites, each with an IT load and a PUE: which one draws less, and by how much."""
    each = SITE_LOAD.findall(text)
    if len(each) != 2 or not re.search(r"\bless|\bmore|\bdifference|\bsav|\blower|\bhigher|\bwhich", asked, re.I):
        return None
    totals = [(num(load) * KILO[unit] * num(pue), site, f"{load} {unit} × {pue}") for site, load, unit, pue in each]
    low, high = sorted(totals)
    return Result(f"{low[1]} uses {show(high[0] - low[0])} kW less in total: {show(low[0])} kW ({low[2]}) against {show(high[0])} kW for {high[1]} ({high[2]}).",
                  power=low[0])


def share_of_rating(text, asked, by, name):
    """ "At 72% of its 800 kVA rating": the load."""
    m = re.search(rf"({NUM})\s?(?:%|percent)\s+(?:of|on)\s+(?:its|the|a|an)?\s*(?:rated\s+)?({NUM})\s?(kVA|kW|MW|MVA)\b", text)
    if not m or not re.search(r"\bload\b|\bhow (?:much|many)\b|\bdraw|\bpower\b", asked, re.I) or yes_no(text) or len(by.get("power", [])) + len(by.get("kva", [])) != 1 \
            or by.get("volts") or by.get("hours"):
        return None
    if len(by.get("percent", [])) != 1 or re.search(r"\bpf\b|power factor", text, re.I):
        return None
    value = num(m[1]) / 100 * num(m[2])
    unit = m[3]
    return Result(f"{name or 'It'} carries {show(value)} {unit} ({m[1]}% of {m[2]} {unit}).", power=value * KILO[unit] if unit in KILO else None)


def derated(text, asked, by, name):
    """The continuous power of a circuit that may be loaded only to a share of its rating."""
    amps, volts, share = by.get("amps", []), by.get("volts", []), by.get("percent", [])
    if [len(amps), len(volts), len(share)] != [1, 1, 1] or by.get("power") or not re.search(r"\bderat|\bcontinuous", text, re.I) or yes_no(text):
        return None
    pf = re.search(rf"\b(?:PF|power factor)\s*(?:of|is|=|:)?\s*({NUM})", text, re.I)
    three = bool(re.search(r"\b(?:3|three)[- ]?phase", text, re.I))
    factor = (num(pf[1]) if pf else 1) * (Decimal(3).sqrt() if three else 1)
    value = amps[0].value * volts[0].value * share[0].value / 100 * factor / 1000
    how = f"{show(volts[0].value)} V × {show(amps[0].value)} A × {show(share[0].value)}%{' × √3' if three else ''}{f' × {pf[1]}' if pf else ''}"
    return Result(f"The maximum continuous power of {name or 'the circuit'} is {show(value, 3)} kW ({how}).", power=value,
                  notes=[] if pf or re.search(r"\bunity\b", text, re.I) else ["A power factor of 1 was used because none is given."])


def sum_of_feeds(text, asked, by, name):
    """Two or three feeds read together, and their total is asked."""
    power = by.get("power", [])
    m = re.search(r"\b(?:feeds?|PDUs?|circuits?|supplies|PSUs?|phases?)\b[^.?\d]{0,40}", text, re.I)
    if not 2 <= len(power) <= 3 or not m or m.end() > power[0].end or yes_no(text) or len({k for k in by}) != 1 \
            or not re.search(r"\btotal|\bcombined|\btogether|\bsum\b", asked, re.I) or re.search(r"\blimit|\brated|\beach\b|\bmax|\bfail|\blos[et]", text, re.I):
        return None
    if any(re.fullmatch(r"(?:\s*,?\s*(?:and\s+)?|[^\d.?]{0,25})", text[a.end:b.start]) is None for a, b in zip(power, power[1:], strict=False)):
        return None
    whole = sum(q.value for q in power)
    return Result(f"{name or 'It'} draws {show(whole)} kW in total ({' + '.join(show(q.value) for q in power)} kW).", power=whole)


def in_range(text, asked, by, name):
    """One temperature against the range the question gives, in either unit."""
    spans = list(SPAN.finditer(text))
    if len(spans) != 1 or not (yes_no(text) or re.search(r"\bwhether\b", text, re.I)) or not re.search(r"\bwithin\b|\binside\b|\bin (?:the )?range\b|\bbetween\b", text, re.I):
        return None
    m = spans[0]
    outside = [q for q in by.get("temp", []) if not m.start() <= q.start < m.end() and not ELSEWHERE.search(q.before)]
    if len(outside) != 1 or by.get("power"):
        return None
    low, high = (num(m[i].lstrip("-")) * (-1 if m[i].startswith("-") else 1) for i in (1, 3))
    if m[4] == "F":
        low, high = ((v - 32) * 5 / 9 for v in (low, high))
    temp, ok = outside[0].value, low <= outside[0].value <= high
    raw = f" ({outside[0].raw})" if "F" in outside[0].raw else ""
    return Result(f"{'Yes' if ok else 'No'}, {name or 'it'} reads {show(temp, 1)} °C{raw}, {'inside' if ok else 'outside'} the {show(low, 1)}–{show(high, 1)} °C range.",
                  "in_range" if ok else "out_of_range", temp=temp)
