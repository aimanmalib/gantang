"""Balance of an address or ENS name in a chain's coin or in one ERC-20 token, at the newest block or at a past one."""

import re
from dataclasses import replace
from decimal import Decimal

from teras import bukanevm, ens, evm, lalu, lambang, mentah
from teras.ambang import decided
from teras.balasan import missing, reply
from teras.klien import SourceDown
from teras.silang import checksum

VERSION = "2.2.0"
METHOD = (
    "Every call is made at one numbered block: the newest, the block asked, or the last block before the time asked (00:00 UTC for a day). Old blocks are read from "
    "archive nodes. An ENS name is resolved on Ethereum (EIP-137 namehash, the registry's resolver, then its addr() record). The coin balance is eth_getBalance; a "
    "token balance is balanceOf() on the token's contract divided by 10^decimals() of that contract. Token symbols are understood only when listed for the chain "
    "(config/token.yaml, config/nod.yaml). Bitcoin = confirmed outputs received - spent; Solana = getBalance or the associated token account; Tron = eth_getBalance and "
    "balanceOf(). A raw figure in the question (wei, a hex result, the funded and spent sums of a Bitcoin address) is converted. "
    "An address is encoded as a call argument on request."
)
WHY_DISTINCT = "Reads the balance on chain at a stated block, today or years ago, resolves ENS names itself, and divides by the token contract's own decimals."
EXAMPLE = "What was the USDC balance of vitalik.eth on Ethereum at block 21000000?"
TOKEN_BEFORE = re.compile(r"\b(?:token|contract|erc-?20)\s*(?:address)?\s*[:=]?\s*$", re.I)
RESULT = re.compile(
    r"[\"']?(?:result|balance|balanceOf|returned|returns|raw(?: (?:balance|value|amount))?)[\"']?\W{0,4}(?:is |was |of |value )?[\"'`]?(0x[0-9a-f]{1,64}|\d{7,})\b(?!\.)", re.I
)
WEI = re.compile(r"(?<![\w.,])(0x[0-9a-f]+|\d{1,3}(?:,\d{3})+|\d+)\s*wei\b", re.I)
PLACES = re.compile(r"\b(\d{1,2})[- ]decimals?\b|\bdecimals?\s*(?:\(\))?\s*(?:is|are|of|=|:|returned|returns)?\s*(\d{1,2})\b", re.I)


OTHER_NAMES = {"ETH": ("ETHER", "ETHEREUM"), "POL": ("MATIC",), "BNB": ("BINANCE COIN",)}
ANY_TOKEN = ("ALL", "ANY", "*", "ERC20", "ERC-20", "TOKENS", "ALL TOKENS")


def show(value):
    text = f"{value:,.6f}"
    return text.rstrip("0").rstrip(".")


def short(address):
    return f"{address[:6]}…{address[-4:]}"


def holder_and_token(ask, chain):
    """(holder text, token text or '') from the parameters, else from the question."""
    text = ask.question
    holder, token = ask.get("address"), ask.get("token")
    if found := evm.ADDRESS.search(holder) or ens.NAME.search(holder):  # "0x... (Binance 8)"
        holder = found.group()
    addresses = [(m.start(), m.group()) for m in evm.ADDRESS.finditer(text)]
    tokens = [address for at, address in addresses if TOKEN_BEFORE.search(text[:at])]
    others = [address for _, address in addresses if address not in tokens]
    if not evm.ADDRESS.fullmatch(holder) and not ens.NAME.fullmatch(holder):
        named = ens.NAME.search(text)
        holder = others[0] if others else named.group(1) if named else holder
    others = [address for address in others if address.lower() != holder.lower()]
    if not token:
        token = tokens[0] if tokens else (others[0] if others else "")
        if not token:
            rest = ens.NAME.sub(" ", evm.ADDRESS.sub(" ", text))
            symbol = evm.target(rest)
            token = symbol.symbol if symbol.address else lambang.written(rest, chain)
    return holder.strip(), token.strip()


