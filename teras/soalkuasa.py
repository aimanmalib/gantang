"""What a question asks for, against what was read: apparent power, energy, a load from a PUE, a claimed load, devices inside racks, and figures left unused.

The formulas follow the rule of teras/rumus.py: every figure they need is there, or the next one is tried.
"""
import re

from teras.soalan import sentences
from teras.ukuran import NUM, PF, PUE, Result, agree, num, polarity, pue_stated, show, yes_no

TEENS = "two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen"
SMALL = dict(zip(TEENS.split(), range(2, 20), strict=True)) | {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "eighty": 80, "a hundred": 100}
THINGS = (r"(?:servers?|nodes?|racks?|cabinets?|GPUs?|devices?|machines?|units?|blades?|hosts?|chassis|switch(?:es)?|kilowatts?|megawatts?|kW|MW|"
          r"hours?|days?)")
SPELT = re.compile(rf"\b({'|'.join(SMALL)})\b(?=\s+(?:[a-z-]+\s+){{0,2}}?{THINGS}\b)", re.I)
SETS = re.compile(rf"\b({'|'.join(SMALL)})\s+(?=\d[\d,.]*\s?(?:k|M)(?:VA|W)\b)", re.I)
NEST = re.compile(rf"({NUM})\s+(?:[a-z-]+\s+)?(rack|cabinet|row|hall|pod)s?\b[^.\d]{{0,30}}?({NUM})\s+(?:[a-z-]+\s+){{0,2}}?([a-z]+?)s?"
                  rf"\s+(?:in|per)\s+(?:each\s+|every\s+)?\2\b[^\d.]{{0,40}}?({NUM})\s?(kW|W)\b", re.I)
IT = r"(?<!non-)\bIT\b|\bservers?\b|\b[Cc]omputers?\b|\bcompute\b|\bcritical\b"
WHOLE = r"\btotal|\bfacility|\boverall|\butility|\bgrid|\bmains|\bwhole|\bentire|\bincom|\bmeter|\bbuilding|\bsite\b"
NEST_WITH = re.compile(rf"({NUM})\s+(rack|cabinet|row|hall|pod)s\b,?\s+(?:each|every\s+one)\s+(?:with|holding|has|holds|containing)\s+({NUM})\s+(?:[a-z-]+\s+)?([a-z]+?)s\b"
                       rf"[^\d]{{0,60}}?({NUM})\s?(kW|W|watts?|kilowatts?)\b", re.I)
COUNTED = re.compile(rf"(?<![\w.,-])({NUM})\s+(?:[a-z-]+\s+)?(server|node|rack|cabinet|GPU|blade|chassi|machine)s\b[^\d]{{0,60}}?\b(?:each|every)\s+(?:one|of them|\2s?)\b"
                     rf"[^\d.]{{0,40}}?(?:{NUM})\s?k?W\b", re.I)
