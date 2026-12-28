"""What an address held, or how many transactions it had sent, at one past block: read from an archive node, in Gwei."""

import asyncio
import re
from decimal import Decimal

from teras import batas, ens, evm, hujunghari, lalu, masablok
from teras.arah import plain_lead
from teras.balasan import missing, reply
from teras.klien import SourceDown
from teras.silang import checksum

VERSION = "1.1.4"
METHOD = (
    "eth_getBalance and eth_getTransactionCount for the address, both at the block asked, from a public archive node of the chain; the second node is asked when the "
    "first has no state for that block. balance_gwei = wei / 10^9; tx_count is the account's nonce after that block, and a question for the number of transactions "
    "gets it whatever `metric` holds, unless it names a balance too; a `metric` that "
    "holds the word balance, such as account_balance, asks for the balance. A date becomes the last block at or before it (UTC). Two blocks give the change between them. "
    "Without a block or a date the newest one is read and named."
)
WHY_DISTINCT = (
    "Reads the state as it was after the block asked, from an archive node, not today's balance, and compares it with the figure the question claims."
)
EXAMPLE = "What was the balance of 0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045 on Ethereum at block 18000000?"
BLOCK = re.compile(r"\b(?:block|height)(?:\s+(?:number|height|no\.?))?\s*[:=#]?\s*(\d{1,3}(?:,\d{3})+|\d+|0x[0-9a-f]+)\b|#\s?(\d{4,})\b", re.I)
HEIGHT = r"(\d{1,3}(?:,\d{3})+|\d+|0x[0-9a-f]+)"
PAIR = re.compile(rf"\bblocks?\s+#?{HEIGHT}\s*(?:and|to|until|through|versus|vs\.?|[-–])\s*(?:blocks?\s+)?#?{HEIGHT}\b", re.I)
COUNT = re.compile(
    r"\b(?:nonce|tx[_ ]?count|(?:how many|number of|count of)\s+(?:\w+\s+){0,2}(?:transactions?|txs?|txns?)|transactions?\s+(?:count|sent|had))\b", re.I
)
COUNTS = re.compile(r"nonce|(?<![a-z])(?:tx|trans|count)", re.I)  # the parameter `metric`, in whatever words it comes; "account" holds no count
CLAIM = re.compile(r"(?<![\w.,])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*(?:(k|m|thousand|million|billion)\s*)?(gwei|wei|eth|ether|matic|pol)\b", re.I)
SCALE = {"k": 10**3, "thousand": 10**3, "m": 10**6, "million": 10**6, "billion": 10**9}
LEAST = ("at least", "no less than")
ABOVE = re.compile(r"\b(more than|above|over|exceed\w*|greater than|at least|no less than)\W+(?:\w+\s+)?$", re.I)
BELOW = re.compile(r"\b(less than|below|under|fewer than|at most|no more than)\W+(?:\w+\s+)?$", re.I)
CHANGE = re.compile(r"\b(?:change\w*|differ\w*|increas\w*|decreas\w*|grow|grew|gain\w*|lose|lost|rise|rose|fall|fell|drop\w*|between)\b", re.I)
TO_NOW = re.compile(r"\bsince\b|\b(?:and|to|until)\s+(?:now|today)\b", re.I)
UP = r"increase\w*|rise|risen|rose|grow|grown|grew|gain\w*|go(?:ne)? up"
DOWN = r"decrease\w*|fall|fallen|fell|drop\w*|shrink|shrunk|lose|lost|go(?:ne)? down"
WENT = re.compile(rf"\W*(?:did|has|have|is|was)\b[^?]*?\b(?:({UP})|({DOWN}))\b", re.I)
UNREAD = re.compile(r"\b(average|mean|highest|lowest|peak|gas|volume|(?:maximum|minimum)(?! of))\b", re.I)  # no state of one block holds these
EMPTY = re.compile(r"\W*(?:was|is|did|does|had|has)\b[^?]*\b(?:zero|empty|nothing)\b", re.I)
UNITS = {"wei": Decimal("1e-9"), "gwei": Decimal(1)}
CLOSE = Decimal("0.001")  # a claim written with a few digits agrees when it is this close, as a share


def show(value):
    """A figure for reading, to six decimals; a balance below one keeps all of them, so that it is not rounded to nothing."""
    digits = 6 if value >= 1 else 18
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
    if (over := ABOVE.search(before)) or (under := BELOW.search(before)):
        return f"{(over or under)[1].lower()} {said}", gwei >= value if over and over[1].lower() in LEAST else gwei > value if over else gwei < value
    return said, abs(value - gwei) <= max(gwei, value) * CLOSE


def balance_text(gwei, native, question):
    """The balance in both units; the unit the question asks for comes first."""
    small, large = f"{show(gwei)} Gwei", f"{show(gwei.scaleb(-9))} {native}"
    wants_large = re.search(rf"\b(?:{native}|ether)\b", question, re.I) and not re.search(r"\bgwei\b", question, re.I)
    return f"{large} ({small})" if wants_large else f"{small} ({large})"


def counted(metric, question):
    """Whether the number of transactions is asked. A question that asks for it and names no balance wins over the parameter, which may hold only its default."""
    named = COUNTS.search(metric) and "balance" not in metric.lower()
    return bool(named or COUNT.search(question) and not (metric and re.search(r"\bbalance", question, re.I)))


def foreign_token(ask, chain, native):
    """A token the question names instead of the native coin, or None."""
    names = [name for name in lalu.tokens(chain) if name not in (native, "ETH") and re.search(rf"\b{re.escape(name)}\b", ask.question)]
    return names[0] if names else None


