"""Rules for rows of telemetry that ask for more than one figure: load against each device's own rating, a rise, headroom of a sum, claimed against measured,
how long a limit was passed or the power was gone, which rows leave a range, two entries for one time, and the PUE of every reading.

Each rule answers only when the rows and the question hold everything it needs. teras/deret.py asks them before its general reading.
"""

import re
from decimal import Decimal

from teras import telemetri
from teras.tetapan import telemetry
from teras.ukuran import Result, num, polarity, quantities, show, yes_no

UNIT = {"power": "kW", "temp": "°C", "humidity": "%", "pue": "", "energy": "kWh"}
WORD = {"power": "power", "temp": "temperature", "humidity": "humidity", "pue": "PUE", "energy": "energy"}
CLAIMED, MEASURED = r"claim|report|stated|declared|advertised|operator", r"measur|actual|meter|audit|observed"


def amount(kind, value):
    return f"{show(value)}{'' if kind in ('pue', 'humidity') else ' '}{UNIT[kind]}"


def _held(rows, kind):
    return [r for r in rows if r.values.get(kind) is not None]


def _place(row):
    return " at ".join(part for part in (row.who, row.at) if part) or "a reading"


def _result(kind, value, head, verdict="computed", at=None):
    return Result(head, verdict, at=at or None, **({kind: value} if kind in ("power", "temp", "pue") else {}))


def _hours(a, b):
    first, last = telemetri.moment(a.at), telemetri.moment(b.at)
    return Decimal((last - first).total_seconds()) / 3600


def solve(rows, rest, asked, who, timed, pue_of):
    for rule in (
        conflicting,
        pue_at,
        by_name,
        mean_claimed,
        odd_one,
        all_between,
        against_rating,
        claimed_measured,
        out_of_ranges,
        too_long,
        outage,
        status_at,
        rise,
        room_left,
    ):
        if found := rule(rows, rest, asked, who, timed):
            return found
    return every_pue(rows, rest, asked, who, pue_of)


def conflicting(rows, rest, asked, who, timed):
    """One device has two different values for the same time."""
    for kind in ("power", "temp"):
        seen = {}
        for row in _held(rows, kind):
            if row.at:
                seen.setdefault((row.who, row.at), []).append(row.values[kind])
        twice = {key: values for key, values in seen.items() if len(set(values)) > 1}
        hour = re.search(r"\bat (\d{1,2})(?::(\d{2}))?\b", rest)
        for (_, at), values in twice.items():
            if at in rest or hour and re.match(rf"0?{hour[1]}:{hour[2] or '00'}", at) or not hour and len(seen) == 1:
                return Result(
                    f"No, this cannot be confirmed: there are {len(values)} entries for {at} that differ, {' and '.join(amount(kind, v) for v in values[:3])}, "
                    f"and nothing in the data says which is right.",
                    "undetermined",
                    at=at,
                    sure=False,
                )
    return None


def against_rating(rows, rest, asked, who, timed):
    """Each device against its own rating in the same row."""
    for kind in ("power", "temp"):
        held = [r for r in _held(rows, kind) if r.values.get(f"{kind}_limit")]
        if (
            len(held) < 2
            or len({r.values[f"{kind}_limit"] for r in held}) < 2
            and len(held) == len(rows)
            and not re.search(r"closest|nearest|percent|%|utili", asked, re.I)
        ):
            continue
        if not re.search(r"closest|nearest|percent|%|utili|headroom|room|spare|which|who|any|over|exceed", asked, re.I):
            continue
        share = sorted(((r.values[kind] / r.values[f"{kind}_limit"] * 100, r) for r in held), key=lambda pair: -pair[0])
        listed = ", ".join(f"{_place(r)} {show(s, 1)}%" for s, r in share[1:7])
        over = [r for s, r in share if s > 100]
        if re.search(r"\bover\b|above|exceed", asked, re.I) and not re.search(r"closest|nearest", asked, re.I):
            names = "; ".join(f"{_place(r)} ({amount(kind, r.values[kind])} of {amount(kind, r.values[f'{kind}_limit'])})" for r in over)
            return _result(
                kind,
                share[0][1].values[kind],
                f"{names} {'is' if len(over) == 1 else 'are'} over the limit."
                if over
                else f"None is over its limit; {_place(share[0][1])} is closest at {show(share[0][0], 1)}%.",
                "over_limit" if over else "within_limit",
            )
        most = re.search(r"most (?:headroom|room|spare)|least (?:loaded|used)|emptiest", asked, re.I)
        s, r = share[-1] if most else share[0]
        return _result(
            kind,
            r.values[kind],
            f"{_place(r)} is {'furthest from' if most else 'closest to'} its rating, at {show(s, 1)}% ({amount(kind, r.values[kind])} of "
            f"{amount(kind, r.values[f'{kind}_limit'])}){'' if most else f'; then {listed}'}.",
        )
    return None


