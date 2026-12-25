"""Data centre telemetry: power usage effectiveness, power draw, rack load and inlet temperature, computed from the readings in the question."""
import re
from decimal import Decimal

from teras import arah, deret, label_kuasa, pusatdata, rumus, soalkuasa, telemetri
from teras.balasan import missing, reply
from teras.soalan import sentences, tokens
from teras.tetapan import telemetry
from teras.ukuran import agree, num, pue_stated, question, yes_no

VERSION = "1.3.1"
METHOD = ("Tables, CSV, JSON, logs and lists in the question are read as rows (device, time, metric) and the latest, average, highest, first over a limit, count "
          "or energy between two counter readings is taken from them. Figures in prose go to the formula they fit: PUE = total / IT power or energy, "
          "V × A × power factor (× √3 for three phases), kVA × power factor, BTU/h / 3,412, 1 / DCiE, energy / hours, load against a rating or limit. "
          "A yes/no question is answered yes or no first. Otherwise power figures are labelled by the nearest word (total, IT, cooling) and a clash is "
          "named. Inlet temperatures are compared with the range in the question, else with the recommended range of the configuration (ASHRAE A1). "
          "A claimed PUE is compared with the readings, not used as one. A figure of the question that the formula did not use is named in `limits` and lowers the "
          "confidence. "
          "When a figure that is needed is missing, the answer says that it cannot be determined.")
WHY_DISTINCT = "Reads whole telemetry tables and logs as well as prose, works each figure out by a named formula, and says when the data cannot settle the question."
EXAMPLE = "Facility DC-1 draws 1.5 MW in total and the IT load is 1.2 MW. What is the PUE?"
NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
POWER = re.compile(rf"(?<![\w.,])({NUM})\s?(GW|MW|kW|W|megawatts?|kilowatts?|watts?)(?!h|\w)", re.I)
ENERGY = re.compile(rf"(?<![\w.,])({NUM})\s?(GWh|MWh|kWh|Wh)\b(?:[^.;\d]{{0,30}}?\b(?:over|in|during|per|for|across|a|each)\s+(?:the\s+(?:last|past|same)\s+)?"
                    rf"(?:({NUM})\s*)?(hours?|hrs?|h|days?|weeks?|months?|years?|day|month)\b)?", re.I)
PUE = re.compile(rf"\bPUE\b\s*(?:of|is|=|:|was|at|reported\s+as|reported|stated|says)?\s*(?:of\s+)?({NUM})(?![\d%]|[.,]\d|\s?(?:%|(?:[kM]?W|percent)\b))", re.I)
TEMP = re.compile(r"(-?\d+(?:\.\d+)?)\s?(?:°|º|deg(?:rees?)?)?\s?(C|F|Celsius|Fahrenheit)\b")
STAMP = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:?\d{2})?)?\b")
FACILITY = re.compile(r"\b(?i:rack|hall|room|pod|row|cage|site|facility|data\s?cent(?:er|re)|DC|campus|building)\s+"
                      r"(?!\d[\d,]*(?:\.\d+|\s?(?:[GMk]?Wh?|°|[CF]\b|%)))(?=[\w-]*[A-Z0-9])([A-Z0-9][\w-]*)"
                      r"|\b[A-Z][a-z]+\s+[A-Z]{2,3}\d{1,2}\b|\b(?:PDU|UPS|RPP|CRAC|CRAH|ATS|GEN)[- ]?(?=\w*\d|[A-Z]\b)[A-Z0-9][\w-]*")
UNIT = {"gw": 10**6, "mw": 1000, "kw": 1, "w": Decimal("0.001"), "megawatt": 1000, "kilowatt": 1, "watt": Decimal("0.001"), "gwh": 10**6, "mwh": 1000,
        "kwh": 1, "wh": Decimal("0.001")}


INLET = re.compile(r"\b(?:inlet|intake|supply|cold\s?aisle)\b", re.I)
NORMAL = re.compile(r"\b(?:normal|acceptable|safe|healthy|within (?:the )?(?:\w+ )?(?:range|limits?|spec\w*)|in range|okay|ok|fine)\b", re.I)


def readings(text, opts):
    """[(kind, kW, how it was read)] and the label clashes named."""
    hours = opts["period_hours"]
    found, taken = [], [False] * len(text)

    def free(m):
        if any(taken[m.start():m.end()]):
            return False
        taken[m.start():m.end()] = [True] * (m.end() - m.start())
        return True

    found += [("each", m) for m in pusatdata.EACH.finditer(text) if pusatdata.multiplied(text, m) and free(m)]
    found += [("energy", m) for m in ENERGY.finditer(text) if free(m)]
    found += [("power", m) for m in POWER.finditer(text) if free(m)]
    found.sort(key=lambda f: f[1].start())
    kinds = label_kuasa.place(text, [m.span() for _, m in found], opts)
    out, doubts = [], [doubt for _, doubt in kinds if doubt]
    for (shape, m), (kind, _) in zip(found, kinds, strict=True):
        if shape == "each":
            out.append((kind if kind in ("overhead", "rating") else "it", num(m[1]) * num(m[3]) * UNIT[m[4].lower().rstrip('s')], f"{m[1]} × {m[3]} {m[4]}"))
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