def raw_figure(ask):
    """The reply for a balance the question gives in raw units ("result": "0x1bc16d674ec80000"), or None. A token needs its decimals said, or a listed stablecoin's."""
    found = RESULT.search(evm.ADDRESS.sub(" ", ask.question)) or WEI.search(ask.question)
    if not found:
        return None
    wei = bool(WEI.search(ask.question))
    figure = found[1].replace(",", "")
    raw = int(figure, 16) if figure.lower().startswith("0x") else int(figure)
    places, token = PLACES.search(ask.question), ask.get("token").upper()
    chain = lalu.chain_in(ask.question, ask.get("chain")) or evm.settings()["default_chain"]
    symbol = token or next((name for name in lalu.tokens(chain) if re.search(rf"\b{re.escape(name)}\b", ask.question)), "") or lalu.native(chain)
    if places:
        decimals = int(places[1] or places[2])
    elif wei or symbol == lalu.native(chain).upper():
        decimals = 18
    elif (decimals := evm.settings()["cross_chain_decimals"].get(symbol)) is None or (chain == "bsc"):
        return None
    amount = Decimal(raw).scaleb(-decimals)
    return reply(
        f"The balance is {show(amount)} {symbol}.",
        value=float(amount),
        unit=symbol,
        method=METHOD,
        confidence="computed",
        fields={"address": ask.get("address") or None, "chain": chain, "balance": float(amount), "token_symbol": symbol, "as_of": "figure given"},
        raw_balance=str(raw),
        decimals=decimals,
        limitations=[f"Converted from the raw figure in the question ({raw} / 10^{decimals}); no chain was read."],
    )


def worked(ask):
    """The reply for the sums of a Bitcoin address record, or for an address as a call argument, that the question gives; None otherwise."""
    address, limits = ask.get("address"), ["Worked out from the question; no chain was read."]
    if held := mentah.coins(ask.question):
        amount = mentah.fraction(held[0], 8)
        return reply(f"The confirmed balance is {show(amount)} BTC: {held[1]:,} satoshis received minus {held[2]:,} spent.", value=float(amount), unit="BTC", method=METHOD,
                     confidence="computed", fields={"address": address or None, "chain": "bitcoin", "balance": float(amount), "token_symbol": "BTC", "as_of": "figure given"},
                     raw_balance=str(held[0]), decimals=8, limitations=limits)
    found = evm.ADDRESS.search(ask.question) or evm.ADDRESS.search(address)
    if found and (coded := mentah.encoded(ask.question, found.group())):
        word, call = coded
        text = f"The address is left-padded with 24 zeros to 32 bytes: 0x{word}."
        text += f" The whole call data is {call}, with the selector 0x{mentah.SELECTOR} in front." if call else ""
        return reply(text, verdict="encoded", method=METHOD, confidence="computed", encoded=f"0x{word}", call_data=call,
                     fields={"address": found.group(), "chain": None, "balance": None, "token_symbol": None, "as_of": None}, limitations=limits)
    return None


