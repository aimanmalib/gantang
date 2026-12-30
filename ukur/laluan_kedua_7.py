"""Second path of the promises, return terms, attestations and raw figures that stand in the question itself. Same rule as ukur/laluan_kedua.py: nothing is imported
from the services or their helpers. Every case carries the same facts as plain data, and these functions work on that data with fractions."""
from datetime import date, datetime
from fractions import Fraction


def near(value):
    return round(float(value), 6)


def counted(_, case):
    """[kept or None, missed, all, target in percent]."""
    kept, missed, every, target = case["kept_of"]
    share = Fraction(100 * (every - missed if kept is None else kept), every)
    return {"value": near(share), "compliant": share >= Fraction(target)}


def ranked(_, case):
    """The smallest sample that at least the asked share of all samples does not exceed."""
    share, samples, limit = case["samples"]
    found = next(one for one in sorted(samples) if Fraction(100 * sum(other <= one for other in samples), len(samples)) >= share)
    return {"value": float(found), "compliant": found < limit}


def bounded(_, case):
    """[measured, limit] for each quantity; the figure reported is the first one over its limit, else the first."""
    over = [Fraction(value) for value, limit in case["bounds"] if Fraction(value) >= Fraction(limit)]
    return {"value": near((over or [Fraction(case["bounds"][0][0])])[0]), "compliant": not over}


def between(_, case):
    first, last, minutes = case["stamps"]
    took = Fraction(int((datetime.fromisoformat(last) - datetime.fromisoformat(first)).total_seconds()), 60)
    return {"value": near(took), "compliant": took <= minutes}


def without_upkeep(_, case):
    down, upkeep, days, target = case["upkeep"]
    up = (1 - Fraction(down - upkeep, days * 1440)) * 100
    return {"uptime_pct": near(up), "compliant": up >= Fraction(target)}


def returned(_, case):
    """[days of the window that fits the goods, days since they came or two dates, whether the condition holds]."""
    days, used, fit = case["window_of"]
    used = used if isinstance(used, int) else (date.fromisoformat(used[1]) - date.fromisoformat(used[0])).days
    return {"return_window_days": days, "days_used": used, "verdict": "allowed" if fit and used <= days else "not_allowed"}


def covered(_, case):
    """Parts of the reserve less what is owed, over the parts of the supply times what one token stands for."""
    sheet = case["sheet"]
    held = sum(map(Fraction, sheet["reserve"])) - Fraction(sheet.get("owed", 0)) - Fraction(sheet.get("twice", 0))
    ratio = held / (sum(map(Fraction, sheet["supply"])) * Fraction(sheet.get("each", 1)))
    return {"reserve_ratio": round(float(ratio), 8), "promise_kept": ratio * 100 >= Fraction(sheet.get("promised", 100))}


def scaled(_, case):
    raw, places, field = case["scaled"]
    return {field: float(Fraction(sum(raw), 10**places))}


def stepped(_, case):
    """A rate in percent that moves by a share of itself, in basis points."""
    rate, step = case["step"]
    return {"supply_apy": round(float(Fraction(rate) * (100 + Fraction(step))), 2)}


PATHS = {"kept_of": counted, "samples": ranked, "bounds": bounded, "stamps": between, "upkeep": without_upkeep, "window_of": returned, "sheet": covered, "scaled": scaled,
         "step": stepped}


def expected(_, recording, case):
    """(True, figures) for a case of this file, else (False, None)."""
    path = next((PATHS[key] for key in PATHS if key in case), None)
    return (True, path(recording, case)) if path else (False, None)
