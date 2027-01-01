"""Second path of the reserves. Same rule as ukur/laluan_kedua.py: nothing is imported from the services or their helpers.

The recorded replies are read here with separate code; `cast` and `dig` ran when the cases were recorded and asked other publishers than the services do.
"""
import json
import math
import re
from datetime import UTC, datetime, timedelta
from fractions import Fraction


def replies(recording, part):
    return [(key, json.loads(held["body"])) for key, held in recording["http"].items() if part in key and held["status"] in (200, 404)]


def apart_km(a, b):
    """Great-circle distance by the cosine law."""
    lat1, lat2, turn = math.radians(a[0]), math.radians(b[0]), math.radians(a[1] - b[1])
    return 6371 * math.acos(min(1, math.sin(lat1) * math.sin(lat2) + math.cos(lat1) * math.cos(lat2) * math.cos(turn)))


# --- storm-alert ---
GUSTS = {0: 0, 39: 10, 62: 35, 89: 60, 118: 85, 154: 100}      # km/h -> score in hundredths
RAIN = {0: 0, 10: 10, 30: 35, 60: 60, 100: 80, 200: 100}       # mm in 24 hours


def curve(points, value):
    above = min((x for x in points if x >= value), default=None)
    if above is None:
        return max(points.values())
    below = max((x for x in points if x < value), default=above)
    share = 1 if above == below else Fraction(value - below) / (above - below)
    return points[below] + share * (points[above] - points[below])


STORMY = "storm|hurricane|tornado|typhoon|wind|gale|flood|blizzard|squall|small craft|marine warning|hazardous seas"
LEAST = {"tornado warning": 85, "hurricane warning": 85, "warning": 60, "watch": 35, "advisory": 35}   # first match counts


def grade(points):
    level = "LOW" if points < 30 else "MODERATE" if points < 60 else "HIGH" if points < 80 else "SEVERE"
    return {"risk_score": round(float(points) / 100, 2), "risk_level": level}


def past_events(recording, near, start, end):
    """Names of the storm warnings that overlap a past window, from the archive's reply for the point."""
    names = set()
    for key, body in replies(recording, "vtec_events_bypoint"):
        lat, lon = (float(re.search(rf"\b{axis} (-?[\d.]+)", key)[1]) for axis in ("lat", "lon"))
        if apart_km((lat, lon), near) < 25:
            for row in body["events"]:
                begins, ends = (datetime.fromisoformat(row[at]).replace(tzinfo=None) for at in ("issue", "expire"))
                if begins < ends and begins < end and ends > start and re.search(STORMY, row["name"], re.I):
                    names.add(row["name"])
    return names


def storm(recording, case):
    if "given" in case:
        gust, rain = Fraction(case["given"]["gust"]), Fraction(case["given"]["rain"])
        return {"peak_gust_kmh": round(float(gust), 1), "precipitation_mm": round(float(rain), 1)} | grade(max(curve(GUSTS, gust), curve(RAIN, rain)))
    hours, past = case.get("ahead", 24), case.get("date")
    bodies = [body for key, body in replies(recording, "open-meteo.com/v1/") if "hourly" in body and apart_km((body["latitude"], body["longitude"]), case["near"]) < 25]
    if past:
        start = datetime.fromisoformat(past)
        body = next(body for body in bodies if body["hourly"]["time"][0] <= start.strftime("%Y-%m-%dT%H:%M") < body["hourly"]["time"][-1])
    else:
        body = bodies[0]
        start = datetime.fromisoformat(recording["recorded_at"]).astimezone(UTC).replace(tzinfo=None) + timedelta(seconds=body["utc_offset_seconds"])
        start = start.replace(minute=0, second=0, microsecond=0)
    if "day" in case:
        start = start.replace(hour=0) + timedelta(days=case["day"])
    table = body["hourly"]
    rows = [row for row in zip(table["time"], table["wind_gusts_10m"], table["precipitation"], table["weather_code"], strict=True)
            if start < datetime.fromisoformat(row[0]) <= start + timedelta(hours=hours)]
    gust, rain = max(Fraction(str(row[1])) for row in rows), sum(Fraction(str(row[2])) for row in rows)
    points = [curve(GUSTS, gust), curve(RAIN, rain * 24 / max(hours, 24)), max({95: 35, 96: 50, 99: 60}.get(row[3], 0) for row in rows)]
    if past:
        shift = timedelta(seconds=body["utc_offset_seconds"])
        names = past_events(recording, case["near"], start - shift, start - shift + timedelta(hours=hours))
        if case.get("warned") and case["warned"] not in names:
            raise ValueError(f"{case['warned']} is not in the archive's reply")
        points += [next((value for word, value in LEAST.items() if word in name.lower()), 0) for name in names]
    else:
        warned = [row["properties"]["event"] for key, body in replies(recording, "/alerts/active?point")
                  if apart_km([float(part) for part in key.split("point ")[1].split(",")], case["near"]) < 25 for row in body["features"]]
        if any(re.search(STORMY, event, re.I) for event in warned):
            raise ValueError("a warning was in force when this was recorded; choose another place")
    return {"peak_gust_kmh": round(float(gust), 1), "precipitation_mm": round(float(rain), 1)} | grade(max(points))


