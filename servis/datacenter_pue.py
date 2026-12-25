"""Data centre telemetry: power usage effectiveness, power draw, rack load and inlet temperature, computed from the readings in the question."""
import re
from decimal import Decimal

from teras import deret, rumus, telemetri
from teras.balasan import missing, reply
from teras.soalan import sentences, tokens
from teras.ukuran import agree, pue_stated, yes_no

VERSION = "1.1.0"
METHOD = ("Tables, CSV, JSON, logs and lists in the question are read as rows (device, time, metric) and the latest, average, highest, first over a limit, count "
          "or energy between two counter readings is taken from them. Figures in prose go to the formula they fit: PUE = total / IT power or energy, "
          "V × A × power factor (× √3 for three phases), kVA × power factor, BTU/h / 3,412, 1 / DCiE, energy / hours, load against a rating or limit. "
          "A yes/no question is answered yes or no first. Otherwise power figures are labelled by the nearest word (total, IT, cooling) and a clash is "
          "named. Inlet temperatures are compared with the range in the question, else with the recommended range of the configuration (ASHRAE A1). "
          "When a figure that is needed is missing, the answer says that it cannot be determined.")
WHY_DISTINCT = "Reads whole telemetry tables and logs as well as prose, works each figure out by a named formula, and says when the data cannot settle the question."
EXAMPLE = "Facility DC-1 draws 1.5 MW in total and the IT load is 1.2 MW. What is the PUE?"
NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
POWER = re.compile(rf"(?<![\w.,])({NUM})\s?(GW|MW|kW|W|megawatts?|kilowatts?|watts?)(?!h|\w)", re.I)
ENERGY = re.compile(rf"(?<![\w.,])({NUM})\s?(GWh|MWh|kWh|Wh)\b(?:[^.;\d]{{0,30}}?\b(?:over|in|during|per|for|across|a|each)\s+(?:the\s+(?:last|past|same)\s+)?"
                    rf"(?:({NUM})\s*)?(hours?|hrs?|h|days?|weeks?|months?|years?|day|month)\b)?", re.I)
EACH = re.compile(rf"\b({NUM})\s+(?:[\w-]+\s+){{0,2}}?(?:servers?|nodes?|racks?|GPUs?|devices?|machines?|units?|blades?|hosts?)\s+(?:at|drawing|using|of|each\s+at|"
                  rf"each\s+drawing|consuming)\s+({NUM})\s?(kW|W)\b", re.I)
PUE = re.compile(rf"\bPUE\b\s*(?:of|is|=|:|was|at|reported\s+as|reported|stated|says)?\s*(?:of\s+)?({NUM})(?!\s?(?:%|kW|MW|W))", re.I)
TEMP = re.compile(r"(-?\d+(?:\.\d+)?)\s?(?:°|º|deg(?:rees?)?)?\s?(C|F|Celsius|Fahrenheit)\b")
STAMP = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:?\d{2})?)?\b")
FACILITY = re.compile(r"\b(?i:rack|hall|room|pod|row|cage|site|facility|data\s?cent(?:er|re)|DC|campus|building)\s+"
                      r"(?!\d[\d,]*(?:\.\d+|\s?(?:[GMk]?Wh?|°|[CF]\b|%)))(?=[\w-]*[A-Z0-9])([A-Z0-9][\w-]*)"
                      r"|\b(?:PDU|UPS|RPP|CRAC|CRAH|ATS|GEN)[- ]?(?=\w*\d|[A-Z]\b)[A-Z0-9][\w-]*")
UNIT = {"gw": 10**6, "mw": 1000, "kw": 1, "w": Decimal("0.001"), "megawatt": 1000, "kilowatt": 1, "watt": Decimal("0.001"), "gwh": 10**6, "mwh": 1000,
        "kwh": 1, "wh": Decimal("0.001")}


def num(text):
    return Decimal(text.replace(",", ""))


