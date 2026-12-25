"""The electrical and cooling formulas: kVA x power factor, volts x amps, a breaker's limit, the current of a load, BTU/h and tons of cooling."""
import re
from decimal import Decimal

from teras.tetapan import telemetry
from teras.ukuran import PF, Result, agree, num, polarity, show, told, yes_no


def power_factor(text):
    m = PF.search(text)
    return num(m[1] or m[2]) if m else None


def rating_share(text, by):
    """The share of a rating that may be used ("loaded beyond 80 %"), as a fraction."""
    return next(
        (
            q.value / 100
            for q in by.get("percent", [])
            if q.value <= 100
            and re.search(
                r"limit|beyond|over|exceed|more than|up to|above|below|under|within|policy|rule|max|derat|only|keep|"
                r"of (?:its|the|breaker|rated|rating|nameplate|capacity)",
                q.before + q.after,
                re.I,
            )
        ),
        None,
    )


def against(result, value, limit, asked, name, unit, claimed, how=""):
    """Yes or no against one stated figure: a claim must agree, a limit must hold."""
    shape = f" ({how})" if how else ""
    if claimed or not polarity(asked):
        same = agree(limit, value)
        result.head = (
            f"{'Yes' if same else 'No'}, {name or 'the computed figure'} is {show(value)} {unit}{shape}, "
            f"{'which agrees with' if same else 'not'} the stated {show(limit)} {unit}."
        )
        result.verdict = "supported" if same else "not_supported"
        return result
    over = value > limit
    yes = over == (polarity(asked) == "over")
    side = "over" if over else "exactly at" if value == limit else "under"
    gap = f", {show(abs(value - limit))} {unit} {'above' if over else 'below'} it" if value != limit else ""
    result.head = f"{'Yes' if yes else 'No'}, {name or 'it'} is at {show(value)} {unit}{shape}, {side} the {show(limit)} {unit} limit{gap}."
    result.verdict = "over_limit" if over else "within_limit"
    return result


def apparent(text, asked, by, name):
    kva, pf, power = by.get("kva", []), power_factor(text), by.get("power", [])
    if len(kva) != 1:
        return None
    size = kva[0].value
    if pf and power:
        real, limit = power[0].value, size * pf
        share = real / limit * 100
        return Result(
            f"{name or 'It'} is at {show(share, 1)}% of its real-power capacity: {show(real)} kW of {show(limit)} kW ({show(size)} kVA × {pf}).",
            "over_limit" if share > 100 else "computed",
            real,
        )
    if pf:
        return Result(f"{name or 'It'} draws {show(size * pf)} kW ({show(size)} kVA × power factor {pf}).", power=size * pf)
    if power and re.search(r"power factor|\bpf\b", asked, re.I):
        return Result(
            f"The power factor of {name or 'it'} is {show(power[0].value / size)} ({show(power[0].value)} kW / {show(size)} kVA).", power=power[0].value
        )
    return None


def circuit(text, asked, by, name):
    volts, amps, pf = by.get("volts", []), by.get("amps", []), power_factor(text)
    rated = [q for q in amps if q.near(r"breaker|circuit|rated|rating|limit|max|fuse|feed|whip")]
    drawn = [q for q in amps if q not in rated] or (amps if not volts or len(amps) == 1 else [])
    if (
        len(amps) == 2
        and len(rated) == 1
        and len(drawn) == 1
        and (yes_no(text) or re.search(r"percent|%|utili|load", asked, re.I))
        and not re.search(r"\bkW|kilowatt|watts", asked)
    ):
        share, stated = drawn[0].value / rated[0].value * 100, next((q.value for q in by.get("percent", []) if q.value < 100), None)
        limit = rated[0].value * (stated or 100) / 100
        over = drawn[0].value > limit
        lead = f"{'Yes' if over == (polarity(asked) == 'over') else 'No'}, " if yes_no(text) and polarity(asked) else ""
        return Result(
            f"{lead}{name or 'the circuit'} carries {show(drawn[0].value)} A, {show(share, 1)}% of the {show(rated[0].value)} A rating"
            + (f"; {show(stated)}% of it is {show(limit)} A, so it is {'over' if over else 'inside'} that limit." if stated else "."),
            "over_limit" if over else "within_limit",
        )
    if len(volts) != 1 or not drawn or len({q.value for q in drawn}) != 1 and len(drawn) != 3:
        return None
    three = re.search(r"\b(?:three|3)[- ]?(?:phase|ph|φ)|3φ|\b3P\b", text, re.I)
    if len(drawn) == 3 and not three:
        return None
    neutral = three and re.search(r"line[- ]to[- ]neutral|phase[- ]to[- ]neutral|\bL-?N\b|to neutral|phase voltage", text, re.I)
    current = sum(q.value for q in drawn) / len(drawn)
    factor = Decimal(3) if neutral else Decimal(3).sqrt() if three else Decimal(1)
    power = volts[0].value * current * factor * (pf or 1) / 1000
    shape = f"{'3 × ' if neutral else '√3 × ' if three else ''}{show(volts[0].value)} V × {show(current)} A{f' × {pf}' if pf else ''}"
    notes = [] if pf else ["No power factor was given, so 1 was used; the real power is lower when it is below 1."]
    result = Result(f"{name or 'It'} draws {show(power)} kW ({shape} = {show(power * 1000, 0)} {'W' if pf else 'VA, taken as W'}).", power=power, notes=notes)
    stated = [q for q in by.get("power", [])]
    if stated and yes_no(text):
        return against(result, power, stated[0].value, asked, name, "kW", stated[0] in told(text, stated), shape)
    return result


