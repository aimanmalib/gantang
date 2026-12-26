"""Reserves behind a tokenized asset as its Chainlink Proof of Reserve feed attests them on Ethereum, at a numbered block."""
import datetime as dt
import re
from decimal import Decimal

from teras.balasan import missing, reply

VERSION = "1.0.0"
METHOD = ("The asset is found by its symbol, a listed name or its token contract. Its Proof of Reserve feed (listed in the configuration, each checked by "
          "description()) is read with latestRoundData() and decimals() through a public Ethereum RPC; the block number is read in the same moment. attested_reserve = "
          "the feed's answer / 10^decimals x 10^6, in micro-units of the underlying asset (BTC, ETH, USD, grams of gold, ounces of silver).")
WHY_DISTINCT = "Reads the attestation from the Proof of Reserve contract itself, names the block, the round's update time and the auditor kind, with nothing scraped."
EXAMPLE = "What reserves back WBTC according to its Proof of Reserve?"
ADDRESS = re.compile(r"\b0x[0-9a-fA-F]{40}\b")


def asset_of(text, rule):
    """(symbol, entry) of the asset the text names: a token contract, else the longest listed symbol or name; None when none is listed."""
    if m := ADDRESS.search(text):
        return next(((symbol, entry) for symbol, entry in rule["assets"].items() if entry.get("contract", "").lower() == m[0].lower()), (m[0], None))
    found = []
    for symbol, entry in rule["assets"].items():
        for name in [symbol, *entry["names"]]:
            if hit := re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text, re.I):
                found.append((-len(name), hit.start(), symbol))
    if found:
        symbol = min(found)[2]
        return symbol, rule["assets"][symbol]
    return None


def show(value):
    return f"{value:,.8f}".rstrip("0").rstrip(".")


async def answer(ask, client):
    rule = ask.options
    text = " ".join(part for part in (ask.get("asset"), ask.question) if part)
    found = asset_of(text, rule)
    if found is None:
        return missing([f"the asset (one of {', '.join(rule['assets'])}, or its token contract)"], EXAMPLE, METHOD)
    symbol, entry = found
    if entry is None:
        return reply(f"No Proof of Reserve feed is listed for the contract {symbol}. No reserve is given.", verdict="not_found", method=METHOD,
                     confidence="single", fields={"attested_reserve": None, "asset": symbol, "block": None, "source": None},
                     limitations=[f"Listed assets: {', '.join(rule['assets'])}."])
    head, head_reading = await client.rpc("ethereum", "eth_blockNumber", [])
    words, reading = await client.eth_call("ethereum", entry["feed"], "0xfeaf968c")  # latestRoundData()
    decimals_words, _ = await client.eth_call("ethereum", entry["feed"], "0x313ce567")  # decimals()
    if len(words) < 4 or not decimals_words or words[1] <= 0:
        return reply(f"The Proof of Reserve feed of {symbol} gave no reserve figure. No reserve is given.", verdict="not_found", method=METHOD,
                     confidence="single", fields={"attested_reserve": None, "asset": symbol, "block": None, "source": entry["feed"]},
                     evidence=[reading.evidence()], limitations=["A feed that answers nothing usable is not read as zero."])
    block = int(head, 16)
    reserve = Decimal(words[1]).scaleb(-decimals_words[0])
    updated = dt.datetime.fromtimestamp(words[3], dt.UTC)
    age_h = (client.now() - updated).total_seconds() / 3600
    notes = [f"The feed was last updated {age_h:.0f} hours ago, more than its heartbeat of {entry['heartbeat_h']} hours."] if age_h > entry["heartbeat_h"] else []
    unit = entry["unit"]
    text = f"The attested reserve of {symbol} is {show(reserve)} {unit} ({show(reserve * 10**6)} micro-units), at Ethereum block {block:,}."
    return reply(text, value=float(reserve * 10**6), unit=f"micro-{unit}", method=METHOD, confidence="partial" if notes else "single",
                 fields={"attested_reserve": float(reserve * 10**6), "asset": symbol, "block": str(block),
                         "source": f"Chainlink Proof of Reserve feed {entry['feed']} on Ethereum"},
                 reserve=float(reserve), reserve_unit=unit, updated_at=updated.isoformat().replace("+00:00", "Z"), attested_by=entry["kind"],
                 evidence=[reading.evidence(block=block, round_updated=updated.isoformat().replace("+00:00", "Z")), head_reading.evidence()],
                 limitations=[*notes, f"What the feed counts is set by its publisher ({entry['kind']}); the figure is the attestation, not an audit by this service.",
                              "The reserve is not compared with the token's supply: cross-chain reserves back tokens on several chains."])