def label(before, labels, after=""):
    """The label whose word stands nearest before the figure; else the first one right after it. Used for the question sentence."""
    near = words(before, labels)
    if near:
        return max(near)[1]
    later = words(after, labels)
    return min(later)[1] if later else None


def words(text, labels, offset=0):
    """[(start, kind, end)] of every label word in text, positions shifted by offset."""
    out = []
    for kind, names in labels.items():
        for word in names:
            for m in re.finditer(rf"(?<![\w-]){re.escape(word)}(?![\w-])", text, 0 if word.isupper() else re.I):
                out.append((m.start() + offset, kind, m.end() + offset))
    return out


def breaks(opts):
    """A full stop, semicolon or comma, a joining word from the configuration ('and', 'against', 'of which' …), or a digit."""
    joins = "|".join(re.escape(word) for word in opts["label_breaks"])
    return re.compile(rf"[.;,](?:\s|$)|(?<![\w-])(?:{joins})(?![\w-])|\d", re.I)


def clause_end(text, end, limit, cut):
    """Where the clause after a figure stops."""
    m = cut.search(text, end, end + limit)
    return m.start() if m else min(len(text), end + limit)


def place(text, spans, opts):
    """For each figure span, (kind or None, doubt or None). The search never passes another figure.

    Words before a figure count from the last break (comma, 'and', 'against' …) after the previous figure, or from the sentence start; words
    after it only to the end of its clause.
    When the nearest word before and the nearest word after name different things, the nearer one is used and the clash is named."""
    starts = [start for start, _ in sentences(text)] or [0]
    labels, cut = opts["labels"], breaks(opts)
    out = []
    for i, (at, end) in enumerate(spans):
        prev_end = spans[i - 1][1] if i else 0
        sentence = max((s for s in starts if s <= at), default=0)
        low = max(prev_end, sentence, at - opts["label_reach"])
        if i and prev_end >= sentence:  # another figure earlier in the sentence: look back only to the last break between them
            low = max([low] + [m.end() for m in cut.finditer(text, low, at)])
        high = clause_end(text, end, opts["label_reach_after"], cut)  # the clause stops at a digit, so never at the next figure
        before = [(at - stop, kind) for _, kind, stop in words(text[low:at], labels, low)]
        after = [(begin - end, kind) for begin, kind, _ in words(text[end:high], labels, end)]
        if any(kind == "rating" for _, kind in before):  # "the rack is rated 10 kW": the qualifier decides
            before = [(gap, kind) for gap, kind in before if kind == "rating"]
        if len({kind for _, kind in before}) > 1 and (colon := text.rfind(": ", low, at)) >= 0:  # "Data centre in Phoenix: IT load 4 MW"
            before = [(gap, kind) for gap, kind in before if at - gap > colon] or before
        b, a = min(before, default=None), min(after, default=None)
        mixed = sorted({kind for _, kind in before})
        tied = [kind for gap, kind in before if re.fullmatch(r"\s*(?:load|power|draw|equipment)?\s*(?:is|was|of|at|=|:)\s*", text[at - gap:at], re.I)]
        if tied and len(mixed) == 1:  # "the IT load is 1,600 kW at DC-3": the words are joined, so what follows cannot contradict them
            out.append((tied[0], None))
        elif len(mixed) > 1:
            out.append((b[1], f"{text[at:end]} has both {' and '.join(mixed)} words before it; read as {b[1]}"))
        elif b and a and b[1] != a[1]:
            pick = b if b[0] <= a[0] else a
            out.append((pick[1], f"{text[at:end]} has '{b[1]}' before it and '{a[1]}' after it; read as {pick[1]}"))
        else:
            out.append(((b or a or (0, None))[1], None))
    return out


