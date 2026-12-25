"""Data centre telemetry: power usage effectiveness, power draw, rack load and inlet temperature, computed from the readings in the question."""
import re
from decimal import Decimal

from teras.balasan import missing, reply
from teras.soalan import sentences, tokens

VERSION = "1.0.0"
METHOD = ("Power figures (W, kW, MW, or energy in kWh over a stated period) are labelled by the nearest word before them: total / facility / utility, "
          "IT / servers / critical, or cooling / lighting / losses. PUE = total facility power / IT power; when one of the three is missing it is "
          "derived from the other two, or total = IT + overhead. 'N servers at W each' adds N × W to the IT load. Inlet temperatures are compared with "
          "the recommended range in the configuration (ASHRAE A1 recommended envelope). power_kw is the total facility power when known, else the IT load.")
WHY_DISTINCT = "Works the PUE out of labelled readings, checks it against a PUE that was reported, and flags readings that cannot all be true."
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
FACILITY = re.compile(r"\b(?i:rack|hall|room|pod|row|cage|site|facility|data\s?cent(?:er|re)|DC|campus|building)\s+(?=[\w-]*[A-Z0-9])([A-Z0-9][\w-]*)")
UNIT = {"gw": 10**6, "mw": 1000, "kw": 1, "w": Decimal("0.001"), "megawatt": 1000, "kilowatt": 1, "watt": Decimal("0.001"), "gwh": 10**6, "mwh": 1000,
        "kwh": 1, "wh": Decimal("0.001")}


def num(text):
    return Decimal(text.replace(",", ""))


def label(before, labels, after=""):
    """The label whose word stands nearest before the figure, within the same sentence; else the first one right after it ("2 MW data centre")."""
    best, next_one = None, None
    for kind, words in labels.items():
        for word in words:
            pattern = rf"(?<![\w-]){re.escape(word)}(?![\w-])"
            for m in re.finditer(pattern, before, 0 if word.isupper() else re.I):
                if best is None or m.end() > best[0]:
                    best = (m.end(), kind)
            m = re.search(pattern, after, 0 if word.isupper() else re.I)
            if m and (next_one is None or m.start() < next_one[0]):
                next_one = (m.start(), kind)
    return best[1] if best else next_one[1] if next_one else None


def readings(text, opts):
    """[(kind, kW, how it was read)] and the spans used."""
    out, taken = [], [False] * len(text)
    hours = opts["period_hours"]
    starts = [start for start, _ in sentences(text)] or [0]

    def before(at):
        start = max(s for s in starts if s <= at) if any(s <= at for s in starts) else 0
        return text[max(start, at - opts["label_reach"]):at]

    def after(end):
        rest = text[end:end + opts["label_reach_after"]]
        return re.split(r"[.;,]\s|\band\b|\d", rest)[0]

    def mark(m):
        taken[m.start():m.end()] = [True] * (m.end() - m.start())

    for m in EACH.finditer(text):
        kw = num(m[1]) * num(m[2]) * UNIT[m[3].lower()]
        out.append((label(before(m.start()), opts["labels"]) or "it", kw, f"{m[1]} × {m[2]} {m[3]}"))
        mark(m)
    for m in ENERGY.finditer(text):
        if any(taken[m.start():m.end()]):
            continue
        unit = m[4].lower().rstrip("s") if m[4] else None
        unit = {"hr": "hour", "h": "hour"}.get(unit, unit)
        if unit is None:  # no period: no power, but two such figures over the same span still give a PUE
            kind = label(before(m.start()), opts["labels"], after(m.end()))
            out.append((f"energy_{kind}" if kind in ("total", "it") else "energy_without_period", num(m[1]) * UNIT[m[2].lower()], m.group()))
        else:
            span = (num(m[3]) if m[3] else 1) * Decimal(str(hours[unit]))
            out.append((label(before(m.start()), opts["labels"], after(m.end())) or "unlabelled", num(m[1]) * UNIT[m[2].lower()] / span, f"{m[1]} {m[2]} over {span} h"))
        mark(m)
    for m in POWER.finditer(text):
        if any(taken[m.start():m.end()]):
            continue
        unit = m[2].lower().rstrip("s")
        out.append((label(before(m.start()), opts["labels"], after(m.end())) or "unlabelled", num(m[1]) * UNIT[unit], m.group()))
    return out


