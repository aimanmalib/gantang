"""Swaps of a Uniswap v2 or v3 pool over a recent block window, as transfers between each trader and the pool.

A sale of the measured token is trader -> pool; a purchase is pool -> trader. The trader is the recipient named in the Swap event.
Whether a recipient is a contract is read in one eth_call that runs EXTCODESIZE for each address, so no bytecode is downloaded.
"""
import asyncio
from decimal import Decimal

from teras import evm

DELEGATED_EOA_BYTES = 23  # an EIP-7702 account holds only its 23-byte delegation designator


async def kind(client, chain, address, block):
    """3, 2 or None: v3 pools answer fee(), both answer token0()."""
    abi = evm.settings()["abi"]
    (token0, _), (token1, _), (fee, _) = await asyncio.gather(*(evm.call(client, chain, address, abi[key], block) for key in ("token0", "token1", "fee")))
    first, second = evm.words_of(token0), evm.words_of(token1)
    if not first or not second:
        return None, None
    pair = (f"0x{first[0]:040x}", f"0x{second[0]:040x}")
    return (3 if evm.words_of(fee) else 2), pair


async def pools_for(client, chain, token, block):
    """[(pool, version)] for a token, paired with the configured partners, in the configured order."""
    conf = evm.settings()["pools"]
    factories = conf["factories"].get(chain, {})
    partners = [evm.listed(chain).get(symbol) for symbol in conf["pair_with"]]
    asks = []
    for partner in (p for p in partners if p and p.lower() != token.lower()):
        words = evm.address_word(token) + evm.address_word(partner)
        if "v2" in factories:
            asks.append((2, factories["v2"], evm.settings()["abi"]["get_pair"] + words))
        if "v3" in factories:
            asks += [(3, factories["v3"], evm.settings()["abi"]["get_pool"] + words + f"{fee:064x}") for fee in conf["v3_fees"]]
    results = await asyncio.gather(*(evm.call(client, chain, factory, data, block) for _, factory, data in asks))
    found = []
    for (version, _, _), (result, _) in zip(asks, results, strict=True):
        word = evm.words_of(result)
        if word and word[0]:
            found.append((f"0x{word[0]:040x}", version))
    return list(dict.fromkeys(found))[:conf["max_pools"]]


async def swaps(client, chain, pool, version, side, first, last):
    """([(sender, receiver, amount)], [block of each swap], reading). `side` 0 or 1 = which token of the pair is measured."""
    abi = evm.settings()["abi"]
    topic = abi["swap_v3"] if version == 3 else abi["swap_v2"]
    logs, reading = await client.rpc(evm.settings()["chains"][chain]["source"], "eth_getLogs",
                                     [{"address": pool, "fromBlock": hex(first), "toBlock": hex(last), "topics": [topic]}])
    edges, blocks = [], []
    for log in logs or []:
        if len(log.get("topics", [])) < 3:
            continue
        data = bytes.fromhex(log["data"][2:])
        words = [int.from_bytes(data[i:i + 32], "big", signed=version == 3) for i in range(0, len(data) - 31, 32)]
        trader = "0x" + log["topics"][2][-40:].lower()
        into_pool = words[side] if version == 3 else words[side] - words[side + 2]  # v2: amountIn - amountOut
        if into_pool:
            edges.append((trader, pool.lower(), Decimal(into_pool)) if into_pool > 0 else (pool.lower(), trader, Decimal(-into_pool)))
            blocks.append(int(log["blockNumber"], 16))
    return edges, blocks, reading


async def contracts(client, chain, addresses, block):
    """The addresses that hold code, from one eth_call with no target: its creation code returns EXTCODESIZE of each address."""
    if not addresses:
        return set()
    code = "".join(f"73{a.removeprefix('0x')}3b61{32 * i:04x}52" for i, a in enumerate(addresses)) + f"61{32 * len(addresses):04x}6000f3"
    result, _ = await client.rpc(evm.settings()["chains"][chain]["source"], "eth_call", [{"data": "0x" + code}, hex(block)])
    sizes = evm.words_of(result)
    if len(sizes) != len(addresses):
        return None
    return {a for a, size in zip(addresses, sizes, strict=True) if size > DELEGATED_EOA_BYTES}
