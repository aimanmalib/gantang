"""Uniswap pools read at one block: the tokens a pool contract holds, priced by Chainlink feeds or by the pool's own price."""
import asyncio
import re
from decimal import Decimal

from teras import evm

FEE = re.compile(r"\b(0\.01|0\.05|0\.3|0\.30|1(?:\.0)?)\s*%")
TIERS = {"0.01": 100, "0.05": 500, "0.3": 3000, "0.30": 3000, "1": 10000, "1.0": 10000}


def word_address(value):
    return "0x" + f"{value:064x}"[-40:]


async def first_word(client, chain, to, data, block):
    result, _ = await evm.call(client, chain, to, data, block)
    found = evm.words_of(result)
    return found[0] if found else None


async def usd_feed(client, name, rule):
    feed = rule["feeds"][name]
    words, reading = await client.eth_call("ethereum", feed, "0xfeaf968c")
    return (Decimal(words[1]).scaleb(-8) if len(words) > 3 and words[1] > 0 else None), reading


async def side(client, chain, pool, address, block):
    """(symbol, decimals, balance as a Decimal) of one token of the pool."""
    abi = evm.settings()["abi"]
    (symbol, _), decimals, raw = await asyncio.gather(evm.call(client, chain, address, abi["symbol"], block),
                                                      first_word(client, chain, address, abi["decimals"], block), evm.balance(client, chain, address, pool, block))
    return evm.text_of(symbol), decimals or 0, Decimal(raw).scaleb(-(decimals or 0))


async def read_pool(client, chain, pool, block, rule):
    """{"tokens": [...], "liquidity_usd", "priced_by"} or None when the address is no pool."""
    abi = evm.settings()["abi"]
    first, second = await asyncio.gather(first_word(client, chain, pool, abi["token0"], block), first_word(client, chain, pool, abi["token1"], block))
    if not first or not second:
        return None
    addresses = [word_address(first), word_address(second)]
    tokens = await asyncio.gather(*(side(client, chain, pool, address, block) for address in addresses))
    prices, how = [None, None], [None, None]
    for i, (symbol, _, _) in enumerate(tokens):
        if symbol.upper() in rule["stablecoins"]:
            prices[i], how[i] = Decimal(1), "stablecoin at 1 USD"
        elif (feed := rule["priced_by_feed"].get(symbol.upper())):
            prices[i], _ = await usd_feed(client, feed, rule)
            how[i] = f"Chainlink {feed} on Ethereum"
    if None in prices and prices != [None, None]:
        known = 0 if prices[0] is not None else 1
        other = 1 - known
        slot = await evm.call(client, chain, pool, rule["slot0"], block)
        words = evm.words_of(slot[0])
        if words and words[0]:
            ratio = (Decimal(words[0]) / Decimal(2**96)) ** 2 * Decimal(10) ** (tokens[0][1] - tokens[1][1])  # token1 per token0
        elif tokens[0][2] and tokens[1][2]:
            ratio = tokens[1][2] / tokens[0][2]  # a v2 pair holds equal value on both sides
        else:
            ratio = None
        if ratio:
            prices[other] = prices[known] * (ratio if other == 0 else 1 / ratio)
            how[other] = "the pool's own price"
    if None in prices:
        return {"addresses": addresses, "tokens": tokens, "liquidity_usd": None, "priced_by": how}
    value = sum(balance * price for (_, _, balance), price in zip(tokens, prices, strict=True))
    return {"addresses": addresses, "tokens": tokens, "prices": prices, "liquidity_usd": value, "priced_by": how}


async def candidates(client, chain, text, block, rule):
    """Pool addresses for "WETH/USDC 0.05%": the tier written, else every tier and the v2 pair. [] when two listed tokens are not named."""
    listed = evm.listed(chain)
    symbols = [word.upper() for word in re.findall(r"[A-Za-z][A-Za-z0-9.]{1,9}", text) if word.upper() in listed]
    symbols = list(dict.fromkeys(symbols))[:2]
    if len(symbols) < 2:
        return []
    a, b = sorted((listed[symbols[0]], listed[symbols[1]]), key=str.lower)
    factories, abi = evm.settings()["pools"]["factories"].get(chain, {}), evm.settings()["abi"]
    fee = FEE.search(text)
    tiers = [TIERS[fee[1]]] if fee else rule["tiers"]
    calls = [abi["get_pool"] + evm.address_word(a) + evm.address_word(b) + evm.word(hex(tier)) for tier in tiers] if "v3" in factories else []
    found = await asyncio.gather(*(first_word(client, chain, factories["v3"], data, block) for data in calls))
    if not fee and "v2" in factories:
        found.append(await first_word(client, chain, factories["v2"], abi["get_pair"] + evm.address_word(a) + evm.address_word(b), block))
    return [word_address(value) for value in found if value]
