"""Balances on chains without EVM addresses: Bitcoin through an Esplora explorer, Solana through a public RPC. Now only: neither gives an old balance without a key."""

import re
from decimal import Decimal

BITCOIN = re.compile(r"(?<![\w])(?:bc1[02-9ac-hj-np-z]{11,87}|[13][1-9A-HJ-NP-Za-km-z]{25,34})(?![\w])")
SOLANA = re.compile(r"(?<![\w])[1-9A-HJ-NP-Za-km-z]{32,44}(?![\w])")


def place(text, given):
    """("bitcoin" | "solana", address or "") when the chain is named, or a Bitcoin address stands in the text; else None."""
    word = given.strip().lower()
    if re.search(r"\b(?:bitcoin|btc)\b", word) or (not word and re.search(r"\bbitcoin\b", text, re.I) and not re.search(r"0x[0-9a-f]{40}", text, re.I)):
        found = BITCOIN.search(text)
        return "bitcoin", found.group() if found else ""
    if re.search(r"\b(?:solana|sol)\b", word) or (not word and re.search(r"\bsolana\b", text, re.I)):
        found = SOLANA.search(text)
        return "solana", found.group() if found else ""
    found = BITCOIN.search(text) if not word else None
    return ("bitcoin", found.group()) if found and not re.search(r"0x[0-9a-f]{40}", text, re.I) else None


async def balance(client, chain, address):
    """(amount, symbol, raw units, decimals, as_of, reading) or None when the explorer does not know such an address."""
    if chain == "bitcoin":
        reading = await client.fetch("esplora-address", path=f"/{address}", empty=400)
        held = reading.json().get("chain_stats") if reading.body.startswith(b"{") else None
        if held is None:
            return None
        raw = held["funded_txo_sum"] - held["spent_txo_sum"]
        return Decimal(raw).scaleb(-8), "BTC", raw, 8, f"the confirmed chain at {reading.retrieved_at}", reading
    result, reading = await client.rpc("solana", "getBalance", [address])
    if not isinstance(result, dict):
        return None
    return Decimal(result["value"]).scaleb(-9), "SOL", result["value"], 9, f"slot {result['context']['slot']}", reading
