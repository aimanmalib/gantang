"""Liquidity of a Uniswap pool in dollars: the two tokens the pool contract holds, priced by Chainlink feeds or by the pool's own price, at one block."""
from teras import arkib, evm, lalu, tukaran
from teras.balasan import missing, reply
from teras.tasik import candidates, read_pool

VERSION = "1.3.0"
METHOD = ("The pool is the contract named, or the Uniswap pool of the two listed tokens named (v3 at the fee tier written, else every v3 tier and the v2 "
          "pair, the deepest taken). At one block: token0(), token1(), decimals() and balanceOf(pool) of each. Dollar prices: listed stablecoins = 1; "
          "ETH and BTC tokens from Chainlink's ETH/USD and BTC/USD feeds on Ethereum; any other token from the pool's own price against a priced token "
          "(v3 slot0, v2 balance ratio). liquidity_usd = the sum of both balances x their prices. A past block or day that the question names is "
          "read at that block from an archive node, with the feeds' prices of the same moment. A trade of a stated size: on v2 x*y=k after the fee "
          "of 0.3 %, on v3 the answer of Uniswap's own quoter contract at that block; slippage = the distance from the pool's price before the trade.")
WHY_DISTINCT = "Counts the tokens the pool contract actually holds at a numbered block and says how each token was priced; nothing comes from an indexer."
EXAMPLE = "How much liquidity is in the WETH/USDC 0.05% pool on Ethereum?"


def show(value):
    return f"{value:,.2f}"


async def answer(ask, client):
    rule = ask.options
    text = " ".join(part for part in (ask.get("pool"), ask.get("chain"), ask.question) if part)
    goal = evm.target(text)
    given = ask.get("chain")
    other = goal.other_chain or (given if given and evm.chain_in(given) is None and lalu.chain_in("", given) not in evm.settings()["chains"] else None)
    if other:
        return missing([f"a chain this service reads ({evm.chains()}); {other} is not one of them"], EXAMPLE, METHOD)
    chain = lalu.chain_in("", given) if given else goal.chain
    past, today = lalu.asked(ask.question, client.now()), client
    try:
        client, block, head_reading = await arkib.at(today, chain, past) if past else (today, *await evm.head(today, chain))
    except arkib.NotYet as reason:
        return missing([str(reason)], EXAMPLE, METHOD)
    written = evm.ADDRESS.search(text)  # a symbol alone is a token, not a pool
    pools = [written[0]] if written else await candidates(client, chain, text, block, rule)
    if not pools and past and await candidates(today, chain, text, (await evm.head(today, chain))[0], rule):
        return reply(f"No Uniswap pool of this pair existed on {chain.capitalize()} {lalu.written(past, block)}. No liquidity is given.", verdict="not_a_pool",
                     method=METHOD, confidence="single", fields={"liquidity_usd": None}, evidence=[head_reading.evidence(block=block)],
                     limitations=["The pool was opened later."])
    if not pools:
        return missing(["the pool: its contract address, or two listed tokens and the chain (WETH/USDC 0.05% on Ethereum)"], EXAMPLE, METHOD)
    read = [(pool, await read_pool(client, chain, pool, block, rule)) for pool in pools]
    read = [(pool, found) for pool, found in read if found]
    if not read:
        return reply(f"{pools[0]} on {chain.capitalize()} is not a pool with token0() and token1() at block {block:,}. No liquidity is given.", verdict="not_a_pool",
                     method=METHOD, confidence="single", fields={"liquidity_usd": None}, evidence=[head_reading.evidence(block=block)],
                     limitations=["Only Uniswap-style pools (v2 pairs and v3 pools) are read."])
    pool, found = max(read, key=lambda row: row[1]["sure_usd"])
    names = "/".join(symbol for symbol, _, _ in found["tokens"])
    if found["liquidity_usd"] is None:
        return reply(f"The {names} pool {pool} on {chain.capitalize()} holds tokens that could not be priced. No dollar figure is given.", verdict="unpriced",
                     method=METHOD, confidence="partial", fields={"liquidity_usd": None}, pool=pool, chain=chain, block=block,
                     evidence=[head_reading.evidence(block=block)], limitations=["Neither token is a listed stablecoin, ETH or BTC token."])
    notes = [f"No fee tier was written; of {len(read)} pools of this pair the deepest is given."] if len(read) > 1 else []
    if "the pool's own price" in found["priced_by"]:
        notes.append("One token is priced by the pool's own price, which a thin pool can distort.")
    value = found["liquidity_usd"]
    text = (f"The {names} pool on {chain.capitalize()} held ${show(value)} USD of liquidity {lalu.written(past, block)}." if past
            else f"The {names} pool on {chain.capitalize()} holds ${show(value)} USD of liquidity as of block {block:,}.")
    notes += past.note() if past else []
    trade = tukaran.size_in(ask.question, [symbol for symbol, _, _ in found["tokens"]])
    swap = await tukaran.quoted(client, chain, pool, found, trade, block, rule) if trade else None
    if swap:
        text = f"{tukaran.told(swap, bool(past))} {text}"
    elif trade:
        notes.append("What the trade would get could not be read from this pool.")
    return reply(text, value=float(round(value, 2)), unit="USD", method=METHOD, confidence="partial" if notes else "single",
                 fields={"liquidity_usd": float(round(value, 2))}, pool=pool, chain=chain, block=block,
                 trade={key: part if isinstance(part, str) else float(part) for key, part in swap.items()} if swap else None,
                 trade_in=float(round(swap["amount"], 2)) if swap else None, trade_out=float(round(swap["out"], 2)) if swap else None,
                 trade_off_pct=float(round(swap["off_pct"], 2)) if swap else None,
                 tokens=[{"symbol": symbol, "address": address, "balance": float(balance), "usd_price": float(price), "priced_by": how}
                         for (symbol, _, balance), address, price, how in zip(found["tokens"], found["addresses"], found["prices"], found["priced_by"], strict=True)],
                 evidence=[head_reading.evidence(block=block)],
                 limitations=[*notes, "A v3 pool's balance includes tokens outside the current price range and uncollected fees: "
                              "it is what the pool holds, not depth at the price."])