def claimed_measured(rows, rest, asked, who, timed):
    """One row of claimed values and one of measured values, with or without a tolerance."""
    said = next((r for r in rows if re.search(CLAIMED, r.who, re.I)), None)
    seen = next((r for r in rows if re.search(MEASURED, r.who, re.I)), None)
    if not said or not seen or said is seen:
        return None
    allowed = next((q.value for q in quantities(rest) if q.kind == "percent"), None)
    parts, bad = [], []
    for kind in WORD:
        a, b = said.values.get(kind), seen.values.get(kind)
        if not a or b is None:
            continue
        gap = (b - a) / a * 100
        fine = abs(gap) <= (allowed if allowed is not None else Decimal(1))
        bad += [] if fine else [WORD[kind]]
        parts.append(
            f"{WORD[kind]} {'holds' if fine else 'does not hold'} ({amount(kind, b)} measured against {amount(kind, a)} claimed, {'+' if gap > 0 else ''}{show(gap, 1)}%)"
        )
    if not parts:
        return None
    lead = ("No, " if bad else "Yes, ") if yes_no(rest) else ""
    body = "; ".join(parts)
    return Result(
        f"{lead}{body if lead else body[0].upper() + body[1:]}{f', with {show(allowed)}% allowed' if allowed is not None else ''}.",
        "not_supported" if bad else "supported",
        power=seen.values.get("power"),
        temp=seen.values.get("temp"),
        pue=seen.values.get("pue"),
    )


RANGE = re.compile(r"(-?\d+(?:\.\d+)?)\s?(°?\s?C|°?\s?F|%|kW)?\s?(?:-|–|to|and)\s?(-?\d+(?:\.\d+)?)\s?(°?\s?C|°?\s?F|%|kW)(?!\w)")


def ranges(rest):
    out = {}
    for m in RANGE.finditer(rest):
        kind = "humidity" if m[4] == "%" else "power" if m[4] == "kW" else "temp"
        low, high = Decimal(m[1]), Decimal(m[3])
        if m[4].endswith("F"):
            low, high = (low - 32) * 5 / 9, (high - 32) * 5 / 9
        if low < high:
            out.setdefault(kind, (low, high))
    return out


def out_of_ranges(rows, rest, asked, who, timed):
    """Which rows leave the allowed ranges, over every metric that has one."""
    held = {kind: band for kind, band in ranges(rest).items() if _held(rows, kind)}
    if not held or len({r.who for r in rows if r.who}) < 2 or not re.search(r"\b(?:which|who|what|list|any|all|every)\b", asked, re.I):
        return None
    if len(held) < 2 and not re.search(r"\bout\b|outside|breach|violat|fail|exceed", asked, re.I):
        return None
    out = []
    for row in rows:
        wrong = [
            f"{WORD[kind]} {amount(kind, v)}, {'above' if v > high else 'below'} {show(low)}–{amount(kind, high)}"
            for kind, (low, high) in held.items()
            if (v := row.values.get(kind)) is not None and not low <= v <= high
        ]
        if wrong:
            out.append(f"{_place(row)} ({' and '.join(wrong)})")
    top = max((r.values["temp"] for r in _held(rows, "temp")), default=None)
    if not out:
        return Result(
            f"None: all {len(rows)} are inside {' and '.join(f'{show(a)}–{amount(k, b)}' for k, (a, b) in held.items())}.", "in_range", temp=top
        )
    return Result(f"{len(out)} of {len(rows)} {'is' if len(out) == 1 else 'are'} out of range: {'; '.join(out[:8])}.", "out_of_range", temp=top)


