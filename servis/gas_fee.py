"""Gas price of a public chain now: the base fee of the next block plus the median priority tip of recent blocks, and what a plain transfer costs in dollars."""
import re
import statistics
from decimal import Decimal

from teras import evm
from teras.balasan import missing, reply

VERSION = "1.1.1"
METHOD = ("eth_feeHistory over the newest blocks of the chain (count in the configuration) through a public RPC. gas_price_gwei = the base fee the chain "
          "set for the next block + the median of the blocks' median priority tips. transfer_fee_usd = 21,000 gas x that price x the native coin's dollar "
          "price, read from its Chainlink feed on chain at the same time.")
WHY_DISTINCT = "Computes the price from the chain's own fee history at a numbered block, splits base fee and tip, and prices a transfer with an on-chain feed."
EXAMPLE = "What is the gas price on Ethereum right now?"
COST = re.compile(r"\btransfer\b|\bsend(?:ing)?\b|\bexpensive\b|\bcosts?\b|\bdollars?\b|\bUSD\b|\$", re.I)
GWEI = Decimal(10) ** 9


def show(value, places=6):
    text = f"{value:,.{places}f}".rstrip("0").rstrip(".")
    return text if text not in ("", "-0") else "0"


def digits(value, count=4):
    """The figure to four significant digits, or whole when it is larger; the fields hold it in full."""
    return show(value, max(count - 1 - value.adjusted(), 0) if value else 0)


async def native_usd(client, symbol, rule):
    """(dollars per coin, reading, seconds since the feed's last update) from the coin's Chainlink feed."""
    feed = rule["price_feeds"][symbol]
    words, reading = await client.eth_call(feed["chain"], feed["contract"], "0xfeaf968c")  # latestRoundData()
    if len(words) < 4 or words[1] <= 0:
        return None, reading, None
    return Decimal(words[1]).scaleb(-feed["decimals"]), reading, int(client.now().timestamp()) - words[3]


async def answer(ask, client):
    rule = ask.options
    text = " ".join(part for part in (ask.get("chain"), ask.question) if part)
    chain = evm.chain_in(text)
    other = evm.other_chain(text) if chain is None else None
    if other or (chain is None and ask.get("chain")):
        return missing([f"a chain this service reads ({evm.chains()}); {other or ask.get('chain')} is not one of them"], EXAMPLE, METHOD)
    named = chain is not None
    if not named and not re.search(rf"\b(?:{'|'.join(rule['gas_words'])})\b", text, re.I):
        return missing([f"the chain ({evm.chains()})"], EXAMPLE, METHOD)  # without a chain, only a question about gas is given the default one
    chain = chain or evm.settings()["default_chain"]
    history, reading = await client.rpc(chain, "eth_feeHistory", [hex(rule["blocks"]), "latest", [rule["tip_percentile"]]])
    bases = [int(fee, 16) for fee in history["baseFeePerGas"]]
    tips = [int(row[0], 16) for row in history.get("reward") or [] if row]
    block = int(history["oldestBlock"], 16) + len(bases) - 2  # the last base fee is that of the block still to come
    base, tip = Decimal(bases[-1]) / GWEI, Decimal(int(statistics.median(tips)) if tips else 0) / GWEI
    price = base + tip
    coin = evm.settings()["chains"][chain]["native"]
    usd, feed_reading, age = await native_usd(client, coin, rule)
    notes, fee = [], None
    if usd is not None:
        fee = price * rule["transfer_gas"] * usd / GWEI
        if age > rule["feed_max_age_s"]:
            notes.append(f"The {coin}/USD feed was last updated {age // 3600} hours ago, so the dollar figure may be old.")
    else:
        notes.append(f"The {coin}/USD feed gave no price, so no dollar figure is given.")
    if not named:
        notes.append(f"No chain was named, so {chain.capitalize()} is used.")
    if not tips:
        notes.append("The chain reported no priority tips, so the tip is taken as 0.")
    where = chain.capitalize()
    if COST.search(ask.question) and fee is not None:
        text = f"A plain {coin} transfer on {where} costs about ${show(fee, 4)}, at a gas price of {digits(price)} gwei."
    else:
        text = f"The current gas price on {where} is {digits(price)} gwei."
    evidence = [reading.evidence(block=block)] + ([feed_reading.evidence()] if usd is not None else [])
    return reply(text, method=METHOD, value=float(round(price, 9)), unit="gwei", confidence="single" if named and usd is not None and not notes else "partial",
                 fields={"chain": chain, "gas_price_gwei": float(round(price, 9)), "transfer_fee_usd": float(round(fee, 6)) if fee is not None else None,
                         "as_of": f"block {block}"},
                 base_fee_gwei=float(round(base, 9)), priority_tip_gwei=float(round(tip, 9)), block=block, native_usd=float(usd) if usd is not None else None,
                 evidence=evidence,
                 limitations=[*notes, "A gas price moves every block; this is the price for the next block when it was read.",
                              *(["On a rollup a transaction also pays for its data on Ethereum, which is not in this figure."] if chain in rule["rollups"] else [])])
