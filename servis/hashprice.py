"""Bitcoin hashprice at a block: what one PH/s of hashing earns in a day at that block's reward (subsidy + fees) and difficulty."""
import re
from decimal import Decimal

from teras.balasan import missing, reply
from teras.klien import SourceDown

VERSION = "1.1.1"
METHOD = ("The block at the height asked is read from the mempool.space Esplora API (Blockstream's as fallback): its difficulty, time and coinbase "
          "transaction. reward = the coinbase outputs (subsidy + the block's fees, in sats). hashprice = reward x 86,400 s x 10^15 / (difficulty x 2^32), "
          "the sats one PH/s earns in a day when every block pays that reward at that difficulty. Implied hashrate = difficulty x 2^32 / 600 s. USD = "
          "hashprice x the BTC/USD price mempool.space reports for the block's hour. With a network hashrate or difficulty stated in the question, no block is "
          "read: hashprice = reward x blocks per day (144, or 86,400 x hashrate / (difficulty x 2^32)) / hashrate.")
WHY_DISTINCT = ("Computes hashprice from the block itself (coinbase outputs and difficulty), shows the subsidy and fee parts, the implied hashrate and "
                "the USD value at that hour.")
EXAMPLE = "What was the Bitcoin hashprice at block 880000?"
TWO_32 = Decimal(2) ** 32
PH_DAY = Decimal(86400) * Decimal(10) ** 15


def show(value, places=2):
    text = f"{value:,.{places}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


NUMBER = r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
HASHRATE = re.compile(rf"{NUMBER}\s*(EH|ZH)(?:/s|ash)?", re.I)
DIFFICULTY = re.compile(rf"\bdifficulty\b\D{{0,20}}{NUMBER}\s*(T|trillion)?\b", re.I)
PRICE = re.compile(rf"[$]\s?{NUMBER}\s*(k)?\b", re.I)
REWARD = re.compile(rf"\b(?:reward|subsidy)\b\D{{0,20}}{NUMBER}\s*BTC|{NUMBER}\s*BTC\s+(?:block\s+)?(?:reward|subsidy)|{NUMBER}\s*BTC\s+per\s+block", re.I)
FEES = (re.compile(rf"\bfees?\b\D{{0,20}}{NUMBER}\s*BTC", re.I),   # "3.125 BTC plus fees" is no figure for the fees
        re.compile(rf"{NUMBER}\s*BTC\s+(?:in\s+|of\s+)?(?:(?!(?:plus|and|excluding|excl|without|before|not)\b)\w+\s+)?fees?\b", re.I))


# The amount of such a question is the whole reward.
WITH_FEES = re.compile(r"(?<!not )(?<!without )\b(?:includ(?:es?|ing)|incl\.?|inclusive\s+of|of\s+which)(?=(?:[^.?!;]|\.\d){0,40}\bfees?\b)"
                       r"|(?<!no )(?<!without )\bfees?\s+(?:are\s+)?(?:already\s+)?includ", re.I)
AMOUNT = re.compile(rf"{NUMBER}\s*BTC\b", re.I)
BLOCKS = re.compile(rf"{NUMBER}\s+blocks\s+(?:a|per|each|every)\s+day\b", re.I)


def whole_reward(question):
    """The amount in BTC that the question says already holds the fees ("pays 3.2 BTC including fees"), or None."""
    held = WITH_FEES.search(question)
    if not held:
        return None
    found = list(AMOUNT.finditer(question))
    return next((match for match in reversed(found) if match.start() < held.start()), found[0] if found else None)


def number(match):
    return Decimal(next(part for part in match.groups() if part and part[0].isdigit()).replace(",", ""))


def from_figures(question, rule):
    """The reply for a network hashrate or difficulty that the question states, or None."""
    rate, hard = HASHRATE.search(question), DIFFICULTY.search(question)
    if not rate and not hard:
        return None
    if rate:
        petahash = number(rate) * (10**6 if rate[2].upper() == "ZH" else 1000)
    else:
        petahash = number(hard) * (10**12 if hard[2] else 1) * TWO_32 / 600 / Decimal(10) ** 15
    whole, dollars, daily = whole_reward(question), PRICE.search(question), BLOCKS.search(question)
    paid, fees = whole or REWARD.search(question), None if whole else next(filter(None, (form.search(question) for form in FEES)), None)
    blocks = number(daily) if daily else Decimal(144)
    reward = (number(paid) if paid else Decimal(rule["subsidy_now_btc"])) + (number(fees) if fees else 0)
    sats = reward * 10**8 * blocks / petahash
    usd = sats * number(dollars) * (1000 if dollars[2] else 1) / 10**8 if dollars else None
    text = f"The hashprice is {show(sats)} sats per PH/s per day" + (f" (${show(usd)})" if usd is not None else "") + (
        f": {show(reward, 8)} BTC per block{' (fees included)' if whole else ''} x {show(blocks)} blocks a day over {show(petahash / 1000)} EH/s.")
    notes = ([] if paid else [f"No block reward was given, so the subsidy of {rule['subsidy_now_btc']} BTC is used."])
    notes += ([] if fees or whole else ["No fees were given; none are counted."])
    return reply(text, value=float(round(sats, 6)), unit="sats per PH/s per day", method=METHOD, confidence="partial" if not paid else "computed",
                 fields={"hashprice_sats_per_ph_day": float(round(sats, 6)), "block_height": None, "hashrate_eh_s": float(round(petahash / 1000, 6)),
                         "hashprice_usd_per_ph_day": None if usd is None else float(round(usd, 6))},
                 limitations=[*notes, f"Computed from the figures in the question at {show(blocks)} blocks a day; no block was read."])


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
    if height in ("", "tip") and (computed := from_figures(ask.question, rule)):
        return computed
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