NOT_LOAD = re.compile(r"\bremove|\bable to|\bcapacity|\bN\+1|\bsuppl|\badd\b|\bcool", re.I)  # what a device can carry, not what it draws
NUMBER = re.compile(rf"(?<![\w.,:/#-])({NUM})(?![\w:]|[.,]\d|-\d)")
DATED = re.compile(r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b|\b\d{4}-\d\d|\bweek\b", re.I)
CITY = re.compile(r"[a-z,] [A-Z][a-z]+\s$|^[A-Z][a-z]+\s$")  # "Dublin 4"
MEASURE = r"[kMG]?W|[kMG]?Wh|k?VA?|A|°\s?[CF]?|C|F|%|BTU|watts?|kilowatts?|megawatts?|amps?|volts?|percent|hours?|days?|h"
LOOSE = re.compile(rf"(?<![\w.,:/#-])({NUM})(?![\d:/]|[.,]\d|-\d)(\s?[A-Za-z%°]+)?")
DAY = re.compile(r"\b(?:one|a|per|each|full|whole)\s+day\b|\bdaily\b", re.I)


def numerals(text):
    """ "twelve cabinets" and "four kilowatts" with figures."""
    text = SETS.sub(lambda m: f"{SMALL[m[1].lower()]} × ", text)  # "two 800 kVA units"
    return SPELT.sub(lambda m: str(SMALL[m[1].lower()]), text)


def solve(text, asked, by, name):
    for rule in (no_temperature, nested, counted_each, rest, overhead_claim, total_claim, loaded_ups, apparent, energy_used,
                 from_pue, load_claim, feeds_in_amps, breaker, kva_share, saved, energy_months, register):
        if found := rule(text, asked, by, name):
            return found
    return None


def _one_pue(text):
    stated = [num(a or b) for a, b in PUE.findall(text)]
    return stated[0] if len(stated) == 1 and stated[0] >= 1 else None


def no_temperature(text, asked, by, name):
    if by.get("temp") or not (by.get("power") or by.get("energy")) or not re.search(r"\btemperature\b|\bhow (?:hot|warm|cold)\b", asked, re.I) or \
            re.search(r"\b(?:PUE|kW|power|load)\b", asked):
        return None
    return Result(f"The temperature of {name or 'the site'} cannot be determined: the question gives power readings but no temperature.", "undetermined", sure=False)


def nested(text, asked, by, name):
    """6 racks, 4 chassis in each rack, each chassis 3.2 kW."""
    m = NEST.search(text) or NEST_WITH.search(text)
    if not m or len(by.get("power", [])) != 1 or yes_no(text) or not re.search(r"\beach\b|\bper\b|\bevery\b", m.group(), re.I):
        return None
    each = by["power"][0].value
    whole = num(m[1]) * num(m[3]) * each
    return Result(f"The combined load is {show(whole)} kW ({m[1]} {m[2]}s × {m[3]} × {show(each)} kW).", power=whole)


def counted_each(text, asked, by, name):
    """ "The cluster has 32 nodes. Each node pulls 6.2 kW." """
    m = COUNTED.search(text)
    if not m or len(by.get("power", [])) != 1 or yes_no(text) or PUE.search(text) or by.get("hours") or not re.search(r"\bhow (?:much|many)\b|\btotal|\bload\b", asked, re.I):
        return None
    each = by["power"][0].value
    return Result(f"{name or 'It'} draws {show(num(m[1]) * each)} kW ({m[1]} × {show(each)} kW).", power=num(m[1]) * each)


def energy_months(text, asked, by, name):
    """Total and IT energy of two periods: how much the PUE moved."""
    energy = by.get("energy", [])
    if len(energy) != 4 or not re.search(r"\bPUE\b", asked) or yes_no(text) or by.get("power"):
        return None
    pairs = [sorted((q.value for q in energy[i:i + 2]), reverse=True) for i in (0, 2)]
    marked = [sum(bool(re.search(IT, q.before[-40:] + q.after[:25])) for q in energy[i:i + 2]) for i in (0, 2)]
    if marked != [1, 1] or not all(pair[1] for pair in pairs):
        return None
    before, after = (pair[0] / pair[1] for pair in pairs)
    return Result(f"The PUE {'fell' if after < before else 'rose'} by {show(abs(before - after))}, from {show(before, 3)} to {show(after, 3)}.", pue=after)


def rest(text, asked, by, name):
    """The total and the IT load are given, perhaps the cooling too, and what is left over is asked."""
    power = by.get("power", [])
    other = re.search(r"\boverhead|(?:n't|not|non)[- ]IT\b|other than IT|everything else|\bthe rest\b|\bremain", asked, re.I)
    if not other or len(power) not in (2, 3) or PUE.search(text) or yes_no(text) or re.search(r"\bcost|\bbill|kWh|%|\bpercent|\bshare", asked, re.I):
        return None
    held = {}
    for q in power:
        for near in (q.before, q.after):  # the words before a figure name it; those after it only when nothing before it does
            kinds = [k for k, pattern in (("it", IT), ("cooling", r"\bcool|\bchill|\bCRAC|\bHVAC"), ("total", WHOLE)) if re.search(pattern, near, 0 if k == "it" else re.I)]
            if kinds:
                break
        if len(kinds) != 1 or kinds[0] in held:
            return None
        held[kinds[0]] = q.value
    if "total" not in held or "it" not in held or sum(held.values()) > 2 * held["total"] or len(held) == 3 and re.search(r"\boverhead", asked, re.I):
        return None
    left = 2 * held["total"] - sum(held.values())
    taken = " − ".join(f"{show(held[k])} kW {word}" for k, word in (("it", "IT"), ("cooling", "cooling")) if k in held)
    part = "everything else" if len(held) == 3 else "overhead, everything that is not IT"
    return Result(f"{show(left)} kW goes to {part}: {show(held['total'])} kW in total − {taken}.", power=left)


def overhead_claim(text, asked, by, name):
    """ "Overhead is below 300 kW", beside the total and the IT load."""
    power = by.get("power", [])
    if len(power) != 3:
        return None
    said = [q for q in power if re.search(r"\boverhead\b", q.before, re.I)]
    whole = [q for q in power if q not in said and re.search(WHOLE + r"|\binput", q.before + q.after, re.I) and not re.search(IT, q.before + q.after)]
    it = [q for q in power if q not in said and re.search(IT, q.before + q.after) and q not in whole]
    if not yes_no(text) or [len(said), len(whole), len(it)] != [1, 1, 1]:
        return None
    left, limit = whole[0].value - it[0].value, said[0].value
    side = polarity(said[0].before)
    good = agree(limit, left) if side is None else left > limit if side == "over" else left < limit
    told = ("as stated" if good else f"not {show(limit)} kW") if side is None else f"{'over' if left > limit else 'not over'} {show(limit)} kW"
    return Result(f"{'Yes' if good else 'No'}, the overhead is {show(left)} kW ({show(whole[0].value)} kW in total − {show(it[0].value)} kW IT), {told}.",
                  "supported" if good else "not_supported", power=left)


def total_claim(text, asked, by, name):
    """ "The total is below 2 MW", beside the metered IT load and the PUE."""
    power, pue = by.get("power", []), _one_pue(text)
    if len(power) != 2:
        return None
    it = [q for q in power if re.search(IT, q.before)]
    said = [q for q in power if q not in it and re.search(WHOLE, q.before, re.I) and polarity(q.before)]
    if not yes_no(text) or pue is None or [len(it), len(said)] != [1, 1] or pue_stated(text)[1] == "limit":
        return None
    total, limit = it[0].value * pue, said[0].value
    good = total > limit if polarity(said[0].before) == "over" else total <= limit
    return Result(f"{'Yes' if good else 'No'}, {name or 'the site'} draws {show(total)} kW in total ({show(it[0].value)} kW of IT × PUE {pue}), "
                  f"{'over' if total > limit else 'not over'} {show(limit)} kW.", "supported" if good else "not_supported", power=total, pue=pue)


def loaded_ups(text, asked, by, name):
    """A rating in kVA, the share it is loaded to, and the power factor: the real load."""
    kva, share = by.get("kva", []), by.get("percent", [])
    factor = PF.findall(text)
    if len(kva) != 1 or len(share) != 1 or len(factor) != 1 or by.get("power") or yes_no(text) or not re.search(r"\bload|\butili[sz]|\brunning at", share[0].before, re.I) \
            or not re.search(r"\bkW\b|\breal\b|\bactive\b|kilowatt", asked, re.I):
        return None
    pf = num(factor[0][0] or factor[0][1])
    power = kva[0].value * share[0].value / 100 * pf
    return Result(f"{name or 'It'} carries {show(power)} kW ({show(kva[0].value)} kVA × {show(share[0].value)}% × power factor {pf}).", power=power)


def apparent(text, asked, by, name):
    """kVA from kW and the power factor."""
    m = re.search(r"\b(?:PF|power factor)\s*(?:of|is|=|:)?\s*(0\.\d+|1(?:\.0+)?)\b|\b(0\.\d+)\s*(?:PF|power factor)\b", text, re.I)
    power = by.get("power", [])
    if not m or len(power) != 1 or by.get("kva") or by.get("volts") or yes_no(text) or not re.search(r"\bapparent\b|\bkVA\b", text, re.I):
        return None
    pf = num(m[1] or m[2])
    return Result(f"The apparent power is {show(power[0].value / pf)} kVA ({show(power[0].value)} kW / {pf}).", power=power[0].value)


def energy_used(text, asked, by, name):
    """The energy of a steady load over a time; with a PUE, the energy of the whole facility."""
    power, hours = by.get("power", []), by.get("hours", [])
    spans = {q.value for q in hours} or ({24} if DAY.search(text) else set())
    if len(power) != 1 or len(spans) != 1 or by.get("energy") or yes_no(text) or not re.search(r"\benergy\b|\bk?Wh\b|\bMWh\b|kilowatt[- ]hours", asked, re.I) or \
            re.search(r"[$€£]|\bcost|\bbattery|\bcents?\b", text, re.I):
        return None
    if PUE.search(text) and (_one_pue(text) is None):
        return None
    pue, load, span = _one_pue(text), power[0], spans.pop()
    whole = pue and re.search(IT, load.before + load.after) and not re.search(IT, asked)
    used = load.value * span * (pue if whole else 1)
    how = f"{show(load.value)} kW{f' × PUE {pue}' if whole else ''} × {show(span)} h"
    return Result(f"{name or 'It'} uses {show(used)} kWh ({how}).", power=load.value * (pue if whole else 1), pue=pue)


def from_pue(text, asked, by, name):
    """One power and a PUE: the IT load behind a metered total, or the total above an IT load."""
    power, pue = by.get("power", []), _one_pue(text)
    if len(power) != 1 or not pue or yes_no(text) or re.search(r"\bk?Wh\b|[$€£]|\bcost|\boverhead|\bcooling|n't IT|not IT|non-IT", asked, re.I):
        return None
    load = power[0]
    around, value = text[max((a for a, _ in sentences(text) if a <= load.start), default=0):load.start] + load.after, load.value
    is_it, is_total = bool(re.search(IT, around)), bool(re.search(WHOLE, around, re.I))
    if is_total and not is_it and re.search(IT, asked):
        return Result(f"The IT load of {name or 'the site'} is {show(value / pue)} kW ({show(value)} kW total / PUE {pue}).", power=value / pue, pue=pue)
    if is_it and not is_total and re.search(WHOLE, asked, re.I) and not re.search(IT, asked):
        return Result(f"{name or 'The site'} draws {show(value * pue)} kW in total ({show(value)} kW of IT × PUE {pue}).", power=value * pue, pue=pue)
    return None


def load_claim(text, asked, by, name):
    """ "Hall 6 draws under 400 kW" against 52 racks at 8.1 kW."""
    from teras import pusatdata
    power, found = by.get("power", []), [m for m in pusatdata.EACH.finditer(text) if pusatdata.multiplied(text, m)]
    if len(power) != 2 or not yes_no(text) or NOT_LOAD.search(text) or by.get("percent") or PUE.search(text):
        return None
    if len(found) == 1:
        m = found[0]
        count, one, raw = num(m[1]), num(m[3]) * (1 if m[4].lower().startswith("k") else num("0.001")), f"{m[3]} {m[4]}"
        other = next((q for q in power if not m.start() <= q.start < m.end()), None)
    elif apart := pusatdata.apiece(text, by):
        count, one, other = apart
        raw = f"{show(one)} kW"
    else:
        return None
    if other is None:
        return None
    load = count * one
    how = f"{show(count)} × {raw} = {show(load)} kW"
    side = polarity(other.before[-25:]) or polarity(asked)
    if side:
        good = load > other.value if side == "over" else load <= other.value
        return Result(f"{'Yes' if good else 'No'}, {name or 'the load'} is at {show(load)} kW ({how}), {'over' if load > other.value else 'not over'} {show(other.value)} kW.",
                      "supported" if good else "not_supported", power=load)
    same = agree(other.value, load)
    return Result(f"{'Yes' if same else 'No'}, {how}, {'as stated' if same else f'not {show(other.value)} kW'}.", "supported" if same else "not_supported", power=load)


def feeds_in_amps(text, asked, by, name):
    """Two single-phase feeds that share the load at one voltage."""
    volts, amps = by.get("volts", []), by.get("amps", [])
    if len(volts) != 1 or len(amps) != 2 or by.get("power") or yes_no(text) or not re.search(r"\bfeeds?\b|\bPDUs?\b|\bsupplies\b", text, re.I) or \
            not re.search(r"\btotal|\bcombined|\btogether", asked, re.I) or re.search(r"\bthree[- ]phase|\b3[- ]?phase|\bbreaker|\brated|\blimit", text, re.I):
        return None
    m = re.search(r"\b(?:PF|power factor)\s*(?:of|is|=|:)?\s*(0\.\d+|1(?:\.0+)?)\b", text, re.I)
    pf, current = num(m[1]) if m else 1, amps[0].value + amps[1].value
    value = volts[0].value * current * pf / 1000
    return Result(f"{name or 'It'} draws {show(value)} kW in total ({show(volts[0].value)} V × ({show(amps[0].value)} + {show(amps[1].value)}) A{f' × {pf}' if m else ''}).",
                  power=value, notes=[] if m else ["No power factor was given, so 1 was used."])


def breaker(text, asked, by, name):
    """A current against a share of a breaker's rating."""
    amps, share = by.get("amps", []), by.get("percent", [])
    if len(amps) != 2 or len(share) != 1 or not yes_no(text) or by.get("power"):
        return None
    rated = [q for q in amps if re.search(r"^\W*(?:breaker|circuit|fuse|rating|supply)\b", q.after, re.I)
             or re.search(r"\b(?:breaker|circuit|fuse|rated)\W+(?:\w+\W+)?$", q.before, re.I)]
    if len(rated) != 1:
        return None
    drawn = next(q for q in amps if q is not rated[0])
    limit = rated[0].value * share[0].value / 100
    over = drawn.value > limit
    yes = over == (polarity(asked) == "over")
    return Result(f"{'Yes' if yes else 'No'}, {name or 'the circuit'} carries {show(drawn.value)} A, {'over' if over else 'inside'} the limit of {show(limit)} A "
                  f"({show(share[0].value)}% of {show(rated[0].value)} A).", "over_limit" if over else "within_limit")


def kva_share(text, asked, by, name):
    """A load in kVA as a share of a rating in kVA."""
    kva = by.get("kva", [])
    rated = [q for q in kva if re.search(r"\brat|\bcapacity|\bnameplate|\bmax", q.before + q.after[:12], re.I)]
    if len(kva) != 2 or len(rated) != 1 or not rated[0].value or by.get("power") or yes_no(text) or not re.search(r"%|\bpercent|\bshare|\bhow (?:full|loaded)", asked, re.I):
        return None
    load = next(q for q in kva if q is not rated[0])
    return Result(f"{name or 'It'} is at {show(load.value / rated[0].value * 100, 1)}% of its capacity ({show(load.value)} of {show(rated[0].value)} kVA).",
                  "over_limit" if load.value > rated[0].value else "within_limit")


def saved(text, asked, by, name):
    """The total before and after a change with the same IT load: how much the PUE moved."""
    power = by.get("power", [])
    it = [q for q in power if re.search(IT, q.before[-60:] + q.after[:12])]
    if len(power) != 3 or len(it) != 1 or not it[0].value or not re.search(r"\bPUE\b", asked) or not re.search(r"\bbefore\b|\bwas\b|\bpreviously\b", text, re.I) or \
            not re.search(r"\bafter|\bnow\b|\bsince\b", text, re.I) or yes_no(text):
        return None
    before, after = (q.value / it[0].value for q in power if q is not it[0])
    if min(before, after) < 1:
        return None
    move = "fell" if after < before else "rose"
    return Result(f"The PUE {move} by {show(abs(before - after), 3)}, from {show(before, 3)} to {show(after, 3)} at the same {show(it[0].value)} kW IT load.", pue=after)


def register(text, asked, by, name):
    """Two readings of a counter, each with its time: the average power between them."""
    held = re.findall(rf"\b([01]?\d|2[0-3]):([0-5]\d)\b[^\d\n]{{0,30}}?({NUM})\s?(kWh|MWh)\b", text)
    if not held and re.search(r"\bkWh\b", text) and re.search(r"\bmeter|\bcounter|\bregister", text, re.I):  # "kWh counter at 08:00 read 884,200"
        held = [(*m, "kWh") for m in re.findall(rf"\b([01]?\d|2[0-3]):([0-5]\d)\b[^\d\n]{{0,40}}?\bread(?:s|ing)?\s+({NUM})(?![\w.,]*\d|\s?[A-Za-z]*W)", text)]
    energy, hours = by.get("energy", []), {q.value for q in by.get("hours", [])}
    if not held and len(energy) == 2 and energy[1].value > energy[0].value and re.search(r"\bmeter|\bcounter|\bregister", text, re.I) and not PUE.search(text) \
            and not re.search(IT, text) and re.search(r"\bconsum|\bused?\b|\benergy\b|\belectricity\b", asked, re.I) and not yes_no(text):
        used = energy[1].value - energy[0].value
        span = hours.pop() if len(hours) == 1 else None
        return Result(f"{name or 'It'} used {show(used)} kWh ({show(energy[1].value)} − {show(energy[0].value)})"
                      f"{f', an average of {show(used / span)} kW over {show(span)} hours' if span else ''}.", power=used / span if span else None)
    if len(held) != 2 or len(energy) not in (0, 2) or by.get("power") or not re.search(r"\baverage|\bmean|\bdemand|\bpower|\bkW\b", asked, re.I):
        return None
    (h1, m1, a, u1), (h2, m2, b, u2) = held
    first, last = (num(v) * (1000 if u == "MWh" else 1) for v, u in ((a, u1), (b, u2)))
    span = num(str((int(h2) * 60 + int(m2)) - (int(h1) * 60 + int(m1)))) / 60
    if span <= 0 or last < first:
        return None
    return Result(f"The average power was {show((last - first) / span)} kW ({show(last - first)} kWh over {show(span)} hours).", power=(last - first) / span)


def _alike(value):
    """A figure as an answer may show it: rounded to one, two or three places."""
    return {show(value, places) for places in (1, 2, 3)}


def _reaches(value, unit, others, targets):
    """Does one step from this figure give a number of the answer: a conversion, or a sum, difference, product or ratio with another figure?"""
    steps = [value * 1000, value / 1000, value * 24, value / 100, value / num("3412")]
    if re.match(r"(?:°\s?)?F|deg", unit):
        steps.append((value - 32) * 5 / 9)
    for w in others:
        steps += [value + w, abs(value - w), value * w, value * w / 1000]
        steps += [value / w] if w else []
        steps += [w / value] if value else []
    return any(_alike(step) & targets for step in steps)


def left_out(text, head, place, rows=0):
    """Figures of the question that neither appear in the answer nor lead to a number in it: the formula did not use them."""
    figures = []
    for m in LOOSE.finditer(text):
        before, unit = text[max(0, m.start() - 60):m.start()], (m[2] or "").strip()
        year = re.fullmatch(r"(?:19|20)\d\d", m[1]) and not re.fullmatch(MEASURE, unit)
        if re.fullmatch(r"°?\s?[CF]", unit) and re.search(r"\b(?:exhaust|outside|outdoor|ambient)\b", before[-40:], re.I) and unit[-1] + " " not in head:
            continue  # the weather, beside a question about power
        if not (year or place.search(before) or CITY.search(before) or DATED.search(text[max(0, m.start() - 12):m.end() + 12])):
            figures.append((num(m[1]), unit if re.fullmatch(MEASURE, unit) else "", m.group().strip()))
    if len(figures) > 60:
        return [f"most of {len(figures)} figures"]  # nobody asks one formula that much, and comparing each with each costs time
    shown = {num(n) for n in re.findall(NUM, head)} | ({num(str(rows))} if rows else set())  # "4 racks", and four rows were read
    written = {value for value, *_ in figures}
    targets = {show(v, 3) for v in shown - written}
    for unit in {u for _, u, _ in figures if u}:  # the sum or the mean of all figures in one unit
        same = [v for v, u, _ in figures if u == unit]
        if len(same) > 2 and {show(sum(same), 3), *_alike(sum(same) / len(same))} & {show(v, 3) for v in shown}:
            shown |= set(same)
    ratio = re.search(r"kWh / [\d,.]+ kWh", head)  # over one period, so its length does not matter
    every = {show(v, 3) for v in shown | written}
    same_said = {raw for value, unit, raw in figures if unit in ("days", "day") and (ratio or show(value * 24, 3) in every)  # "31 days (744 h)"
                 or re.match(r"(?:°\s?)?F", unit) and _alike((value - 32) * 5 / 9) & every}  # "27 °C (80.6 °F)"
    left = [raw for i, (value, unit, raw) in enumerate(figures)
            if value not in shown and raw not in same_said and not _reaches(value, unit, [v for j, (v, *_) in enumerate(figures) if j != i] + list(shown), targets)]
    return list(dict.fromkeys(left))


def unused(text, spans, place):
    """Figures of the question that no reading, name, date or range took up."""
    if len(spans) > 200:
        return ["part of a long list"]
    left = []
    known = {num(n) for a, b in spans if re.fullmatch(NUM, n := re.sub(r"[^\d.,]", "", text[a:b]).strip(".,"))}
    for m in NUMBER.finditer(text):
        before = text[max(0, m.start() - 60):m.start()]
        if any(a <= m.start() < b for a, b in spans) or num(m[1]) in known or place.search(before) or re.fullmatch(r"(?:19|20)\d\d", m[1]) \
                or CITY.search(before):
            continue
        left.append(m[1] + (f" {word[1]}" if (word := re.match(r"\s?([A-Za-z%°]+)", text[m.end():])) else ""))
    return list(dict.fromkeys(left))
