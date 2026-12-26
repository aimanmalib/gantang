"""Reserves behind a tokenized asset as its Chainlink Proof of Reserve feed attests them on Ethereum, at a numbered block."""
import datetime as dt
import re
from decimal import Decimal

from teras import lalu
from teras.balasan import missing, reply
from teras.nisbah import stated

VERSION = "1.1.0"
METHOD = ("The asset is found by its symbol, a listed name or its token contract. Its Proof of Reserve feed (listed in the configuration, each checked by "
          "description()) is read with latestRoundData() and decimals() through a public Ethereum RPC; the block number is read in the same moment. attested_reserve = "
          "the feed's answer / 10^decimals x 10^6, in micro-units of the underlying asset (BTC, ETH, USD, grams of gold, ounces of silver). A block or day the "
          "question names is read at that block from an archive node. With a reserve and a supply stated in the question, reserve ratio = reserve / supply.")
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


async def attested(client, entry, past):
    """(the feed's round, its decimals, block, [readings]) now, or at the block of the past moment asked."""
    if past is None:
        head, seen = await client.rpc("ethereum", "eth_blockNumber", [])
        words, reading = await client.eth_call("ethereum", entry["feed"], "0xfeaf968c")  # latestRoundData()
        block = int(head, 16)
    else:
        block, seen = (past.block, None) if past.block is not None else await lalu.block_of(client, "ethereum", past.moment)
        raw, reading = await lalu.read(client, "ethereum", "eth_call", [{"to": entry["feed"], "data": "0xfeaf968c"}, hex(block)], past=True)
        words = [int(raw[at:at + 64], 16) for at in range(2, len(raw) - 63, 64)]
    decimals, _ = await client.eth_call("ethereum", entry["feed"], "0x313ce567")  # decimals()
    return words, decimals, block, [held for held in (reading, seen) if held]


def from_figures(found, symbol):
    """The reply for a question that states a reserve and a supply."""
    ratio = found.reserve / found.supply * 100
    full = found.reserve >= found.supply
    lead = f"{'Yes, fully backed' if full else 'No, not fully backed'}: " if found.yes_no else ""
    text = lead + f"the reserve ratio is {ratio:.4g} % ({show(found.reserve)} / {show(found.supply)})."
    return reply(text[0].upper() + text[1:], value=float(round(ratio, 6)), unit="%", method=METHOD, confidence="computed",
                 fields={"attested_reserve": float(found.reserve * 10**6), "asset": symbol, "block": None, "source": "figures given in the question"},
                 reserve_ratio=float(round(ratio / 100, 8)), fully_backed=full, limitations=["Computed from the figures in the question; no attestation was read."])


def show(value):
    return f"{value:,.8f}".rstrip("0").rstrip(".")


async def answer(ask, client):
    rule = ask.options
    text = " ".join(part for part in (ask.get("asset"), ask.question) if part)
    found = asset_of(text, rule)
    if figures := stated(ask.question):
        return from_figures(figures, found[0] if found else ask.get("asset") or None)
    if found is None:
        return missing([f"the asset (one of {', '.join(rule['assets'])}, or its token contract)"], EXAMPLE, METHOD)
    symbol, entry = found
    if entry is None:
        return reply(f"No Proof of Reserve feed is listed for the contract {symbol}. No reserve is given.", verdict="not_found", method=METHOD,
                     confidence="single", fields={"attested_reserve": None, "asset": symbol, "block": None, "source": None},
                     limitations=[f"Listed assets: {', '.join(rule['assets'])}."])
    past = lalu.asked(ask.question, client.now())
    words, decimals_words, block, (reading, *others) = await attested(client, entry, past)
    if len(words) < 4 or not decimals_words or words[1] <= 0:
        return reply(f"The Proof of Reserve feed of {symbol} gave no reserve figure. No reserve is given.", verdict="not_found", method=METHOD,
                     confidence="single", fields={"attested_reserve": None, "asset": symbol, "block": None, "source": entry["feed"]},
                     evidence=[reading.evidence()], limitations=["A feed that answers nothing usable is not read as zero."])
    reserve = Decimal(words[1]).scaleb(-decimals_words[0])
    updated = dt.datetime.fromtimestamp(words[3], dt.UTC)
    age_h = (client.now() - updated).total_seconds() / 3600
    late = past is None and age_h > entry["heartbeat_h"]
    notes = [f"The feed was last updated {age_h:.0f} hours ago, more than its heartbeat of {entry['heartbeat_h']} hours."] if late else []
    unit = entry["unit"]
    text = f"The attested reserve of {symbol} {'was' if past else 'is'} {show(reserve)} {unit} ({show(reserve * 10**6)} micro-units), at Ethereum block {block:,}."
    return reply(text, value=float(reserve * 10**6), unit=f"micro-{unit}", method=METHOD, confidence="partial" if notes else "single",
                 fields={"attested_reserve": float(reserve * 10**6), "asset": symbol, "block": str(block),
                         "source": f"Chainlink Proof of Reserve feed {entry['feed']} on Ethereum"},
                 reserve=float(reserve), reserve_unit=unit, updated_at=updated.isoformat().replace("+00:00", "Z"), attested_by=entry["kind"],
                 evidence=[reading.evidence(block=block, round_updated=updated.isoformat().replace("+00:00", "Z")), *(held.evidence() for held in others)],
                 limitations=[*notes, f"What the feed counts is set by its publisher ({entry['kind']}); the figure is the attestation, not an audit by this service.",
                              "The reserve is not compared with the token's supply: cross-chain reserves back tokens on several chains."])