def breaker_share(text, asked, by, name):
    """A breaker and a voltage give a limit in kW; the load is stated in kW."""
    volts, amps, power = by.get("volts", []), by.get("amps", []), by.get("power", [])
    if len(volts) != 1 or len(amps) != 1 or len(power) != 1 or not amps[0].near(r"breaker|circuit|fuse|rated|rating|limit|max|feed|whip"):
        return None
    three, share, pf = re.search(r"\b(?:three|3)[- ]?(?:phase|ph)", text, re.I), rating_share(text, by), power_factor(text) or 1
    limit = volts[0].value * amps[0].value * (share or 1) * pf * (Decimal(3).sqrt() if three else 1) / 1000
    how = f"limit {show(volts[0].value)} V × {show(amps[0].value)} A{' × √3' if three else ''}{f' × {show(share * 100)}%' if share else ''} = {show(limit)} kW"
    if not yes_no(text):
        return Result(
            f"{name or 'It'} may carry {show(limit)} kW ({how}); it draws {show(power[0].value)} kW, {show(limit - power[0].value)} kW of headroom.",
            power=power[0].value,
        )
    asked = asked if polarity(asked) else "within"
    result = against(Result("", power=power[0].value), power[0].value, limit, asked, name, "kW", False)
    result.head = f"{result.head[:-1]} ({how})."
    return result


def ammeter(text, asked, by, name):
    """The current a stated load draws."""
    volts, power, pf = by.get("volts", []), by.get("power", []), power_factor(text)
    if len(volts) != 1 or len(power) != 1 or by.get("amps") or not re.search(r"\bcurrent\b|\bamps?\b|ammeter|amperes", asked, re.I):
        return None
    three = re.search(r"\b(?:three|3)[- ]?(?:phase|ph)", text, re.I)
    neutral = three and re.search(r"to[- ]neutral|\bL-?N\b", text, re.I)
    factor = Decimal(3) if neutral else Decimal(3).sqrt() if three else Decimal(1)
    amps = power[0].value * 1000 / (volts[0].value * factor * (pf or 1))
    how = f"{show(power[0].value * 1000, 0)} W / ({'3 × ' if neutral else '√3 × ' if three else ''}{show(volts[0].value)} V{f' × {pf}' if pf else ''})"
    return Result(
        f"{name or 'It'} draws {show(amps, 1)} A{' per phase' if three else ''}: {how}.",
        power=power[0].value,
        notes=[] if pf else ["No power factor was given, so 1 was used."],
    )


def heat(text, asked, by, name):
    cfg = telemetry()["constants"]
    if by.get("btu"):
        q = by["btu"][0]
        power = q.value / Decimal(str(cfg["btu_per_kwh"]))
        other = by.get("power", [])
        if other and yes_no(text):
            return against(Result("", power=other[0].value), other[0].value, power, asked, name, "kW", not polarity(asked), "")
        return Result(f"{q.raw} is {show(power)} kW (1 kW = 3,412 BTU/h).", power=power)
    if by.get("power") and re.search(r"\bBTU", text, re.I):
        power = by["power"][0].value
        return Result(f"{show(power)} kW is {show(power * Decimal(str(cfg['btu_per_kwh'])), 0)} BTU/h (1 kW = 3,412 BTU/h).", power=power)
    if by.get("tons") and re.search(r"cool|chill|refrigerat|CRA[CH]|heat", text, re.I):
        q, other = by["tons"][0], by.get("power", [])
        power = q.value * Decimal(str(cfg["kw_per_ton"]))
        if other and yes_no(text):
            enough, load = power >= other[0].value, other[0].value
            return Result(
                f"{'Yes' if enough else 'No'}, {q.raw} is {show(power)} kW of cooling, {'enough for' if enough else 'less than'} the {show(load)} kW load.",
                "within_limit" if enough else "over_limit",
                load,
            )
        return Result(f"{q.raw} is {show(power)} kW of cooling (1 ton = 3.517 kW).", power=power)
    return None
