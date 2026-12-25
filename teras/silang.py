"""One address or one transfer looked at on several chains. Read only.

An account is proven: the proof the RPC returns is checked against the state root of a block whose hash is recomputed from its header.
"""
import asyncio
import re
from dataclasses import dataclass
from decimal import Decimal

from teras import bukti, evm
from teras.klien import SourceDown

HASH = re.compile(r"\b0x[0-9a-fA-F]{64}\b")
TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"


def chains_in(text):
    """Every listed chain named in the text, in the order written. Of two aliases in the same place the longer one counts."""
    found, taken = [], []
    aliases = [(alias, chain) for chain, entry in evm.settings()["chains"].items() for alias in entry["aliases"]]
    for alias, chain in sorted(aliases, key=lambda pair: -len(pair[0])):
        for match in re.finditer(rf"(?<![\w-]){re.escape(alias)}(?![\w-])", text, re.I):
            if not any(match.start() < end and start < match.end() for start, end in taken):
                taken.append(match.span())
                found.append((match.start(), chain))
    return list(dict.fromkeys(chain for _, chain in sorted(found)))


def others_in(text, names):
    """Chains the text names that this service does not read."""
    return [name for name in names if re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text, re.I)]


def source(chain):
    return evm.settings()["chains"][chain]["source"]


async def rpc(client, chain, method, params, mark=None):
    return await client.rpc(source(chain), method, params, mark)


@dataclass(frozen=True)
class Account:
    chain: str
    block: int
    block_hash: str
    nonce: int
    balance: int
    code_hash: str | None   # None = no contract code at the address
    evidence: dict


DELEGATION = bytes.fromhex("ef0100")  # EIP-7702: this and a 20-byte address are the whole code of a delegated account
EMPTY_CODE = "0x" + bukti.keccak(b"").hex()


async def proven_state(client, chain, address, blocks):
    """(proof, its block or None, state root, reading). Some RPCs prove only their very latest state, so the block is found afterwards: the one whose state root is
    the hash of the first proof node, among the newest `blocks` and the two that may have come since."""
    mark = int(address[-8:], 16)
    (held, reading), (head, _) = await asyncio.gather(rpc(client, chain, "eth_getProof", [address, [], "latest"], mark), rpc(client, chain, "eth_blockNumber", [], mark))
    if not held or not held.get("accountProof"):
        raise SourceDown(f"the {chain.capitalize()} RPC gave no state proof")
    root = "0x" + bukti.keccak(bukti.raw(held["accountProof"][0])).hex()
    near = await asyncio.gather(*(rpc(client, chain, "eth_getBlockByNumber", [hex(int(head, 16) + 2 - n), False], mark) for n in range(blocks + 2)))
    return held, next((b for b, _ in near if b and b.get("stateRoot") == root), None), root, reading


async def account(client, chain, address, blocks, tries):
    """The account at `address`, proven against the header of the block that has the state."""
    for _ in range(tries):
        held, block, root, reading = await proven_state(client, chain, address, blocks)
        if block:
            break
    else:
        raise SourceDown(f"the {chain.capitalize()} RPC proved a state that none of its newest {blocks} blocks has")
    if bukti.header_hash(block) != block["hash"]:
        raise bukti.BadProof(f"the header of block {int(block['number'], 16)} on {chain.capitalize()} does not give the hash the RPC names")
    found = bukti.account(root, address, held["accountProof"]) or {"nonce": 0, "balance": 0, "code_hash": EMPTY_CODE}
    number = int(block["number"], 16)
    return Account(chain, number, block["hash"], found["nonce"], found["balance"], None if found["code_hash"] == EMPTY_CODE else found["code_hash"],
                   reading.evidence(call="eth_getProof", block=number, block_hash=block["hash"], state_root=root))


async def code(client, chain, address, code_hash):
    """The contract code, checked against the proven hash."""
    held, _ = await rpc(client, chain, "eth_getCode", [address, "latest"])
    data = bukti.raw(held or "0x")
    if "0x" + (await asyncio.to_thread(bukti.keccak, data)).hex() != code_hash:
        raise SourceDown(f"the code the {chain.capitalize()} RPC returned does not have the proven hash")
    return data


def checksum(plain):
    """The address in EIP-55 capitals."""
    digest = bukti.keccak(plain.encode()).hex()
    return "0x" + "".join(c.upper() if int(d, 16) > 7 else c for c, d in zip(plain, digest, strict=False))


def delegate(data):
    """The contract an EIP-7702 account hands its calls to; None for ordinary contract code. Such an account belongs to a key: it is not a contract."""
    return checksum(data[len(DELEGATION):].hex()) if len(data) == len(DELEGATION) + 20 and data.startswith(DELEGATION) else None


async def codes_of(client, held, address):
    """{code hash: code} of the accounts with code. Equal hashes are read once."""
    chains = {item.code_hash: item.chain for item in reversed(held) if item.code_hash}
    return dict(zip(chains, await asyncio.gather(*(code(client, chain, address, code_hash) for code_hash, chain in chains.items())), strict=True))


def value_gaps(codes, longest):
    """Number of places where codes of equal length differ, when every place is at most `longest` bytes: values written in at deployment, such as the
    chain id. None when the lengths differ or a place is longer."""
    if len({len(c) for c in codes}) != 1:
        return None
    differing = [i for i, column in enumerate(zip(*codes, strict=True)) if len(set(column)) > 1]
    places = []
    for i in differing:
        if places and i - places[-1][0] < longest:
            places[-1][1] = i
        else:
            places.append([i, i])
    return len(places)


