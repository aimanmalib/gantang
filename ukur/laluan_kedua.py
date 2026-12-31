"""Second path for the golden cases: expected answers worked out without importing anything from servis/ or teras/.
It reads the same recordings with its own decoding, or evaluates the written arithmetic of a case. Fractions are used instead of decimals."""
import ast
import json
import math
import operator
import re
from datetime import UTC, datetime, timedelta
from fractions import Fraction

from ukur import (
    laluan_kedua_3c,
    laluan_kedua_4b,
    laluan_kedua_5,
    laluan_kedua_6,
    laluan_kedua_7,
    laluan_kedua_8,
    laluan_kedua_9,
    laluan_kedua_10,
    laluan_kedua_11,
    laluan_kedua_12,
    laluan_kedua_13,
    laluan_kedua_14,
    laluan_kedua_r,
)

OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def arithmetic(text):
    """'120*45*1.08 - 500' -> Fraction. Only + - * / and numbers."""
    def walk(node):
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.BinOp):
            return OPS[type(node.op)](walk(node.left), walk(node.right))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -walk(node.operand)
        if isinstance(node, ast.Constant):
            return Fraction(ast.get_source_segment(text, node))
        raise ValueError(f"not arithmetic: {text}")
    return walk(ast.parse(text, mode="eval"))


# Contract address -> currency, typed in here on purpose instead of being read from the configuration.
FEEDS = {"0xb49f677943bc038e9857d61e7d053caa2c1734c1": "EUR", "0x73366fe0aa0ded304479862808e02506fe556a98": "EUR", "0x5c0ab2d9b5a7ed9f470386e82bb36a3613cdd4b5": "GBP",
         "0x099a2540848573e94fb1ca0fa420b00acbbc845a": "GBP", "0xbce206cae7f0ec07b545edde332a47c2f75bbeb3": "JPY", "0xd647a6fc9bc6402301583c91decc5989d8bc382d": "JPY",
         "0xa34317db73e77d453b1b8d04550c44d10e981c8e": "CAD", "0xaca44abb8b04d07d883202f99fa5e3c53ed57fb5": "CAD", "0xbd92b4919ae82be8473859295def0e778a626302": "SEK"}