def readings(text, opts):
    """[(kind, kW, how it was read)] and the label clashes named."""
    hours = opts["period_hours"]
    found, taken = [], [False] * len(text)

    def free(m):
        if any(taken[m.start():m.end()]):
            return False
        taken[m.start():m.end()] = [True] * (m.end() - m.start())
        return True

    found += [("each", m) for m in EACH.finditer(text) if free(m)]
    found += [("energy", m) for m in ENERGY.finditer(text) if free(m)]
    found += [("power", m) for m in POWER.finditer(text) if free(m)]
    found.sort(key=lambda f: f[1].start())
    kinds = place(text, [m.span() for _, m in found], opts)
    out, doubts = [], [doubt for _, doubt in kinds if doubt]
    for (shape, m), (kind, _) in zip(found, kinds, strict=True):
        if shape == "each":
            out.append((kind or "it", num(m[1]) * num(m[2]) * UNIT[m[3].lower()], f"{m[1]} × {m[2]} {m[3]}"))
        elif shape == "energy" and not m[4]:  # no period: no power, but two such figures over the same span still give a PUE
            out.append((f"energy_{kind}" if kind in ("total", "it") else "energy_without_period", num(m[1]) * UNIT[m[2].lower()], m.group()))
        elif shape == "energy":
            unit = m[4].lower().rstrip("s")
            span = (num(m[3]) if m[3] else 1) * Decimal(str(hours[{"hr": "hour", "h": "hour"}.get(unit, unit)]))
            out.append((kind or "unlabelled", num(m[1]) * UNIT[m[2].lower()] / span, f"{m[1]} {m[2]} over {span} h"))
        else:
            out.append((kind or "unlabelled", num(m[1]) * UNIT[m[2].lower().rstrip("s")], m.group()))
    return out, doubts


def show(value, places=3):
    return f"{value.quantize(Decimal(1).scaleb(-places)).normalize():,f}"


def work(found, reported_pue):
    """(total, it, pue, how) from the labelled readings."""
    sums, how = {}, []
    for kind, kw, _ in found:
        sums[kind] = sums.get(kind, Decimal(0)) + kw
    totals = list(dict.fromkeys(kw for kind, kw, _ in found if kind == "total"))  # the same total written twice is one reading
    if totals:
        sums["total"] = totals[0]
    total, it, over = sums.get("total"), sums.get("it"), sums.get("overhead")
    if total is None and it is not None and over is not None:
        total = it + over
        how.append("total = IT + overhead")
    if it is None and total is not None and over is not None:
        it = total - over
        how.append("IT = total − overhead")
    pue = total / it if total is not None and it else None
    if pue is None and sums.get("energy_total") and sums.get("energy_it"):
        pue = sums["energy_total"] / sums["energy_it"]
        how.append("PUE = total energy / IT energy over the same period")
    if pue is None and reported_pue:
        if it is not None:
            total, pue = it * reported_pue, reported_pue
            how.append("total = IT × reported PUE")
        elif total is not None:
            it, pue = total / reported_pue, reported_pue
            how.append("IT = total / reported PUE")
    return total, it, pue, how


LIMITS = ["Computed from the readings written in the question; no meter or DCIM system is read."]


def named(ask, text):
    """The device or site the question is about."""
    given = re.split(r"[:;,\n]", ask.get("facility"))[0].strip()
    return given[:60] or next((m.group() for m in FACILITY.finditer(text)), None)


def direct(ask, text):
    """The answer when the question carries rows of data, or the figures of one of the listed formulas."""
    rows, rest = telemetri.read(text)
    name = named(ask, text)
    rows = [] if rumus.electrical(text) else rows
    result = (rumus.solve(text, name, first=True) or (deret.answer(rows, rest, name, ask.get("facility")) if rows else None)
              or rumus.solve(rest if rows else text, name))
    if not result:
        return None
    return reply(result.head, verdict=result.verdict, method=METHOD, confidence="computed" if result.sure and not result.notes else "partial", value=result.power,
                 unit="kW" if result.power is not None else None, limitations=[*result.notes, *LIMITS],
                 fields={"facility": name, "power_kw": result.power, "temperature_c": result.temp, "pue": result.pue, "observed_at": result.at})


