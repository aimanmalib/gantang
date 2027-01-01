"""Second path of cases about code that is tried on its tests, an amount booked and paid at two rates, fixed compensation for a flight, a tariff excerpt, trading ratios,
a Tether allowance, a DMARC record in a snapshot and packs with some of them reserved. Nothing is imported from the services or their helpers."""
from fractions import Fraction

from ukur import laluan_kedua_15, laluan_kedua_16


def code_run(_, case):
    """{old, new: source of f with its line breaks, tests: [[name, call, value as written]]}: the code of this file's own cases is run by Python itself."""
    told, held = case["code_run"], {}
    for side in ("old", "new"):
        space = {}
        exec(told[side], space)  # noqa: S102 - our own text, only in the tests
        held[side] = [eval(call, space) == eval(value) for _, call, value in told["tests"]]  # noqa: S307
    broke = [name for (name, _, _), was, now in zip(told["tests"], held["old"], held["new"], strict=True) if was and not now]
    return {"regression_found": bool(broke), "failing_tests": broke, "failures_after": held["new"].count(False)}


def two_rates(_, case):
    """[foreign amount, home currency for one unit when booked, when paid]"""
    total, booked, paid = (Fraction(part) for part in case["two_rates"])
    return {"fx_loss": round(float(round(total * paid, 2) - round(total * booked, 2)), 2)}


def flight_claim(_, case):
    """{notice: days or None, late: hours or None, outside: whether the airline could not help it}."""
    told = case["flight_claim"]
    falls = told["outside"] or (told["notice"] is not None and told["notice"] >= 14) or (told["late"] is not None and told["late"] < 3)
    return {"compensation_owed": not falls}


def excerpt(_, case):
    """[back before departure, fee for a change or None, fee for a cancellation or None]"""
    back, change, cancel = case["excerpt"]
    return {"refundable": back, "change_fee": change, "cancellation_fee": cancel}


def ratios(_, case):
    share = Fraction(case["ratios"]) * 100
    return {"wash_volume_pct": float(share), "verdict": "wash_trading" if share >= 50 else "organic" if share < 20 else "likely_wash_trading"}


def second_approval(_, case):
    held, wanted = case["second_approval"]
    return {"verdict": "reverts" if held and wanted else "passes", "risk_level": "LOW"}


def snapshot(_, case):
    tags = dict(part.strip().split("=", 1) for part in case["snapshot"].split(";") if part.strip())
    return {"dmarc": {"policy": tags["p"], "subdomain_policy": tags.get("sp"), "adkim": "strict" if tags.get("adkim") == "s" else "relaxed",
                      "aspf": "strict" if tags.get("aspf") == "s" else "relaxed", "pct": tags.get("pct", "100")}}


def packed(_, case):
    """{full: [counts to multiply], loose, held: packs reserved}: the last count is the size of a pack."""
    told, whole = case["packed"], 1
    for count in told["full"]:
        whole *= count
    return {"quantity": whole + told["loose"], "available": whole + told["loose"] - told["held"] * told["full"][-1]}


PATHS = {"code_run": code_run, "two_rates": two_rates, "flight_claim": flight_claim, "excerpt": excerpt, "ratios": ratios, "second_approval": second_approval,
         "snapshot": snapshot, "packed": packed}
PATHS |= laluan_kedua_15.PATHS | laluan_kedua_16.PATHS


def expected(_, recording, case):
    """(True, figures) for a case of this file, else (False, None)."""
    path = next((PATHS[key] for key in PATHS if key in case), None)
    return (True, path(recording, case)) if path else (False, None)
