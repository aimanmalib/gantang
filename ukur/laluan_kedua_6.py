"""Second path of the cases whose rule, schedule or lines stand in the question itself. Same rule as ukur/laluan_kedua.py: nothing is imported from the services
or their helpers. Every case carries the same facts as plain data, and these functions work on that data with fractions."""
import json
import re
from datetime import date
from fractions import Fraction


def euro(value):
    """Half a cent goes up."""
    return Fraction(int(value * 100 + Fraction(1, 2)), 100)


def billed(_, case):
    """Lines and tax against what the ledger or the supplier says; one cent is rounding."""
    goods = sum(Fraction(n) * Fraction(price) for n, price in case["lines"])
    gap = abs(euro(goods * (1 + Fraction(case.get("tax", 0), 100))) - Fraction(case["against"]))
    return {"discrepancy": float(gap if gap > Fraction(1, 100) else 0), "reconciled": gap <= Fraction(1, 100)}


def ordered(_, case):
    """[billed, billed price, ordered, order price, received] for each order: what was billed beyond the smallest count and the smaller price."""
    over = sum(Fraction(n) * Fraction(p) - min(Fraction(n), Fraction(o), Fraction(r)) * min(Fraction(p), Fraction(q)) for n, p, o, q, r in case["orders"])
    return {"discrepancy": float(over), "reconciled": over == 0}


def scheduled(_, case):
    """The first step, from the longest notice down, that the days reach: [days, fee] or [days, share refunded in percent]."""
    first, last = (date.fromisoformat(day) for day in case["days"])
    step = next(amount for days, amount in sorted(case["steps"], reverse=True) if (last - first).days >= days)
    old, new = [Fraction(fare) for fare in case["fares"]] if len(case["fares"]) == 2 else (Fraction(case["fares"][0]), None)
    if new is None:
        return {"refund_amount": float(old * step / 100), "refundable": step > 0}
    return {"change_fee": step, "change_cost": float(step + max(new - old, 0))}


def share_of(value):
    return {"wash_volume_pct": float(round(value, 6)), "verdict": "wash_trading" if value >= 50 else "likely_wash_trading" if value >= 20 else "organic"}


def told_share(_, case):
    part, whole = case["part"]
    return share_of(Fraction(part) * 100 / Fraction(whole))


def among(_, case):
    """What the wallets that belong together moved among themselves, of all that was moved."""
    inside = sum(amount for one, other, amount in case["moves"] if {one, other} <= set(case["together"]))
    return share_of(Fraction(inside * 100, sum(amount for _, _, amount in case["moves"])))


def raw(recording, end):
    return next(json.loads(held["body"]) for key, held in recording["http"].items() if key.endswith(end) and held["status"] == 200)


def counted(recording, case):
    """The advisories in the raw reply, one for each CVE, and the step of the question's rule that holds the number."""
    name, version, ecosystem = case["counted"]
    rows = raw(recording, json.dumps({"package": {"ecosystem": ecosystem, "name": name}, "version": version}, sort_keys=True)).get("vulns", [])
    number = len({min([one for one in [row["id"], *row.get("aliases", [])] if one.startswith("CVE")] or [row["id"]]) for row in rows if not row.get("withdrawn")})
    return {"vulnerability_count": number, "verdict": next(word for least, word in sorted(case["rule"], reverse=True) if number >= least)}


def one_advisory(recording, case):
    """The version against the "fixed" event of the advisory's own record."""
    ident, name, version = case["advisory"]
    text = json.dumps(raw(recording, f"/vulns/{ident}"))
    assert f'"{name}"' in text
    fixed = [tuple(map(int, found.split("."))) for found in re.findall(r'"fixed": "([\d.]+)"', text)]
    return {"verdict": "Not affected" if tuple(map(int, version.split("."))) >= max(fixed) else "Insecure"}


SERVICES = ("invoice-match", "fare-rules", "wash-trading", "dependency-cve")
PATHS = {"lines": billed, "orders": ordered, "steps": scheduled, "part": told_share, "moves": among, "counted": counted, "advisory": one_advisory,
         "flaws": lambda _, case: {"vulnerability_count": case["flaws"], "verdict": "Insecure"}}


def expected(service, recording, case):
    """(True, figures) for a case of this file, else (False, None)."""
    path = next((PATHS[key] for key in PATHS if key in case and service in SERVICES), None)
    return (True, path(recording, case)) if path else (False, None)
