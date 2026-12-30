"""Second path of cases that are told whole in the question: stock groups that share units, flights with their own times, deadlines on two clocks, shared keys, prices per
thousand. Same rule as ukur/laluan_kedua.py: nothing is imported from the services or their helpers. Units are laid out one by one as sets, times are real dates."""
import base64
import hashlib
import json
from datetime import datetime, timedelta
from fractions import Fraction


def shared_units(_, case):
    """Every unit gets a number; the two groups are sets that overlap at their ends."""
    whole, one, other, both, promised = case["overlap"]
    blocked = set(range(one)) | set(range(one - both, one - both + other))
    return {"quantity": len(set(range(whole)) - blocked) - promised, "blocked": len(blocked)}


def after_inspection(_, case):
    opening, moves, good = case["inspected"]
    return {"quantity": opening + sum(moves) + good}


def open_postings(_, case):
    system, counted, waiting, scrap = case["postings"]
    left = counted - (system + waiting)
    return {"variance": counted - system, "unexplained": 0 if left == -scrap else left}


def turned_round(_, case):
    """[lands, minutes late, minutes needed, leaves] with full dates."""
    lands, late, need, leaves = case["turnaround"]
    ready = datetime.fromisoformat(lands) + timedelta(minutes=late + need)
    behind = max(ready - datetime.fromisoformat(leaves), timedelta())
    return {"delay_minutes": int(behind.total_seconds() // 60), "disrupted": bool(behind), "ready_at": f"{ready:%H:%M}"}


def newest(_, case):
    """The planned time and [sent, new time, gate] of each update."""
    planned, rows = case["updates"]
    last = max(rows)
    moved = datetime.strptime(last[1], "%H:%M") - datetime.strptime(planned, "%H:%M")
    return {"delay_minutes": int(moved.total_seconds() // 60), "gate": last[2]}


def in_force(_, case):
    begins, ends, asked = case["stop_from_to_asked"]
    return {"disrupted": begins <= asked < ends}


def in_time(_, case):
    """[cancelled, departed, hours the rule asks for, whether that hour itself is too late]; both times carry their own offset."""
    gone, left, need, strict = case["deadline"]
    apart = Fraction(int((datetime.fromisoformat(left) - datetime.fromisoformat(gone)).total_seconds()), 3600)
    return {"hours_before_departure": round(float(apart), 2), "refundable": apart > need or apart == need and not strict}


def tagged(_, case):
    """HMAC written out from its definition (RFC 2104) for the hash functions with blocks of 64 bytes."""
    key, text, tag = bytes.fromhex(case["mac"][0]).ljust(64, b"\0"), case["mac"][1].encode(), case["mac"][2]
    inner = hashlib.sha256(bytes(b ^ 0x36 for b in key) + text).digest()
    return {"authentic": hashlib.sha256(bytes(b ^ 0x5C for b in key) + inner).hexdigest() == tag}


def relabelled(_, case):
    kind, text, digest = case["really"]
    return {"authentic": hashlib.new(kind, text.encode()).hexdigest() == digest}


def per_thousand(_, case):
    price, size, raw, bad, billed = case["per_size"]
    gap = Fraction(billed) - Fraction(price) * (raw - bad) / size
    return {"discrepancy": round(abs(float(gap)), 2), "reconciled": not gap}


def typed(_, case):
    invoice, entered = map(Fraction, case["typed"])
    return {"discrepancy": round(float(abs(invoice - entered)), 2), "reconciled": invoice == entered}


def fees(recording, case):
    """The base fee of the first block, from the recorded fee history that begins there."""
    for key, held in recording["http"].items():
        if "eth_feeHistory" in key and hex(case["blocks_asked"][0]) in key and held["status"] == 200:
            body = held["body"] if held["body"].lstrip().startswith("{") else base64.b64decode(held["body"]).decode()
            return {"gas_price_gwei": round(int(json.loads(body)["result"]["baseFeePerGas"][0], 16) / 1e9, 9)}
    return None


PATHS = {"overlap": shared_units, "inspected": after_inspection, "postings": open_postings, "turnaround": turned_round, "updates": newest, "stop_from_to_asked": in_force,
         "deadline": in_time, "mac": tagged, "really": relabelled, "per_size": per_thousand, "typed": typed, "blocks_asked": fees}


def expected(_, recording, case):
    """(True, figures) for a case of this file, else (False, None)."""
    path = next((PATHS[key] for key in PATHS if key in case), None)
    return (True, path(recording, case)) if path else (False, None)