def no_reading(ask, text):
    """Nothing to compute from: say what is missing, and that a private site's telemetry is not public."""
    name = named(ask, text)
    body = missing(["the power or temperature readings"], EXAMPLE, METHOD)
    if name:
        body["answer"] = (f"The telemetry of {name} cannot be given or verified: the question contains no reading, and the telemetry of a private data centre is not public. "
                          f"Ask its operator, or send the readings. Example: {EXAMPLE}")
    return body


async def answer(ask, client):
    opts = ask.options
    text = ask.question or ask.text()
    if body := direct(ask, text):
        return body
    found, doubts = readings(text, opts)
    reported = [num(m[1]) for m in PUE.finditer(text)]
    temps = [(Decimal(m[1]) if m[2][0].upper() == "C" else (Decimal(m[1]) - 32) * 5 / 9, m.start()) for m in TEMP.finditer(text)]
    if not found and not reported and not temps:
        return no_reading(ask, text)
    total, it, pue, how = work(found, reported[0] if reported else None)
    paired = any("energy" in step for step in how)
    loose = [read for kind, _, read in found if kind == "unlabelled"]
    no_period = [read for kind, _, read in found if kind == "energy_without_period" or (kind.startswith("energy_") and not paired)]
    single = [kw for kind, kw, _ in found if kind == "unlabelled"]
    asked = " ".join(text[a:b] for a, b in sentences(text) if text[a:b].rstrip().endswith("?"))
    asked = "" if POWER.search(asked) or ENERGY.search(asked) else asked  # a question that carries its own readings names them, not what it asks for
    wants_it = it is not None and label(asked, {k: opts["labels"][k] for k in ("it", "total")}) == "it"
    power = it if wants_it or total is None else total
    if power is None and len(single) == 1 and len(found) == 1:
        power, loose = single[0], []  # one reading and nothing else: it is the draw asked about
    totals = list(dict.fromkeys(f"{show(kw)} kW" for kind, kw, _ in found if kind == "total"))
    if len(totals) > 1:  # two different totals are not added up: one of them is something else, and the question does not say which
        doubts.append(f"two different total readings ({', '.join(totals)}); the first was used and they were not added")
    if pue is None and re.search(r"\bPUE\b|power usage effectiveness", asked or text, re.I):
        need = [name for name, value in (("total facility power", total), ("IT power", it)) if value is None]
        doubts.append(f"the PUE was asked for but cannot be worked out: {' and '.join(need) or 'a non-zero IT power'} could not be read")
    rated = sum((kw for kind, kw, _ in found if kind == "rating"), Decimal(0)) or None
    flags = []
    if pue is not None and pue < 1:
        flags.append(f"the readings give a PUE of {show(pue)}, below 1, so total and IT power cannot both be right")
    elif pue is not None and pue > Decimal(str(opts["pue_unusual_above"])):
        flags.append(f"a PUE of {show(pue)} is above {opts['pue_unusual_above']}, unusually high")
    if pue is not None and reported and total is not None and it and abs(total / it - reported[0]) > reported[0] * Decimal(str(opts["pue_agree_share"])):
        flags.append(f"the reported PUE {reported[0]} differs from the {show(total / it)} the power readings give")
    if rated and power is not None and power > rated * Decimal(str(opts["rated_share"])):
        flags.append(f"the load of {show(power)} kW is over {int(opts['rated_share'] * 100)} % of the rated {show(rated)} kW")
    low, high = (Decimal(str(v)) for v in opts["inlet_recommended_c"])
    inlet = next((t for t, at in temps if re.search(r"inlet|intake|supply|cold\s?aisle", text[max(0, at - 40):at], re.I)), temps[0][0] if temps else None)
    if inlet is not None and not low <= inlet <= high:
        flags.append(f"the inlet temperature {show(inlet, 1)} °C is outside the recommended {low}–{high} °C")
    facility = re.split(r"[:;,]", ask.get("facility"))[0].strip() or next((m.group() for m in FACILITY.finditer(text)), None)
    observed = next(iter(STAMP.findall(text)), None) or next((t.value for t in tokens(text) if t.kind == "date"), None)
    who, parts = facility or "the facility", []
    split = f"{show(total)} kW total / {show(it)} kW IT" if total is not None and it else None
    said, kind = pue_stated(text) if split and reported and pue >= 1 else (None, None)
    if said is not None and yes_no(text) and not (how and "reported" in how[-1]):
        over, same = pue > said, agree(said, pue)
        good = same if kind == "claim" else not over
        parts.append(f"{'Yes' if good else 'No'}, the PUE of {who} is {show(pue)} ({split}), "
                     + (("as stated" if same else f"not {said}") if kind == "claim" else f"{'over' if over else 'not over'} {said}"))
    elif pue is not None and (re.search(r"\bPUE\b|effectiveness", asked, re.I) or power is None):
        parts.append(f"The PUE of {who} is {show(pue)}" + (f" ({split})" if split else ""))
    elif power is not None:
        parts.append(f"The IT load of {who} is {show(power)} kW" if wants_it else f"{facility or 'It'} draws {show(power)} kW{' in total' if total is not None else ''}")
        if pue is not None:
            parts.append(f"PUE {show(pue)}" + (f" ({split})" if split else ""))
    elif pue is not None:
        parts.append(f"The PUE of {who} is {show(pue)}")
    if pue is None and total is None and re.search(r"\bPUE\b|effectiveness", asked, re.I):
        parts.insert(0, f"The PUE of {who} cannot be calculated: the total facility power is missing")
    if inlet is not None:
        parts.append(f"inlet {show(inlet, 1)} °C" if parts else f"The inlet temperature of {who} is {show(inlet, 1)} °C")
    if inlet is not None and len(parts) == 1 and len(temps) == 1 and yes_no(text) and re.search(r"ASHRAE|recommended", text, re.I):
        good = low <= inlet <= high
        parts[0] = f"{'Yes' if good else 'No'}, the inlet temperature of {who} is {show(inlet, 1)} °C, {'inside' if good else 'outside'} the recommended {low}–{high} °C"
        flags = []
    impossible = [f for f in flags if "cannot" in f]
    if impossible and yes_no(text) or re.search(r"\bplausib|\bpossible|\brealistic", asked, re.I) and pue is not None:
        lead = f"{'No, that is not possible' if impossible else 'Yes, that is possible'}: "
        parts[0] = lead + parts[0][0].lower() + parts[0][1:]
    head = ("; ".join(parts) + "." if parts else "No power figure could be read.") + (f" Worked out: {'; '.join(how)}." if how else "")
    head += (" Check: " + "; ".join(flags) + ".") if flags else ""
    if loose:
        head += f" Not placed (no total / IT / cooling label next to it): {', '.join(loose[:3])}."
    if doubts:
        head += " Not certain: " + "; ".join(doubts) + "."
    if no_period:
        head += f" Energy without a period, so no power can be worked out from it: {', '.join(no_period[:3])}."
        loose = loose + no_period
    verdict = ("inconsistent" if any("cannot" in f or "differs" in f for f in flags) else "out_of_range" if flags else
               "in_range" if parts else "not_computed")
    limitations = ["Computed from the readings written in the question; no meter or DCIM system is read.",
                   "Energy over a period becomes an average power; a month counts as the configured number of hours."]
    sure = power is not None and not loose and not doubts and verdict != "inconsistent"
    return reply(head, verdict=verdict, method=METHOD, confidence="computed" if sure else "partial", value=power, unit="kW",
                 fields={"facility": facility, "power_kw": power, "temperature_c": inlet, "pue": pue, "observed_at": observed},
                 it_power_kw=it, total_power_kw=total, checks=flags, readings=[{"label": k, "kw": kw, "as_written": r} for k, kw, r in found],
                 limitations=limitations)