@dataclass(frozen=True)
class Receipt:
    chain: str
    tx_hash: str
    ok: bool   # receipts from before October 2017 carry no status; a mined one counts as done
    block: int
    time: int
    sender: str
    moves: tuple   # (token contract, from, to, raw amount) of every ERC-20 Transfer
    evidence: dict


def moves_of(logs):
    found = []
    for log in logs or []:
        topics = log.get("topics", [])
        if len(topics) == 3 and topics[0] == TRANSFER and len(log.get("data", "")) == 66:
            found.append((log["address"].lower(), "0x" + topics[1][-40:], "0x" + topics[2][-40:], int(log["data"], 16)))
    return tuple(found)


async def receipt(client, chain, tx_hash):
    held, reading = await rpc(client, chain, "eth_getTransactionReceipt", [tx_hash])
    if not held:
        return None
    block, _ = await rpc(client, chain, "eth_getBlockByNumber", [held["blockNumber"], False])
    number = int(held["blockNumber"], 16)
    return Receipt(chain, tx_hash, held.get("status") != "0x0", number, int(block["timestamp"], 16) if block else 0, held["from"].lower(), moves_of(held.get("logs")),
                   reading.evidence(call="eth_getTransactionReceipt", block=number))


def symbol_of(chain, contract):
    """The listed symbol of a token contract, without the marks of a bridged or renamed copy (USDC.E, USDT0)."""
    names = [symbol for symbol, address in evm.listed(chain).items() if address.lower() == contract]
    return min(names, key=len).removesuffix(".E").removesuffix("0") if names else None


def sent(source_receipt):
    """[(symbol, whole amount in raw units)] of listed tokens that left the sender."""
    return [(symbol, amount) for token, giver, _, amount in source_receipt.moves
            if giver == source_receipt.sender and amount and (symbol := symbol_of(source_receipt.chain, token))]


def close(sent_raw, got_raw, fee_max_pct):
    """The amount that arrived is the amount sent less a fee of at most `fee_max_pct`."""
    return Decimal(sent_raw) * (100 - Decimal(str(fee_max_pct))) / 100 <= got_raw <= sent_raw


def same_transfer(one, other, fee_max_pct):
    """(symbol, sent, received) when a listed token that left the sender on one chain reached the same address on the other, or None."""
    for symbol, amount in sent(one):
        for token, _, taker, got in other.moves:
            if taker == one.sender and symbol_of(other.chain, token) == symbol and close(amount, got, fee_max_pct):
                return symbol, amount, got
    return None


async def block_at(client, chain, moment, span):
    """The number of a block close to `moment`, from the average block time of the last `span` blocks, corrected once."""
    head, _ = await evm.head(client, chain)

    async def time_of(number):
        block, _ = await rpc(client, chain, "eth_getBlockByNumber", [hex(max(number, 1)), False])
        if not block:
            raise SourceDown(f"the {chain.capitalize()} RPC no longer has the blocks of that time")
        return int(block["timestamp"], 16)

    newest, older = await asyncio.gather(time_of(head), time_of(head - span))
    pace = max((newest - older) / span, 0.01)
    guess = head - int((newest - moment) / pace)
    if guess >= head:
        return head, head, pace
    guess += int((moment - await time_of(guess)) / pace)
    return min(max(guess, 1), head), head, pace


async def arrival(client, chain, source_receipt, options):
    """(match, evidence, note): a transfer of the same token to the sender's address on `chain`, within the search window after the source transaction."""
    wanted = [(symbol, amount) for symbol, amount in sent(source_receipt) if any(symbol_of(chain, a.lower()) == symbol for a in evm.listed(chain).values())]
    if not wanted:
        return None, None, "the source transaction moves no token from its sender that this service lists on both chains"
    if chain not in options["search_blocks"]:
        return None, None, f"the public {chain.capitalize()} RPCs do not serve the event search this needs"
    start, head, pace = await block_at(client, chain, source_receipt.time, options["pace_blocks"])
    start = max(start - int(options["clock_slack_s"] / pace), 1)
    stop = min(start + options["search_blocks"][chain], head)
    for symbol, amount in wanted:
        contracts = {a.lower() for a in evm.listed(chain).values() if symbol_of(chain, a.lower()) == symbol}
        for contract in sorted(contracts):
            topics = [TRANSFER, None, "0x" + evm.address_word(source_receipt.sender)]
            logs, reading = await rpc(client, chain, "eth_getLogs", [{"address": contract, "fromBlock": hex(start), "toBlock": hex(stop), "topics": topics}])
            for log in logs or []:
                got = int(log["data"], 16)
                if close(amount, got, options["fee_max_pct"]):
                    block = int(log["blockNumber"], 16)
                    return ((symbol, amount, got, log["transactionHash"], block), reading.evidence(call="eth_getLogs", from_block=start, to_block=stop), "")
    minutes = round((stop - start) * pace / 60)
    return None, None, f"no matching transfer to {source_receipt.sender} was found on {chain.capitalize()} in the {minutes} minutes after it (blocks {start:,} to {stop:,})"
