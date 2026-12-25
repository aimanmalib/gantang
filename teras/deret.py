"""Answer a question about rows of telemetry: latest, average, peak, first time over a limit, how many or which are over it, energy between two counters, PUE."""

import datetime as dt
import re
from decimal import Decimal

from teras import baris, telemetri
from teras.rumus import band_of
from teras.tetapan import telemetry
from teras.ukuran import Result, agree, num, polarity, pue_stated, quantities, question, show, told, yes_no

UNIT = {"power": "kW", "temp": "°C", "pue": "", "energy": "kWh", "humidity": "%", "kva": "kVA", "amps": "A", "volts": "V", "pf": ""}
WORD = {
    "power": "power",
    "temp": "temperature",
    "pue": "PUE",
    "energy": "energy",
    "humidity": "humidity",
    "kva": "apparent power",
    "amps": "current",
    "volts": "voltage",
    "pf": "power factor",
}
ASKS = {
    "temp": r"temp|inlet|outlet|hot|cold|cool|warm|°|\bC\b|thermal|aisle",
    "power": r"power|load|draw|\bkW\b|consum|watt",
    "pue": r"\bPUE\b",
    "energy": r"energy|kWh|consum",
    "humidity": r"humid|\bRH\b",
    "amps": r"\bamps?\b|current draw",
    "volts": r"volt",
    "kva": r"kVA",
    "pf": r"power factor",
}


def base(kind):
    return kind.split("_")[0]


def amount(kind, value):
    return f"{show(value)}{' ' if UNIT[kind] else ''}{UNIT[kind]}".replace(" %", "%")


def merge(rows):
    """One value per metric: kinds with a role ("power_total") answer for the plain one when the row has no other."""
    for row in rows:
        for kind in list(row.values):
            plain = base(kind)
            if (
                plain != kind
                and not kind.endswith("_limit")
                and plain not in row.values
                and not (kind.endswith("_cooling") and any(k.startswith(plain) and k != kind and not k.endswith("_limit") for k in row.values))
            ):
                other = f"{plain}_total"
                row.values[plain] = row.values.get(other, row.values[kind])
    return rows