def show(value, places=3):
    return f"{value.quantize(Decimal(1).scaleb(-places)).normalize():,f}"


def work(found, reported_pue):
    """(total, it, pue, how) from the labelled readings."""
    sums = {}
    for kind, kw, _ in found:
        sums[kind] = sums.get(kind, Decimal(0)) + kw
    total, it, over = sums.get("total"), sums.get("it"), sums.get("overhead")
    how = []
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


async def answer(ask, client):
    opts = ask.options
    text = ask.question or ask.text()
    found = readings(text, opts)
    reported = [num(m[1]) for m in PUE.finditer(text)]
    temps = [(Decimal(m[1]) if m[2][0].upper() == "C" else (Decimal(m[1]) - 32) * 5 / 9, m.start()) for m in TEMP.finditer(text)]
    if not found and not reported and not temps:
        return missing(["the power readings"], EXAMPLE, METHOD)
    total, it, pue, how = work(found, reported[0] if reported else None)
    paired = any("energy" in step for step in how)
    loose = [read for kind, _, read in found if kind == "unlabelled"]
    no_period = [read for kind, _, read in found if kind == "energy_without_period" or (kind.startswith("energy_") and not paired)]
    single = [kw for kind, kw, _ in found if kind == "unlabelled"]
    asked = " ".join(text[a:b] for a, b in sentences(text) if text[a:b].rstrip().endswith("?"))
    wants_it = it is not None and label(asked, {k: opts["labels"][k] for k in ("it", "total")}) == "it"
    power = it if wants_it or total is None else total
    if power is None and len(single) == 1 and len(found) == 1:
        power, loose = single[0], []  # one reading and nothing else: it is the draw asked about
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
    parts = []
    if power is not None:
        parts.append(f"The IT load of {facility or 'the facility'} is {show(power)} kW" if wants_it else
                     f"{facility or 'It'} draws {show(power)} kW{' in total' if total is not None else ''}")
    if pue is not None:
        parts.append(f"PUE {show(pue)}" + (f" (total {show(total)} kW / IT {show(it)} kW; non-IT overhead such as cooling {show(total - it)} kW)"
                                           if total is not None and it else ""))
    if inlet is not None:
        parts.append(f"inlet {show(inlet, 1)} °C")
    head = ("; ".join(parts) + "." if parts else "No power figure could be read.") + (f" Worked out: {'; '.join(how)}." if how else "")
    head += (" Check: " + "; ".join(flags) + ".") if flags else (" All readings are consistent and inside the configured ranges." if parts else "")
    if loose:
        head += f" Not placed (no total / IT / cooling label next to it): {', '.join(loose[:3])}."
    if no_period:
        head += f" Energy without a period, so no power can be worked out from it: {', '.join(no_period[:3])}."
        loose = loose + no_period
    verdict = ("inconsistent" if any("cannot" in f or "differs" in f for f in flags) else "out_of_range" if flags else
               "in_range" if parts else "not_computed")
    limitations = ["Computed from the readings written in the question; no meter or DCIM system is read.",
                   "Energy over a period becomes an average power; a month counts as the configured number of hours."]
    sure = power is not None and not loose and verdict != "inconsistent"
    return reply(head, verdict=verdict, method=METHOD, confidence="computed" if sure else "partial", value=power, unit="kW",
                 fields={"facility": facility, "power_kw": power, "temperature_c": inlet, "pue": pue, "observed_at": observed},
                 it_power_kw=it, total_power_kw=total, checks=flags, readings=[{"label": k, "kw": kw, "as_written": r} for k, kw, r in found],
                 limitations=limitations)
