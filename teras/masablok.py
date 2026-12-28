"""The last block at or before a moment: from the list of block times, or, when that does not answer, searched on the chain itself."""
from teras import lalu
from teras.klien import SourceDown

STEPS = 40


async def block_of(client, sources, chain, moment, head):
    """(block, reading or None). `sources`: archive nodes of the chain, asked in order."""
    try:
        return await lalu.block_of(client, chain, moment)
    except SourceDown:
        return await search(client, sources, int(moment.timestamp()), head), None


async def search(client, sources, target, head):
    """The last block whose own time is not after `target`. The next guess follows the pace between the two blocks known, a little past the goal, so
    that both ends close in."""
    async def time_of(number):
        for source in sources:
            try:
                block, _ = await client.rpc(source, "eth_getBlockByNumber", [hex(number), False])
            except SourceDown:
                continue
            if block and block.get("timestamp"):
                return int(block["timestamp"], 16)
        raise SourceDown("no archive node gave the time of a block")

    low, high = 1, head
    start, end = await time_of(low), await time_of(high)
    if target < start:
        raise SourceDown("the time named is before the first block")
    if target >= end:
        return head
    raised = None
    for _ in range(STEPS):
        if high - low <= 1:
            return low
        guess = low + (target - start) * (high - low) // (end - start)
        if raised is not None:   # the end that did not move last time is moved now
            guess += max(1, abs(guess - low) // 8 + 1) if raised else -max(1, abs(high - guess) // 8 + 1)
        guess = min(max(guess, low + 1), high - 1)
        moment = await time_of(guess)
        raised = moment <= target
        if raised:
            low, start = guess, moment
        else:
            high, end = guess, moment
    raise SourceDown("the block of that time was not found")
