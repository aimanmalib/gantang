"""Second path of cases about several limits at once, downtime over some days, results written as changes, several sources, deadlines in hours, two currencies, a reported
delay, a reply held against a timeout, a vendor packet and winter figures. Same rule as ukur/laluan_kedua.py: nothing is imported from the services or their helpers."""
import re
from datetime import datetime
from fractions import Fraction


def limits(_, case):
    """[total, [count, bound, 1 for a lower limit]...] typed out; cross products instead of a division."""
    total, *rows = case["limits_of"]
    return {"compliant": all((Fraction(count) * 100 - Fraction(bound) * total) * (1 if least else -1) >= 0 for count, bound, least in rows)}


def down_over(_, case):
    minutes, days, target = (Fraction(str(part)) for part in case["down_over"])
    up = 100 - minutes * 100 / (days * 1440)
    return {"uptime_pct": round(float(up), 6), "compliant": up >= target}


def state_rows(_, case):
    """"a+- b++": a passed before and fails now; b passed both times."""
    rows = [(part[:-2], part[-2], part[-1]) for part in case["state_rows"].split()]
    broke = [name for name, was, now in rows if was + now == "+-"]
    return {"regression_found": bool(broke), "failing_tests": broke, "fixed_tests": [name for name, was, now in rows if was + now == "-+"],
            "tests_passing": sum(now == "+" for _, _, now in rows)}


def patchwork(_, case):
    """Copied words, found with a text search for every run of four words."""
    *sources, checked = [re.sub(r"[^a-z0-9 ]", "", text.lower().replace("-", " ")).split() for text in case["patchwork"]]
    joined, hit = [f" {' '.join(words)} " for words in sources], set()
    for at in range(len(checked) - 3):
        if any(f" {' '.join(checked[at:at + 4])} " in text for text in joined):
            hit |= {at, at + 1, at + 2, at + 3}
    return {"overlap_pct": round(len(hit) * 100 / len(checked), 1), "copied_words": len(hit), "checked_words": len(checked)}


def hours_between(_, case):
    limit, came, asked = case["hours_between"]
    used = (datetime.fromisoformat(asked) - datetime.fromisoformat(came)).total_seconds() / 3600
    return {"hours_used": used, "verdict": "allowed" if used <= limit else "not_allowed"}


def two_currencies(_, case):
    """[ordered, billed, what one unit of the invoice's currency is worth as a fraction]"""
    ordered, billed, worth = (Fraction(part) for part in case["two_currencies"])
    gap = round(billed * worth * 100) - ordered * 100
    return {"discrepancy": float(gap / 100), "reconciled": gap == 0}


def reported(_, case):
    return {"disrupted": case["reported"] == "trouble"}


def against_timeout(_, case):
    took, waits, code = case["against_timeout"]
    return {"up": took <= waits and code < 500, "latency_ms": round(took * 1000)}


def packet(_, case):
    """The two check digits worked out the long way, beside the names typed out."""
    held = case["packet"]
    names = len(set(held["names"])) == 1
    digits = [int(char) for char in held["german_vat"]]
    carry = 10
    for digit in digits[:-1]:
        carry = ((digit + carry) % 10 or 10) * 2 % 11
    vat = len(digits) == 9 and (carry + digits[-1]) % 10 == 1
    remainder = 0
    for char in held["iban"][4:] + held["iban"][:4]:
        value = int(char, 36)
        remainder = (remainder * (100 if value > 9 else 10) + value) % 97
    return {"verdict": "pass" if names and vat and remainder == 1 and held["clean"] else "fail"}


def winter(_, case):
    """[gust in mph, snow in inches, visibility in miles]; the limits of a blizzard are 35 mph and a quarter of a mile."""
    gust, snow, sight = (Fraction(part) for part in case["winter"])
    return {"snow_cm": round(float(snow * Fraction("2.54")), 1),
            "visibility_m": round(sight * Fraction("1609.344")), "blizzard_conditions": gust >= 35 and sight <= Fraction(1, 4)}


PATHS = {"limits_of": limits, "down_over": down_over, "state_rows": state_rows, "patchwork": patchwork, "hours_between": hours_between, "two_currencies": two_currencies,
         "reported": reported, "against_timeout": against_timeout, "packet": packet, "winter": winter}


def expected(_, recording, case):
    """(True, figures) for a case of this file, else (False, None)."""
    path = next((PATHS[key] for key in PATHS if key in case), None)
    return (True, path(recording, case)) if path else (False, None)
