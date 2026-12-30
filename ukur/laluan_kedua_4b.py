"""Second path of the questions about the past (gas-fee, wallet-balance, tvl, grid-price, reserve-ratio). Same rule as ukur/laluan_kedua.py: nothing is imported from the
services or their helpers. Every function reads the recorded replies by itself."""
import base64
import io
import json
import re
import zipfile
from datetime import UTC, datetime
from fractions import Fraction
from urllib.parse import quote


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
    if "tron" in case:   # holder and contract as the bytes inside their base58 addresses
        data = "0x70a08231" + case["tron"][0].rjust(64, "0")
        raw = next(json.loads(row["body"])["result"] for key, row in recording["http"].items() if data in key and "0x" + case["tron"][1] in key)
        return {"balance": float(Fraction(int(raw, 16), 10**6))}
    if "solana_token" in case:   # bytes 64 to 72 of an SPL token account hold the amount, lowest byte first
        row = next(row for key, row in recording["http"].items() if "getAccountInfo" in key)
        data = base64.b64decode(json.loads(row["body"])["result"]["value"]["data"][0])
        return {"balance": float(Fraction(int.from_bytes(data[64:72], "little"), 10 ** case["solana_token"]))}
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


def past_supply(recording, case):
    """totalSupply() of the contract at the block of the case; the decimals are typed into the case."""
    raw = next(result for params, result in calls(recording, "eth_call", case["past"])
               if params[0]["to"].lower() == case["contract"].lower() and params[0]["data"] == "0x18160ddd" and result)
    return {"total_supply": float(Fraction(int(raw, 16), 10 ** case["decimals"]))}


def reserve(recording, case):
    """The round of the feed at the block of the case, or the two figures typed into the case."""
    if "stated" in case:
        return {"reserve_ratio": round(float(Fraction(case["stated"][0]) / Fraction(case["stated"][1])), 8), "attested_reserve": float(Fraction(case["stated"][0]) * 10**6)}
    if "raw" in case:
        return {"attested_reserve": float(Fraction(int(case["raw"][0]), 10 ** case["raw"][1]) * 10**6)}
    raw = next(result for params, result in calls(recording, "eth_call", case["past"]) if params[0]["to"].lower() == case["feed"].lower() and result)
    return {"attested_reserve": float(Fraction(int(raw[66:130], 16), 100))}   # 8 decimals, in millionths of a coin


def receipt_text(recording, case):
    if "tx_hash_read" in case:
        for key, row in recording["http"].items():
            if key.startswith("POST ") and "eth_getTransactionReceipt" in key and case["tx_hash_read"] in key and (held := json.loads(row["body"]).get("result")):
                fee = int(held["gasUsed"], 16) * int(held["effectiveGasPrice"], 16) + int(held.get("l1Fee") or "0x0", 16)
                return {"block_number": int(held["blockNumber"], 16), "fee_native": float(Fraction(fee, 10**18))}
    block, gas, price = (int(part, 16) for part in case["quoted"])
    return {"block_number": block, "fee_native": float(Fraction(gas * price, 10**18))}


def weekdays_taken(_, case):
    """Monday to Friday between the two days, counted by the number of the day in its week."""
    first, last = (datetime.fromisoformat(case[name]).toordinal() for name in ("shipped", "delivered"))
    return {"transit_days_min": case["terms"][0], "transit_days_max": case["terms"][1], "days_taken": sum((day - 1) % 7 < 5 for day in range(first + 1, last + 1))}


def days_used(_, case):
    return {"return_window_days": case["terms"], "days_used": (datetime.fromisoformat(case["back"]) - datetime.fromisoformat(case["bought"])).days}


def old_pool(recording, case):
    """balanceOf(pool) of the two tokens at the block of the case x their prices: 1 for a dollar token, else the answer of the feed at the Ethereum block of the case."""
    total = Fraction(0)
    for token, decimals, feed in case["sides"]:
        wanted = "0x70a08231" + case["pool"].lower()[2:].rjust(64, "0")
        raw = next(result for params, result in calls(recording, "eth_call", case["past"])
                   if params[0]["to"].lower() == token.lower() and params[0]["data"] == wanted and result)
        price = Fraction(1)
        if feed:
            round_data = next(result for params, result in calls(recording, "eth_call", case.get("feed_block", case["past"]))
                              if params[0]["to"].lower() == feed.lower() and params[0]["data"] == "0xfeaf968c" and result)
            price = Fraction(int(round_data[66:130], 16), 10**8)
        total += Fraction(int(raw, 16), 10**decimals) * price
    return {"liquidity_usd": round(float(total), 2)}


def old_rate(recording, case):
    """The last reading that carries the date of the case, percent x 100."""
    rows = next(json.loads(held["body"])["data"] for key, held in recording["http"].items() if key.endswith(f"/chart/{case['chart']}"))
    last = max((row for row in rows if row["timestamp"].startswith(case["day"])), key=lambda row: row["timestamp"])
    return {"supply_apy": float(round(Fraction(str(last["apyBase"])) * 100, 2))}


def yield_figures(recording, case):
    """A stated APR compounded in whole numbers, or the last readings of two days, percent x 100, and their difference."""
    if "apr" in case:
        rate, times = Fraction(case["apr"][0]) / 100, case["apr"][1]
        return {"supply_apy": float(round(((1 + rate / times) ** times - 1) * 10000, 2))}
    if "days" not in case:
        return old_rate(recording, case)
    first, last = (old_rate(recording, case | {"day": day})["supply_apy"] for day in case["days"])
    return {"supply_apy": last, "difference_bps": round(last - first, 2)}


def old_sky(recording, case):
    """Highest and lowest hour, and the sum of the precipitation, of the recorded table for the days of the case."""
    table = next(json.loads(held["body"])["hourly"] for key, held in recording["http"].items()
                 if f"start_date {case['first']}" in key and f"end_date {case['last']}" in key and f"latitude {case['north']}" in key)
    return {"temp_max_c": max(table["temperature_2m"]), "temp_min_c": min(table["temperature_2m"]),
            "precipitation_mm": float(round(sum(Fraction(str(part)) for part in table["precipitation"]), 1))}


def found_by_title(recording, case):
    """The largest count of the three indexes for exactly this title."""
    held = [row["body"] for key, row in recording["http"].items() if re.search(rf"[ 2]{re.escape(quote(case['title'], safe=' '))}(?:&|%22&)", key)]
    counts = [re.search(r'(?:"total-results":|"hitCount":|totalResults>)(\d+)', body) for body in held]
    return {"total_matches": max(int(count[1]) for count in counts if count)}


def by_facts(_, case):
    """The definition: one owner on both sides and a second sign = wash trading; one of the two = likely; a single other sign says little."""
    owner, others = case["facts"]
    return {"verdict": "wash_trading" if owner and others else "likely_wash_trading" if owner or others > 1 else "inconclusive"}


NEW = {"wash-trading": (("facts",), by_facts),
       "paper-search": (("title",), found_by_title), "depth-slippage": (("past",), old_pool),
       "defi-yield": (("chart", "apr"), yield_figures), "weather": (("first",), old_sky),
       "token-supply": (("past",), past_supply), "reserve-ratio": (("past", "stated", "raw"), reserve), "return-window": (("terms",), days_used),
       "tx-receipt": (("quoted", "tx_hash_read"), receipt_text), "delivery-window": (("terms",), weekdays_taken),
       "gas-fee": (("past", "sum", "wei"), fee), "wallet-balance": (("past", "raw", "bitcoin", "tron", "solana_token"), balance), "tvl": (("history",), past_value),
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
