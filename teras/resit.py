"""One transaction from its receipt: status, block, fee, and every coin or token movement it holds. Read only."""
import asyncio
import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal

from teras import evm, lalu
from teras.klien import SourceDown
from teras.silang import checksum, moves_of


@dataclass(frozen=True)
class Move:
    symbol: str
    amount: Decimal
    sender: str       # lower case
    receiver: str     # lower case, "" for a contract creation
    contract: str | None = None


@dataclass(frozen=True)
class Found:
    chain: str
    status: str                       # confirmed | reverted | pending
    sender: str
    receiver: str
    value: Decimal
    evidence: dict
    block: int | None = None
    confirmations: int = 0
    when: dt.datetime | None = None
    fee: Decimal | None = None
    gas: int | None = None
    gas_limit: int | None = None
    gas_price: int | None = None      # wei
    l1_fee: Decimal | None = None     # part of `fee`: what a rollup pays for its data on Ethereum
    burned: Decimal | None = None     # base fee x gas used: what the chain destroys of the fee
    nonce: int | None = None
    moves: list = field(default_factory=list)
    created: str | None = None
    more_tokens: int = 0
    status_known: bool = True         # receipts before the Byzantium fork (October 2017) carry no status bit


def show(address):
    return checksum(address[2:]) if address else "a new contract"


async def token_moves(client, chain, logs, most):
    """(moves, how many further token contracts were left out). NFTs carry a fourth topic and are not read as amounts."""
    raw = moves_of(logs)
    contracts = list(dict.fromkeys(row[0] for row in raw))
    head, _ = await evm.head(client, chain)
    known = await asyncio.gather(*(evm.token(client, chain, contract, head) for contract in contracts[:most]))
    tokens = {contract: token for contract, (token, _) in zip(contracts, known, strict=False) if token}
    return [Move(tokens[contract].symbol, Decimal(amount).scaleb(-tokens[contract].decimals), giver, taker, checksum(contract[2:]))
            for contract, giver, taker, amount in raw if contract in tokens], len(contracts) - len(tokens)


async def find(client, chain, tx_hash):
    """(transaction, source that knows it, reading), the transaction None only when every node of the chain says so. Behind one public address stands a pool
    of nodes, and one that is behind answers null for a transaction that exists: so a null is asked again past the cache, then at the other nodes."""
    first = evm.entry(chain)["source"]
    sent, reading = await client.rpc(first, "eth_getTransactionByHash", [tx_hash])
    if sent:
        return sent, first, reading
    asked = [(first, 2), *((source, 3) for source in evm.entry(chain)["others"])]
    for source, mark in asked:   # `mark` passes the cache by
        try:
            sent, again = await client.rpc(source, "eth_getTransactionByHash", [tx_hash], mark=mark)
        except SourceDown:   # the first node did answer; a second one that is down takes nothing from that
            continue
        if sent:
            return sent, source, again
    return None, first, reading


async def look(client, chain, tx_hash, most):
    """The transaction on one chain, or None when no node of that chain knows it."""
    native = evm.entry(chain)["native"]
    sent, source, reading = await find(client, chain, tx_hash)
    if not sent:
        return None
    value = Decimal(int(sent["value"], 16)).scaleb(-18)
    parties = {"sender": sent["from"].lower(), "receiver": (sent.get("to") or "").lower(), "value": value}
    if not sent.get("blockNumber"):
        return Found(chain, "pending", evidence=reading.evidence(), **parties)
    (receipt, _), (block, _), (head, _) = await asyncio.gather(client.rpc(source, "eth_getTransactionReceipt", [tx_hash]),
                                                               client.rpc(source, "eth_getBlockByNumber", [sent["blockNumber"], False]), evm.head(client, chain))
    if not receipt:   # a pool of nodes: the one asked may be a moment behind; `mark` passes the cache by
        receipt, _ = await client.rpc(source, "eth_getTransactionReceipt", [tx_hash], mark=2)
    if not receipt:
        raise SourceDown(f"the {lalu.label(chain)} RPC gave the transaction without its receipt")
    number, good = int(sent["blockNumber"], 16), receipt.get("status") != "0x0"
    price, data = int(receipt.get("effectiveGasPrice") or sent["gasPrice"], 16), int(receipt.get("l1Fee") or "0x0", 16)
    fee = int(receipt["gasUsed"], 16) * price + data
    base = (block or {}).get("baseFeePerGas")
    moves, left = await token_moves(client, chain, receipt.get("logs"), most) if receipt.get("logs") else ([], 0)
    if value and good:
        moves.insert(0, Move(native, value, parties["sender"], parties["receiver"]))
    return Found(chain, "confirmed" if good else "reverted", evidence=reading.evidence(block=number), block=number, confirmations=max(head - number + 1, 1),
                 when=dt.datetime.fromtimestamp(int(block["timestamp"], 16), dt.UTC) if block else None, fee=Decimal(fee).scaleb(-18), moves=moves,
                 burned=Decimal(int(base, 16) * int(receipt["gasUsed"], 16)).scaleb(-18) if base else None,
                 gas=int(receipt["gasUsed"], 16), gas_price=price, l1_fee=Decimal(data).scaleb(-18) if data else None,
                 gas_limit=int(sent["gas"], 16) if sent.get("gas") else None, nonce=int(sent["nonce"], 16) if sent.get("nonce") else None,
                 created=(receipt.get("contractAddress") or None), more_tokens=left, status_known="status" in receipt, **parties)
