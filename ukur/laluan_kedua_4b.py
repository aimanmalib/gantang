"""Second path of the questions about the past (gas-fee, wallet-balance, tvl, grid-price, reserve-ratio). Same rule as ukur/laluan_kedua.py: nothing is imported from the
services or their helpers. Every function reads the recorded replies by itself."""
import base64
import io
import json
import zipfile
from datetime import UTC, datetime
from fractions import Fraction


def calls(recording, method, block):
    """The results of the recorded JSON-RPC calls of one method that carry the block, (parameters, result).
    No two cases of a service use the same block on two chains."""
    for key, held in sorted(recording["http"].items()):
        if not key.startswith("POST ") or "body" not in held:
            continue
        request = key.split(" ", 2)[2]
        request = json.loads(request)
        if request["method"] == method and hex(block) in request["params"]:
            yield request["params"], json.loads(held["body"]).get("result")


def past_fee(recording, case):
    """Base fee of the block, plus the tip in the middle of its transactions, from the fee history of that single block."""
    history = next(result for _, result in calls(recording, "eth_feeHistory", case["past"]) if result)
    wei = int(history["baseFeePerGas"][0], 16) + (int(history["reward"][0][0], 16) if case["part"] == "both" else 0)
    return {"gas_price_gwei": round(float(Fraction(wei, 10**9)), 9)}


def fee(recording, case):
    if "past" in case:
        return past_fee(recording, case)
    if "sum" in case:
        return {"gas_price_gwei": float(sum(Fraction(part) for part in case["sum"]))}
    return {"gas_price_gwei": float(Fraction(int(case["wei"], 16), 10**9))}


def balance(recording, case):
    if "raw" in case:
        return {"balance": float(Fraction(int(case["raw"][0], 16), 10 ** case["raw"][1]))}
    if "bitcoin" in case:
        held = json.loads(next(row["body"] for key, row in recording["http"].items() if f"/address/{case['bitcoin']}" in key))["chain_stats"]
        return {"balance": float(Fraction(held["funded_txo_sum"] - held["spent_txo_sum"], 10**8))}
    if "contract" not in case:
        wei = next(result for params, result in calls(recording, "eth_getBalance", case["past"]) if params[0].lower() == case["holder"].lower() and result)
        return {"balance": float(Fraction(int(wei, 16), 10**18))}
    wanted = "0x70a08231" + case["holder"].lower()[2:].rjust(64, "0")
    raw = next(result for params, result in calls(recording, "eth_call", case["past"])
               if params[0]["to"].lower() == case["contract"].lower() and params[0]["data"] == wanted and result)
    return {"balance": float(Fraction(int(raw, 16), 10 ** case["decimals"]))}


def past_value(recording, case):
    """The last daily figure not after 00:00 UTC of the day, in the history of the slug (or, with "on", of its part on that chain) or of the chain."""
    until = datetime.fromisoformat(case["day"]).replace(tzinfo=UTC).timestamp()
    key, body = next((key, json.loads(held["body"])) for key, held in recording["http"].items() if key.endswith((f"/protocol/{case['history']}", f"Tvl/{case['history']}")))
    if "/historicalChainTvl/" in key:
        rows = [(row["date"], row["tvl"]) for row in body]
    else:
        rows = [(row["date"], row["totalLiquidityUSD"]) for row in (body["chainTvls"][case["on"]] if "on" in case else body)["tvl"]]
    value = round([figure for day, figure in rows if day <= until][-1], 2)
    return {"chain_tvl_usd": value} if "on" in case else {"tvl_usd": value}


def unzipped(held, start=""):
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(held["b64"]))) as archive:
        return archive.read(next(name for name in archive.namelist() if name.startswith(start))).decode()


def price(recording, case):
    if "parts" in case:
        return {"lmp_usd_per_mwh": float(sum(Fraction(part) for part in case["parts"]))}
    if "node" in case:   # columns: start, ..., node, ..., type, ..., price before the last
        for key, held in recording["http"].items():
            if "oasis.caiso.com" in key and "b64" in held:
                for line in unzipped(held).splitlines():
                    cells = line.split(",")
                    if cells[0] == case["begins"] and case["node"] in cells and "LMP" in cells:
                        return {"lmp_usd_per_mwh": float(cells[-2])}
    if "area" in case:
        rows = [row for key, held in recording["http"].items() if "elering" in key for row in json.loads(held["body"])["data"][case["area"]]]
        return {"value": next(row["price"] for row in rows if row["timestamp"] == case["at"])}
    return None


def archived_zone(recording, case):
    """The row of the day's file inside the recorded archive of its month."""
    day = datetime.fromisoformat(case["day"])
    held = next(held for key, held in recording["http"].items() if f"{day:%Y%m}01damlbmp_zone_csv.zip" in key)
    wanted = f'"{day:%m/%d/%Y} {case["time"]}","{case["zone"]}"'
    line = next(line for line in unzipped(held, f"{day:%Y%m%d}").splitlines() if line.startswith((wanted, wanted.replace('"', ""))))
    return {"lmp_usd_per_mwh": float(line.split(",")[3])}


def reserve(recording, case):
    """The round of the feed at the block of the case, or the two figures typed into the case."""
    if "stated" in case:
        return {"reserve_ratio": round(float(Fraction(case["stated"][0]) / Fraction(case["stated"][1])), 8), "attested_reserve": float(Fraction(case["stated"][0]) * 10**6)}
    raw = next(result for params, result in calls(recording, "eth_call", case["past"]) if params[0]["to"].lower() == case["feed"].lower() and result)
    return {"attested_reserve": float(Fraction(int(raw[66:130], 16), 100))}   # 8 decimals, in millionths of a coin


def days_used(_, case):
    return {"return_window_days": case["terms"], "days_used": (datetime.fromisoformat(case["back"]) - datetime.fromisoformat(case["bought"])).days}


NEW = {"reserve-ratio": (("past", "stated"), reserve), "return-window": (("terms",), days_used),
       "gas-fee": (("past", "sum", "wei"), fee), "wallet-balance": (("past", "raw", "bitcoin"), balance), "tvl": (("history",), past_value),
       "grid-price": (("node", "area", "parts"), price)}


def expected(service, recording, case):
    """(True, figures) for a case of this file, else (False, None)."""
    if service == "url-lists" and "stated" in case:
        return True, {"detections": case["stated"], "safe": case["stated"] == 0}
    if service == "grid-price" and "zone" in case and not any(case["day"].replace("-", "") + kind in key and held["status"] == 200
                                                              for kind in ("damlbmp_zone.csv", "realtime_zone.csv") for key, held in recording["http"].items()):
        return True, archived_zone(recording, case)
    marks, path = NEW.get(service, ((), None))
    return (True, path(recording, case)) if any(mark in case for mark in marks) else (False, None)
