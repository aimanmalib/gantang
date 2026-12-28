"""A deposit into the Across bridge followed to its payout on another chain. Read only.

The bridge's own contract keeps the state of every deposit: the hash of the whole order leads to "unfilled", "slow fill asked for" or "filled" on the
destination chain, whatever the time since. Nothing is matched by likeness, so it does not matter who sent the transaction or in which coin.
"""
import datetime as dt
import re
from dataclasses import dataclass
from decimal import Decimal

from teras import evm, silang
from teras.bukti import keccak
from teras.klien import SourceDown

DEPOSITED = "0x32ed1a409ef04c7b0227189c3a103dc5ac10e775a15b785dcc510201f7c25ad3"   # FundsDeposited(...) of the bridge's SpokePool
FILLED = "0x44b559f101f8fbcc8a0ea43fa91a05a729a5ea6e14a7c75aa750374690137208"      # FilledRelay(...)
FILL_STATUS = "0xc35c83fc"                                                         # fillStatuses(bytes32)
PAID_OUT = 2
LIMITS = ["The deposit and its payout are read from the bridge's own contracts; the money is not followed further after that.",
          "Other bridges are not read this way: there the two sides are matched by token, receiver and amount."]
GIVER = re.compile(r"\b(?:from|by|sender|contract|token)\s+$", re.I)
SURE = {"confidence": "single", "limits": LIMITS}


@dataclass(frozen=True)
class Deposit:
    origin: str
    target: int          # chain id of the destination
    number: int
    recipient: str
    token_in: str
    token_out: str
    paid: int
    due: int
    deadline: int
    order: str           # hash of the whole order, the key of its state on the destination chain


def cut(data):
    data = data.removeprefix("0x")
    return [data[at:at + 64] for at in range(0, len(data), 64)]


def place(word):
    return "0x" + word[-40:]


def read_deposit(log, origin, origin_id):
    """The deposit in one event. The order is hashed the way the contract does it: abi.encode(order, destination chain id)."""
    held, topics = cut(log["data"]), [topic[2:] for topic in log["topics"]]
    order = [topics[3], held[7], held[8], *held[:4], evm.word(origin_id), topics[2], *held[5:7], evm.word(12 * 32), *held[10:]]
    key = "0x" + keccak(bytes.fromhex(evm.word(64) + topics[1] + "".join(order))).hex()
    return Deposit(origin, int(topics[1], 16), int(topics[2], 16), place(held[7]), place(held[0]), place(held[1]), int(held[2], 16), int(held[3], 16), int(held[5], 16), key)


async def deposits(client, chain, tx_hash, rule):
    """Every deposit in the transaction. Only events of the bridge's own contract count: anybody can write an equal one."""
    held, _ = await silang.rpc(client, chain, "eth_getTransactionReceipt", [tx_hash])
    return [read_deposit(log, chain, rule["chain_ids"][chain]) for log in (held or {}).get("logs") or []
            if log["address"].lower() == rule["pools"][chain].lower() and log["topics"][0] == DEPOSITED and len(log["topics"]) == 4]


async def money(client, chain, token, raw):
    """"30 USDC", with the symbol and decimals of the list or of the contract itself."""
    symbol = silang.symbol_of(chain, token)
    decimals = evm.settings()["cross_chain_decimals"].get(symbol)
    if decimals is None:
        found, _ = await evm.token(client, chain, token, (await evm.head(client, chain))[0])
        symbol, decimals = (found.symbol, found.decimals) if found else (f"units of token {token}", 0)
    value = Decimal(raw).scaleb(-decimals)
    text = f"{value:,.{18 if value < 1 else 6}f}"
    return f"{text.rstrip('0').rstrip('.') if '.' in text else text} {symbol}"


async def payout(client, chain, found, moment, rule, options):
    """(transaction, block, amount, evidence) of the payout, or None when the public node does not list the events of that time."""
    if chain not in options["search_blocks"]:
        return None
    try:
        start, head, pace = await silang.block_at(client, chain, moment, options["pace_blocks"])
        start = max(start - int(options["clock_slack_s"] / pace), 1)
        stop = min(start + options["search_blocks"][chain], head)
        topics = [FILLED, "0x" + evm.word(rule["chain_ids"][found.origin]), "0x" + evm.word(found.number)]
        logs, reading = await silang.rpc(client, chain, "eth_getLogs", [{"address": rule["pools"][chain], "fromBlock": hex(start), "toBlock": hex(stop), "topics": topics}])
    except SourceDown:
        return None
    for log in logs or []:
        if len(held := cut(log["data"])) > 13 and place(held[9]) == found.recipient:
            return log["transactionHash"], int(log["blockNumber"], 16), int(held[13], 16), reading.evidence(call="eth_getLogs", from_block=start, to_block=stop)
    return None


