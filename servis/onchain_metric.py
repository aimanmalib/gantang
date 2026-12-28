"""What an address held, or how many transactions it had sent, at one past block: read from an archive node, in Gwei."""

import re
from decimal import Decimal

from teras import ens, evm, lalu
from teras.balasan import missing, reply
from teras.klien import SourceDown
from teras.silang import checksum

VERSION = "1.1.0"
METHOD = (
    "eth_getBalance and eth_getTransactionCount for the address, both at the block asked, from a public archive node of the chain; the second node is asked when the first "
    "has no state for that block. balance_gwei = wei / 10^9; tx_count is the account's nonce after that block. A date becomes the last block at or before it (UTC). Two "
    "blocks give the change between them. Without a block or a date the newest one is read and named."
)
WHY_DISTINCT = (
    "Reads the state as it was after the block asked, from an archive node, not today's balance, and compares it with the figure the question claims."
)
EXAMPLE = "What was the balance of 0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045 on Ethereum at block 18000000?"
BLOCK = re.compile(r"\b(?:block|height)(?:\s+(?:number|height|no\.?))?\s*[:=#]?\s*(\d{1,3}(?:,\d{3})+|\d+|0x[0-9a-f]+)\b|#\s?(\d{4,})\b", re.I)
COUNT = re.compile(
    r"\b(?:nonce|tx[_ ]?count|(?:how many|number of|count of)\s+(?:\w+\s+){0,2}(?:transactions?|txs?|txns?)|transactions?\s+(?:count|sent|had))\b", re.I
)
CLAIM = re.compile(r"(?<![\w.,])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*(?:(k|m|thousand|million|billion)\s*)?(gwei|wei|eth|ether|matic|pol)\b", re.I)
SCALE = {"k": 10**3, "thousand": 10**3, "m": 10**6, "million": 10**6, "billion": 10**9}
ABOVE = re.compile(r"\b(?:more than|above|over|exceed\w*|greater than|at least|no less than)\W+(?:\w+\s+)?$", re.I)
BELOW = re.compile(r"\b(?:less than|below|under|fewer than|at most|no more than)\W+(?:\w+\s+)?$", re.I)
CHANGE = re.compile(r"\b(?:change\w*|differ\w*|increas\w*|decreas\w*|grow|grew|gain\w*|lose|lost|between)\b", re.I)
UNITS = {"wei": Decimal("1e-9"), "gwei": Decimal(1)}
CLOSE = Decimal("0.001")  # a claim written with a few digits agrees when it is this close, as a share


def show(value):
    """A figure for reading: fewer decimals the larger it is. The fields hold all of them."""
    digits = 2 if value >= 1000 else 6 if value >= 1 else 18
    return f"{value:,.{digits}f}".rstrip("0").rstrip(".")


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
    """(claim as written, whether it agrees), or None. A claim counts only with a unit; "more than" and "less than" are read as such."""
    text = BLOCK.sub(" ", text)
    found = CLAIM.search(text)
    if not found:
        return None
    value = Decimal(found[1].replace(",", "")) * SCALE.get((found[2] or "").lower(), 1) * UNITS.get(found[3].lower(), Decimal(10**9))
    said = f"{found[1]}{f' {found[2]}' if found[2] else ''} {found[3] if found[3].lower() in UNITS else native}"
    before = text[: found.start()]
    if (over := ABOVE.search(before)) or BELOW.search(before):
        return f"{'more' if over else 'less'} than {said}", gwei > value if over else gwei < value
    return said, abs(value - gwei) <= max(gwei, value) * CLOSE


def balance_text(gwei, native, question):
    """The balance in both units; the unit the question asks for comes first."""
    small, large = f"{show(gwei)} Gwei", f"{show(gwei.scaleb(-9))} {native}"
    wants_large = re.search(rf"\b(?:{native}|ether)\b", question, re.I) and not re.search(r"\bgwei\b", question, re.I)
    return f"{large} ({small})" if wants_large else f"{small} ({large})"


def foreign_token(ask, chain, native):
    """A token the question names instead of the native coin, or None."""
    names = [name for name in lalu.tokens(chain) if name not in (native, "ETH") and re.search(rf"\b{re.escape(name)}\b", ask.question)]
    return names[0] if names else None


def blocks_in(text):
    """The two different blocks that a question about a change names, or []."""
    held = list(dict.fromkeys(written(found[1] or found[2]) for found in BLOCK.finditer(evm.ADDRESS.sub(" ", text))))
    return held if len(held) == 2 and CHANGE.search(text) else []


async def change(client, sources, address, pair, chain, native, question, notes):
    """The answer about two blocks: the balance at each and the difference."""
    (old, _, first), (new, count, last) = [await read(client, sources, address, block) for block in pair]
    before, after = Decimal(old).scaleb(-9), Decimal(new).scaleb(-9)
    moved = "rose" if after > before else "fell" if after < before else "did not change"
    by = f" by {balance_text(abs(after - before), native, question)}" if after != before else ""
    return reply(
        f"The balance of {address} {moved}{by} on {chain.capitalize()} between block {pair[0]:,} and block {pair[1]:,}: "
        f"from {balance_text(before, native, question)} to {balance_text(after, native, question)}.",
        value=float(after - before),
        unit="Gwei",
        method=METHOD,
        confidence="partial" if notes else "single",
        fields={"balance_gwei": float(after), "address": address, "block": str(pair[1]), "chain": chain, "tx_count": count},
        balance_wei=str(new),
        balance_before_gwei=float(before),
        evidence=[first.evidence(block=pair[0]), last.evidence(block=pair[1])],
        limitations=[*notes, "balance_gwei and tx_count are those at the later block."],
    )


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
    if token := foreign_token(ask, chain, evm.settings()["chains"][chain]["native"]):
        return missing([f"a question about the native coin or the transaction count ({token} is a token, which this service does not read)"], EXAMPLE, METHOD)
    past = lalu.asked(ask.question, client.now()) if block is None else None
    if past and past.moment:
        block, _ = await lalu.block_of(client, chain, past.moment)
        notes += [f"{past.moment:%Y-%m-%d %H:%M} UTC is read as block {block:,}, the last one at or before it.", *past.note()]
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
    day = f" ({past.moment:%-d %B %Y, %H:%M} UTC)" if past and past.moment else ""
    held = f"the balance of {address} {where}{day} was {balance_text(gwei, native, ask.question)}"
    pair = blocks_in(ask.question) if not wants_count else []
    if pair and max(pair) <= head:
        return await change(client, nodes[chain], address, sorted(pair), chain, native, ask.question, notes)
    claim = None if wants_count else claimed(ask.question, native, gwei)
    if wants_count:
        sentence = f"The transaction count (nonce) of {address} {where}{day} was {count:,}."
    elif claim:
        sentence = f"Yes, {held}." if claim[1] else f"No, not {claim[0]}: {held}."
    else:
        sentence = f"T{held[1:]}."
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