def blocks_in(text):
    """The two different blocks that a question about a change names, or []."""
    text = evm.ADDRESS.sub(" ", text)
    if two := PAIR.search(text):
        held = list(dict.fromkeys(written(part) for part in two.groups()))
        return held if len(held) == 2 else []
    held = list(dict.fromkeys(written(found[1] or found[2]) for found in BLOCK.finditer(text)))
    return held if len(held) == 2 and CHANGE.search(text) else []


async def span(client, sources, chain, question, head, now):
    """(first block, last block, note, name of the day) between two times that a question about a change names, or at the two ends of the day, month or year in which
    something was done; None for any other."""
    if (whole := hujunghari.within(question, now)) and not BLOCK.search(evm.ADDRESS.sub(" ", question)):
        first, last = [(await masablok.block_of(client, sources, chain, moment, head))[0] for moment in whole[:2]]
        return first, last, f"What happened {whole[2]} (UTC) is read from the blocks after {first:,} up to {last:,}.", f" {whole[2]} (UTC),"
    if not CHANGE.search(question) or BLOCK.search(evm.ADDRESS.sub(" ", question)):
        return None
    days, past = hujunghari.two(question, now), hujunghari.asked(question, now)
    if not days and past and past.moment and TO_NOW.search(question):
        first, _ = await masablok.block_of(client, sources, chain, past.moment, head)
        return first, head, f"{past.moment:%Y-%m-%d %H:%M} UTC is read as block {first:,}; the newest block stands for now.", ""
    if not days:
        return None
    first, last = [(await masablok.block_of(client, sources, chain, day, head))[0] for day in days]
    return first, last, f"{days[0]:%Y-%m-%d, %H:%M} and {days[1]:%Y-%m-%d, %H:%M} UTC are read as blocks {first:,} and {last:,}.", ""


async def change(client, sources, address, pair, chain, native, question, notes, counts, when=""):
    """The answer about two blocks: the balance (or, with `counts`, the number of transactions sent) at each and the difference."""
    (old, sent, first), (new, count, last) = await asyncio.gather(*(read(client, sources, address, block) for block in pair))
    before, after = Decimal(old).scaleb(-9), Decimal(new).scaleb(-9)
    where = f"on {chain.capitalize()}{when} between block {pair[0]:,} and block {pair[1]:,}"
    moved = "rose" if after > before else "fell" if after < before else "did not change"
    by = f" by {balance_text(abs(after - before), native, question)}" if after != before else ""
    asked = None if counts else WENT.match(evm.ADDRESS.sub(" ", question))
    lead = "T"
    if asked:
        limit, size = batas.limit(question), abs(after - before)
        size = size if re.search(r"\bgwei\b", question, re.I) else size.scaleb(-9)
        lead = f"{'Yes' if (after > before if asked[1] else after < before) and (not limit or limit.holds(size)) else 'No'}, t"
    told = (f"{address} sent {count - sent:,} transactions {where}: its count (nonce) went from {sent:,} to {count:,}." if counts else
            f"{lead}he balance of {address} {moved}{by} {where}: from {balance_text(before, native, question)} to {balance_text(after, native, question)}.")
    return reply(
        told,
        value=count - sent if counts else float(after - before),
        unit="transactions" if counts else "Gwei",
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
    pair = blocks_in(ask.question)
    if pair and max(pair) <= head:
        block = max(pair)
    between = await span(client, nodes[chain], chain, ask.question, head, client.now()) if block is None else None
    if between:
        pair, block = between[:2], between[1]
        notes.append(between[2])
    past = hujunghari.asked(ask.question, client.now()) if block is None else None
    if past and past.moment:
        block, _ = await masablok.block_of(client, nodes[chain], chain, past.moment, head)
        notes += [f"{past.moment:%Y-%m-%d %H:%M} UTC is read as block {block:,}, the last one at or before it.", *past.note()]
    if block is None:
        block = head
        notes.append("No block was named, so the newest block is used.")
    if (late := max([block, *pair])) > head:
        return missing([f"a block that exists (the newest on {chain.capitalize()} is {head:,}; {late:,} is not there yet)"], EXAMPLE, METHOD)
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
    native, wants_count = evm.settings()["chains"][chain]["native"], counted(ask.get("metric"), ask.question)
    if pair:
        return await change(client, nodes[chain], address, sorted(pair), chain, native, ask.question, notes, wants_count, between[3] if between else "")
    wei, count, reading = await read(client, nodes[chain], address, block)
    gwei = Decimal(wei).scaleb(-9)
    where = f"at block {block}"   # the address and the chain stand in the fields: the short sentence is the one that was measured (D77)
    day = f" ({past.moment:%-d %B %Y, %H:%M} UTC)" if past and past.moment else ""
    held = f"the balance {where}{day} was {balance_text(gwei, native, ask.question)}"
    claim = None if wants_count else claimed(ask.question, native, gwei)
    if wants_count:
        sentence = f"The transaction count (nonce) {where}{day} was {count:,}."
    elif claim:
        sentence = f"Yes, {held}." if claim[1] else f"No, not {claim[0]}: {held}."
    elif EMPTY.match(ask.question):
        sentence = f"{'No' if wei else 'Yes'}, {held}."
    else:
        sentence = f"T{held[1:]}."
    if other := UNREAD.search(ask.question):
        notes.append("Only the native balance and the transaction count at one block are read.")
        sentence = f"Cannot tell the {other[1].lower()}: only the balance and the transaction count at one block are read here. {plain_lead(sentence)}"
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
