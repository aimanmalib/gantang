"""Total supply of an ERC-20 token, read from the contract at a numbered block."""
import asyncio
from dataclasses import replace
from decimal import Decimal

from teras import arkib, evm, lalu, lambang
from teras.balasan import missing, reply

VERSION = "1.1.0"
METHOD = ("total_supply = totalSupply() / 10^decimals(), both read from the token contract at one numbered block through a public RPC. Balances held at "
          "the burn addresses are read at the same block and reported beside it; they are not taken off. A past block or day that the question names is read at "
          "that block (the last one before 00:00 UTC of the day, or before the time given) from an archive node.")
WHY_DISTINCT = "Reads totalSupply() and decimals() from the contract itself at a block number it names, so anyone can repeat the call and get the same figure."
EXAMPLE = "What is the total supply of USDC on Ethereum?"


def show(value):
    text = f"{value:,.6f}".rstrip("0").rstrip(".")
    return text or "0"


async def answer(ask, client):
    text = " ".join(part for part in (ask.get("token"), ask.question) if part)
    if not text.strip():
        return missing(["the token (symbol or contract address, and its chain)"], EXAMPLE, METHOD)
    goal = evm.target(text)
    if goal.other_chain:
        return missing([f"a chain this service reads ({evm.chains()}); {goal.other_chain} is not one of them"], EXAMPLE, METHOD)
    if goal.address is None:   # a token of the longer list: the parameter by symbol or name, a question only next to a word about tokens
        more = lalu.tokens(goal.chain)
        symbol = name if (name := lambang.tidy(ask.get("token"))) in more else lambang.written(ask.question, goal.chain)
        goal = replace(goal, address=more[symbol], symbol=symbol) if symbol else goal
    chain_entry = evm.settings()["chains"][goal.chain]
    if goal.address is None:
        if goal.symbol and goal.symbol.upper() == chain_entry["native"] and not evm.listed(goal.chain).get(goal.symbol.upper()):
            return missing([f"a token contract ({goal.symbol} is the native coin of {goal.chain}; it has no totalSupply() to read)"], EXAMPLE, METHOD)
        named = f"{goal.symbol} is not in the token list for {goal.chain}" if goal.symbol else "no token is named"
        return missing([f"the token contract address ({named}; send the 0x address and the chain)"], EXAMPLE, METHOD)
    past = lalu.asked(ask.question, client.now())
    try:
        client, block, _ = await arkib.at(client, goal.chain, past, feeds=False) if past else (client, *await evm.head(client, goal.chain))
    except arkib.NotYet as reason:
        return missing([str(reason)], EXAMPLE, METHOD)
    found, reading = await evm.token(client, goal.chain, goal.address, block)
    if found is None:
        return reply(f"{goal.address} on {goal.chain} does not answer totalSupply() and decimals() at block {block:,}, so it is not an ERC-20 token there. "
                     "No supply is given.", verdict="not_a_token", method=METHOD, confidence="single", chain=goal.chain, address=goal.address, block=block,
                     evidence=[reading.evidence(block=block)], limitations=["Only ERC-20 contracts are read."])
    burns = await asyncio.gather(*(evm.balance(client, goal.chain, goal.address, holder, block) for holder in evm.settings()["burn"]))
    burned = Decimal(sum(burns)).scaleb(-found.decimals)
    symbol = found.symbol or goal.symbol or "the token"
    head = (f"The total supply of {symbol} on {goal.chain.capitalize()} {'was' if past else 'is'} {show(found.supply)} tokens {lalu.written(past, block)} "
            f"(contract {found.address}, {found.decimals} decimals).")
    if burned:
        head += f" Of these, {show(burned)} {'sat' if past else 'sit'} at burn addresses and cannot move; they are still counted in totalSupply()."
    if not goal.chain_named:
        head += f" No chain was named, so {goal.chain.capitalize()} was read."
    if goal.symbol and found.symbol and found.symbol.upper().removesuffix("0") != goal.symbol.upper().removesuffix("0").removesuffix(".E"):
        head += f" The contract calls itself {found.symbol}."
    limitations = [*(past.note() if past else []),
                   "totalSupply() is what the contract reports; for bridged tokens it counts only the copies on this chain.",
                   "Minting and burning change the figure from block to block."]
    return reply(head, method=METHOD, confidence="partial" if past and past.vague else "single", value=found.supply,
                 unit=f"{symbol} (whole tokens)", fields={"total_supply": found.supply},
                 token=symbol, chain=goal.chain, address=found.address, decimals=found.decimals, raw_total_supply=str(found.raw_supply), block=block,
                 at_burn_addresses=burned, evidence=[reading.evidence(block=block, call="totalSupply(), decimals(), symbol()")], limitations=limitations)