def pue_at(rows, rest, asked, who, timed):
    """The PUE at one time, also when one of its two figures is missing there."""
    m = re.search(rf"\b(?:at|for)\s+({telemetri.STAMP.pattern})", asked)
    row = next((r for r in rows if r.at and m and m[1] in r.at), None)
    if not row or not re.search(r"\bPUE\b", asked) or row.values.get("pue"):
        return None
    total, it = row.values.get("power_total"), row.values.get("power_it")
    if total and it:
        return Result(
            f"The PUE of {who or 'the site'} at {row.at} was {show(total / it)} ({show(total)} kW / {show(it)} kW).",
            power=total,
            pue=total / it,
            at=row.at,
        )
    gap = "the IT power" if not it else "the total power"
    known = [r for r in rows if r.values.get("power_total") and r.values.get("power_it")]
    near = f" It was {show(known[-1].values['power_total'] / known[-1].values['power_it'])} at {known[-1].at}." if known else ""
    return Result(
        f"The PUE of {who or 'the site'} at {row.at} cannot be determined: {gap} for that time is missing.{near}",
        "undetermined",
        power=total,
        at=row.at,
        sure=False,
    )


def by_name(rows, rest, asked, who, timed):
    """One meter per row ("IT load 1200", "Cooling 310"): the PUE from their names."""
    if (
        not re.search(r"\bPUE\b", rest, re.I)
        or len(rows) < 2
        or any(len([k for k in r.values if k.split("_")[0] in ("power", "energy")]) > 2 for r in rows)
    ):
        return None
    kind = next((k for k in ("power", "energy") if len(_held(rows, k)) == len(rows)), None)
    it = [r for r in rows if re.search(r"\bIT\b|\bservers?\b|\bcritical\b", r.who) and not re.search(r"\bnon", r.who, re.I)]
    if not kind or len(it) != 1 or timed or not it[0].values[kind]:
        return None
    total = next((r.values[kind] for r in rows if re.search(r"\btotal|\bfacility|\butility|\bincomer|\bmains", r.who, re.I)), None)
    whole, unit = total or sum(r.values[kind] for r in rows), UNIT[kind]
    pue = whole / it[0].values[kind]
    said = re.search(r"\bPUE\b[^.?\d]{0,20}(\d\.\d+)", rest, re.I)
    same = said and abs(num(said[1]) - pue) < Decimal("0.01")
    lead = f"{'Yes' if same else 'No'}, the" if said and yes_no(rest) else "The"
    return Result(
        f"{lead} PUE of {who or 'the site'} is {show(pue)} ({show(whole)} {unit}{'' if total else ' added up'} / {show(it[0].values[kind])} {unit} of IT)"
        f"{f', not {said[1]}' if said and not same else ''}.",
        power=whole if kind == "power" else None,
        pue=pue,
    )


def mean_claimed(rows, rest, asked, who, timed):
    """ "My colleague wrote down an average of 23.1": the mean of the rows against a bare figure."""
    m = re.search(r"\baverage\s+(?:temperature |power |load |draw )?(?:of|was|is|as|at|=)\s+(-?\d+(?:\.\d+)?)", rest, re.I)
    kinds = [k for k in ("temp", "power", "humidity", "pue") if len(_held(rows, k)) > 2]
    if not m or len(kinds) != 1 or not yes_no(rest) or polarity(asked):
        return None
    values = [r.values[kinds[0]] for r in _held(rows, kinds[0])]
    mean, said = sum(values) / len(values), num(m[1])
    same = abs(mean - said) <= max(Decimal("0.05"), abs(said) * Decimal("0.002"))
    return _result(
        kinds[0],
        mean,
        f"{'Yes' if same else 'No'}, the average of the {len(values)} readings is {amount(kinds[0], mean)}{'' if same else f', not {said}'}.",
        "supported" if same else "not_supported",
    )


