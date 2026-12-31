"""Gas price of a public chain, now or at a past block or day: base fee plus the median priority tip, and what a plain transfer costs in dollars."""

import asyncio
import datetime as dt
import re
import statistics
from decimal import Decimal

from teras import angkagas, evm, lalu
from teras.ambang import decided
from teras.balasan import missing, reply
from teras.klien import SourceDown

VERSION = "2.2.0"
METHOD = (
    "Now: eth_feeHistory over the newest blocks of the chain; gas_price_gwei = the base fee the chain set for the next block + the median of the blocks' median "
    "priority tips. At a past block: the base fee of that block + its median tip, from an archive node; a question about the base fee gets the base fee alone. On "
    "a past day, month or year: the mean over blocks spread evenly over it (count in the configuration). transfer_fee_usd = 21,000 gas x the price x the native coin's dollar "
    "price at that time. Two to four blocks named together are read one by one. Figures given in the question (base fee + tip, gas used, wei) are computed without a chain."
)
WHY_DISTINCT = "Reads the chain's own fee history at a numbered block, past or present, splits base fee and tip, and prices a transfer with the coin's price of that time."
EXAMPLE = "What was the base fee on Ethereum at block 21000000?"
COST = re.compile(r"\btransfer\b|\bswap(?:s|ping)?\b|\bsend(?:ing)?\b|\bexpensive\b|\bcosts?\b|\bdollars?\b|\bUSD\b|\$", re.I)
BASE = re.compile(r"\bbase[ -]?fees?\b|\bbaseFeePerGas\b", re.I)
TIP = re.compile(r"\b(?:priority[ -]?fees?|tips?|maxPriorityFeePerGas)\b", re.I)
SENDS = re.compile(r"\btransfer\b|\bsend(?:ing)?\b|\bdollars?\b|\bUSD\b|\$", re.I)
EACH_BLOCK = re.compile(rf"\bblocks?\s*(?:number\s*)?#?\s*((?:{lalu.NUMBER})(?:(?:\s*,)?\s*(?:and|&|vs\.?|versus|or|,)\s*(?:at\s+)?(?:block\s*)?#?\s*"
                        rf"(?:{lalu.NUMBER})(?!\w|\.\d))*)", re.I)
MOST_BLOCKS = 4
GWEI = Decimal(10) ** 9
SWAP = re.compile(r"\bswap(?:s|ping)?\b", re.I)
SWAP_NOTE = "A swap is counted with {gas:,} gas, the median of 157 swaps through one pool on Ethereum on 31 December 2026; one with more steps costs more."
COMPARED = re.compile(r"\b(?:higher|lower|differen\w+|which|rise|rose|fell|change\w*)\b", re.I)
HEIGHT = re.compile(r"\bblock (?:height|number)\b|\b(?:latest|newest|current|last) block\b", re.I)
ROLLUP = "On a rollup a transaction also pays for its data on Ethereum, which is not in this figure."


def wanted_use(question, rule):
    """(what is done, its gas) for a question about a token swap, else a plain transfer (None, gas)."""
    return ("token swap", rule["swap_gas"]) if SWAP.search(question) else (None, rule["transfer_gas"])


def in_coin(question, coin, price, gas):
    """" 0.00066633 AVAX," when the question asks for the cost in the coin of the chain too, else ""."""
    both = rf"\b(?:in|cost\w*|fee)\b[^.?]{{0,40}}\b{re.escape(coin)}\s+(?:and|or|&|plus)\s+(?:in\s+)?(?:US|\$|dollars)|\bin\s+{re.escape(coin)}\b"
    return f" {show(price * gas / GWEI, 12)} {coin}," if re.search(both, question) else ""


def show(value, places=6):
    text = f"{value:,.{places}f}".rstrip("0").rstrip(".") if places else f"{value:,.0f}"
    return text if text not in ("", "-0") else "0"


def digits(value, count=4):
    """The figure to four significant digits, or whole when it is larger; the fields hold it in full."""
    return show(value, max(count - 1 - value.adjusted(), 0) if value else 0)


async def native_usd(client, chain, rule, moment=None):
    """(dollars per coin, reading, seconds since the last update): the coin's Chainlink feed now, DefiLlama's price for a past time or a coin without a feed."""
    symbol = lalu.native(chain)
    feed = rule["price_feeds"].get(symbol)
    if feed and moment is None:
        words, reading = await client.eth_call(feed["chain"], feed["contract"], "0xfeaf968c")  # latestRoundData()
        if len(words) < 4 or words[1] <= 0:
            return None, reading, None
        return Decimal(words[1]).scaleb(-feed["decimals"]), reading, int(client.now().timestamp()) - words[3]
    coin = f"coingecko:{rule['coins'][symbol]}"
    reading = await client.fetch("price-at", path=f"/{int((moment or client.now()).timestamp())}/{coin}")
    found = (reading.json().get("coins") or {}).get(coin, {}).get("price")
    return (Decimal(str(found)) if found else None), reading, 0


