"""What an address held, or how many transactions it had sent, at one past block: read from an archive node, in Gwei."""

import re
from decimal import Decimal

from teras import ens, evm, lalu
from teras.balasan import missing, reply
from teras.klien import SourceDown
from teras.silang import checksum

VERSION = "1.0.0"
METHOD = (
    "eth_getBalance and eth_getTransactionCount for the address, both at the block asked, from a public archive node of the chain; the second node is asked when the first "
    "has no state for that block. balance_gwei = wei / 10^9; tx_count is the account's nonce after that block. Without a block the newest one is read and named."
)
WHY_DISTINCT = (
    "Reads the state as it was after the block asked, from an archive node, not today's balance, and compares it with the figure the question claims."
)
EXAMPLE = "What was the balance of 0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045 on Ethereum at block 18000000?"
BLOCK = re.compile(r"\b(?:block|height)(?:\s+(?:number|height|no\.?))?\s*[:=#]?\s*(\d{1,3}(?:,\d{3})+|\d+|0x[0-9a-f]+)\b|#\s?(\d{4,})\b", re.I)
COUNT = re.compile(
    r"\b(?:nonce|tx[_ ]?count|(?:how many|number of|count of)\s+(?:\w+\s+){0,2}(?:transactions?|txs?|txns?)|transactions?\s+(?:count|sent|had))\b", re.I
)
CLAIM = re.compile(r"(?<![\w.,])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*(gwei|wei|eth|ether|matic|pol)\b", re.I)
UNITS = {"wei": Decimal("1e-9"), "gwei": Decimal(1)}
CLOSE = Decimal("0.001")  # a claim written with a few digits agrees when it is this close, as a share


def show(value):
    return f"{value:,.9f}".rstrip("0").rstrip(".")


def written(text):
    return int(text, 16) if text.lower().startswith("0x") else int(text.replace(",", ""))


def block_in(ask):
    """The block asked, None for the newest one; raises ValueError on something that is no block number."""
    if given := ask.get("block"):
        return None if given.lower() == "latest" else written(given)
    found = BLOCK.search(evm.ADDRESS.sub(" ", ask.question))
    return written(found[1] or found[2]) if found else None


async def read(client, sources, address, block):
    """(wei, nonce, reading) from the first node that has the state of the block."""
    failed = None
    for source in sources:
        try:
            wei, reading = await client.rpc(source, "eth_getBalance", [address, hex(block)])
            count, _ = await client.rpc(source, "eth_getTransactionCount", [address, hex(block)])
            if wei is None or count is None:
                raise SourceDown("the node returned no state for this block")
            return int(wei, 16), int(count, 16), reading
        except SourceDown as reason:
            failed = reason
    raise SourceDown(f"no archive node gave the state at block {block:,} ({failed})")


def claimed(text, native, gwei):
    """(claim as written, whether it agrees), or None. A claim counts only with a unit."""
    found = CLAIM.search(BLOCK.sub(" ", text))
    if not found:
        return None
    value = Decimal(found[1].replace(",", "")) * UNITS.get(found[2].lower(), Decimal(10**9))
    return f"{found[1]} {found[2] if found[2].lower() in UNITS else native}", abs(value - gwei) <= max(gwei, value) * CLOSE


async def answer(ask, client):
    text = " ".join(part for part in (ask.get("chain"), ask.question) if part)
    chain, nodes = evm.chain_in(text) or lalu.chain_in("", ask.get("chain")), ask.options["nodes"]
    other = evm.other_chain(text) if chain is None else None
    if other or (chain is None and ask.get("chain")) or (chain and chain not in nodes):
        return missing(
            [f"a chain this service reads ({', '.join(name.capitalize() for name in nodes)}); {other or chain or ask.get('chain')} is not one of them"],
            EXAMPLE,
            METHOD,
        )
    notes = [] if chain else [f"No chain was named, so {evm.settings()['default_chain'].capitalize()} is used."]
    chain = chain or evm.settings()["default_chain"]
    given = ask.get("address") or ask.question
    found, name = evm.ADDRESS.search(given), ens.NAME.search(given)
    if not found and not name:
        return missing(["the address (0x followed by 40 hex digits) or ENS name"], EXAMPLE, METHOD)
    try:
        block = block_in(ask)
    except ValueError:
        return missing([f"the block as a whole number ({ask.get('block')[:40]} is not one)"], EXAMPLE, METHOD)
    head, _ = await evm.head(client, chain)
    if block is None:
        block = head
        notes.append("No block was named, so the newest block is used.")
    if block > head:
        return missing([f"a block that exists (the newest on {chain.capitalize()} is {head:,}; {block:,} is not there yet)"], EXAMPLE, METHOD)
    address = found.group() if found else None
    if not address:
        ens_head = head if chain == "ethereum" else (await evm.head(client, "ethereum"))[0]
        try:
            address, reason = await ens.resolve(client, name[1], ens_head)
        except ens.NotAscii:
            address, reason = None, f"{name[1]} is not plain ASCII and is not normalised here"
        if not address:
            return missing([f"an address ({reason})"], EXAMPLE, METHOD)
        notes.append(f"{name[1]} is resolved with today's ENS record, not the record at that block.")
    address = checksum(address.lower()[2:])
    wei, count, reading = await read(client, nodes[chain], address, block)
    native, gwei = evm.settings()["chains"][chain]["native"], Decimal(wei).scaleb(-9)
    metric = ask.get("metric").lower()
    wants_count = metric in ("tx_count", "nonce") or (not metric and bool(COUNT.search(ask.question)))
    where = f"on {chain.capitalize()} at block {block:,}"
    held = f"{address} held {show(gwei)} Gwei ({show(gwei.scaleb(-9))} {native}) {where}"
    claim = None if wants_count else claimed(ask.question, native, gwei)
    if wants_count:
        sentence = f"{address} had sent {count:,} transaction{'s' * (count != 1)} {where}."
    elif claim:
        sentence = f"Yes, {held}." if claim[1] else f"No, not {claim[0]}: {held}."
    else:
        sentence = f"{held}."
    return reply(
        sentence,
        value=count if wants_count else float(gwei),
        unit="transactions" if wants_count else "Gwei",
        method=METHOD,
        confidence="partial" if notes else "single",
        fields={"balance_gwei": float(gwei), "address": address, "block": str(block), "chain": chain, "tx_count": count},
        balance_wei=str(wei),
        matches_claim=claim[1] if claim else None,
        evidence=[reading.evidence(block=block)],
        limitations=[
            *notes,
            "The state after the block named, not today's.",
            "tx_count of a contract counts the contracts it created, not the calls it received.",
        ],
    )