WHOLE_TABLE = re.compile(r"\bwhich\b|\btotal|\bcombined|\badd (?:them |these |it )?(?:all )?up|\bsum\b", re.I)
LIMITS = ["Computed from the readings written in the question; no meter or DCIM system is read."]


def named(ask, text):
    """The device or site the question is about."""
    given = re.split(r"[:;,\n]", ask.get("facility"))[0].strip()
    return given[:60] or next((m.group() for m in FACILITY.finditer(text)), None)


def claimed_pue(text):
    """Does someone claim the PUE, beside measured figures?"""
    m = soalkuasa.PUE.search(text)
    return bool(m and re.search(telemetry()["claim"] + r"|\bbrochure|\bmarketing|\bpromis", text[max(0, m.start() - 90):m.end() + 30], re.I))


def in_unit(text, power):
    """The same figure in the unit the question names, when that is not kW."""
    asked = question(text)
    if power is None or re.search(r"\bkW\b|kilowatt", asked):
        return ""
    if re.search(r"\bMW\b|\bmegawatts?\b", asked) and re.search(r"\bin (?:MW|megawatts)|\bto (?:MW|megawatts)|\bhow many (?:MW|megawatts)|\bMW\?", asked):
        return f" That is {show(power / 1000, 4)} MW."
    return f" That is {show(power * 1000)} W." if re.search(r"\b(?:in|how many) watts\b", asked, re.I) else ""


def direct(ask, text):
    """The answer when the question carries rows of data, or the figures of one of the listed formulas."""
    rows, rest = telemetri.read(text)
    name = named(ask, text)
    rows = [] if rumus.electrical(text) else rows
    devices = {row.who.lower() for row in rows if row.who}
    if name and len(devices) > 1 and name.lower() in devices and (WHOLE_TABLE.search(rest) or name.lower() not in f"{question(rest)} {ask.get('facility')}".lower()):
        name = None  # one of several in the table, and not the one that is asked about
    result = (rumus.solve(text, name, first=True) or (deret.answer(rows, rest, name, ask.get("facility")) if rows else None)
              or rumus.solve(rest if rows else text, name) or rumus.solve(pusatdata.multiply(text), name))
    if not result:
        return None
    left = [] if result.verdict == "undetermined" else soalkuasa.left_out(rest if rows else text, result.head, pusatdata.PLACE, len(rows))
    sure = result.sure and not result.notes and not left
    return reply(result.head + in_unit(text, result.power), verdict=result.verdict, method=METHOD, confidence="computed" if sure else "partial", value=result.power,
                 unit="kW" if result.power is not None else None, limitations=[*([f"Not certain: not used: {', '.join(left[:4])}."] if left else []), *result.notes, *LIMITS],
                 fields={"facility": name, "power_kw": result.power, "temperature_c": result.temp, "pue": result.pue, "observed_at": result.at})


def no_reading(ask, text):
    """Nothing to compute from: say what is missing, and that a private site's telemetry is not public."""
    name = named(ask, text)
    body = missing(["the power or temperature readings"], EXAMPLE, METHOD)
    if not re.search(r"\d\s?(?:[kMG]?Wh?|°|%|V|A)\b", text):
        name = name or "this facility"
        body["answer"] = (f"The telemetry of {name} cannot be given or verified: the question contains no reading, and the telemetry of a private data centre is not public. "
                          f"Ask its operator, or send what is missing: {body['missing'][0]}. Example: {EXAMPLE}")
    return body