def dollars_per_unit(recording, currency):
    """Median of the newest feed round younger than 100 hours and the central bank tables of the newest day. Every feed listed above has 8 decimals."""
    now, rounds, banks = datetime.fromisoformat(recording["recorded_at"]), [], []
    for key, held in recording["http"].items():
        address = re.search(r'"to": "(0x\w+)"', key)
        if address and "0xfeaf968c" in key and FEEDS.get(address[1].lower()) == currency:
            raw = bytes.fromhex(re.search(r'"result":\s*"0x(\w+)"', held["body"])[1])
            price, updated = int.from_bytes(raw[32:64]), int.from_bytes(raw[96:128])
            if now - datetime.fromtimestamp(updated, now.tzinfo) < timedelta(hours=100):
                rounds.append((updated, Fraction(price, 10**8)))
        elif "ecb.europa.eu" in key:
            table = {code: Fraction(rate) for code, rate in re.findall(r"currency='(\w{3})' rate='([\d.]+)'", held["body"])} | {"EUR": Fraction(1)}
            if currency in table:
                banks.append((re.search(r"time='([\d-]+)'", held["body"])[1], table["USD"] / table[currency]))
        elif "riksbank" in key and currency == "SEK":
            row = json.loads(held["body"])
            banks.append((row["date"], 1 / Fraction(str(row["value"]))))
        elif "bankofcanada" in key:
            row = max((row for row in json.loads(held["body"])["observations"] if "FXUSDCAD" in row), key=lambda row: row["d"])
            per_cad = {name[2:5]: Fraction(cell["v"]) for name, cell in row.items() if name != "d"} | {"CAD": Fraction(1)}
            if currency in per_cad:
                banks.append((row["d"], per_cad[currency] / per_cad["USD"]))
    values = sorted([rate for _, rate in sorted(rounds)[-1:]] + [rate for day, rate in banks if day == max(banks)[0]])
    return (values[(len(values) - 1) // 2] + values[len(values) // 2]) / 2


def fx(recording, case):
    base, quote, amount = case["pair"]
    value = {code: Fraction(1) if code == "USD" else dollars_per_unit(recording, code) for code in (base, quote)}
    rate = value[base] / value[quote]
    return {"rate": float(rate), "converted_amount": float(Fraction(str(amount)) * rate)}


def dig(recording, case):
    """Read the output of `dig +noall +comments +answer`, saved when the case was recorded."""
    name, kind = case["dig"]
    output = recording["dig"][f"{name} {kind}"]
    rows = [line.split(None, 4) for line in output.splitlines() if line and not line.startswith(";")]
    found = [row[4] for row in rows if row[3] == kind and case.get("starts", "") in row[4]]
    return {"has_record": bool(found)} | ({"count": len(found)} if case.get("stable") else {})


def invoice(_, case):
    return {"discrepancy": float(arithmetic(case["working"])), "reconciled": case["reconciled"]}


# --- Services that compare what the question states. Each case also carries the same facts as plain data; these functions work on that data. ---

SUFFIXES = {"inc", "corp", "corporation", "co", "company", "ltd", "limited", "llc", "plc", "gmbh", "ag", "sa", "bv", "nv", "pty", "sdn", "bhd"}
OPEN = {"approved", "open", "released", "issued", "active", "confirmed"}


def purchase_order(_, case):
    claim, record = case["claim"], case["record"]

    def vendor(name):
        words = re.sub(r"[^a-z0-9& ]", " ", name.lower()).split()
        while words and words[-1] in SUFFIXES:
            words.pop()
        return words

    def number(value):
        return re.sub(r"^PO", "", re.sub(r"[^A-Z0-9]", "", value.upper()))

    amount = record.get("amount", claim.get("amount"))
    if not record:
        return {"verified": False} | ({"amount": amount} if amount is not None else {})
    same = {"po": lambda a, b: number(a) == number(b), "vendor": lambda a, b: vendor(a) == vendor(b),
            "amount": lambda a, b: abs(Fraction(str(a)) - Fraction(str(b))) <= Fraction(1, 100)}
    fine = all(test(claim[key], record[key]) for key, test in same.items() if key in claim and key in record)
    fine &= record.get("status", "approved") in OPEN
    fine &= not claim or any(key in claim and key in record for key in same)  # something presented has to be compared
    fine &= all(Fraction(str(amount)) <= Fraction(str(record[key])) for key in ("budget", "limit") if key in record)
    return {"verified": bool(fine)} | ({"amount": amount} if amount is not None else {})


ORDER = ["failure", "timed_out", "cancelled", "pending", "success", "neutral", "skipped"]


def recorded_checks(recording, address):
    """The outcomes at one address of the recording, read again without the service: a run or pipeline has its own, a commit has those of all its checks."""
    pages = [json.loads(held["body"]) for key, held in sorted(recording["http"].items()) if f"{address}?" in key or key.endswith(address)]
    words = {"failed": "failure", "error": "failure", "canceled": "cancelled"}
    out = []
    for page in pages:
        for item in page.get("check_runs", []) + page.get("statuses", []):
            out.append(item.get("conclusion") or item.get("state") or "pending")
        if "check_runs" not in page and "statuses" not in page:
            out.append(page.get("conclusion") or page["status"])
    return {words.get(word, word) for word in out}


def patch(recording, case):
    present = set().union(*(recorded_checks(recording, address) for address in case["recorded"])) if "recorded" in case else set(case["checks"].values())
    conclusion = next(c for c in ORDER if c in present)
    return {"passed": conclusion == "success", "conclusion": conclusion}


def regression(_, case):
    before, after = case["before"], case["after"]
    old, new = before.get("tests", {}), after.get("tests", {})
    bad = {"failure", "timed_out"}
    failing = [name for name, result in new.items() if result in bad and old.get(name) not in bad]
    by_count = not failing and "failed" in before and "failed" in after and after["failed"] > before["failed"]
    gone = [name for name in old if new and name not in new and not after.get("all_pass")]
    found = bool(failing) or by_count
    return {"regression_found": found, "verdict": "fail" if found else "inconclusive" if gone else "pass", "failing_tests": failing}


def telemetry(_, case):
    return {field: float(arithmetic(working)) for field, working in case["working"].items()}


GUST_LIMIT, GUST_ODDS, DISRUPTION_ODDS, DISRUPTION_KM = 75, Fraction(3, 2), 2, 300


def shipment(recording, case):
    """P(miss) = P(late) × exp(−buffer / mean delay), with the odds of P(late) multiplied by the factors; read port factors from the recording itself."""
    model = case["model"]
    odds = (1 - Fraction(str(model["on_time"]))) / Fraction(str(model["on_time"]))
    for factor in model.get("odds", []):
        odds *= Fraction(str(factor))
    today = datetime.fromisoformat(recording["recorded_at"]).date()
    held = {key: json.loads(value["body"]) for key, value in recording["http"].items()}
    for index, name in enumerate(case.get("ports", [])):  # the first port is the destination: only there is the weather read
        eta = datetime.fromisoformat(case["eta"]).date()
        wanted = name.upper().replace(" ", "+")
        port = next(body["features"][0]["attributes"] for key, body in held.items() if "PortWatch_ports_database" in key and f"%27{wanted}" in key and body.get("features"))
        for key, body in held.items():
            if "disruptions_with_ports" in key and f"%27{port['portid']}%27" in key:
                for row in (feature["attributes"] for feature in body["features"]):
                    begins = datetime.fromtimestamp(row["fromdate"] / 1000, UTC).date()
                    ends = datetime.fromtimestamp(row["todate"] / 1000, UTC).date()
                    if begins <= eta and ends >= today and row["distance_km"] <= DISRUPTION_KM:
                        odds *= DISRUPTION_ODDS
            if index == 0 and "open-meteo" in key and f"latitude={round(port['lat'], 3)}&" in key:
                days = zip(body["daily"]["time"], body["daily"]["wind_gusts_10m_max"], strict=True)
                if max((g for d, g in days if today.isoformat() <= d <= eta.isoformat() and g is not None), default=0) >= GUST_LIMIT:
                    odds *= GUST_ODDS
    late = float(odds / (1 + odds))
    buffer = model.get("buffer")
    probability = late if buffer is None else 1.0 if buffer < 0 else late * math.exp(-buffer / model["mean_delay"])
    probability = round(probability, 4)
    level = "low" if probability < 0.2 else "moderate" if probability < 0.45 else "high" if probability < 0.7 else "severe"
    return {"delay_probability": probability, "risk_level": level}

# --- P1b services ---------------------------------------------------------------------------------------------------------------------
RPC_HOST = {"ethereum": "ethereum-rpc", "polygon": "polygon-bor-rpc", "base": "base-rpc", "arbitrum": "arbitrum-one-rpc"}


def rpc_calls(recording, chain):
    """[(request payload, reply)] of the JSON-RPC calls recorded for one chain."""
    found = []
    for key, held in recording["http"].items():
        method, url, *body = key.split(" ", 2)
        if method == "POST" and RPC_HOST[chain] in url and body:
            found.append((json.loads(body[0]), json.loads(held["body"])))
    return found


def call_result(recording, chain, to, selector):
    for request, answer in rpc_calls(recording, chain):
        target = request["params"][0] if request["method"] == "eth_call" else {}
        if target.get("to", "").lower() == to.lower() and target.get("data") == selector:
            return answer.get("result")
    return None


def supply(recording, case):
    """totalSupply / 10^decimals, decoded from the two recorded replies."""
    total = int(call_result(recording, case["chain"], case["contract"], "0x18160ddd"), 16)
    decimals = int(call_result(recording, case["chain"], case["contract"], "0x313ce567"), 16)
    figures = {"total_supply": float(Fraction(total, 10**decimals))}
    if "burn" in case:   # balanceOf() of each burn address, added up as raw amounts
        raw = sum(int(call_result(recording, case["chain"], case["contract"], "0x70a08231" + holder.removeprefix("0x").lower().zfill(64)), 16) for holder in case["burn"])
        figures["at_burn_addresses"] = float(Fraction(raw, 10**decimals))
    return figures


def certificate(recording, case):
    """`openssl s_client` output saved when the case was recorded: return code 0 and not on the revocation list (`openssl crl`) = valid."""
    output = recording["openssl"][case["openssl"]]
    code = re.search(r"Verify return code: (\d+)", output)
    if "subject=" not in output:
        raise ValueError(f"no certificate in the openssl reading of {case['openssl']}")
    return {"certificate_valid": int(code[1]) == 0 and "crl: revoked" not in output}


def register(recording, case):
    """The GLEIF record with the LEI typed into the case, wherever it appears in the recorded replies."""
    for key, held in recording["http"].items():
        if "api.gleif.org" in key:
            for row in json.loads(held["body"]).get("data") or []:
                if row["id"] == case["lei"]:
                    entity = row["attributes"]["entity"]
                    active = entity["status"] == "ACTIVE" and not (entity.get("expiration") or {}).get("reason")
                    return {"active": active, "registration_id": entity.get("registeredAs") or row["id"], "legal_name": entity["legalName"]["name"]}
    raise LookupError(case["lei"])


WASH_PCT, LIKELY_PCT, MIN_TRADES, MIN_SWAPS = 50, 20, 2, 20


def grade(share, enough):
    return "inconclusive" if not enough else "wash_trading" if share >= WASH_PCT else "likely_wash_trading" if share >= LIKELY_PCT else "organic"


def circular_share(trades):
    """Self-trades, then two-party round trips, then three-party cycles, each at its smallest leg, names in sorted order."""
    flow = {}
    for sender, receiver, amount in trades:
        flow[(sender, receiver)] = flow.get((sender, receiver), 0) + Fraction(str(amount))
    total = sum(flow.values())
    loops = sum(amount for (a, b), amount in flow.items() if a == b)
    flow = {pair: (0 if pair[0] == pair[1] else amount) for pair, amount in flow.items()}
    names = sorted({n for pair, amount in flow.items() if amount for n in pair})
    leg = lambda a, b: flow.get((a, b), 0)  # noqa: E731
    for a in names:
        for b in (n for n in names if n > a):
            low = min(leg(a, b), leg(b, a))
            flow[(a, b)], flow[(b, a)], loops = leg(a, b) - low, leg(b, a) - low, loops + 2 * low
    for a in names:
        for b in (n for n in names if n > a):
            for c in (n for n in names if n > a and n != b):
                low = min(leg(a, b), leg(b, c), leg(c, a))
                if low > 0:
                    flow[(a, b)], flow[(b, c)], flow[(c, a)], loops = leg(a, b) - low, leg(b, c) - low, leg(c, a) - low, loops + 3 * low
    return loops * 100 / total


FACTORIES = {"ethereum": [("0xe6a43905", "0x5c69bee701ef814a2b6a3edd4b1652cb9cc5aa6f", None), *(("0x1698ee82", "0x1f98431c8ad98523631ae4a59f267346ea31f984", f)
                                                                                             for f in (3000, 10000, 500))],
             "base": [("0x1698ee82", "0x33128a8fc17869897dce68ed026d694621f6fdfd", f) for f in (3000, 10000, 500)]}
PARTNERS = {"ethereum": ["0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2", "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"],
            "base": ["0x4200000000000000000000000000000000000006", "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"]}


def chain_pools(recording, case):
    """[(pool, measured token)] in the order WETH then USDC, v2 then v3 fee 3000, 10000, 500; at most three."""
    if "pool" in case:
        token0 = call_result(recording, case["chain"], case["pool"], "0x0dfe1681")
        return [(case["pool"].lower(), "0x" + token0[-40:])]
    token, found = case["token"].lower(), []
    for partner in (p for p in PARTNERS[case["chain"]] if p != token):
        for selector, factory, fee in FACTORIES[case["chain"]]:
            data = selector + token[2:].rjust(64, "0") + partner[2:].rjust(64, "0") + ("" if fee is None else f"{fee:064x}")
            result = call_result(recording, case["chain"], factory, data)
            if result and int(result, 16) and "0x" + result[-40:] not in [f for f, _ in found]:
                found.append(("0x" + result[-40:], token))
    return found[:3]


def wash_on_chain(recording, case):
    calls = rpc_calls(recording, case["chain"])
    sizes = {}
    for request, answer in calls:
        target = request["params"][0] if request["method"] == "eth_call" else {}
        if "to" not in target and target.get("data", "").startswith("0x73"):
            found = re.findall(r"73([0-9a-f]{40})3b61", target["data"])
            words = [int(answer["result"][2 + 64 * i:66 + 64 * i], 16) for i in range(len(found))]
            sizes |= {"0x" + a: size for a, size in zip(found, words, strict=True)}
    moved, total, swaps = {}, 0, 0
    for pool, measured in chain_pools(recording, case):
        side = 0 if "0x" + call_result(recording, case["chain"], pool, "0x0dfe1681")[-40:] == measured else 1
        for request, answer in calls:
            if request["method"] == "eth_getLogs" and request["params"][0]["address"].lower() == pool:
                v3 = request["params"][0]["topics"][0].startswith("0xc42079")
                for log in answer["result"]:
                    raw = bytes.fromhex(log["data"][2:])
                    words = [int.from_bytes(raw[i:i + 32], "big", signed=v3) for i in range(0, len(raw), 32)]
                    net = words[side] if v3 else words[side] - words[side + 2]
                    if net:
                        trader = "0x" + log["topics"][2][-40:].lower()
                        bought, sold = moved.get((trader, pool), (0, 0))
                        moved[(trader, pool)] = (bought - net, sold) if net < 0 else (bought, sold + net)
                        total, swaps = total + abs(net), swaps + 1
    counted = sum(2 * min(b, s) for (trader, _), (b, s) in moved.items() if trader in sizes and sizes[trader] <= 23)
    share = Fraction(counted * 100, total) if total else Fraction(0)
    verdict = grade(share, swaps >= MIN_SWAPS)
    return {"wash_volume_pct": float(share), "verdict": "likely_wash_trading" if verdict == "wash_trading" else verdict}  # a swap log alone stops at "likely"


def wash(recording, case):
    if "trades" in case:
        share = circular_share(case["trades"])
        return {"wash_volume_pct": float(share), "verdict": grade(share, len(case["trades"]) >= MIN_TRADES)}
    return wash_on_chain(recording, case)


# --- P2a services --------------------------------------------------------------------------------------------------------------------------
def listed(recording, case):
    """`grep` over the published files: matched when some line holds every word of the case."""
    return {"matched": sum(recording["grep"][" ".join(case["grep"])].values()) > 0}


def sealed(recording, case):
    said = recording["seal"][case["id"]]
    if "claimed" in case:
        return {"authentic": said == case["claimed"]}
    return {"authentic": bool(re.search(r"Verified OK|Verified Successfully|(?m:: OK$)", said))}


def located(recording, case):
    """The CSV row of the same file, and the longest prefix in `dig` output."""
    row = recording["dbip"][case["ip"]]
    lines = [line.strip('"').split(" | ") for line in recording["dig"][case["origin"]].splitlines()]
    best = max(lines, key=lambda line: int(line[1].split("/")[1]))
    return {"country_code": row[3], "city": row[5], "latitude": float(row[6]), "longitude": float(row[7]), "prefix": best[1], "asn": int(best[0].split()[0])}


def validator(recording, case):
    """Balance and slashing from the state reply; efficiency from the sums in the rewards reply."""
    if "epoch" in case:   # the state of the first slot of that epoch
        body = next(held["body"] for key, held in recording["http"].items() if key.endswith(f"/states/{case['epoch'] * 32}/validators/{case['index']}"))
        old = json.loads(body)["data"]
        return {"effective_balance": int(old["validator"]["effective_balance"]), "slashed": old["validator"]["slashed"], "status": old["status"],
                "balance_gwei": int(old["balance"])}
    rows = [row for key, held in recording["http"].items() if "/states/head/validators" in key for row in json.loads(held["body"])["data"]]
    mine = next(row for row in rows if row["index"] == str(case["index"]))
    found = {"effective_balance": int(mine["validator"]["effective_balance"]), "slashed": mine["validator"]["slashed"], "status": mine["status"]}
    for key, held in recording["http"].items():
        if "/rewards/attestations/" in key and key.endswith(f'["{case["index"]}"]') and held["status"] == 200:
            data = json.loads(held["body"])["data"]
            ideal = next(row for row in data["ideal_rewards"] if row["effective_balance"] == mine["validator"]["effective_balance"])
            got, best = (sum(Fraction(row[part]) for part in ("head", "target", "source")) for row in (data["total_rewards"][0], ideal))
            found["attestation_efficiency_pct"] = round(float(got * 100 / best), 2)
    return found


def sky(recording, case):
    """Mean of the agencies' own highs and lows over the hours of the case, and the reading of the nearest station, from the raw replies."""
    lat, lon = case["at"]
    now = datetime.fromisoformat(recording["recorded_at"])
    held = {key: json.loads(value["body"]) for key, value in recording["http"].items() if value["status"] == 200 and "tgftp" not in key}
    short = f"{lat:.3f}".rstrip("0").rstrip("."), f"{lon:.3f}".rstrip("0").rstrip(".")
    model = next(body for key, body in held.items() if "api.open-meteo.com" in key and f"latitude={short[0]}&longitude={short[1]}&" in key)
    offset = timedelta(seconds=model["utc_offset_seconds"])
    local = (now + offset).replace(minute=0, second=0, microsecond=0, tzinfo=None)
    start = local if "hours" in case else local.replace(hour=0) + timedelta(days=case["day"])
    stop = start + timedelta(hours=case.get("hours", 24))
    agencies = [dict(zip(map(datetime.fromisoformat, model["hourly"]["time"]), model["hourly"]["temperature_2m"], strict=True))]
    for key, body in held.items():
        if "api.met.no" in key and f"lat={short[0]}&lon={short[1]}" in key:
            agencies.append({datetime.fromisoformat(row["time"]).replace(tzinfo=None) + offset: row["data"]["instant"]["details"]["air_temperature"]
                             for row in body["properties"]["timeseries"] if "next_1_hours" in row["data"]})
        if f"/points/{lat:.4f},{lon:.4f}".rstrip("0") in key:
            grid = body["properties"]
            hourly = next(b for k, b in held.items() if f"/gridpoints/{grid['gridId']}/{grid['gridX']},{grid['gridY']}/forecast/hourly" in k)
            agencies.append({datetime.fromisoformat(row["startTime"]).replace(tzinfo=None): (row["temperature"] - 32) / 1.8 for row in hourly["properties"]["periods"]})
    highs, lows = [], []
    for series in agencies:
        inside = [value for moment, value in series.items() if start <= moment < stop]
        if len(inside) >= 0.9 * (stop - start) / timedelta(hours=1):
            highs.append(max(inside))
            lows.append(min(inside))
    figures = {"temp_max_c": round(sum(highs) / len(highs), 1), "temp_min_c": round(sum(lows) / len(lows), 1)}
    if "station" in case:  # the airport named in the case; group 6 of its report is "12/10", with M for minus
        report = next(value["body"] for key, value in recording["http"].items() if key.endswith(f"/{case['station']}.TXT"))
        group = next(part for part in report.split() if part.count("/") == 1 and part.replace("M", "").replace("/", "").isdigit() and len(part) <= 7)
        return figures | {"temperature_c": int(group.split("/")[0].replace("M", "-"))}
    stations = {row["icaoId"]: row for key, body in held.items() if "aviationweather" in key for row in body
                if row.get("temp") is not None and now.timestamp() - row["obsTime"] <= 6000}
    near = min(stations.values(), key=lambda row: (row["lat"] - lat) ** 2 + ((row["lon"] - lon) * math.cos(math.radians(lat))) ** 2)
    return figures | {"temperature_c": near["temp"]}


def cross_chain(recording, case):
    """What `cast` printed: contract code compared byte by byte, receipts compared by token amount, a header compared with the block itself."""
    said = recording["cast"]
    if "code" in case:
        codes = [bytes.fromhex(said[f"{chain} code {case['code']}"].removeprefix("0x")) for chain in case["on"]]
        apart = sum(len(set(column)) > 1 for column in zip(*codes, strict=False))
        return {"consistent": len({len(code) for code in codes}) == 1 and apart <= 128}  # at most four 32-byte values
    if "receipts" in case:
        (gone, arrived), sums = [json.loads(said[f"{chain} receipt {tx} --json"]) for tx, chain in case["receipts"]], []
        for receipt, side in ((gone, 1), (arrived, 2)):
            sums.append({int(log["data"], 16) for log in receipt["logs"] if len(log["topics"]) == 3
                         and log["topics"][0].startswith("0xddf252ad") and log["topics"][side][-40:] == gone["from"][-40:]})
        done = all(int(receipt["status"], 16) == 1 for receipt in (gone, arrived))
        return {"consistent": done and any(0.97 * out <= back <= out for out in sums[0] for back in sums[1])}
    real = json.loads(said[f"ethereum block {case['block']} --json"])["data"]
    return {"consistent": real["hash"] == case["claimed"] and all(real[field] == value for field, value in case["header"].items())}


# --- P2b services --------------------------------------------------------------------------------------------------------------------------
def number_holds(kind, text):
    """The whole number goes into its checksum: the sum must divide evenly."""
    if kind == "GTIN" or (kind == "ISBN" and len(text) == 13):
        return sum(int(digit) * (3 if place % 2 else 1) for place, digit in enumerate(reversed(text))) % 10 == 0
    if kind == "ISBN":
        return sum(place * (10 if digit == "X" else int(digit)) for place, digit in enumerate(reversed(text), 1)) % 11 == 0
    if kind == "IMEI":
        return sum(sum(divmod(int(digit) * (1 + place % 2), 10)) for place, digit in enumerate(reversed(text))) % 10 == 0
    letters = {letter: value for row in ("ABCDEFGH", "JKLMN", "P", "R") for value, letter in enumerate(row, {"P": 7, "R": 9}.get(row, 1))}
    letters |= {letter: value for value, letter in enumerate("STUVWXYZ", 2)}
    weighed = sum((int(c) if c.isdigit() else letters[c]) * weight for c, weight in zip(text, [*range(8, 1, -1), 10, 0, *range(9, 1, -1)], strict=True))
    return "0123456789X"[weighed % 11] == text[8]


def product(recording, case):
    """Checksums over the whole number; a recall from the ProductUPCs field, which the service does not read; the direction of the signs from the case."""
    if "signs" in case:
        return {"authentic": case["signs"] > 0}
    good = number_holds(*case["number"])
    found = {"number_valid": good} | ({} if good else {"authentic": False})
    if "recall" in case:
        rows = [row for key, held in recording["http"].items() if "saferproducts" in key for row in json.loads(held["body"])]
        found["recalled"] = any(upc["UPC"] == case["recall"] for row in rows for upc in row["ProductUPCs"])
    return found


def pool_rate(recording, case):
    rows = json.loads(next(held["body"] for key, held in recording["http"].items() if key.endswith("yields.llama.fi/pools")))["data"]
    fits = [row for row in rows if all(row[name].upper() == value.upper() for name, value in case["pool"].items()) and row["apyBase"] is not None]
    top = max(fits, key=lambda row: row["tvlUsd"])
    return {"supply_apy": math.floor(Fraction(str(top["apyBase"])) * 10000 + Fraction(1, 2)) / 100, "tvl_usd": round(top["tvlUsd"])}


def copied_share(recording, case):
    """Every four words of the checked text looked up in the source as a string."""
    source, checked = (re.sub(r"[^a-z0-9 ]", "", text.lower()).split() for text in case["pair"])
    whole = f" {' '.join(source)} "
    held = {at + step for at in range(len(checked) - 3) if f" {' '.join(checked[at:at + 4])} " in whole for step in range(4)}
    share = Fraction(len(held) * 100, len(checked))
    return {"overlap_pct": round(float(share), 1), "copied_words": len(held), "checked_words": len(checked)}


def ticket(recording, case):
    """The two US rules and the sums, from the figures written in the case."""
    model = case["model"]
    in_time = "hours" in model and model["hours"] <= 24 and model["days"] >= 7
    due = model.get("airline", False) or model.get("moved", 0) >= model.get("limit", 1)
    found = {"refundable": model["own"] or in_time or due}
    found |= {"change_fee": model["change_fee"]} if "change_fee" in model else {}
    return found | {name: float(arithmetic(model[key])) for key, name in (("refund", "refund_amount"), ("change_cost", "change_cost")) if key in model}


def stock(recording, case):
    return {name: float(arithmetic(text)) for name, text in case["sum"].items()}


def triage(recording, case):
    """Scores, catalogue and probabilities from the raw replies; the priority from the written table."""
    held = {key: value["body"] for key, value in recording["http"].items() if value["status"] == 200}
    listed = next(body for key, body in held.items() if "known_exploited" in key)
    ranked = []
    for cve in case["cves"]:
        entry = next((json.loads(body)["vulnerabilities"][0]["cve"] for key, body in held.items() if key.endswith((f"cveId={cve}", f"cveId {cve}"))), None)
        if entry:
            score = next(row["cvssData"]["baseScore"] for row in entry["metrics"]["cvssMetricV31"] if row["source"] == "nvd@nist.gov")
        else:  # the NVD did not answer when this was recorded: the first version 3.1 score in the CVE record
            record = next(body for key, body in held.items() if key.endswith(f"/cve/{cve}"))
            score = json.loads(re.search(r'"cvssV3_1":\s*(\{[^{}]*\})', record).group(1))["baseScore"]
        chance = next(float(match) for key, body in held.items() if "epss" in key for match in re.findall(rf'"{cve}","epss":"([0-9.]+)"', body))
        exploited, level = f'"{cve}"' in listed, 4
        if exploited or (score >= 7 and chance >= 0.5):
            level = 1
        elif score >= 9 or (score >= 7 and chance >= 0.1):
            level = 2
        elif score >= 7 or chance >= 0.1:
            level = 3
        level = min(max(level + case.get("move", 0), 1), 2 if exploited else 4)
        ranked.append(((cve not in case.get("exposed", []), -score) if "by_score" in case else (level, -chance, -score), level, -score))
    _, level, score = min(ranked)
    return {"priority": f"P{level}", "cvss_base_score": -score}


def bodies(recording):
    return {key: value["body"] for key, value in recording["http"].items() if value["status"] in (200, 404)}


def published_score(recording, case):
    """The NVD's own v3.1 (then v3.0) score from the raw reply; without one, the first v3 score in the CVE record, the CNA's before CISA's."""
    held, cve = bodies(recording), case["cve"]
    nvd = next((json.loads(body) for key, body in held.items() if key.endswith(f"cveId={cve}")), {"vulnerabilities": []})
    metrics = nvd["vulnerabilities"][0]["cve"]["metrics"] if nvd["vulnerabilities"] else {}
    for name in ("cvssMetricV31", "cvssMetricV30"):
        for row in metrics.get(name, []):
            if row["source"] == "nvd@nist.gov":
                return {"cvss_score": float(row["cvssData"]["baseScore"])}
    record = next(body for key, body in held.items() if key.endswith(f"/cve/{cve}"))
    containers = json.loads(record)["containers"]
    for part in [containers["cna"], *containers.get("adp", [])]:
        for metric in part.get("metrics", []):
            for name in ("cvssV3_1", "cvssV3_0"):
                if name in metric:
                    return {"cvss_score": float(metric[name]["baseScore"])}
    raise ValueError(f"{cve}: no v3 score recorded")


def world_bank(recording, case):
    """The value of the year asked, else the first year with a value, in the series reply of the country and code typed into the case."""
    country, code = case["series"]
    body = next(json.loads(body) for key, body in bodies(recording).items() if f"/country/{country}/indicator/{code}?" in key)
    rows = [row for row in body[1] if row["value"] is not None]
    row = next(row for row in rows if row["date"] == case["year"]) if "year" in case else rows[0]
    return {"value" if case.get("level") else "rate_pct": row["value"]}


def advisories(recording, case):
    """Advisories joined through shared ids and aliases (union of sets until nothing changes); verdict from the database's own severity words."""
    held, found = bodies(recording), []
    for name, version, ecosystems in case["packages"]:
        lists = []
        for ecosystem in ecosystems if isinstance(ecosystems, list) else [ecosystems]:
            sent = json.dumps({"package": {"ecosystem": ecosystem, "name": name}, "version": version}, sort_keys=True)
            lists.append([vuln for vuln in json.loads(next(body for key, body in held.items() if key.endswith(sent))).get("vulns", []) if not vuln.get("withdrawn")])
        found += next((vulns for vulns in lists if vulns), lists[0])
    groups = [({vuln["id"], *vuln.get("aliases", [])}, {str(vuln.get("database_specific", {}).get("severity", "")).upper()}) for vuln in found]
    joined = True
    while joined:
        joined = False
        for first in range(len(groups)):
            for second in range(first + 1, len(groups)):
                if groups[first][0] & groups[second][0]:
                    groups[first] = (groups[first][0] | groups[second][0], groups[first][1] | groups[second][1])
                    del groups[second]
                    joined = True
                    break
            if joined:
                break
    serious = any(words & {"HIGH", "CRITICAL"} for _, words in groups)
    return {"vulnerability_count": len(groups), "verdict": "Insecure" if serious else "Needs changes" if groups else "Secure"}


def vat_register(recording, case):
    country, number = case["vat"].split("/")
    body = next(json.loads(body) for key, body in bodies(recording).items() if key.endswith(f"/ms/{country}/vat/{number}"))
    return {"valid": body["isValid"] is True}


def staff(recording, case):
    """The English label and the employee count of the item typed into the case: preferred statement, else the latest point in time, else the first."""
    item = next(json.loads(body)["entities"][case["qid"]] for key, body in bodies(recording).items() if "wbgetentities" in key and "claims" in key
                and case["qid"] in json.loads(body).get("entities", {}))
    out = {"company": item["labels"]["en"]["value"]}
    claims = [claim for claim in item["claims"].get("P1128", []) if claim["rank"] != "deprecated"]
    if claims:
        def dated(claim):
            times = [row["datavalue"]["value"]["time"] for row in claim.get("qualifiers", {}).get("P585", [])]
            return times[0] if times else ""
        preferred = [claim for claim in claims if claim["rank"] == "preferred"]
        pick = preferred[0] if preferred else max(claims, key=dated) if any(dated(claim) for claim in claims) else claims[0]
        out["employee_count"] = int(Fraction(pick["mainsnak"]["datavalue"]["value"]["amount"]))
    return out


def search_totals(recording, case):
    """The largest of the three counts, read from the raw replies of this case's query."""
    query = case["params"].get("query") or case["params"]["question"]
    asking = {"find", "recent", "research", "papers", "about", "what", "does", "studies"}
    words = [word for word in re.findall(r"[a-z]{5,}", query.lower()) if word not in asking][:2]
    totals = []
    for key, body in bodies(recording).items():
        if not all(word in key.lower() for word in words):
            continue
        found = re.search(r'"total-results":(\d+)|"hitCount":(\d+)|<opensearch:totalResults>(\d+)<', body)
        if found:
            totals.append(int(next(group for group in found.groups() if group)))
    return {"total_matches": max(totals)}


# Chain -> (chain of the feed, Chainlink feed of its native coin), typed in here on purpose. Both feeds have 8 decimals.
COIN_FEEDS = {"ethereum": ("ethereum", "0x5f4eC3Df9cbd43714FE2740f5E3616155c5b8419"), "base": ("ethereum", "0x5f4eC3Df9cbd43714FE2740f5E3616155c5b8419"),
              "arbitrum": ("ethereum", "0x5f4eC3Df9cbd43714FE2740f5E3616155c5b8419"), "polygon": ("polygon", "0xAB594600376Ec9fD91F8e885dADF0CE036862dE0")}


def gas(recording, case):
    """The last base fee of the fee history (the block to come) + the median of the tips, in gwei; x 21,000 x the coin's feed price."""
    history = next(answer["result"] for request, answer in rpc_calls(recording, case["chain"]) if request["method"] == "eth_feeHistory")
    tips = sorted(int(row[0], 16) for row in history["reward"])
    middle = len(tips) // 2
    tip = Fraction(tips[middle]) if len(tips) % 2 else Fraction(tips[middle - 1] + tips[middle], 2)
    price = (int(history["baseFeePerGas"][-1], 16) + math.floor(tip)) / Fraction(10**9)
    feed_chain, feed = COIN_FEEDS[case["chain"]]
    usd = Fraction(int(call_result(recording, feed_chain, feed, "0xfeaf968c")[66:130], 16), 10**8)
    return {"gas_price_gwei": round(float(price), 9), "transfer_fee_usd": round(float(price * 21000 * usd / 10**9), 6)}


def filings(recording, case):
    """Rows of the recorded EDGAR record of the CIK typed into the case, filed between the two dates of the case ("today" = the day of the recording)."""
    body = json.loads(next(held["body"] for key, held in recording["http"].items() if f"CIK{case['cik']:010d}.json" in key))
    recent, today = body["filings"]["recent"], recording["recorded_at"][:10]
    first = case["from"] if case["from"] != "365 days ago" else (datetime.fromisoformat(today) - timedelta(days=365)).date().isoformat()
    last = today if case["to"] == "today" else case["to"]
    count = sum(1 for form, day in zip(recent["form"], recent["filingDate"], strict=True)
                if first <= day <= last and (not case.get("forms") or form.split("/")[0] in case["forms"]))
    return {"filing_count": count}


def zone_price(recording, case):
    """The LBMP column of the recorded NYISO file of the case's day: the row stamped with the hour (day-ahead), or the first stamped after the time (real-time)."""
    kind = "realtime" if case["market"] == "rt" else "damlbmp"
    body = next(held["body"] for key, held in recording["http"].items() if f"{case['day'].replace('-', '')}{kind}_zone.csv" in key)
    asked = datetime.fromisoformat(f"{case['day']}T{case['time']}")
    rows = []
    for line in body.splitlines()[1:]:
        cells = [cell.strip('"') for cell in line.split(",")]
        moment = datetime.strptime(cells[0], "%m/%d/%Y %H:%M:%S" if cells[0].count(":") == 2 else "%m/%d/%Y %H:%M")
        if cells[1] == case["zone"]:
            rows.append((moment, float(cells[3])))
    picked = min(row for row in rows if row[0] > asked) if case["market"] == "rt" else next(row for row in rows if row[0] == asked)
    return {"lmp_usd_per_mwh": picked[1]}


def reserve(recording, case):
    """latestRoundData() and decimals() of the feed typed into the case, from the recorded replies; x 10^6 for micro-units."""
    answer = int(call_result(recording, "ethereum", case["feed"], "0xfeaf968c")[66:130], 16)
    decimals = int(call_result(recording, "ethereum", case["feed"], "0x313ce567"), 16)
    return {"attested_reserve": float(Fraction(answer * 10**6, 10**decimals))}


USD_FEEDS = {"eth": "0x5f4eC3Df9cbd43714FE2740f5E3616155c5b8419", "btc": "0xF4030086522a5bEEa4988F8cA5B36dbC97BeE88c"}  # Chainlink on Ethereum, 8 decimals


def pool_value(recording, case):
    """balanceOf(pool) of the two tokens typed into the case x their prices: usd = 1, eth / btc = the recorded feed, pool = the recorded slot0 price."""
    def held(token):
        return Fraction(int(call_result(recording, case["chain"], token, "0x70a08231" + case["pool"].lower()[2:].rjust(64, "0")), 16))
    amounts = [held(token) / 10**decimals for token, decimals, _ in case["sides"]]
    prices = [Fraction(1) if kind == "usd" else Fraction(int(call_result(recording, "ethereum", USD_FEEDS[kind], "0xfeaf968c")[66:130], 16), 10**8)
              if kind in USD_FEEDS else None for _, _, kind in case["sides"]]
    if None in prices:
        root = Fraction(int(call_result(recording, case["chain"], case["pool"], "0x3850c7bd")[2:66], 16), 2**96)
        token1_per_token0 = root * root * Fraction(10) ** (case["sides"][0][1] - case["sides"][1][1])
        prices = [prices[1] * token1_per_token0, prices[1]] if prices[0] is None else [prices[0], prices[0] / token1_per_token0]
    return {"liquidity_usd": round(float(sum(a * p for a, p in zip(amounts, prices, strict=True))), 2)}


def transit(_, case):
    """The range typed into the case from the carrier's page (quoted there); the far range when the case goes to Alaska or Hawaii."""
    low, high = case["published"]
    return {"transit_days_min": low, "transit_days_max": high}



# Card ranges typed in from the schemes' published IIN lists (longest prefix wins), and IBAN lengths of the countries the cases use.
CARD_RANGES = [("4", "4", "Visa"), ("51", "55", "Mastercard"), ("2221", "2720", "Mastercard"), ("34", "34", "American Express"), ("37", "37", "American Express"),
               ("6011", "6011", "Discover"), ("65", "65", "Discover"), ("3528", "3589", "JCB"), ("62", "62", "UnionPay")]
IBAN_SIZE = {"GB": 22, "DE": 22, "NO": 15, "FR": 27}


def payment(_, case):
    """Luhn by doubling every second digit from the right; IBAN as one big number mod 97; ABA with the 3-7-1 weights; a BIN by its range."""
    number, kind = case["number"].replace(" ", "").replace("-", ""), case["kind"]
    hits = sorted((len(low), name) for low, high, name in CARD_RANGES if number.isdigit() and int(low) <= int(number[:len(low)]) <= int(high))
    network = hits[-1][1] if hits else None
    named = {"network": network} if network else {}
    if kind == "bin":
        return {"valid": network is not None} | named
    if kind == "iban":
        moved = number[4:] + number[:4]
        found = {"valid": int("".join(c if c.isdigit() else str(ord(c) - 55) for c in moved)) % 97 == 1 and IBAN_SIZE[number[:2]] == len(number)}
        if "bank" in case:   # the check digits by trying all of them, the bank code as typed into the case
            whole = {pair: "".join(c if c.isdigit() else str(ord(c) - 55) for c in f"{number[4:]}{number[:2]}{pair}") for pair in (f"{n:02d}" for n in range(2, 99))}
            found |= {"check_digits_needed": next(pair for pair, digits in whole.items() if int(digits) % 97 == 1), "bank_code": case["bank"]}
        return found
    if kind == "aba":
        return {"valid": sum(int(d) * w for d, w in zip(number, [3, 7, 1] * 3, strict=True)) % 10 == 0}
    doubled = "".join(str(int(d) * 2) if i % 2 else d for i, d in enumerate(reversed(number)))
    sizes = {"Visa": (13, 16, 19), "Mastercard": (16,), "American Express": (15,)}.get(network, range(12, 20))
    return {"valid": sum(map(int, doubled)) % 10 == 0 and len(number) in sizes} | named


def uptime(recording, case):
    """From the figures typed into the case; for a status page, the union of the recorded major and critical incident windows in the period."""
    if "incidents_of" in case:
        rows = json.loads(next(held["body"] for key, held in recording["http"].items() if case["incidents_of"] in key))["incidents"]
        end = datetime.fromisoformat(recording["recorded_at"]) if case["period_end"] == "now" else datetime.fromisoformat(case["period_end"])
        start = datetime.fromisoformat(case["period_start"])
        spans = sorted((max(start, datetime.fromisoformat(r.get("started_at") or r["created_at"])), min(end, datetime.fromisoformat(r["resolved_at"])))
                       for r in rows if r["impact"] in ("major", "critical") and r["resolved_at"])
        down, reach = Fraction(0), start
        for low, high in spans:
            if high > max(low, reach):
                down += Fraction(int((high - max(low, reach)).total_seconds()), 60)
                reach = high
        return {"uptime_pct": round(float((1 - down / Fraction(int((end - start).total_seconds()), 60)) * 100), 6)}
    if "budget" in case:
        return {"error_budget_minutes": round(float((100 - Fraction(case["budget"][0])) / 100 * arithmetic(case["budget"][1])), 4)}
    if "stated" in case:
        up = Fraction(case["stated"])
    else:
        share = arithmetic(case["failed"]) / arithmetic(case["total"]) if "failed" in case else arithmetic(case["down_min"]) / arithmetic(case["period_min"])
        up = (1 - share) * 100
    return {"uptime_pct": round(float(up), 6)} | ({"compliant": up >= Fraction(case["target"])} if "target" in case else {})


def block_hashprice(recording, case):
    """Coinbase outputs of the recorded block x 86,400 x 10^15 / (difficulty x 2^32), and difficulty x 2^32 / 600 / 10^18."""
    if "second" in case:   # the same reward over the two difficulties
        first, last = (block_hashprice(recording, {"height": height}) for height in (case["height"], case["second"]))
        levels = [Fraction(str(next(body for held in recording["http"].values() if held["body"].startswith("{") and (body := json.loads(held["body"])).get("height") == height
                                    and "difficulty" in body)["difficulty"])) for height in (case["height"], case["second"])]
        return first | {"second_hashprice_sats_per_ph_day": last["hashprice_sats_per_ph_day"],
                        "difficulty_only_change_pct": round(float((levels[0] / levels[1] - 1) * 100), 6)}
    bodies = [json.loads(held["body"]) for key, held in recording["http"].items() if held["body"].startswith("{")]
    block = next(body for body in bodies if body.get("height") == case["height"] and "difficulty" in body)
    coinbase = next(body for body in bodies if body.get("status", {}).get("block_height") == case["height"] and body["vin"][0].get("is_coinbase"))
    hashes = Fraction(str(block["difficulty"])) * 2**32
    return {"hashprice_sats_per_ph_day": round(float(sum(out["value"] for out in coinbase["vout"]) * 86400 * 10**15 / hashes), 6),
            "hashrate_eh_s": round(float(hashes / 600 / 10**18), 6)}


def held_balance(recording, case):
    """eth_getBalance, or balanceOf(holder) on the token typed into the case, / 10^decimals typed into the case."""
    for request, answer in rpc_calls(recording, case["chain"]):
        if case.get("contract") is None and request["method"] == "eth_getBalance" and request["params"][0].lower() == case["holder"].lower():
            return {"balance": float(Fraction(int(answer["result"], 16), 10**18))}
        target = request["params"][0] if request["method"] == "eth_call" else {}
        if case.get("contract") and target.get("to", "").lower() == case["contract"].lower() and target["data"] == "0x70a08231" + case["holder"].lower()[2:].rjust(64, "0"):
            return {"balance": float(Fraction(int(answer["result"], 16), 10**case["decimals"]))}
    return None


def mail_lookup(recording, case):
    """The status line `dig` printed for the name and type of the case, saved when the case was recorded."""
    name, kind = case["dig"]
    return {"lookup_ok": re.search(r"status: (\w+)", recording["dig"][f"{name} {kind}"])[1] == "NOERROR"}


def policy_days(recording, case):
    """The number of days in the quote typed into the case, after checking that the quote is on the recorded page excerpt."""
    page = recording["pages"][case["page"]]
    assert any(case["quote"] in excerpt for excerpt in page["excerpts"]), case["quote"]
    return {"return_window_days": int(re.search(r"(\d+)[- ](?:calendar )?days?\b", case["quote"], re.I)[1])}


def tvl(recording, case):
    """A pool is the same sum as for depth-slippage; protocols and chains are read from the recorded lists."""
    if "pool" in case:
        return {"tvl_usd": pool_value(recording, case | {"chain": case["chain_read"]})["liquidity_usd"]}
    return laluan_kedua_3c.value_locked(recording, case)


PATHS = {"fx-midrate": fx, "dns-records": dig, "invoice-match": invoice, "po-check": purchase_order, "patch-check": patch, "test-regression": regression,
         "datacenter-pue": telemetry, "shipment-delay": shipment, "token-supply": supply, "tls-cert": certificate, "company-register": register, "wash-trading": wash,
         "sanctions-screen": listed, "document-seal": sealed, "ip-location": located, "validator-duty": validator, "weather": sky, "chain-proof": cross_chain,
         "product-code": product, "defi-yield": pool_rate, "text-overlap": copied_share, "fare-rules": ticket, "bin-stock": stock, "vuln-triage": triage,
         "cve-score": published_score, "macro-print": world_bank, "dependency-cve": advisories, "vendor-check": vat_register, "company-enrich": staff,
         "paper-search": search_totals, "gas-fee": gas, "filing-watch": filings, "grid-price": zone_price, "reserve-ratio": reserve, "depth-slippage": pool_value,
         "delivery-window": transit, "payment-id": payment, "sla-math": uptime, "hashprice": block_hashprice, "wallet-balance": held_balance, "mail-auth": mail_lookup,
         "return-window": policy_days, "tvl": tvl} | laluan_kedua_3c.PATHS | laluan_kedua_5.PATHS | laluan_kedua_r.PATHS
PARTS = (laluan_kedua_14, laluan_kedua_13, laluan_kedua_12, laluan_kedua_11, laluan_kedua_10, laluan_kedua_9, laluan_kedua_8, laluan_kedua_7, laluan_kedua_6, laluan_kedua_4b)


def expected(service, recording, case):
    """What the case should give, or None for a case that expects a refusal or a request for more input."""
    told = [figures for new, figures in (part.expected(service, recording, case) for part in PARTS if "verdict" not in case) if new]
    return None if "verdict" in case else told[0] if told else PATHS[service](recording, case)
