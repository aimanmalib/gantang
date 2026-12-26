"""Balance of an address or ENS name in a chain's native coin or in one ERC-20 token, read at a numbered block through a public RPC."""
import re
from decimal import Decimal

from teras import ens, evm
from teras.balasan import missing, reply
from teras.silang import checksum

VERSION = "1.0.0"
METHOD = ("The newest block number is read first and every call is made at that block. An ENS name is resolved on Ethereum (EIP-137 namehash, the "
          "registry's resolver, then its addr() record). The native coin balance is eth_getBalance; a token balance is balanceOf() on the token's "
          "contract divided by 10^decimals() of that contract. Token symbols are understood only when listed for the chain (config/token.yaml).")
WHY_DISTINCT = "Reads the balance on chain at a stated block number, resolves ENS names itself, and divides by the token contract's own decimals."
EXAMPLE = "What is the USDC balance of vitalik.eth on Ethereum?"
TOKEN_BEFORE = re.compile(r"\b(?:token|contract|erc-?20)\s*(?:address)?\s*[:=]?\s*$", re.I)


def show(value):
    text = f"{value:,.6f}"
    return text.rstrip("0").rstrip(".")


def short(address):
    return f"{address[:6]}…{address[-4:]}"


def holder_and_token(ask):
    """(holder text, token text or '') from the parameters, else from the question."""
    text = ask.question
    holder, token = ask.get("address"), ask.get("token")
    addresses = [(m.start(), m.group()) for m in evm.ADDRESS.finditer(text)]
    tokens = [address for at, address in addresses if TOKEN_BEFORE.search(text[:at])]
    others = [address for _, address in addresses if address not in tokens]
    if not holder:
        named = ens.NAME.search(text)
        holder = others[0] if others else named.group(1) if named else ""
    if not token:
        token = tokens[0] if tokens else (others[1] if len(others) > 1 else "")
        if not token:
            rest = ens.NAME.sub(" ", evm.ADDRESS.sub(" ", text))
            symbol = evm.target(rest)
            token = symbol.symbol if symbol.address else ""
    return holder.strip(), token.strip()


async def answer(ask, client):
    text = " ".join(part for part in (ask.get("chain"), ask.question) if part)
    chain = evm.chain_in(text)
    other = evm.other_chain(text) if chain is None else None
    if other or (chain is None and ask.get("chain")):
        return missing([f"a chain this service reads ({evm.chains()}); {other or ask.get('chain')} is not one of them"], EXAMPLE, METHOD)
    notes = [] if chain else [f"No chain was named, so {evm.settings()['default_chain'].capitalize()} is used."]
    chain = chain or evm.settings()["default_chain"]
    holder, token = holder_and_token(ask)
    if not holder:
        return missing(["the address (0x followed by 40 hex digits) or ENS name"], EXAMPLE, METHOD)
    block, reading = await evm.head(client, chain)
    name = None
    if not evm.ADDRESS.fullmatch(holder):
        if not ens.NAME.fullmatch(holder):
            return missing([f"an address of 0x and 40 hex digits or an ENS name ({holder} is neither)"], EXAMPLE, METHOD)
        name = holder.lower()
        ens_block = block if chain == "ethereum" else (await evm.head(client, "ethereum"))[0]
        try:
            resolved, reason = await ens.resolve(client, name, ens_block)
        except ens.NotAscii:
            resolved, reason = None, f"{holder} is not plain ASCII and is not normalised here"
        if resolved is None:
            return reply(f"No balance: {reason}.", verdict="not_found", method=METHOD, confidence="single",
                         fields={"address": name, "chain": chain, "balance": None, "token_symbol": None, "as_of": f"block {ens_block}"},
                         evidence=[reading.evidence(block=block)], limitations=["The name was looked up in the ENS registry on Ethereum."])
        holder = resolved
        if chain != "ethereum":
            notes.append(f"{name} was resolved on Ethereum; the same address is read on {chain.capitalize()}.")
    address = checksum(holder.lower()[2:])
    symbol, decimals, contract = evm.settings()["chains"][chain]["native"], 18, None
    if token and not evm.ADDRESS.fullmatch(token):
        listed = evm.listed(chain)
        if token.upper() == symbol or token.upper() in ("", "NATIVE"):
            token = ""
        elif token.upper() not in listed:
            return missing([f"a token listed for {chain.capitalize()} ({', '.join(listed)}) or its contract address; {token} is not listed"], EXAMPLE, METHOD)
        else:
            token = listed[token.upper()]
    if token:
        found, _ = await evm.token(client, chain, token, block)
        if found is None:
            return missing([f"a token contract ({token} answers neither totalSupply nor decimals on {chain.capitalize()})"], EXAMPLE, METHOD)
        raw = await evm.balance(client, chain, token, address, block)
        symbol, decimals, contract = found.symbol or "tokens", found.decimals, checksum(token.lower()[2:])
    else:
        result, _ = await client.rpc(evm.settings()["chains"][chain]["source"], "eth_getBalance", [address, hex(block)])
        raw = int(result or "0x0", 16)
    amount = Decimal(raw).scaleb(-decimals)
    who = f"{name} ({short(address)})" if name else address
    text = f"{who} holds {show(amount)} {symbol} on {chain.capitalize()} at block {block:,}."
    return reply(text, value=float(amount), unit=symbol, method=METHOD, confidence="partial" if notes else "single",
                 fields={"address": address, "chain": chain, "balance": float(amount), "token_symbol": symbol, "as_of": f"block {block}"},
                 ens_name=name, token_contract=contract, raw_balance=str(raw), decimals=decimals, block=block,
                 evidence=[reading.evidence(block=block)],
                 limitations=[*notes, "A balance changes with every transfer; this is the balance at the block named.",
                              *(["Shown to 6 decimals; raw_balance holds every unit."] if amount != round(amount, 6) else [])])
