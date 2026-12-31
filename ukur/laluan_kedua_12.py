"""Second path of cases about a stated reserve, a fare that comes back as credit, a hashprice worked out from stated figures, tokens sent to a dead address, an invoice written
as "qty 2 x $4,600.00", a count with units in quarantine, several days named together and the parts of a CAISO price.
Nothing is imported from the services or their helpers."""
import base64
import csv
import io
import json
import zipfile
from datetime import date, timedelta
from fractions import Fraction


def backing(_, case):
    """[locked, issued]; the share is held against one without dividing."""
    locked, issued = (Fraction(part) for part in case["backing"])
    return {"reserve_ratio": round(float(locked / issued), 8), "fully_backed": locked >= issued}


def credit_of(_, case):
    fare, fee = case["credit_of"]
    return {"credit_amount": float(fare - fee if fare > fee else 0), "refundable": False}


def miner_income(_, case):
    """[difficulty in T, the parts of the reward in BTC, dollars per BTC]: a share of the blocks times the reward, for 10^15 hashes a second over 86,400 seconds."""
    difficulty, parts, price = case["miner_income"]
    blocks = Fraction(10**15 * 86400) / (Fraction(difficulty) * 10**12 * 2**32)
    coins = blocks * sum(Fraction(part) for part in parts)
    return {"hashprice_sats_per_ph_day": round(float(coins * 10**8), 6), "hashprice_usd_per_ph_day": round(float(coins * Fraction(price)), 6)}


def left_over(_, case):
    total, dead = case["left_over"]
    return {"total_supply": total, "at_burn_addresses": dead}


def billed(_, case):
    """[[count, price]...], tax in per cent, ledger; everything in cents."""
    rows, rate, ledger = case["billed"]
    net = sum(count * round(Fraction(price) * 100) for count, price in rows)
    tax = round(net * Fraction(rate) / 100)
    gap = round(Fraction(ledger) * 100) - net - tax
    return {"invoice_total": (net + tax) / 100, "tax": tax / 100, "discrepancy": abs(gap) / 100, "reconciled": gap == 0}


def on_the_floor(_, case):
    return {"quantity": sum(case["on_the_floor"])}


def deviates(_, case):
    return {"authentic": not case["deviates"]}


def days_named(recording, case):
    """The hours of the days named, picked by their date in the recorded reply; `days_named` = the dates."""
    wanted = case["days_named"]
    body = next(json.loads(held["body"])["hourly"] for key, held in recording["http"].items()
                if f"start_date {wanted[0]}" in key and f"end_date {wanted[-1]}" in key and "temperature_2m" in key)
    rows = [(heat, wet) for stamp, heat, wet in zip(body["time"], body["temperature_2m"], body["precipitation"], strict=True) if stamp[:10] in wanted]
    assert len(rows) == 24 * len(wanted)
    return {"temp_max_c": max(heat for heat, _ in rows), "temp_min_c": min(heat for heat, _ in rows), "precipitation_mm": round(sum(wet for _, wet in rows), 1)}


def lmp_parts(recording, case):
    """The four rows of one interval in the recorded OASIS table, and the check that the parts add up to the price."""
    node, begins = case["lmp_parts"]
    day = date.fromisoformat(begins[:10])
    for key, held in recording["http"].items():
        if f"node {node}" in key and any(f"startdatetime {some:%Y%m%d}" in key for some in (day, day - timedelta(days=1))):
            with zipfile.ZipFile(io.BytesIO(base64.b64decode(held["b64"]))) as packed:
                rows = list(csv.DictReader(io.StringIO(packed.read(packed.namelist()[0]).decode())))
            found = {row["LMP_TYPE"]: Fraction(row["MW"]) for row in rows if row["INTERVALSTARTTIME_GMT"].startswith(begins)}
            if found:
                assert abs(found["MCE"] + found["MCC"] + found["MCL"] + found["MGHG"] - found["LMP"]) < Fraction(1, 100)
                return {"lmp_usd_per_mwh": round(float(found["LMP"]), 4),
                        "components": {"energy": float(found["MCE"]), "congestion": float(found["MCC"]), "loss": float(found["MCL"])}}
    return None


PATHS = {"backing": backing, "credit_of": credit_of, "miner_income": miner_income, "left_over": left_over, "billed": billed, "on_the_floor": on_the_floor,
         "deviates": deviates, "days_named": days_named, "lmp_parts": lmp_parts}


def expected(_, recording, case):
    """(True, figures) for a case of this file, else (False, None)."""
    path = next((PATHS[key] for key in PATHS if key in case), None)
    return (True, path(recording, case)) if path else (False, None)