# --- port-congestion ---
def port(recording, case):
    body = next(body for key, body in replies(recording, "Daily_Ports_Data") if f"%27{case['portid']}%27" in key)
    year = [row["attributes"]["portcalls"] for row in sorted(body["features"], key=lambda row: row["attributes"]["date"])][-365:]
    weeks = [Fraction(sum(year[end - 7:end]), 7) for end in range(7, len(year) + 1)]
    load = weeks[-1] / sorted(weeks)[int(Fraction(95, 100) * (len(weeks) - 1))]
    level = sum(load >= limit for limit in (Fraction("0.8"), Fraction("0.95"), Fraction("1.1")))
    found = {"calls_per_day": round(float(weeks[-1]), 2), "load": round(float(load), 3)}
    if "waiting" in case:
        wait = case["waiting"] / weeks[-1] * 24
        level = max(level, sum(wait >= limit for limit in (8, 24, 72)))
        found |= {"wait_hours": round(float(wait), 1), "vessels_waiting": case["waiting"]}
    if "anchor" in case:
        ships = next(body for _, body in replies(recording, "/ais/v1/locations"))["features"]
        found["vessels_waiting"] = sum(ship["properties"]["navStat"] == 1 and apart_km(ship["geometry"]["coordinates"][::-1], case["anchor"]) <= 15 for ship in ships)
        level = level if found["vessels_waiting"] else 0
    return found | {"congestion_level": ("low", "moderate", "high", "severe")[level]}


# --- onchain-metric: `cast` at another archive node ---
def past_state(recording, case):
    address, block, chain = case["held"]
    wei, count = (int(recording["cast"][f"{chain} {what} {address} --block {block}"].split()[0]) for what in ("balance", "nonce"))
    return {"balance_gwei": float(Fraction(wei, 10**9)), "tx_count": count, "balance_wei": str(wei)} | ({"matches_claim": case["agrees"]} if "agrees" in case else {})


# --- malware-hash: the marks in the recorded lookup, and what `dig` printed for the registry ---
def digest(recording, case):
    body = next(body for key, body in replies(recording, "hashlookup.circl.lu") if key.lower().endswith(case["digest"]))
    marked, released = bool(body.get("KnownMalicious")), body.get("hashlookup:trust", 0) >= 50
    rate = re.search(r'"\d+ (\d+)"', recording["mhr"].get((body.get("MD5") or case["digest"]).lower(), ""))
    return {"malicious": marked or (bool(rate) and not released)} | ({"detection_rate_pct": int(rate[1])} if rate and len(case["digest"]) == 64 else {})


# --- tx-risk: the signals counted in the receipt that `cast` printed ---
WEIGHT = {"sanctioned_address": 95, "poisoning": 60, "approval_for_all": 50, "unlimited_approval": 35, "unpublished_code": 25, "large_value": 20, "failed": 10}
APPROVAL, FOR_ALL = "0x8c5be1e5ebec7d5bd14f71427d1e84f3dd0314c0f7b2291e5b200ac8c7c3b925", "0x17307eab39ab6107e8899845ad3d59bd9653f200f220920489ca2b5937696c31"
MOVE = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"


def seen_in(recording, case):
    (tx, chain), = case["receipts"]
    receipt, sent = (one.get("data") or one for one in (json.loads(recording["cast"][f"{chain} {kind} {tx} --json"]) for kind in ("receipt", "tx")))
    found = set(case["signals"])
    for log in receipt["logs"]:
        kind, size, raw = log["topics"][0], len(log["topics"]), log["data"].removeprefix("0x")
        if kind == APPROVAL and size == 3 and raw and int(raw[0], 16) >= 8:   # the highest bit of the 256
            found.add("unlimited_approval")
        elif kind == FOR_ALL and raw.strip("0"):
            found.add("approval_for_all")
        elif kind == MOVE and size == 3 and not raw.strip("0") and log["topics"][1][-40:] != receipt["from"][2:].lower() and log["topics"][1].strip("0x"):
            found.add("poisoning")
    if receipt.get("status") == "0x0":
        found.add("failed")
    if int(sent["value"], 16) >= 100 * 10**18:
        found.add("large_value")
    if any(sent["to"].lower() in key.lower() and not body.get("match") for key, body in replies(recording, "sourcify.dev")):
        found.add("unpublished_code")
    return [Fraction(WEIGHT[name], 100) for name in found]