async def answer(ask, client):
    opts = ask.options
    text = soalkuasa.numerals(ask.question or ask.text())
    body = direct(ask, text)
    if body and body["verdict"] != "undetermined":
        return body
    found, doubts = readings(text, opts)
    reported = [num(m[1]) for m in PUE.finditer(text)] or [
        num(m[1] or m[2]) for m in soalkuasa.PUE.finditer(text) if not (arah.OVER.search(m.group()) and m.group() in arah.asked(text))]
    bands = [m.span() for m in pusatdata.SPAN.finditer(text)]  # "18 to 27 °C" is a range, not a reading
    temps = [(Decimal(m[1]) if m[2][0].upper() == "C" else (Decimal(m[1]) - 32) * 5 / 9, m.start()) for m in TEMP.finditer(text)
             if not any(a <= m.start() < b for a, b in bands)]
    if body and not reported:
        return body
    if not found and not reported and not temps:
        return no_reading(ask, text)
    used = [m.span() for m in pusatdata.EACH.finditer(text) if pusatdata.multiplied(text, m)]
    used += [m.span() for pattern in (ENERGY, POWER, PUE, TEMP, STAMP, FACILITY, soalkuasa.PUE) for m in pattern.finditer(text)]
    if len(found) == 1:  # one reading cannot be mistaken for another, but IT load can still be mistaken for the total
        doubts = [doubt for doubt in doubts if "; read as " not in doubt or ({"it", "total"} <= set(re.findall(r"\w+", doubt)) and not (temps and NORMAL.search(text)))]
    if left := soalkuasa.unused(text, used, pusatdata.PLACE):
        doubts.append(f"not used: {', '.join(left[:4])}")
    total, it, pue, how = work(found, reported[0] if reported else None)
    if body and (pue is None or how):
        return body  # the rows cannot settle it, and neither can the sentences
    if reported and pue is None and found:
        doubts.append(f"the PUE of {reported[0]} was not used")
    paired = any("energy" in step for step in how)
    loose = [read for kind, _, read in found if kind == "unlabelled"]
    no_period = [read for kind, _, read in found if kind == "energy_without_period" or (kind.startswith("energy_") and not paired)]
    single = [kw for kind, kw, _ in found if kind == "unlabelled"]
    asked = " ".join(text[a:b] for a, b in sentences(text) if text[a:b].rstrip().endswith("?"))
    question = asked
    asked = "" if POWER.search(asked) or ENERGY.search(asked) else asked  # a question that carries its own readings names them, not what it asks for
    wants_it = it is not None and label_kuasa.label(asked, {k: opts["labels"][k] for k in ("it", "total")}) == "it"
    if len(found) == 1 and pue is None and any("; read as total" in doubt for doubt in doubts) and label_kuasa.label(asked, opts["labels"]) == "total":
        return reply(f"The total power cannot be determined: {show(total)} kW is the only power reading and the question calls it IT load as well.",
                     verdict="undetermined", method=METHOD, confidence="partial", fields={"facility": named(ask, text), "power_kw": None}, limitations=LIMITS)
    power = it if wants_it or total is None else total
    if power is None and len(single) == 1 and len(found) == 1:
        power, loose = single[0], []  # one reading and nothing else: it is the draw asked about
    totals = list(dict.fromkeys(f"{show(kw)} kW" for kind, kw, _ in found if kind == "total"))
    if len(set(reported)) > 1:
        doubts.append(f"several PUEs are given; {reported[0]} was used")
    if len(totals) > 1:  # two different totals are not added up: one of them is something else, and the question does not say which
        doubts.append(f"two different total readings ({', '.join(totals)}); the first was used and they were not added")
    if pue is None and re.search(r"\bPUE\b|power usage effectiveness", asked or text, re.I):
        need = [name for name, value in (("total facility power", total), ("IT power", it)) if value is None]
        doubts.append(f"the PUE was asked for but cannot be worked out: {' and '.join(need) or 'a non-zero IT power'} could not be read")
    if it is None and total is not None and re.search(r"(?<!non-)(?<!not )\bIT\b", asked) \
            and not re.search(r"\b(?:total|facility|whole|site)\s+(?:power|load|draw)", asked, re.I):
        doubts.append("the IT power was asked for but cannot be worked out: neither the PUE nor the overhead could be read")
    rated = sum((kw for kind, kw, _ in found if kind == "rating"), Decimal(0)) or None
    flags = []
    if pue is not None and pue < 1:
        flags.append(f"the readings give a PUE of {show(pue)}, below 1, so total and IT power cannot both be right")
    elif pue is not None and pue > Decimal(str(opts["pue_unusual_above"])):
        flags.append(f"a PUE of {show(pue)} is above {opts['pue_unusual_above']}, unusually high")
    # "a PUE of 1.5 or lower" is a limit, and a claim that is asked about is answered with yes or no: neither is a reading that must agree.
    promised = pue_stated(text)[1] == "limit" or yes_no(text) and claimed_pue(text)
    if pue is not None and reported and not promised and total is not None and it and abs(total / it - reported[0]) > reported[0] * Decimal(str(opts["pue_agree_share"])):
        flags.append(f"the reported PUE {reported[0]} differs from the {show(total / it)} the power readings give")
    if rated and power is not None and power > rated * Decimal(str(opts["rated_share"])):
        flags.append(f"the load of {show(power)} kW is over {int(opts['rated_share'] * 100)} % of the rated {show(rated)} kW")
    low, high = (Decimal(str(v)) for v in opts["inlet_recommended_c"])
    inlet = next((t for t, at in temps if re.search(r"inlet|intake|supply|cold\s?aisle", text[max(0, at - 40):at], re.I)),
                 next((t for t, at in temps if not pusatdata.ELSEWHERE.search(text[max(0, at - 40):at])), None))
    if inlet is not None and not low <= inlet <= high:
        flags.append(f"the inlet temperature {show(inlet, 1)} °C is outside the recommended {low}–{high} °C")
    both = re.search(r"\b(?:two|both|2)\s+(?:halls|rooms|rows|sites|racks|pods|buildings)\b", text, re.I)  # no single place is meant
    given = re.split(r"[:;,]", ask.get("facility"))[0].strip()
    facility = given or (None if both else next((m.group() for m in FACILITY.finditer(text)), None))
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
    if pue is None and (total is None or it is None) and re.search(r"\bPUE\b|effectiveness", asked, re.I):
        parts.insert(0, f"The PUE of {who} cannot be calculated: the {'total facility' if total is None else 'IT'} power is missing")
    elif any(doubt.startswith("the IT power was asked for") for doubt in doubts):
        parts.insert(0, f"The IT power of {who} cannot be worked out: neither the PUE nor the overhead was given")
    if inlet is not None:
        parts.append(f"inlet {show(inlet, 1)} °C" if parts else f"The inlet temperature of {who} is {show(inlet, 1)} °C")
    named_inlet = len(temps) == 1 or re.search(r"\b(?:inlet|intake|supply|cold\s?aisle)\b", text, re.I) and re.search(r"\breturn|\bexhaust|\boutlet|\bhot\s?aisle", text, re.I)
    if inlet is not None and len(parts) == 1 and named_inlet and yes_no(text) and re.search(r"ASHRAE|recommended", text, re.I):
        good = low <= inlet <= high
        parts[0] = f"{'Yes' if good else 'No'}, the inlet temperature of {who} is {show(inlet, 1)} °C, {'inside' if good else 'outside'} the recommended {low}–{high} °C"
        flags = []
    impossible = [f for f in flags if "cannot" in f]
    if not impossible and not body and inlet is not None and parts and yes_no(text) and NORMAL.search(question) and not re.match(r"(?:Yes|No)\b", parts[0]) \
            and (INLET.search(text) or not pusatdata.ELSEWHERE.search(text)):
        reason = "; ".join(flags) or f"the inlet temperature of {show(inlet, 1)} °C is inside the recommended {low}–{high} °C"
        parts[0], flags = f"{'No' if flags else 'Yes'}, {reason}. {parts[0][0].upper()}{parts[0][1:]}", []
        judged = "out_of_range" if parts[0].startswith("No") else "in_range"
    else:
        judged = None
    if (than := arah.compared(asked, pue)) and re.search(r"\bPUE\b", asked, re.I) and parts and parts[0].startswith("The PUE of"):
        parts[0] = f"{than}, t{parts[0][1:]}"
    if impossible and yes_no(text) or re.search(r"\bplausib|\bpossible|\brealistic", asked, re.I) and pue is not None:
        lead = f"{'No, that is not possible' if impossible else 'Yes, that is possible'}: "
        parts[0] = lead + parts[0][0].lower() + parts[0][1:]
    head = ("; ".join(parts) + "." if parts else "No power figure could be read.") + (f" Worked out: {'; '.join(how)}." if how else "")
    head += (" Check: " + "; ".join(flags) + ".") if flags else ""
    if yes_no(text) and not re.match(r"(?:Yes|No)\b", head):
        doubts.append("the yes or no that was asked for could not be decided")
    unsure = []  # told beside the answer (`limits`) and by the confidence, not inside the answer
    if loose:
        unsure.append(f"Not placed (no total / IT / cooling label next to it): {', '.join(loose[:3])}.")
    if doubts:
        unsure.append("Not certain: " + "; ".join(doubts) + ".")
    if no_period:
        head += f" Energy without a period, so no power can be worked out from it: {', '.join(no_period[:3])}."
        loose = loose + no_period
    contradicted = said is not None and kind == "claim" and bool(parts) and parts[0].startswith("No,")
    verdict = judged or ("inconsistent" if contradicted or any("cannot" in f or "differs" in f for f in flags) else "out_of_range" if flags else
               "in_range" if parts else "not_computed")
    head += in_unit(text, power)
    limitations = [*unsure, "Computed from the readings written in the question; no meter or DCIM system is read.",
                   "Energy over a period becomes an average power; a month counts as the configured number of hours."]
    sure = power is not None and not loose and not doubts and (contradicted or verdict != "inconsistent")
    return reply(head, verdict=verdict, method=METHOD, confidence="computed" if sure else "partial", value=power, unit="kW",
                 fields={"facility": facility, "power_kw": power, "temperature_c": inlet, "pue": pue, "observed_at": observed},
                 it_power_kw=it, total_power_kw=total, checks=flags, readings=[{"label": k, "kw": kw, "as_written": r} for k, kw, r in found],
                 limitations=limitations)
