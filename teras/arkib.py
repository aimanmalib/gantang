"""A chain at a past block: which block a question means, and a client that answers every call with the state of that block. Read only."""

import datetime as dt

from teras import lalu
from teras.klien import SourceDown


class NotYet(Exception):
    """The block asked is newer than the newest one."""


async def ask_archive(client, chain, method, params):
    """(result, reading) from the first archive node that holds the state. A call that the contract reverts is an answer (None); an empty reply is not."""
    failed = "no archive node is listed"
    for source in lalu.settings()["chains"][chain]["past"]:
        try:
            result, reading = await client.rpc(source, method, params)
        except SourceDown as reason:
            failed = reason
            continue
        if result is not None or reading.json().get("error"):
            return result, reading
        failed = "the node returned nothing for this block"
    raise SourceDown(f"no archive node gave {method} on {lalu.label(chain)} ({failed})")


class Then:
    """Stands in for the client: calls to `chain` go to its archive nodes, and price feeds on Ethereum are read at the Ethereum block of the same moment."""

    def __init__(self, client, chain, ethereum_block):
        self.client, self.chain, self.ethereum_block = client, chain, ethereum_block

    async def rpc(self, _, method, params, mark=None):
        return await ask_archive(self.client, self.chain, method, params)

    async def eth_call(self, chain, address, data):
        raw, reading = await ask_archive(self.client, chain, "eth_call", [{"to": address, "data": data}, hex(self.ethereum_block)])
        raw = raw or "0x"
        return [int(raw[at : at + 64], 16) for at in range(2, len(raw) - 63, 64)], reading


async def moment_of(client, chain, block):
    """(Unix time of a block, reading)."""
    header, reading = await ask_archive(client, chain, "eth_getBlockByNumber", [hex(block), False])
    return int(header["timestamp"], 16), reading


async def at(client, chain, past, feeds=True):
    """(a client of that moment, block, reading) for the past point a question names. Without `feeds` no Ethereum block is looked up for price feeds."""
    if past.block is None:
        block, reading = await lalu.block_of(client, chain, past.moment)
        same = block if chain == "ethereum" or not feeds else (await lalu.block_of(client, "ethereum", past.moment))[0]
        return Then(client, chain, same), block, reading
    newest, _ = await lalu.head(client, chain)
    if past.block > newest:
        raise NotYet(f"a block that exists (the newest on {lalu.label(chain)} is {newest:,}; {past.block:,} is not there yet)")
    if not feeds:
        return Then(client, chain, None), past.block, None
    seconds, reading = await moment_of(client, chain, past.block)
    same = past.block if chain == "ethereum" else (await lalu.block_of(client, "ethereum", dt.datetime.fromtimestamp(seconds, dt.UTC)))[0]
    return Then(client, chain, same), past.block, reading
