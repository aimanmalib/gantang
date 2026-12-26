"""Bitcoin hashprice at a block: what one PH/s of hashing earns in a day at that block's reward (subsidy + fees) and difficulty."""
import re
from decimal import Decimal

from teras.balasan import missing, reply
from teras.klien import SourceDown

VERSION = "1.0.0"
METHOD = ("The block at the height asked is read from the mempool.space Esplora API (Blockstream's as fallback): its difficulty, time and coinbase "
          "transaction. reward = the coinbase outputs (subsidy + the block's fees, in sats). hashprice = reward x 86,400 s x 10^15 / (difficulty x 2^32), "
          "the sats one PH/s earns in a day when every block pays that reward at that difficulty. Implied hashrate = difficulty x 2^32 / 600 s. USD = "
          "hashprice x the BTC/USD price mempool.space reports for the block's hour.")
WHY_DISTINCT = ("Computes hashprice from the block itself (coinbase outputs and difficulty), shows the subsidy and fee parts, the implied hashrate and "
                "the USD value at that hour.")
EXAMPLE = "What was the Bitcoin hashprice at block 880000?"
TWO_32 = Decimal(2) ** 32
PH_DAY = Decimal(86400) * Decimal(10) ** 15


def show(value, places=2):
    text = f"{value:,.{places}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def height_in(ask, rule):
    given = re.sub(r"[,\s]", "", str(ask.get("block_height")))
    if given:
        return int(given) if given.isdigit() else None
    m = re.search(rule["block_words"], ask.question, re.I)
    if m:
        return int(m[1].replace(",", ""))
    return "tip" if re.search(rule["topic_words"], ask.question, re.I) else ""


async def answer(ask, client):
    rule = ask.options
    height = height_in(ask, rule)
    if height is None:
        return missing([f"a block height written in digits ({ask.get('block_height')} is not one)"], EXAMPLE, METHOD)
    if height == "":
        return missing(["the Bitcoin block height"], EXAMPLE, METHOD)
    notes = []
    if height == "tip":
        tip = await client.fetch("esplora-tip", fresh=True)
        height = int(tip.body.decode().strip())
        notes.append(f"No block height was given, so the newest block, {height}, is used.")
    found = await client.fetch("esplora", path=f"/block-height/{height}", empty=(400, 404))
    block_hash = found.body.decode().strip()
    if not re.fullmatch(r"[0-9a-f]{64}", block_hash):
        return reply(f"No hashprice: Bitcoin has no block at height {height} yet.", verdict="not_found", method=METHOD, confidence="single",
                     fields={"block_height": height, "hashprice_sats_per_ph_day": None, "hashrate_eh_s": None, "hashprice_usd_per_ph_day": None},
                     evidence=[found.evidence()], limitations=["A height above the chain tip has no block."])
    block = (await client.fetch("esplora", path=f"/block/{block_hash}")).json()
    coinbase_id = (await client.fetch("esplora", path=f"/block/{block_hash}/txid/0")).body.decode().strip()
    coinbase = await client.fetch("esplora", path=f"/tx/{coinbase_id}")
    reward = sum(int(out["value"]) for out in coinbase.json()["vout"])
    subsidy = rule["first_subsidy_sats"] >> (height // rule["halving_interval"]) if height // rule["halving_interval"] < 64 else 0
    difficulty = Decimal(str(block["difficulty"]))
    hashes = difficulty * TWO_32
    hashprice = Decimal(reward) * PH_DAY / hashes
    hashrate = hashes / 600 / Decimal(10) ** 18
    usd = price = None
    evidence = [coinbase.evidence(block_hash=block_hash)]
    try:
        quote = await client.fetch("btc-price", params={"currency": "USD", "timestamp": block["timestamp"]})
        prices = quote.json().get("prices") or []
        if prices and prices[0].get("USD"):
            price = Decimal(str(prices[0]["USD"]))
            usd = hashprice * price / Decimal(10) ** 8
            evidence.append(quote.evidence())
    except SourceDown:  # the price is extra; the hashprice in sats stands without it
        notes.append("No BTC/USD price could be read, so no dollar figure is given.")
    text = (f"The Bitcoin hashprice at block {height} was {show(hashprice)} sats per PH/s per day"
            + (f" (${show(usd)} at ${show(price, 0)} per BTC)." if usd is not None else "."))
    text += f" The block paid {show(Decimal(reward) / 10**8, 8)} BTC ({show(Decimal(subsidy) / 10**8, 8)} subsidy + fees) at difficulty {show(difficulty, 0)}."
    return reply(text, value=float(round(hashprice, 6)), unit="sats per PH/s per day", method=METHOD, confidence="partial" if notes else "single",
                 fields={"hashprice_sats_per_ph_day": float(round(hashprice, 6)), "block_height": height, "hashrate_eh_s": float(round(hashrate, 6)),
                         "hashprice_usd_per_ph_day": None if usd is None else float(round(usd, 6))},
                 reward_sats=reward, subsidy_sats=subsidy, fees_sats=reward - subsidy, difficulty=float(difficulty), block_time=block["timestamp"],
                 block_hash=block_hash, btc_usd=None if price is None else float(price), evidence=evidence,
                 limitations=[*notes, "One block's fees: hashprice indexes that average a day of blocks differ by the fee swings between blocks.",
                              "Implied hashrate assumes the 600-second block target; the real rate around that block may differ."])