async def elsewhere(ask, client, chain, address):
    """Bitcoin, Solana and Tron."""
    name = chain.capitalize()
    if not address:
        return missing([f"a {name} address"], EXAMPLE, METHOD)
    listed, token = bukanevm.tokens(chain), lambang.tidy(ask.get("token"))
    both = [symbol for symbol in (bukanevm.COINS[chain], *listed) if re.search(rf"\b{symbol}\b", ask.question)]
    if not token and len(both) > 1:   # two coins asked in one go
        return await each(ask, client, both)
    token = next((symbol for symbol, (contract, _) in listed.items() if contract == ask.get("token")), token)
    if not token:
        token = next((symbol for symbol in listed if re.search(rf"\b{symbol}\b", ask.question)), "")
    if token in ("", bukanevm.COINS[chain], "BITCOIN", "SOLANA", "TRON", "TRONIX", "NATIVE", "NATIVE COIN"):
        token = None
    elif token not in listed:
        return missing([f"a coin or token this service reads on {name} ({', '.join([bukanevm.COINS[chain], *listed])}; not {ask.get('token')[:40]})"], EXAMPLE, METHOD)
    past = lalu.asked(ask.question, client.now())
    found = await bukanevm.balance(client, chain, address, token)
    if found is None:
        return missing([f"a valid {name} address ({address} is not one)"], EXAMPLE, METHOD)
    amount, symbol, raw, decimals, when, reading = found
    return reply(
        f"{address} holds {show(amount)} {symbol} on {name}{' now' if past else ''}.",
        value=float(amount),
        unit=symbol,
        method=METHOD,
        confidence="partial" if past else "single",
        fields={"address": address, "chain": chain, "balance": float(amount), "token_symbol": symbol, "as_of": when},
        raw_balance=str(raw),
        decimals=decimals,
        evidence=[reading.evidence()],
        limitations=[
            *([f"This is the balance now: an old balance on {name} is not read here."] if past else []),
            *(["Read from the owner's associated token account."] if token and chain == "solana" else []),
        ],
    )


async def owner_of(client, holder, chain, block):
    """(address, ENS name or None, notes, reason when it does not resolve)."""
    if evm.ADDRESS.fullmatch(holder):
        return holder, None, [], None
    name = holder.lower()
    ens_block = block if chain == "ethereum" and block else (await evm.head(client, "ethereum"))[0]
    try:
        found, reason = await ens.resolve(client, name, ens_block)
    except ens.NotAscii:
        return None, name, [], f"{holder} is not plain ASCII and is not normalised here"
    return found, name, ([] if chain == "ethereum" else [f"{name} was resolved on Ethereum; the same address is read on {lalu.label(chain)}."]), reason


async def token_state(client, chain, token, address, block, past):
    """(symbol, decimals, raw balance, reading) of a token, or None when the contract is no token at that block."""
    abi, at = evm.settings()["abi"], hex(block)
    try:
        places, _ = await lalu.read(client, chain, "eth_call", [{"to": token, "data": abi["decimals"]}, at], past)
        raw, reading = await lalu.read(client, chain, "eth_call", [{"to": token, "data": abi["balance_of"] + evm.address_word(address)}, at], past)
        symbol, _ = await lalu.read(client, chain, "eth_call", [{"to": token, "data": abi["symbol"]}, at], past)
    except SourceDown as reason:
        if "returned nothing" in str(reason):  # the call was answered and the contract refused it
            return None
        raise
    places, raw = evm.words_of(places), evm.words_of(raw)
    return (evm.text_of(symbol) or "tokens", places[0], raw[0], reading) if places and raw and places[0] <= 36 else None


async def each(ask, client, names):
    """One reply for "USDC, USDT": a sentence for every token, the figure of the first that has one."""
    found = [await answer(replace(ask, params=ask.params | {"token": name}), client) for name in names]
    first = next((body for body in found if body.get("value") is not None), found[0])
    held = [body for body in found if body.get("value") is not None]
    if len(held) < 2:
        return first
    return first | {"answer": " ".join(body["answer"] for body in held), "balances": {body["unit"]: body["value"] for body in held}}