def odd_one(rows, rest, asked, who, timed):
    """Several sensors at one place and moment, one of them far from the others."""
    kind = next((k for k in ("temp", "power", "humidity") if len(_held(rows, k)) > 2), None)
    if (
        not kind
        or timed
        or not re.search(r"\bbelieve|\btrust|\bwhich (?:one|sensor|reading|value|number)|\bfaulty|\bcorrect|\bright\b(?! now)|\breal", asked, re.I)
    ):
        return None
    held = sorted(_held(rows, kind), key=lambda r: r.values[kind])
    middle = held[len(held) // 2].values[kind]
    far = max(held, key=lambda r: abs(r.values[kind] - middle))
    near = [r.values[kind] for r in held if r is not far]
    gap = min(abs(far.values[kind] - v) for v in near)
    if gap < 3 * max(max(near) - min(near), Decimal("0.5")):
        return None
    return _result(
        kind,
        sum(near) / len(near),
        f"The readings conflict: {len(near)} agree at {show(min(near))}–{amount(kind, max(near))} (average {amount(kind, sum(near) / len(near))}) and "
        f"{far.who + ' at ' if far.who else ''}{amount(kind, far.values[kind])} is {amount(kind, gap)} away from them, so it is the likely faulty one. "
        "The data alone cannot prove "
        "it; check that sensor.",
        "undetermined",
    )


def all_between(rows, rest, asked, who, timed):
    """ "It must stay between 18 and 27": a range whose unit is that of the readings."""
    m = re.search(r"\bbetween\s+(-?\d+(?:\.\d+)?)\s+and\s+(-?\d+(?:\.\d+)?)(?!\s*(?:°|[CF]\b|%|kW|W\b|:|[ap]m|\d))", rest, re.I)
    kinds = [k for k in ("temp", "power", "humidity") if len(_held(rows, k)) > 1]
    if not m or len(kinds) != 1 or not yes_no(rest) or Decimal(m[1]) >= Decimal(m[2]):
        return None
    kind, low, high = kinds[0], Decimal(m[1]), Decimal(m[2])
    held = _held(rows, kind)
    out = [r for r in held if not low <= r.values[kind] <= high]
    good = not re.search(r"\b(?:breach|violat|out of|outside|problem|too)", asked, re.I)
    span, top = f"{show(low)}–{amount(kind, high)}", max(r.values[kind] for r in held)
    listed = "; ".join(f"{amount(kind, r.values[kind])} ({_place(r)})" for r in out[:6])
    body = (
        f"{len(out)} of {len(held)} readings {'is' if len(out) == 1 else 'are'} outside {span}: {listed}"
        if out
        else f"all {len(held)} readings are inside {span}"
    )
    return _result(kind, top, f"{'Yes' if bool(out) != good else 'No'}, {body}.", "out_of_range" if out else "in_range")


def _limit(kind, rest):
    held = [q for q in quantities(rest) if q.kind == ("percent" if kind == "humidity" else kind)]
    held = [q for q in held if re.search(telemetry()["limit"] + "|" + telemetry()["over"], q.before + q.after, re.I)] or held
    return held[0].value if held else None


def too_long(rows, rest, asked, who, timed):
    """The longest time in a row above a limit, against the time that is allowed."""
    allowed = [
        q
        for q in quantities(rest)
        if q.kind == "hours" and re.search(r"more than|longer than|exceed|at most|up to|maximum|limit|for over|for\s*$", q.before, re.I)
    ]
    kind = next((k for k in ("temp", "power", "humidity") if len(_held(rows, k)) > 2), None)
    if not timed or not allowed or not kind or (limit := _limit(kind, rest)) is None or len({r.who for r in rows}) > 1:
        return None
    best, run = [], []
    for row in _held(rows, kind):
        run = [*run, row] if row.values[kind] > limit else []
        best = max(best, run, key=len)
    span = _hours(best[0], best[-1]) * 60 if len(best) > 1 else Decimal(0)
    most, broken = allowed[0].value * 60, not re.search(r"\b(?:compl|within|met|meet|ok|kept|fine)", asked, re.I)
    over = span > most
    if not best:
        return _result(
            kind,
            max(r.values[kind] for r in _held(rows, kind)),
            f"{'No' if broken else 'Yes'}, no reading was above {amount(kind, limit)}.",
            "within_limit",
        )
    return _result(
        kind,
        max(r.values[kind] for r in best),
        f"{'Yes' if over == broken else 'No'}, {who or 'it'} read above {amount(kind, limit)} from {best[0].at} to {best[-1].at}, "
        f"at least {show(span)} minutes in a row, {'more than' if over else 'not more than'} the {show(most)} minutes allowed.",
        "over_limit" if over else "within_limit",
    )


def outage(rows, rest, asked, who, timed):
    """How long the power was gone."""
    held = _held(rows, "power")
    if not timed or not re.search(r"how long|duration|outage|downtime|without power", rest, re.I):
        return None
    gone = [i for i, r in enumerate(held) if r.values["power"] == 0]
    if not gone or gone != list(range(gone[0], gone[-1] + 1)) or not (0 < gone[0] and gone[-1] < len(held) - 1):
        return None
    least, most = _hours(held[gone[0]], held[gone[-1]]) * 60, _hours(held[gone[0] - 1], held[gone[-1] + 1]) * 60
    return Result(
        f"{who or 'It'} was without power for at least {show(least)} minutes (0 kW from {held[gone[0]].at} to {held[gone[-1]].at}) and less than {show(most)} minutes "
        f"(between the readings at {held[gone[0] - 1].at} and {held[gone[-1] + 1].at}).",
        power=Decimal(0),
    )


def status_at(rows, rest, asked, who, timed):
    """ "Back below 25 C by 11:30": the reading at that time against that limit, and when it first held."""
    m = re.search(r"\b(?:(below|under)|(above|over))\s+(\d+(?:\.\d+)?)[^.?;]{0,20}?\b(?:by|at)\s+(\d{1,2}:\d{2})", rest, re.I)
    kind = next((k for k in ("temp", "power") if len(_held(rows, k)) > 1), None)
    if not m or not timed or not kind or not yes_no(rest):
        return None
    held, limit = _held(rows, kind), num(m[3])
    row = next((r for r in held if r.at.zfill(5) == m[4].zfill(5)), None)
    if not row:
        return None

    def holds(r):
        return r.values[kind] < limit if m[1] else r.values[kind] > limit

    side, good = m[1] or m[2], holds(row)
    first = next((r for r in held[held.index(row) :] if holds(r)), None)
    later = f"; the first reading {side} {amount(kind, limit)} was {amount(kind, first.values[kind])} at {first.at}" if first and not good else ""
    return _result(
        kind,
        row.values[kind],
        f"{'Yes' if good else 'No'}, at {row.at} it was {amount(kind, row.values[kind])}, {'' if good else 'not '}{side} {amount(kind, limit)}{later}.",
        "supported" if good else "not_supported",
        row.at,
    )


def rise(rows, rest, asked, who, timed):
    """By how much a figure changed between the first and the last reading."""
    kind = next((k for k in ("power", "temp", "pue", "humidity") if len(_held(rows, k)) > 1), None)
    if (
        not kind
        or not timed
        or len({r.who for r in rows}) > 1
        or not re.search(
            r"\bhow much\b[^?]*\b(?:rise|rose|risen|increas\w*|gr[eo]w\w*|climb\w*|fall\w*|fell|drop\w*|decreas\w*|chang\w*|go(?:ne)? (?:up|down)|went (?:up|down))",
            asked,
            re.I,
        )
    ):
        return None
    held = _held(rows, kind)
    a, b = held[0], held[-1]
    gap = b.values[kind] - a.values[kind]
    share = f", {show(abs(gap) / a.values[kind] * 100, 1)}%" if a.values[kind] and kind == "power" else ""
    return _result(
        kind,
        b.values[kind],
        f"The {WORD[kind]} {'rose' if gap >= 0 else 'fell'} by {amount(kind, abs(gap))}{share}, from {amount(kind, a.values[kind])} at {a.at} to "
        f"{amount(kind, b.values[kind])} at {b.at}.",
        at=b.at,
    )


def room_left(rows, rest, asked, who, timed):
    """Several loads together against one budget."""
    held, limit = _held(rows, "power"), None
    if (
        len(held) < 2
        or timed
        or not re.search(r"headroom|\bleft\b|spare|remaining|\broom\b|how much more", asked, re.I)
        or (limit := _limit("power", rest)) is None
    ):
        return None
    whole = sum(r.values["power"] for r in held)
    return Result(
        f"{who or 'It'} has {show(limit - whole)} kW of headroom: the {len(held)} loads add up to {show(whole)} kW against {show(limit)} kW.",
        "over_limit" if whole > limit else "within_limit",
        whole,
    )


def every_pue(rows, rest, asked, who, pue_of):
    """A PUE limit that must hold at every reading."""
    m = re.search(r"\bPUE\b[^.?\d]{0,30}?(\d\.\d+)", rest, re.I)
    if (
        not m
        or not yes_no(rest)
        or not re.search(r"\b(?:every|each|any|never|always|all|at all times)\b", rest, re.I)
        or re.search(r"\baverage|\bmean\b|annual", rest, re.I)
    ):
        return None
    each = [(r, r.values.get("pue") or (whole[0] if (whole := pue_of([r])) else None)) for r in rows]
    each = [(r, v) for r, v in each if v]
    if len(each) < 2:
        return None
    limit, meant = num(m[1]), polarity(asked) or "under"
    over = [(r, v) for r, v in each if v > limit]
    worst = max(each, key=lambda pair: pair[1])
    listed = ", ".join(f"{show(v)} at {_place(r)}" for r, v in over[:6])
    tail = (
        f"{len(over)} of {len(each)} readings {'is' if len(over) == 1 else 'are'} above {limit}: {listed}"
        if over
        else f"all {len(each)} readings are at or under {limit}; the highest is {show(worst[1])} at {_place(worst[0])}"
    )
    return Result(f"{'Yes' if bool(over) == (meant == 'over') else 'No'}, {tail}.", "over_limit" if over else "within_limit", pue=worst[1])