def chosen(rows, text, asked, facility):
    """Only the rows of the device the question names, when it names one of several."""
    names = {row.who for row in rows if row.who}
    if len(names) < 2:
        return rows
    named = {n for n in names if re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", asked, re.I)}
    if not named and facility:
        named = {n for n in names if n.lower() in facility.lower() or facility.lower() in n.lower()}
        named = named if len(named) == 1 else set()  # "racks E01-E05" names a range, not two racks
    return [row for row in rows if row.who in named] if named and len(named) < len(names) else rows


def order(rows):
    stamps = [telemetri.moment(row.at) if row.at else None for row in rows]
    if any(s is None for s in stamps) or len({s.tzinfo is None for s in stamps}) > 1:
        return None
    return [row for _, row in sorted(zip(stamps, rows, strict=True), key=lambda pair: pair[0])]


def label(row, several):
    return " at ".join(part for part in (row.who if several else "", row.at) if part)


def ops(asked):
    return [name for name, pattern in telemetry()["ops"].items() if re.search(pattern, asked, re.I)]


def limit_for(kind, rows, rest, asked):
    """(limit, claimed value) for a metric, from the prose beside the data or from a limit column."""
    held = [q for q in quantities(rest) if q.kind == ("percent" if kind == "humidity" else kind)]
    claims = told(rest, held)
    limits = [q for q in held if q not in claims and re.search(telemetry()["limit"], q.before + q.after, re.I)] or [
        q for q in held if q not in claims
    ]
    spelled = [q for q in limits if re.search(re.escape(q.raw), asked)] or limits
    column = {row.values[f"{kind}_limit"] for row in rows if row.values.get(f"{kind}_limit") is not None}
    if kind == "pue":
        value, stated = pue_stated(rest)
        return (value, None) if stated == "limit" or polarity(asked) else (None, value)
    limit = spelled[0].value if spelled else column.pop() if len(column) == 1 else None
    return limit, claims[0].value if claims else None


def pue_rows(rows):
    """PUE of all rows together: summed total over summed IT, from power or energy columns."""
    for unit in ("power", "energy"):
        both = [r for r in rows if r.values.get(f"{unit}_it") and (r.values.get(f"{unit}_total") or r.values.get(f"{unit}_cooling"))]
        if both:
            it = sum(r.values[f"{unit}_it"] for r in both)
            total = sum(r.values.get(f"{unit}_total") or r.values[f"{unit}_it"] + r.values[f"{unit}_cooling"] for r in both)
            return total / it, total / len(both), it / len(both), "kW" if unit == "power" else "kWh"
    return None


def columns(rows, asked):
    """A table with a column for IT, one for cooling and perhaps one for the rest: the total is their sum, and the question says which one it wants."""
    if re.search(r"\btotal IT\b|\bIT (?:power|load|draw)\b", asked) and not re.search(r"\bPUE\b|\bfacility|\bcooling|\boverhead|\bshare|%", asked, re.I) \
            and all(r.values.get("power_it") is not None and r.values.get("power_total") is not None for r in rows):
        for row in rows:
            row.values["power"] = row.values["power_it"]
        return rows
    if re.search(r"\boverhead\b|\bnon-IT\b|\b(?:other than|not) IT\b", asked) and not re.search(r"\bPUE\b|%|\bwhich\b|\bshare", asked, re.I) \
            and all(r.values.get("power_it") is not None and r.values.get("power_total") is not None for r in rows):
        for row in rows:
            row.values["power"] = row.values["power_total"] - row.values["power_it"]
        return rows
    if not all(r.values.get("power_it") is not None and r.values.get("power_cooling") is not None and "power_total" not in r.values for r in rows):
        return rows
    for row in rows:
        parts = {kind: row.values[kind] for kind in ("power_it", "power_cooling", "power") if row.values.get(kind) is not None}
        row.values["power_total"] = sum(parts.values())
        it = re.search(r"(?<![Nn]on-)(?<!not )(?<!than )\bIT\b", asked)
        cooling = re.search(r"\bcooling\b", asked, re.I)
        row.values["power"] = parts["power_it"] if it and not cooling else parts["power_cooling"] if cooling and not it else row.values["power_total"]
    return rows


def answer(rows, rest, facility, given=""):
    """A Result for the rows, or None when the question asks for something the rows do not hold."""
    asked, who = question(rest), facility or next((row.who for row in rows if row.who), "")
    if pue_stated(rest)[1] == "limit" and not re.search(r"\bPUE\b", asked) and re.search(r"\btarget|\blimit|\brequirement|\bmeet|\bmet\b", asked, re.I):
        asked = f"PUE: {asked}"  # "Our target is a PUE of 1.40 or lower. Was the target met at 12:00?"
    rows = telemetri.wide(rows, asked)
    written = {row.who for row in rows if row.who}
    rows = merge(chosen(columns(rows, asked), rest, asked, given or facility))
    if len(left := {row.who for row in rows if row.who}) == 1 and len(written) > 1:
        who = left.pop()  # the one that was chosen, not the first of the table
    sorted_rows = order(rows)
    rows = sorted_rows or rows
    several = len({row.who for row in rows if row.who}) > 1
    for row in rows:
        if row.values.get("volts") and row.values.get("amps") and "power" not in row.values:
            row.values["power"] = (
                row.values["volts"]
                * row.values["amps"]
                * (row.values.get("pf") or 1)
                / 1000
                * (Decimal(3).sqrt() if re.search(r"three|\b3[- ]?ph", rest, re.I) else 1)
            )
    if found := baris.solve(rows, rest, asked, who, sorted_rows is not None, pue_rows) or consecutive(rows, rest):
        return found
    if re.search(r"\bPUE\b", asked) and (several or sorted_rows) and (ranked := pue_ranking(rows, asked)):
        return ranked
    if (moved := failover(rows, rest, asked)) or (moved := at_time(rows, rest, asked, who)):
        return moved
    if re.search(r"\bPUE\b", asked) and (whole := pue_rows(rows)):
        return about_pue(whole, rows, rest, asked, who)
    if (
        pue_stated(rest)[0]
        and yes_no(rest)
        and not re.search(r"\bkW|temp|inlet|\bpower\b", asked)
        and not any(r.values.get("pue") for r in rows)
        and (whole := pue_rows(rows))
    ):
        return about_pue(whole, rows, rest, asked, who)  # "the report says PUE 1.34 ... can you confirm the quarterly number?"
    if whole := re.search(r"pue", rest, re.I) and any(r.values.get("pue") for r in rows) and pue_rows(rows):
        return about_pue(whole, rows, rest, asked, who, next(r.values["pue"] for r in rows if r.values.get("pue")))
    if re.search(r"\bPUE\b", asked) and not any(r.values.get("pue") for r in rows):
        given = next((f"{show(r.values['power'])} kW" for r in reversed(rows) if r.values.get("power") is not None), None)
        return Result(
            f"The PUE of {who or 'the site'} cannot be determined from this data: it needs both the total facility power and the IT power, and only "
            f"{f'one power figure ({given})' if given else 'neither'} is given.",
            "undetermined",
            sure=False,
        )
    kinds = [k for k in ASKS if any(r.values.get(k) is not None for r in rows)]
    wanted = sorted((k for k in kinds if re.search(ASKS[k], asked, re.I)), key=lambda k: re.search(ASKS[k], asked, re.I).start()) or (
        [k for k in kinds if k in ("power", "temp", "humidity") and limit_for(k, rows, rest, asked)[0] is not None] or kinds[:2]
    )
    if (
        "power" in wanted
        and "energy" in kinds
        and "power" not in kinds
        or wanted == ["energy"]
        or "energy" in kinds
        and "power" not in kinds
        and re.search(r"\bkW\b|power|load", asked)
    ):
        return counter(rows, asked, who, sorted_rows)
    if not wanted:
        return None
    done, asks, notes = [], ops(asked), []
    low_real, high_real = telemetry()["constants"]["temp_real_c"]
    best = re.search(r"\bbest\b|most efficient", asked, re.I)
    if "energy" in wanted and "power" in wanted:
        wanted.remove("energy")
    for kind in wanted:
        held = [(r, r.values[kind]) for r in rows if r.values.get(kind) is not None]
        empty = [r for r in rows if kind in r.values and r.values[kind] is None]
        if empty:
            notes.append(
                f"{len(empty)} row{'s have' if len(empty) > 1 else ' has'} no {WORD[kind]} value ({', '.join(label(r, several) or 'unnamed' for r in empty[:3])}) and "
                f"{'were' if len(empty) > 1 else 'was'} left out."
            )
        mine = asks if kind != "pue" else ["lowest" if op == "highest" and best else op for op in asks] or (["lowest"] if best else [])
        if kind == "temp" and (broken := [(r, v) for r, v in held if not low_real <= v <= high_real]) and len(broken) < len(held):
            held = [pair for pair in held if pair not in broken]
            notes.append(
                f"{', '.join(f'{amount(kind, v)}{f" at {r.at}" if r.at else ""}' for r, v in broken[:3])} is a sensor fault, not a temperature, and was left out."
            )
        done.append(one(kind, held, rows, rest, asked, who, mine, several, sorted_rows is not None))
    done = [d for d in done if d]
    if not done:
        return None
    first = done[0]
    first.head = " ".join([d.head for d in done] + notes)
    if re.search(r"\bUTC\b|\bGMT\b", asked) and (at := telemetri.moment(first.at or rows[-1].at or "")) and at.utcoffset():
        first.head += f" In UTC that is {at.astimezone(dt.UTC):%Y-%m-%d %H:%M}."
    first.temp = next((d.temp for d in done if d.temp is not None), None)
    first.power = next((d.power for d in done if d.power is not None), None)
    first.pue = next((d.pue for d in done if d.pue is not None), None)
    return first


def pue_ranking(rows, asked):
    """The PUE of every site in a table, best or worst first."""
    each = [((r.who if len({x.who for x in rows}) > 1 else r.at) or r.who, whole[0]) for r in rows if (r.who or r.at) and (whole := pue_rows([r]))]
    if len(each) < 2 or not re.search(r"\bbest|\blowest|\bworst|\bhighest|\bwhich|\brank|\beach|\bmost efficient|\bleast efficient", asked, re.I):
        return None
    worst = bool(re.search(r"\bworst|\bhighest|\bleast efficient", asked, re.I))
    each.sort(key=lambda p: p[1], reverse=worst)
    rest = ", ".join(f"{who} {show(pue)}" for who, pue in each[1:6])
    return Result(f"{each[0][0]} has the {'worst (highest)' if worst else 'best (lowest)'} PUE at {show(each[0][1])}; then {rest}.", pue=each[0][1])


def consecutive(rows, rest):
    """A rule about several readings in a row over a limit."""
    m = re.search(
        r"\b(\d+|two|three|four|five)\s+(?:consecutive|successive|straight)\s+(?:readings?|samples?|intervals?|polls?|values?)|\b(\d+)\s+(?:readings?|samples?)\s+in a row",
        rest,
        re.I,
    )
    kind = next(
        (k for k in ("power", "temp", "humidity") if limit_for(k, rows, rest, question(rest))[0] is not None and any(k in r.values for r in rows)),
        None,
    )
    if not m or not kind:
        return None
    need, (limit, _) = int(num(m[1] or m[2])), limit_for(kind, rows, rest, question(rest))
    best, run = [], []
    for r in rows:
        v = r.values.get(kind)
        run = [*run, r] if v is not None and v > limit else []
        best = max(best, run, key=len)
    met = len(best) >= need
    where = f" ({best[0].at} to {best[-1].at})" if len(best) > 1 and best[0].at else ""
    top = max(r.values[kind] for r in rows if r.values.get(kind) is not None)
    return result(
        kind,
        top,
        f"{'Yes' if met else 'No'}, the longest run above {amount(kind, limit)} was {len(best)} consecutive reading{'s' if len(best) != 1 else ''}{where}, "
        f"and the rule needs {need}.",
        "over_limit" if met else "within_limit",
    )


def failover(rows, rest, asked):
    """One feed fails and the other carries both loads, in kW or in amps."""
    if len(rows) != 2 or not re.search(
        r"\b(?:dies|fails?|failure|lost|loses?|drops?|goes down|trips?|moves? to|shifts? to|failover|fail over|alone|carry both)\b", rest, re.I
    ):
        return None
    kind = next((k for k in ("power", "amps") if all(r.values.get(k) for r in rows) and (k == "power" or rows[0].values.get("amps_limit"))), None)
    if not kind:
        return None
    loads, unit = [r.values[kind] for r in rows], UNIT[kind]
    limit, _ = limit_for(kind, rows, rest, asked)
    share = next((q.value for q in quantities(rest) if q.kind == "percent" and q.value < 100), None) if kind == "amps" else None
    limit = limit * (share or 100) / 100 if limit is not None else None
    whole, power = sum(loads), sum(loads) if kind == "power" else None
    if limit is None:
        return Result(f"The remaining feed would carry {show(whole)} {unit} ({show(loads[0])} + {show(loads[1])}).", power=power)
    over, meant = whole > limit, polarity(asked) or "under"
    of = f", {show(share)}% of the {show(limit * 100 / share)} A breaker" if share else ""
    return Result(
        f"{'Yes' if over == (meant == 'over') else 'No'}, one feed would carry {show(loads[0])} + {show(loads[1])} = {show(whole)} {unit}, {show(abs(whole - limit))} {unit} "
        f"{'over' if over else 'under'} its {show(limit)} {unit} limit{of}.",
        "over_limit" if over else "within_limit",
        power,
    )


def at_time(rows, rest, asked, who):
    """The reading at a time the question names."""
    m = re.search(rf"\b(?:at|about|by)\s+({telemetri.STAMP.pattern})", asked)
    if not m:
        return None
    hit = [i for i, r in enumerate(rows) if r.at and (r.at == m[1] or m[1] in r.at)]
    kinds = [k for k in ASKS if any(k in r.values for r in rows)]
    kinds = [k for k in kinds if re.search(ASKS[k], asked, re.I)] or kinds[:1]
    if len(hit) != 1 or not kinds:
        return None
    kind, row = kinds[0], rows[hit[0]]
    if (v := row.values.get(kind)) is not None:
        limit, _ = limit_for(kind, rows, rest, asked)
        head = f"the {WORD[kind]} of {who or row.who or 'it'} at {row.at} was {amount(kind, v)}"
        if limit is None:
            return result(kind, v, f"T{head[1:]}.", at=row.at)
        over = v > limit
        lead = f"{'Yes' if over == (polarity(asked) == 'over') else 'No'}, {head}" if yes_no(rest) else f"T{head[1:]}"
        return result(
            kind,
            v,
            f"{lead}, {f'{amount(kind, v - limit)} over' if over else 'not over'} the {amount(kind, limit)} limit.",
            "over_limit" if over else "within_limit",
            row.at,
        )
    before = next((r for r in reversed(rows[: hit[0]]) if r.values.get(kind) is not None), None)
    after = next((r for r in rows[hit[0] + 1 :] if r.values.get(kind) is not None), None)
    near = " and ".join(f"{amount(kind, r.values[kind])} at {r.at}" for r in (before, after) if r)
    return Result(
        f"There is no valid {WORD[kind]} reading of {who or row.who or 'it'} at {row.at}.{f' The nearest ones are {near}.' if near else ''}",
        "no_reading",
        at=row.at,
    )


def result(kind, value, head, verdict="computed", at=None, sure=True):
    return Result(head, verdict, at=at or None, sure=sure, **({kind: value} if kind in ("power", "temp", "pue") else {}))


def one(kind, held, rows, rest, asked, who, asks, several, timed):
    word, limit_claim = WORD[kind], limit_for(kind, rows, rest, asked)
    limit, claim = limit_claim
    side = polarity(asked) or polarity(rest) or "over"
    values = [v for _, v in held]
    top, low = max(held, key=lambda p: p[1]), min(held, key=lambda p: p[1])
    mean = sum(values, Decimal(0)) / len(values)

    def at(pair):
        where = label(pair[0], several)
        return f" ({where})" if where else ""

    def beyond(v):
        return v > limit if side == "over" else v < limit

    band = band_of(rest, {"humidity": "percent"}.get(kind, kind), asked) if kind in ("temp", "power", "humidity") else None
    if band and yes_no(rest) and (not timed or "latest" not in asks):
        low_end, high_end, _ = band
        out = [p for p in held if not low_end <= p[1] <= high_end]
        good = polarity(asked) != "over" and not re.search(r"breach|violation|outside|alarm", asked, re.I)
        span = f"{show(low_end)}–{amount(kind, high_end)}"
        listed = "; ".join(f"{label(r, several) or 'a reading'} at {amount(kind, v)}" for r, v in out[:6])
        found = (
            f"{len(out)} of {len(held)} readings {'is' if len(out) == 1 else 'are'} outside {span}: {listed}"
            if out
            else f"all {len(held)} readings are inside {span}"
        )
        return result(
            kind,
            top[1],
            f"{'Yes' if bool(out) != good else 'No'}, {found}.",
            "out_of_range" if out else "in_range",
        )
    if (
        limit is not None
        and any(op in asks for op in ("first", "count"))
        or limit is not None
        and re.search(r"\bwhich\b|\bwho\b|\blist\b|\bwhat (?:racks|zones|nodes|devices|servers)\b", asked, re.I)
        and "highest" not in asks
    ):
        out = [p for p in held if beyond(p[1])]
        phrase = f"{side if side == 'over' else 'below'} {amount(kind, limit)}"
        if not out:
            return result(
                kind, top[1], f"None of the {len(held)} readings is {phrase}; the highest is {amount(kind, top[1])}{at(top)}.", "within_limit"
            )
        listed = "; ".join(f"{label(r, several) or 'reading'}: {amount(kind, v)}" for r, v in out[:8])
        if "first" in asks:
            r, v = out[0]
            return result(
                kind,
                v,
                f"{'Yes, ' if yes_no(rest) else ''}{who or r.who or 'It'} was first {phrase} at {r.at or label(r, several)}, reading {amount(kind, v)}.",
                "over_limit" if side == "over" else "under_limit",
                r.at,
            )
        head = f"{len(out)} of {len(held)} readings {'is' if len(out) == 1 else 'are'} {phrase}: {listed}."
        return result(kind, top[1], head, "over_limit" if side == "over" else "under_limit")
    parts, main, verdict, when = [], None, "computed", None
    if "latest" in asks and timed:
        r, v = held[-1]
        main, when = v, r.at
        parts.append(f"the latest {word}{f' of {who}' if who else ''} is {amount(kind, v)}, read at {r.at}{f' ({r.who})' if several else ''}")
    if "average" in asks:
        main = mean if main is None else main
        parts.append(f"the average {word} is {amount(kind, mean)} over {len(values)} readings")
    if "highest" in asks and not ("latest" in asks and timed):
        main = top[1] if main is None else main
        when = when or top[0].at
        parts.append(f"the highest {word} is {amount(kind, top[1])}{at(top)}")
    if "lowest" in asks:
        main = low[1] if main is None else main
        parts.append(f"the lowest {word} is {amount(kind, low[1])}{at(low)}")
    if "spread" in asks and len(values) > 1:
        main = top[1] - low[1] if main is None else main
        parts.append(
            f"the difference is {amount(kind, top[1] - low[1])}, between {amount(kind, top[1])}{at(top)} and {amount(kind, low[1])}{at(low)}"
        )
    if "sum" in asks and kind in ("power", "energy", "kva") and len(values) > 1 and not timed and not parts:
        main = sum(values)
        parts.append(f"the combined {word} is {amount(kind, main)} ({' + '.join(show(v) for v in values[:12])})")
    asks_yes = yes_no(rest)
    if main is None and "average" in ops(rest) and kind != "energy":  # "keep PUE below 1.35 on a quarterly average"
        main = mean
        parts.append(f"the average {word} is {amount(kind, mean)} over {len(values)} readings")
    if asks_yes and (limit is not None or claim is not None):
        if main is None:
            combined = (
                kind == "power"
                and not timed
                and (limit is not None and claim is None and limit > 2 * top[1] and len(values) < 7  # a limit far above each of them is for all together
                     or several)
                and re.search(r"\b(?:total|combined|together|all|sum|feeds?|circuit|PSUs?|phase|(?:two|three|four|five|six) rows|tenant)\b", f"{rest} {held[0][0].who}", re.I)
            )
            main = sum(values) if combined else top[1] if (polarity(asked) or "over") and side in ("over", "under") else mean
        if claim is not None and limit is None:
            if polarity(rest) and re.search(r"\bnever|\bno reading|\bnot (?:exceed|go)|\bbelow\b|\babove\b|\bover\b|\bunder\b", rest, re.I):
                over = main > claim
                return result(
                    kind,
                    main,
                    f"{'No' if over else 'Yes'}, {parts[0] if parts else f'the highest {word} is {amount(kind, main)}{at(top)}'}, "
                    f"{'above' if over else 'not above'} {amount(kind, claim)}.",
                    "not_supported" if over else "supported",
                    when,
                )
            shown = f"the highest {word} is {amount(kind, main)}{at(top)}" if main == top[1] else f"the combined {word} is {amount(kind, main)}"
            shown = parts[0] if parts else shown
            same = agree(claim, main)
            return result(
                kind,
                main,
                f"{'Yes' if same else 'No'}, {shown}, {'as stated' if same else f'not the stated {amount(kind, claim)}'}.",
                "supported" if same else "not_supported",
                when,
            )
        floor = re.search(r"at least|above the minimum|minimum", asked, re.I) and not parts
        over = main < limit if floor else main > limit
        meant = polarity(asked) or "under"
        yes = over == (meant == "over")
        out = [p for p in held if p[1] > limit]
        where = (
            parts[0]
            if parts
            else f"the highest {word} is {amount(kind, main)}{at(top)}"
            if main == top[1]
            else f"the combined {word} is {amount(kind, main)}"
        )
        head = f"{'Yes' if yes else 'No'}, {where}, {'over' if main > limit else 'exactly at' if main == limit else 'under'} the {amount(kind, limit)} limit."
        if len(out) > 1 and main == top[1]:
            head += f" {len(out)} of {len(held)} readings are over it."
        return result(kind, main, head, "over_limit" if over else "within_limit", when)
    if parts:
        head = "; ".join(parts) + "."
        return result(kind, main, head[0].upper() + head[1:], verdict, when)
    if len(held) == 1:
        r, v = held[0]
        return result(
            kind, v, f"The {word}{f' of {who or r.who}' if who or r.who else ''} is {amount(kind, v)}{f', read at {r.at}' if r.at else ''}.", at=r.at
        )
    listed = "; ".join(f"{label(r, several) or 'reading'}: {amount(kind, v)}" for r, v in held[:6])
    return result(
        kind,
        top[1] if not timed else held[-1][1],
        f"The {word} ranges from {amount(kind, low[1])} to {amount(kind, top[1])}, average {amount(kind, mean)} ({listed}).",
        sure=False,  # the question asks for something that no rule recognised
    )


def counter(rows, asked, who, timed):
    """Two or more readings of an energy counter: the energy between them and the average power."""
    held = [r for r in rows if r.values.get("energy") is not None]
    if len(held) < 2 or not timed or len({r.who for r in held}) > 1:
        total = sum(r.values["energy"] for r in held)
        return Result(f"The combined energy is {show(total)} kWh.") if len(held) > 1 else None
    values = [r.values["energy"] for r in held]
    if any(b < a for a, b in zip(values, values[1:], strict=False)):
        return Result(
            f"The energy adds up to {show(sum(values))} kWh over {len(values)} readings; the values do not rise, so they are not read as one counter.",
            sure=False,
        )
    used = values[-1] - values[0]
    hours = Decimal((telemetri.moment(held[-1].at) - telemetri.moment(held[0].at)).total_seconds()) / 3600
    mean = used / hours if hours else None
    how = f"{show(values[-1], 3)} − {show(values[0], 3)} = {show(used)} kWh over {show(hours)} h"
    if re.search(r"how much energy|kWh|energy (?:was|did|used)", asked, re.I):
        return Result(f"{who or 'It'} used {show(used)} kWh ({how}){f', an average of {show(mean)} kW' if mean else ''}.", power=mean)
    return Result(f"The average power of {who or 'the meter'} was {show(mean)} kW ({how}).", power=mean) if hours else None


def about_pue(whole, rows, rest, asked, who, stated=None):
    pue, total, it, unit = whole
    limit, claim = limit_for("pue", rows, rest, asked) if stated is None else (None, stated)
    how = f"{show(total)} {unit} / {show(it)} {unit}{' on average' if len(rows) > 1 else ''}"
    power = total if unit == "kW" else None
    head, verdict = f"The PUE{f' of {who}' if who else ''} is {show(pue)} ({how}).", "computed"
    if claim is not None and yes_no(rest):
        same = agree(claim, pue)
        head, verdict = (
            f"{'Yes' if same else 'No'}, the PUE is {show(pue)} ({how}), {'as stated' if same else f'not {claim}'}.",
            "supported" if same else "not_supported",
        )
    elif limit is not None and yes_no(rest):
        over = pue > limit
        head = f"{'Yes' if over == (polarity(asked) == 'over') else 'No'}, the PUE is {show(pue)} ({how}), {'over' if over else 'not over'} {limit}."
        verdict = "over_limit" if over else "within_limit"
    return Result(head, verdict, power, pue=pue)