async def answer(ask, client):
    if names := lambang.several(ask.get("token")):
        return await each(ask, client, names)
    if told := worked(ask):
        return told
    if converted := raw_figure(ask):
        return converted
    if other := bukanevm.place(f"{ask.get('address')} {ask.question}", ask.get("chain")):
        return await elsewhere(ask, client, *other)
    chain = lalu.chain_in(ask.question, ask.get("chain"))
    unknown = evm.other_chain(ask.question) if chain is None else None
    if unknown or (chain is None and ask.get("chain")):
        return missing([f"a chain this service reads ({lalu.labels()}, Bitcoin, Solana, Tron; not {unknown or ask.get('chain')})"], EXAMPLE, METHOD)
    notes = [] if chain else ["No chain was named, so Ethereum is used."]
    chain = chain or evm.settings()["default_chain"]
    where, native = lalu.label(chain), lalu.native(chain)
    holder, token = holder_and_token(ask, chain)
    if not holder:
        return missing(["the address (0x followed by 40 hex digits) or ENS name"], EXAMPLE, METHOD)
    if not evm.ADDRESS.fullmatch(holder) and not ens.NAME.fullmatch(holder):
        return missing([f"an address of 0x and 40 hex digits or an ENS name ({holder} is neither)"], EXAMPLE, METHOD)
    if token and not evm.ADDRESS.fullmatch(token):
        listed, written = lalu.tokens(chain), lambang.tidy(token)
        inside = evm.ADDRESS.search(token)
        if inside or written in listed:
            token = inside.group() if inside else listed[written]
        elif written in (native.upper(), "NATIVE", "NATIVE COIN", "NONE", "NULL", "N/A", where.upper(), *OTHER_NAMES.get(native, ())):
            token = ""
        elif written in ANY_TOKEN:
            token = ""
            notes.append(f"No single token was named, so the balance in {native} is given.")
        else:
            return missing([f"a token listed for {where} ({', '.join(listed) or 'none'}; not {token}) or its contract address"], EXAMPLE, METHOD)
    past = lalu.asked(ask.question, client.now())
    head, reading = await lalu.head(client, chain)
    if past and past.block is not None and past.block > head:
        return missing([f"a block that exists (the newest on {where} is {head:,}; {past.block:,} is not there yet)"], EXAMPLE, METHOD)
    block = head if past is None else past.block if past.block is not None else (await lalu.block_of(client, chain, past.moment))[0]
    address, name, more, reason = await owner_of(client, holder, chain, head)
    if address is None:
        return reply(
            f"No balance: {reason}.",
            verdict="not_found",
            method=METHOD,
            confidence="single",
            fields={"address": name, "chain": chain, "balance": None, "token_symbol": None, "as_of": f"block {head}"},
            evidence=[reading.evidence(block=head)],
            limitations=["The name was looked up in the ENS registry on Ethereum."],
        )
    notes += more + ([f"{name} is resolved with today's ENS record, not the record of that time."] if name and past else [])
    address, symbol, decimals, contract = checksum(address.lower()[2:]), native, 18, None
    if token:
        found = await token_state(client, chain, token, address, block, bool(past))
        if found is None:
            return missing([f"a token contract ({token} answers neither decimals nor balanceOf on {where} at block {block:,})"], EXAMPLE, METHOD)
        symbol, decimals, raw, reading = found
        contract = checksum(token.lower()[2:])
    else:
        result, reading = await lalu.read(client, chain, "eth_getBalance", [address, hex(block)], bool(past))
        raw = int(result, 16)
    amount = Decimal(raw).scaleb(-decimals)
    who = f"{name} ({short(address)})" if name else address
    text = f"{who} {'held' if past else 'holds'} {show(amount)} {symbol} on {where} {lalu.written(past, block)}."
    notes += past.note() if past else []
    body = reply(
        text,
        value=float(amount),
        unit=symbol,
        method=METHOD,
        confidence="partial" if notes else "single",
        fields={"address": address, "chain": chain, "balance": float(amount), "token_symbol": symbol, "as_of": f"block {block}"},
        ens_name=name,
        token_contract=contract,
        raw_balance=str(raw),
        decimals=decimals,
        block=block,
        evidence=[reading.evidence(block=block)],
        limitations=[
            *notes,
            "A balance changes with every transfer; this is the balance after the block named.",
            *(["Shown to 6 decimals; raw_balance holds every unit."] if amount != round(amount, 6) else []),
        ],
    )
    return decided(ask.question, body)
