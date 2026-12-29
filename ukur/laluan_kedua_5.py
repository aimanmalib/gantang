"""Second path of coin-price, us-share and air-temp. Same rule as ukur/laluan_kedua.py: nothing is imported from the services or their helpers."""
import json
import re
from datetime import datetime
from fractions import Fraction


def market(recording, coin, part):
    """(time, price) of a coin in the recorded replies of the list whose address contains `part`, or None."""
    for key, held in recording["http"].items():
        if "coins.llama.fi" in key and part in key and held["status"] == 200:
            row = json.loads(held["body"], parse_float=Fraction)["coins"].get(f"coingecko:{coin}")
            if row:
                return row["timestamp"], Fraction(row["price"])
    return None


def round_of(recording, address):
    """(time, price) of the newest round in the raw reply of a feed. Every feed read here has 8 decimals."""
    for key, held in recording["http"].items():
        if address and address.lower() in key.lower() and "0xfeaf968c" in key and held["status"] == 200:
            raw = bytes.fromhex(re.search(r'"result":\s*"0x(\w+)"', held["body"])[1])
            return int.from_bytes(raw[96:128]), Fraction(int.from_bytes(raw[32:64]), 10**8)
    return None


def coin(recording, case):
    """The newer of the two readings; for a past moment the list's price for that moment."""
    name, address = case["coin"]
    if "on" in case:
        return {"price_usd": float(market(recording, name, f"/historical/{case['on']}/")[1])}
    price = max(found for found in (market(recording, name, "/current/"), round_of(recording, address)) if found)[1]
    figures = {"price_usd": float(price)}
    if "units" in case:
        figures["total_usd"] = float(Fraction(case["units"]) * price)
    if "dollars" in case:
        figures["amount"] = float(Fraction(case["dollars"]) / price)
    return figures


def near(key, at):
    found = [re.search(rf"\b{axis}[ =](-?[\d.]+)", key) for axis in ("latitude", "longitude")]
    return all(found) and all(abs(float(one[1]) - wanted) < 0.001 for one, wanted in zip(found, at, strict=True))


def warmth(recording, case):
    """The model's current value, the hour asked, or the mean of the 24 hours of a past day."""
    bodies = [json.loads(held["body"]) for key, held in recording["http"].items() if "open-meteo.com/v1/" in key and held["status"] == 200 and near(key, case["at"])]
    if "day" not in case:
        return {"temperature_c": next(body["current"]["temperature_2m"] for body in bodies if "current" in body)}
    table = next(body["hourly"] for body in bodies if "hourly" in body and body["hourly"]["time"][0].startswith(case["day"]))
    hours = {datetime.fromisoformat(time).hour: value for time, value in zip(table["time"], table["temperature_2m"], strict=True)}
    return {"temperature_c": hours[case["hour"]] if "hour" in case else round(sum(hours.values()) / 24, 1)}


def share(recording, case):
    """The newest round among the recorded feeds of the share, and the amount worked out from it."""
    price = max(found for found in (round_of(recording, address) for address in case["feeds"]) if found)[1]
    figures = {"price_usd": float(price)}
    if "units" in case:
        figures["total_usd"] = float(Fraction(case["units"]) * price)
    if "dollars" in case:
        figures["amount"] = float(Fraction(case["dollars"]) / price)
    return figures


PATHS = {"us-share": share, "coin-price": coin, "air-temp": warmth}