def fees(history, last):
    """(base fee, median tip or None) in gwei from an eth_feeHistory reply."""
    tips = [int(row[0], 16) for row in history.get("reward") or [] if row]
    return Decimal(int(history["baseFeePerGas"][-1 if last else 0], 16)) / GWEI, Decimal(int(statistics.median(tips))) / GWEI if tips else None


async def at_block(client, chain, block, percentile):
    """(base fee, tip or None, reading) of one past block. The header alone gives the base fee when no archive node has the fee history."""
    try:
        history, reading = await lalu.read(client, chain, "eth_feeHistory", ["0x1", hex(block), [percentile]], past=True)
        return *fees(history, last=False), reading
    except SourceDown:
        header, reading = await lalu.read(client, chain, "eth_getBlockByNumber", [hex(block), False], past=False)
        if int(header.get("baseFeePerGas") or "0x0", 16) == 0:  # without the tips, a base fee of zero says nothing about the price
            raise SourceDown(f"{lalu.label(chain)} block {block:,} has no fee history here") from None
        return Decimal(int(header["baseFeePerGas"], 16)) / GWEI, None, reading


async def over_time(client, chain, start, end, rule):
    """(mean base fee, mean tip or None, first block, last block, reading) of a day, month or year, from blocks spread evenly over it."""
    (first, _), (after, _) = await asyncio.gather(lalu.block_of(client, chain, start), lalu.block_of(client, chain, end))
    count = rule["day_samples"]
    blocks = [first + (after - first) * (2 * i + 1) // (2 * count) for i in range(count)]
    done = await asyncio.gather(*(at_block(client, chain, block, rule["tip_percentile"]) for block in blocks), return_exceptions=True)
    held = [item for item in done if not isinstance(item, SourceDown)]
    for item in held:
        if isinstance(item, BaseException):
            raise item
    if len(held) < count * 3 // 4:
        raise SourceDown(f"too few blocks of {lalu.label(chain)} could be read for that time")
    tips = [tip for _, tip, _ in held if tip is not None]
    return sum(base for base, _, _ in held) / len(held), sum(tips) / len(tips) if tips else None, first, after - 1, held[0][2]


def from_figures(found, chain, rule):
    """The reply for a question that carries its own figures."""
    coin = lalu.native(chain) if chain else "ETH"
    spent = found.gwei * found.used / GWEI if found.used else None
    usd = spent * found.usd if spent is not None and found.usd else None
    price = f"{show(found.gwei, 9)} gwei"
    if spent is not None:
        dollars = f", which is ${show(usd, 2 if usd >= 1 else 6)}" if usd is not None else ""
        text = f"The fee is {show(spent, 9)} {coin}{dollars}: {show(found.used)} gas at {price}."
    elif found.base is not None:
        text = f"The gas price is {price}: a base fee of {show(found.base, 9)} gwei plus a priority fee of {show(found.tip, 9)} gwei."
    else:
        text = f"The gas price is {price} ({show(found.gwei * GWEI)} wei)."
    plain = found.gwei * rule["transfer_gas"] * found.usd / GWEI if found.usd else None
    return reply(
        text,
        method=METHOD,
        value=float(found.gwei),
        unit="gwei",
        confidence="computed",
        fields={"chain": chain, "gas_price_gwei": float(found.gwei), "transfer_fee_usd": float(round(plain, 6)) if plain is not None else None, "as_of": "figures given"},
        fee_native=float(spent) if spent is not None else None,
        fee_usd=float(round(usd, 6)) if usd is not None else None,
        limitations=["Computed from the figures in the question; no chain was read."],
    )


async def answer(ask, client):
    rule, text = ask.options, " ".join(part for part in (ask.get("chain"), ask.question) if part)
    chain = lalu.chain_in(ask.question, ask.get("chain"))
    if found := angkagas.given(ask.question, rule["transfer_gas"]):
        return from_figures(found, chain, rule)
    other = evm.other_chain(ask.question) if chain is None else None
    if other or (chain is None and ask.get("chain")):
        return missing([f"a chain this service reads ({lalu.labels()}; not {other or ask.get('chain')})"], EXAMPLE, METHOD)
    past, named, blocks = lalu.asked(ask.question, client.now()), chain is not None, blocks_in(ask.question)
    if not named and not re.search(rf"\b(?:{'|'.join(rule['gas_words'])})\b", text, re.I):
        return missing([f"the chain ({lalu.labels()})"], EXAMPLE, METHOD)  # without a chain, only a question about gas is given the default one
    chain = chain or evm.settings()["default_chain"]
    notes = [] if named else [f"No chain was named, so {lalu.label(chain)} is used."]
    if 1 < len(blocks) <= MOST_BLOCKS:
        return await several(ask, client, chain, blocks, notes)
    return decided(ask.question, await (was(ask, client, chain, past, notes) if past else now(ask, client, chain, notes)))


def wanted(question, base, tip):
    """(the figure asked for, its name): the base fee or the tip when only that is named, else their sum."""
    if BASE.search(question) and not TIP.search(question):
        return base, "base fee"
    if TIP.search(question) and not BASE.search(question) and tip is not None:
        return tip, "median priority fee"
    return base + (tip or 0), "gas price"


def priced(question):
    """Whether the cost of a transfer is asked: "costs" alone does not say so beside a base fee or a tip that is asked by name."""
    return bool(COST.search(question)) and (bool(SENDS.search(question)) or not (BASE.search(question) or TIP.search(question)))


def blocks_in(question):
    """The different blocks a question names, in its order."""
    found = [lalu.number(part[0]) for m in EACH_BLOCK.finditer(question) for part in re.finditer(lalu.NUMBER, m[1])]
    return list(dict.fromkeys(block for block in found if block > 999))


async def several(ask, client, chain, blocks, notes):
    """The same figure at each of the blocks named."""
    rule, where = ask.options, lalu.label(chain)
    newest, _ = await lalu.head(client, chain)
    if late := [block for block in blocks if block > newest]:
        return missing([f"a block that exists (the newest on {where} is {newest:,}; {late[0]:,} is not there yet)"], EXAMPLE, METHOD)
    rows = await asyncio.gather(*(at_block(client, chain, block, rule["tip_percentile"]) for block in blocks))
    figures = [wanted(ask.question, base, tip) for base, tip, _ in rows]
    said = [f"{digits(price)} gwei at block {block}" for (price, _), block in zip(figures, blocks, strict=True)]
    first, last = figures[0][0], figures[-1][0]
    if re.search(r"\b(?:average|mean)\b", ask.question, re.I):
        notes = [*notes, "Read at the blocks named; no average over the blocks between them was taken."]
    text = f"The {figures[0][1]} on {where} was {', '.join(said[:-1])} and {said[-1]}."
    if len(blocks) == 2 and COMPARED.search(ask.question):
        text += f" The {'second' if last > first else 'first'} is higher by {digits(abs(last - first))} gwei." if last != first else " They are equal."
    return reply(text, method=METHOD, value=float(round(first, 9)), unit="gwei", confidence="partial" if notes else "single",
                 fields={"chain": chain, "gas_price_gwei": float(round(first, 9)), "transfer_fee_usd": None, "as_of": f"block {blocks[0]}"},
                 blocks=[{"block": block, "gwei": float(round(price, 9)), "base_fee_gwei": float(round(base, 9))}
                         for block, (price, _), (base, _, _) in zip(blocks, figures, rows, strict=True)],
                 evidence=[reading.evidence(block=block) for block, (_, _, reading) in zip(blocks, rows, strict=True)],
                 limitations=[*notes, *([ROLLUP] if chain in rule["rollups"] else [])])


def parts(question, base, tip):
    """": a base fee of ... plus a tip of ..." when the question names both, so that the sum can be followed."""
    if tip is None or not (BASE.search(question) and TIP.search(question)):
        return ""
    return f": a base fee of {digits(base)} gwei plus a median priority fee of {digits(tip)} gwei"


async def was(ask, client, chain, past, notes):
    """The price at a past block, at a past time, or over a past day."""
    rule, where, moment = ask.options, lalu.label(chain), past.moment
    if past.block is not None:
        newest, _ = await lalu.head(client, chain)
        if past.block > newest:
            return missing([f"a block that exists (the newest on {where} is {newest:,}; {past.block:,} is not there yet)"], EXAMPLE, METHOD)
    if past.moment and not past.has_time:
        moment = {"month": moment.replace(day=1), "year": moment.replace(month=1, day=1)}.get(past.vague, moment)
        base, tip, block, last, reading = await over_time(client, chain, moment, past.until, rule)
        when, average = {"month": f"in {moment:%B %Y}", "year": f"in {moment.year}"}.get(past.vague, f"on {moment.day} {moment:%B %Y}"), "average "
        notes.append(f"The mean of {rule['day_samples']} blocks spread evenly from block {block:,} to {last:,}, not of every transaction.")
    else:
        block = past.block if past.block is not None else (await lalu.block_of(client, chain, moment))[0]
        base, tip, reading = await at_block(client, chain, block, rule["tip_percentile"])
        when, average = lalu.written(past, block), ""
    price, name = wanted(ask.question, base, tip)
    if tip is None:
        notes.append("No tips could be read for this block, so the price is the base fee alone.")
    fee, usd, evidence = None, None, [reading.evidence(block=block)]
    if priced(ask.question):
        if moment is None:
            header, _ = await lalu.read(client, chain, "eth_getBlockByNumber", [hex(block), False], past=True)
            moment = dt.datetime.fromtimestamp(int(header["timestamp"], 16), dt.UTC)
        usd, coin_price, _ = await native_usd(client, chain, rule, moment)
        done, gas = wanted_use(ask.question, rule)
        fee = price * gas * usd / GWEI if usd is not None else None
        notes += [SWAP_NOTE.format(gas=gas)] if done else []
        evidence.append(coin_price.evidence())
    if fee is not None:
        what, size = (done, f" for {gas:,} gas") if done else (f"plain {lalu.native(chain)} transfer", "")
        text = f"A {what} on {where} cost about ${show(fee, 4)}{size} {when}, at a gas price of {digits(price)} gwei."
    elif past.block is not None:  # the question named the block itself, so the answer is the figure (D61)
        text = f"The {name} was {digits(price)} gwei{parts(ask.question, base, tip)}."
    else:
        text = f"The {average}{name} on {where} {when} was {digits(price)} gwei."
    return reply(
        text,
        method=METHOD,
        value=float(round(price, 9)),
        unit="gwei",
        confidence="partial" if notes else "single",
        fields={"chain": chain, "gas_price_gwei": float(round(price, 9)), "transfer_fee_usd": float(round(fee, 6)) if fee is not None else None, "as_of": f"block {block}"},
        base_fee_gwei=float(round(base, 9)),
        priority_tip_gwei=float(round(tip, 9)) if tip is not None else None,
        block=block,
        native_usd=float(usd) if usd is not None else None,
        evidence=evidence,
        limitations=[
            *notes,
            f"Read on {where} {when}.",
            f"Base fee {digits(base)} gwei" + (f", median tip {digits(tip)} gwei." if tip is not None else "."),
            *([ROLLUP] if chain in rule["rollups"] else []),
        ],
    )


async def now(ask, client, chain, notes):
    rule, where, coin, named = ask.options, lalu.label(chain), lalu.native(chain), not notes
    history, reading = await lalu.read(client, chain, "eth_feeHistory", [hex(rule["blocks"]), "latest", [rule["tip_percentile"]]], past=False)
    base, tip = fees(history, last=True)
    block = int(history["oldestBlock"], 16) + len(history["baseFeePerGas"]) - 2  # the last base fee is that of the block still to come
    notes, tips = [], tip is not None
    price, name = wanted(ask.question, base, tip or Decimal(0))
    usd, feed_reading, age = await native_usd(client, chain, rule)
    fee = None
    if usd is not None:
        done, gas = wanted_use(ask.question, rule)
        fee = price * gas * usd / GWEI
        notes += [SWAP_NOTE.format(gas=gas)] if done else []
        if age > rule["feed_max_age_s"]:
            notes.append(f"The {coin}/USD feed was last updated {age // 3600} hours ago, so the dollar figure may be old.")
    else:
        notes.append(f"The {coin}/USD feed gave no price, so no dollar figure is given.")
    if not named:
        notes.append(f"No chain was named, so {where} is used.")
    if not tips:
        notes.append("The chain reported no priority tips, so the tip is taken as 0.")
    if priced(ask.question) and fee is not None:
        native, size = in_coin(ask.question, coin, price, gas), f" for {gas:,} gas" if done else ""
        text = f"A {done or f'plain {coin} transfer'} on {where} costs{native} about ${show(fee, 4)}{size}, at a gas price of {digits(price)} gwei."
    else:
        at = f", and the latest block is {block:,}" if HEIGHT.search(ask.question) else ""
        text = f"The current {name} on {where} is {digits(price)} gwei{parts(ask.question, base, tip)}{at}."
    return reply(
        text,
        method=METHOD,
        value=float(round(price, 9)),
        unit="gwei",
        confidence="single" if named and usd is not None and not notes else "partial",
        fields={"chain": chain, "gas_price_gwei": float(round(price, 9)), "transfer_fee_usd": float(round(fee, 6)) if fee is not None else None, "as_of": f"block {block}"},
        base_fee_gwei=float(round(base, 9)),
        priority_tip_gwei=float(round(tip or Decimal(0), 9)),
        block=block,
        native_usd=float(usd) if usd is not None else None,
        evidence=[reading.evidence(block=block)] + ([feed_reading.evidence()] if usd is not None else []),
        limitations=[*notes, "A gas price moves every block; this is the price for the next block when it was read.", *([ROLLUP] if chain in rule["rollups"] else [])],
    )
