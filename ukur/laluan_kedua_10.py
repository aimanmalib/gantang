"""Second path of cases about trades in a pool, value locked over some days, forecast tables, orders without a stated total, one check on its own and orders by a product.
Same rule as ukur/laluan_kedua.py: nothing is imported from the services or their helpers."""
import base64
import json
from datetime import UTC, datetime, timedelta
from fractions import Fraction


def raw(held):
    return held["body"] if held["body"].lstrip()[:1] in ("{", "[") else base64.b64decode(held["body"]).decode()


def called(recording, chain, to, data):
    """The words an eth_call gave, by the contract and the data typed here."""
    for key, held in recording["http"].items():
        if "eth_call" in key and to.lower() in key.lower() and data.lower() in key.lower() and held["status"] == 200:
            body = json.loads(raw(held)).get("result") or "0x"
            return [int(body[at:at + 64], 16) for at in range(2, len(body), 64)]
    raise AssertionError(f"no reading of {to} on {chain}")


def constant_product(recording, case):
    """x * y = k with fractions: the fee of 0.3 % is taken from what goes in."""
    swap = case["swap_v2"]
    into, out = (Fraction(called(recording, "ethereum", token, "0x70a08231" + swap["pair"].lower()[2:].rjust(64, "0"))[0]) for token in (swap["into"], swap["out"]))
    put = Fraction(swap["units"]) * Fraction(997, 1000)
    got = out - into * out / (into + put)
    return {"trade_out": round(float(got / 10**swap["out_decimals"]), 2), "trade_off_pct": round(float((1 - got / (Fraction(swap["units"]) * out / into)) * 100), 2)}


def quoter(recording, case):
    """The first word of the quoter's own reply to the one quote of the recording."""
    for key, held in recording["http"].items():
        if case["quoter"]["selector"] in key and held["status"] == 200 and case["quoter"]["block"] in key:
            paid = Fraction(int(json.loads(raw(held))["result"][2:66], 16), 10**case["quoter"]["decimals"])
            return {"trade_in": round(float(paid), 2)}
    raise AssertionError("no quote was recorded")


def over_days(recording, case):
    day, back = datetime.fromisoformat(case["moved"]["day"]).replace(tzinfo=UTC), case["moved"]["days"]
    rows = json.loads(raw(next(held for key, held in recording["http"].items() if key.endswith(case["moved"]["source"]))))
    figures = {row["date"]: Fraction(str(row.get("tvl", row.get("totalLiquidityUSD")))) for row in (rows["tvl"] if isinstance(rows, dict) else rows)}
    now, before = (figures[int((day - timedelta(days=ago)).timestamp())] for ago in (0, back))
    return {"tvl_usd": round(float(now), 2), "change_pct": round(float((now - before) / before * 100), 2)}


def table(_, case):
    """The columns typed out: low, high, sum of the rain, strongest gust."""
    heat, rain, gust = case["columns"]
    return {"temp_max_c": max(heat), "temp_min_c": min(heat), "precipitation": round(float(sum(Fraction(str(mm)) for mm in rain)), 2), "gust_max": max(gust)}


def blown(recording, case):
    body = json.loads(raw(next(held for key, held in recording["http"].items() if "wind_gusts_10m" in key and case["windy"] in key)))["hourly"]
    return {"wind_kmh": round(max(body["wind_speed_10m"])), "gust_kmh": round(max(body["wind_gusts_10m"]))}


def order_total(_, case):
    lines, extras = case["lines_of_order"]
    return {"amount": float(sum(Fraction(str(count)) * Fraction(price) for count, price in lines) + sum(map(Fraction, extras)))}


def one_check(_, case):
    return {"passed": case["one_check"] == "success", "conclusion": case["one_check"]}


def by_product(_, case):
    rows = sorted(case["figures_given"], key=lambda row: -Fraction(row[1]) * Fraction(row[2]))
    return {"order": [row[0] for row in rows], "cvss_base_score": float(rows[0][1])}


def may_go_out(_, case):
    """[state, state asked for], the total and the sum approved, typed out."""
    rules = case["release"]
    return {"verified": rules["state"][0] == rules["state"][1] and Fraction(rules["total"]) <= Fraction(rules["approved"]), "amount": float(rules["total"])}


PATHS = {"release": may_go_out, "swap_v2": constant_product, "quoter": quoter, "moved": over_days,
         "columns": table, "windy": blown, "lines_of_order": order_total, "one_check": one_check,
         "figures_given": by_product}


def expected(_, recording, case):
    """(True, figures) for a case of this file, else (False, None)."""
    path = next((PATHS[key] for key in PATHS if key in case), None)
    return (True, path(recording, case)) if path else (False, None)