def swapped(text, hashes, held):
    """The sentence for two transactions that the question puts on each other's chains, or None. `held`: {hash: the chain that holds it}. A chain counts for a
    hash only when it stands right beside it ("0x… on Base", "on Base in transaction 0x…")."""
    names = "|".join(sorted((re.escape(alias) for entry in evm.settings()["chains"].values() for alias in entry["aliases"]), key=len, reverse=True))
    said = {}
    for tx_hash in hashes:
        found = re.search(rf"{tx_hash}\W+(?:(?:was|is|\w+ed|sent|paid|out)\s+){{0,3}}on\s+({names})\b", text, re.I) or re.search(
            rf"(?<!to )(?<!and )\b({names})\W+(?:(?:in|by|with|as|the|transaction|tx|hash|deposit|payout)\W+){{0,4}}{tx_hash}", text, re.I)
        if found:
            said[tx_hash] = silang.chains_in(found[1])[0]
    if len(said) < 2 or any(said[tx_hash] == held.get(tx_hash) for tx_hash in hashes) or None in map(held.get, hashes):
        return None
    return "No, not as stated: " + " and ".join(f"{one} is on {held[one].capitalize()}, not on {said[one].capitalize()}" for one in hashes) + "."


def taker(text, sender):
    """The address the question names as the receiver, in lower case, or None: the only address in it that is neither the sender nor called a contract."""
    named = {m.group().lower() for m in evm.ADDRESS.finditer(text) if not GIVER.search(text[max(0, m.start() - 12):m.start()])} - {sender}
    return named.pop() if len(named) == 1 else None


async def follow(client, source, chains, named, options, by=None):
    """{head, status, consistent, confidence, limits, evidence, destination_tx} for a transaction that put money into the bridge, or None when it did not or
    the state of the deposit cannot be read.
    `chains`: where the question expects the money; `named`: the receiver it names; `by`: the transaction it
    takes for the payout."""
    rule = options["across"]
    if not (held := await deposits(client, source.chain, source.tx_hash, rule)):
        return None
    ids = {number: chain for chain, number in rule["chain_ids"].items()}
    here = [item for item in held if ids.get(item.target) in chains]
    found = next((item for item in here if item.recipient == named), (here or held)[0])
    chain, start = ids.get(found.target), source.chain.capitalize()
    paid = f"{await money(client, source.chain, found.token_in, found.paid)} went into Across deposit {found.number} on {start}"
    if not here:
        goal = chain.capitalize() if chain else f"the chain with id {found.target}"
        return {"head": f"No. {paid}, but that deposit goes to {goal}, not to {' or '.join(one.capitalize() for one in chains)}.", "status": "other destination",
                "consistent": False, **SURE}
    try:
        result, reading = await silang.rpc(client, chain, "eth_call", [{"to": rule["pools"][chain], "data": FILL_STATUS + found.order[2:]}, "latest"])
    except SourceDown:
        return None   # the caller then looks for an equal transfer, as for any other bridge
    if not (state := evm.words_of(result)):
        return None
    goal, seen = chain.capitalize(), [reading.evidence(call="fillStatuses", order=found.order)]
    receiver = silang.checksum(found.recipient[2:])
    if state[0] != PAID_OUT:
        until = dt.datetime.fromtimestamp(found.deadline, dt.UTC)
        late = until < client.now()
        rest = (f"its deadline, {until:%Y-%m-%d %H:%M} UTC, has passed, and a deposit that is not paid out is refunded" if late
                else f"it can be paid out until {until:%Y-%m-%d %H:%M} UTC and is refunded after that")
        return {"head": f"No, not {'paid out' if late else 'yet'}. {paid}, and nothing has been paid out for it on {goal}; {rest}.",
                "status": "expired" if late else "waiting", "consistent": False, **SURE, "evidence": seen}
    out = await payout(client, chain, found, source.time, rule, options)
    got = await money(client, chain, found.token_out, out[2] if out else found.due)
    where = f" in transaction {out[0]} (block {out[1]:,})" if out else ""
    native = " (a plain wallet gets it as the native coin)" if got.endswith((" WETH", " WPOL")) else ""
    seen += [out[3]] if out else []
    told = f"{paid}, and {got}{native} was paid out on {goal} to {receiver}{where}."
    if named and named != found.recipient:
        return {"head": f"No, not to {silang.checksum(named[2:])}. {told}", "status": "paid to another address", "consistent": False, **SURE, "evidence": seen}
    if by and out and by != out[0]:
        return {"head": f"No, not by {by}. {told}", "status": "paid by another transaction", "consistent": False, **SURE, "evidence": seen, "destination_tx": out[0]}
    return {"head": f"Yes. The transfer completed: {told}", "status": "completed", "consistent": True, **SURE, "evidence": seen,
            "destination_tx": out[0] if out else None}