def risk(recording, case):
    left = Fraction(1)
    for weight in [Fraction(str(weight)) for weight in case["weights"]] if "weights" in case else seen_in(recording, case):
        left *= 1 - weight
    score = float(round(1 - left, 2))
    return {"risk_score": score, "risk_level": "LOW" if score < 0.3 else "MEDIUM" if score < 0.6 else "HIGH" if score < 0.85 else "CRITICAL"}


# --- route-eta: the recorded way whose ends lie at the places typed in the case, added up step by step and tested against the straight line between them ---
def ways(recording):
    """(ends, seconds, km) of every recorded way of both engines."""
    for key, body in replies(recording, "/driving/"):
        if body.get("routes"):
            ends = [[float(part) for part in point.split(",")][::-1] for point in key.split("/driving/")[1].split("?")[0].split(";")]
            yield ends, body["routes"][0]["duration"], body["routes"][0]["distance"] / 1000
    for key, body in replies(recording, "valhalla1."):
        numbers = [float(part) for part in re.findall(r"(?:lat|lon)%22%3A(-?[\d.]+)", key)]
        steps = [step for leg in body["trip"]["legs"] for step in leg["maneuvers"]]
        yield [numbers[:2], numbers[2:4]], sum(step["time"] for step in steps), sum(step["length"] for step in steps)


def route(recording, case):
    if "stated" in case:
        km, speed = map(Fraction, case["stated"])
        return {"duration": int(km * 3600 / speed + Fraction(1, 2)), "distance_km": float(km)}
    if "minutes" in case:      # read from the sentence by hand
        return {"duration": 60 * sum(case["minutes"])}
    if "by_air" in case:       # 850 km/h and half an hour, as the method says; whole minutes, because the two paths differ by metres
        return {"minutes_by_air": round(apart_km(*case["by_air"]) / 850 * 60 + 30)}
    start, stop = case["ends"]
    slow, fast = case.get("pace", (30, 130))
    near = [(round(apart_km(ends[0], start) + apart_km(ends[1], stop), 1), seconds, km) for ends, seconds, km in ways(recording)
            if km >= apart_km(start, stop) * 0.97 and slow < km / seconds * 3600 < fast]
    if not near or min(near)[0] > 10:
        raise ValueError(f"{case['id']}: no recorded way between the two places has a possible speed")
    _, seconds, km = min(near)   # the ends closest to the places typed in; of two engines with the same ends, the faster way
    return {"duration": round(seconds) + 60 * case.get("plus_minutes", 0), "distance_km": round(km, 1)}


# --- contract-audit: the weakness put into the source by hand; for a deployed contract what `cast` read ---
def audit(recording, case):
    if "known" in case:
        return {"rules": case["known"]["rules"]}
    address, (chain,) = case["contract"], case["on"]
    body = next(body for key, body in replies(recording, "sourcify.dev") if address in key)
    code, owner = recording["cast"][f"{chain} code {address}"], recording["cast"][f"{chain} call {address} owner()(address)"].strip()
    return {"owner": owner, "code_bytes": len(code) // 2 - 1, "source_published": body["match"] is not None, "proxy": body["proxyResolution"]["isProxy"]}


# --- vessel-position ---
def ship(recording, case):
    if "leg" in case:
        return {"speed_knots": round(case["leg"][0] / case["leg"][1], 2)}
    if "spots" in case:       # 1.852 km to the nautical mile
        start, stop, hours = case["spots"]
        return {"speed_knots": round(apart_km(start, stop) / 1.852 / hours, 2)}
    row = next(body for key, body in replies(recording, "/ais/v1/locations") if key.endswith(f"mmsi {case['mmsi']}"))["features"][0]
    lon, lat = row["geometry"]["coordinates"]
    seen = datetime.fromtimestamp(row["properties"]["timestampExternal"] // 1000, UTC)
    speed = row["properties"]["sog"]
    return {"speed_knots": speed, "latitude": lat, "longitude": lon, "observed_at": f"{seen:%Y-%m-%dT%H:%M:%SZ}", "mmsi": case["mmsi"]} | (
        {"matches_claim": abs(speed - case["claimed"]) <= 1} if "claimed" in case else {})


PATHS = {"storm-alert": storm, "port-congestion": port, "onchain-metric": past_state, "malware-hash": digest, "tx-risk": risk, "route-eta": route,
         "contract-audit": audit, "vessel-position": ship}
