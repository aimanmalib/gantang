"""Second path of cases about maintenance that needs notice, several receipts against one order, the parts of a stablecoin reserve, mail headers, a detour against the stock at
hand, headers on top of a Bitcoin block, a quotation told in words, the first and last delivery day and the check character of an Indian tax number.
Nothing is imported from the services or their helpers."""
from datetime import date, timedelta
from fractions import Fraction


def noticed(_, case):
    """{minutes, outage, upkeep: [[minutes, hours of notice]...], needed (hours), target}."""
    told = case["noticed"]
    down = told["outage"] + sum(minutes for minutes, notice in told["upkeep"] if notice < told["needed"])
    up = 1 - Fraction(down, told["minutes"])
    return {"uptime_pct": round(float(up * 100), 6), "compliant": up * 100 >= Fraction(told["target"])}


def receipts(_, case):
    """{price in cents, rows: [[billed count, billed cents, received count]...]}."""
    told = case["held_against"]
    billed = sum(cents for _, cents, _ in told["rows"])
    owed = sum(min(cents, min(count, came) * told["price"]) for count, cents, came in told["rows"])
    return {"invoice_total": billed / 100, "supported_amount": owed / 100, "discrepancy": (billed - owed) / 100, "reconciled": billed == owed}


def made_of(_, case):
    """{supply, bank, own, foreign} in whole units: the bank deposits must be three tenths of the supply and nothing may be in another currency."""
    told = case["made_of"]
    held = told["bank"] + told["own"] + told["foreign"]
    return {"reserve_ratio": round(held / told["supply"], 8), "fully_backed": held >= told["supply"],
            "rules_met": not told["foreign"] and 10 * told["bank"] >= 3 * told["supply"] and held >= told["supply"]}


def aligned(_, case):
    """{sender, spf (domain it passed for or null), dkim (same), strict}: relaxed alignment is the same registered name, here the last two labels."""
    told = case["aligned"]
    home = told["sender"].split(".")[-2:]
    fits = [name == told["sender"] if told["strict"] else name.split(".")[-2:] == home for name in (told["spf"], told["dkim"]) if name]
    return {"dmarc_pass": any(fits)}


def detour(_, case):
    due, extra, stock = case["detour"]
    return {"days_to_arrival": due + extra, "days_without_stock": max(0, due + extra - stock)}


def on_top(_, case):
    return {"confirmations": case["on_top"], "verdict": "final" if case["on_top"] > 5 else "not_final"}


def told_copy(_, case):
    """[words are the same, quotation marks, source named]."""
    same, marks, source = case["told_copy"]
    words = {(True, True, True): "proper_quotation", (True, True, False): "missing_citation", (True, False, True): "missing_quotation_marks",
             (False, False, True): "cited_paraphrase"}
    return {"verdict": words.get((same, marks, source), "plagiarism_likely")}


def both_days(_, case):
    """[day collected, first day counted from, fewest, most working days]."""
    shipped, start, low, high = case["both_days"]
    days = [day for day in (date.fromisoformat(start) + timedelta(n) for n in range(1, 60)) if day.isoweekday() < 6]
    return {"transit_days_min": low, "transit_days_max": high,
            "delivery_window": {"shipped": shipped, "counted_from": start, "earliest": days[low - 1].isoformat(), "latest": days[high - 1].isoformat()}}


def gst(_, case):
    """The sum of all fifteen characters, the last one counted once, leaves nothing when divided by 36."""
    total = 0
    for at, char in enumerate(case["gst"][:14]):
        product = int(char, 36) * (2 if at % 2 else 1)
        total += product // 36 + product % 36
    return {"verdict": "pass" if (total + int(case["gst"][14], 36)) % 36 == 0 else "fail"}


def signed_for(_, case):
    """[day counted from, fewest, most working days, signature needed]: the window, and the end of the sentence."""
    start, low, high, needed = case["signed_for"]
    days = [day for day in (date.fromisoformat(start) + timedelta(n) for n in range(1, 60)) if day.isoweekday() < 6]
    return {"delivery_window": {"shipped": start, "counted_from": start, "earliest": days[low - 1].isoformat(), "latest": days[high - 1].isoformat()},
            "signature_required": needed}


def by_weight(_, case):
    """{ordered, gross, tare, price in cents, billed, charges in cents}: only the goods without their packing are owed, and no more than was ordered."""
    told = case["by_weight"]
    asked, owed = told["billed"] * told["price"] + told["charges"], min(told["ordered"], told["gross"] - told["tare"]) * told["price"] + told["charges"]
    return {"invoice_total": asked / 100, "supported_amount": owed / 100, "discrepancy": (asked - owed) / 100, "reconciled": asked == owed}


def hours_down(_, case):
    """{hours, down: [...], target}."""
    told = case["hours_down"]
    up = 1 - Fraction(sum(told["down"]), told["hours"])
    return {"uptime_pct": round(float(up * 100), 6), "compliant": up * 100 >= Fraction(told["target"])}


def ring(_, case):
    """[[sender, receiver, amount]...]: with one amount for all, a ring is whole when everybody gives as often as he gets."""
    legs = case["ring"]
    whole = sorted(a for a, _, _ in legs) == sorted(b for _, b, _ in legs)
    return {"wash_volume_pct": 100 if whole else 0, "verdict": "wash_trading" if whole else "organic"}


def bits(_, case):
    good = case["random_bytes"] * 8 >= 128
    return {"verdict": "Secure" if good else "Needs changes", "vulnerability_count": 0 if good else 1}


def on_list(_, case):
    """[own serial, [revoked serials]]"""
    own, revoked = case["on_list"]
    return {"authentic": int(own.replace(":", ""), 16) not in [int(one.replace(":", ""), 16) for one in revoked]}


def goes_back(_, case):
    """{accepts: {state set: [states accepted]}, order}: a later state from which a step sets an earlier one again."""
    told = case["goes_back"]
    back = [to for to, held in told["accepts"].items() if any(told["order"].index(state) > told["order"].index(to) for state in held)]
    return {"rules": ["state_loop"] if back else []}


def set_against(_, case):
    reserve, supply = (Fraction(part) for part in case["set_against"])
    return {"reserve_ratio": round(float(reserve / supply), 8), "fully_backed": reserve >= supply}


def fixed_answer(_, case):
    """A rule of thumb with one answer for each kind of tag: [new code at every tap, signed]."""
    fresh, signed = case["copied_tag"]
    return {"verdict": "copy_fails" if fresh and signed else "copy_works"}


PATHS = {"noticed": noticed, "held_against": receipts, "made_of": made_of, "aligned": aligned, "detour": detour, "on_top": on_top, "told_copy": told_copy,
         "both_days": both_days, "gst": gst, "signed_for": signed_for, "by_weight": by_weight, "hours_down": hours_down, "ring": ring, "random_bytes": bits,
         "on_list": on_list, "goes_back": goes_back, "set_against": set_against, "copied_tag": fixed_answer}


def expected(_, recording, case):
    """(True, figures) for a case of this file, else (False, None)."""
    path = next((PATHS[key] for key in PATHS if key in case), None)
    return (True, path(recording, case)) if path else (False, None)
