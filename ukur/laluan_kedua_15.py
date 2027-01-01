"""Second path of cases about a flight held by a ground stop, a whole with its blocked parts, legs of a trip, a bill at a fixed rate, postings of which one is void,
a row of a rate table and a line that a diff removes. Nothing is imported from the services or their helpers."""
from fractions import Fraction
from math import floor, prod


def held_flight(_, case):
    """[departure, end of the stop] as hours and minutes."""
    leaves, ends = (int(part[:2]) * 60 + int(part[3:]) for part in case["held_flight"])
    return {"disrupted": ends > leaves, "delay_minutes": max(ends - leaves, 0)}


def whole_and_parts(_, case):
    """{whole, parts, below: restock under this number}"""
    told = case["whole_and_parts"]
    free = told["whole"] - sum(told["parts"])
    return {"quantity": free, "on_hand": told["whole"], "reorder_now": free < told["below"]}


def legs(_, case):
    """{late: shares in per cent, grades: [[name, from per cent]...] from low to high}"""
    told = case["legs"]
    chance = 1 - prod(1 - Fraction(str(share)) / 100 for share in told["late"])
    return {"delay_probability": round(float(chance), 6), "risk_level": [name for name, least in told["grades"] if chance * 100 >= least][-1]}


def fixed_rate(_, case):
    """[order, agreed rate, billed]: the order times the rate against the bill."""
    order, rate, billed = (Fraction(part) for part in case["fixed_rate"])
    return {"reconciled": order * rate == billed, "discrepancy": float(abs(billed - order * rate)), "supported_amount": float(order * rate)}


def active_postings(_, case):
    """{count, price, postings: [[amount, active]...]}"""
    told = case["active_postings"]
    gap = told["count"] * told["price"] - sum(amount for amount, active in told["postings"] if active)
    return {"reconciled": gap == 0, "discrepancy": abs(gap)}


def rate_row(_, case):
    """{base, reward} in per cent, rounded half up to hundredths of a per cent."""
    base, reward = (floor(Fraction(case["rate_row"][name]) * 100 + Fraction(1, 2)) for name in ("base", "reward"))
    return {"supply_apy": base, "reward_bps": reward, "gap_bps": base - reward}


def removed_line(_, case):
    """{stands, removes}: a patch fits only when both are the same line."""
    fits = case["removed_line"]["stands"] == case["removed_line"]["removes"]
    return {"passed": fits, "conclusion": "success" if fits else "failure"}


PATHS = {"held_flight": held_flight, "whole_and_parts": whole_and_parts, "legs": legs, "fixed_rate": fixed_rate, "active_postings": active_postings, "rate_row": rate_row,
         "removed_line": removed_line}
