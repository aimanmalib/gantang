"""Total value locked in a DeFi protocol, a chain or one Uniswap pool, in US dollars."""
import asyncio
import re

from teras import evm, llama, tasik
from teras.balasan import missing, reply

VERSION = "1.1.1"
METHOD = ("A protocol's value is the figure DefiLlama lists for it; a protocol with several versions (Aave V1, V2, V3 ...) is the sum of them, each given. "
          "Borrowed amounts, staked governance tokens and pool2 are not added. On a chain: the part of the protocol on that chain. A chain's value is the "
          "sum of the protocols on it as DefiLlama counts it. A pool named by its address or by a pair, or a token named alone, is read on chain at one block: the "
          "tokens the Uniswap pool contract holds x their prices (stablecoins 1, Chainlink ETH/USD and BTC/USD, else the pool's own price).")
WHY_DISTINCT = "Adds up a protocol's versions and shows each, gives the part on one chain apart, and reads a single pool from its contract at a numbered block."
EXAMPLE = "What is the TVL of Aave on Arbitrum?"
PAIR = re.compile(r"\b([A-Za-z][A-Za-z0-9.]{1,9})\s?[/-]\s?([A-Za-z][A-Za-z0-9.]{1,9})\b")
EVERYTHING = re.compile(r"\b(?:total|whole|entire|overall|all)\b.*\b(?:defi|chains)\b|\bdefi\b.*\b(?:total|overall|tvl)\b", re.I)
WRAPPED = {"ETH": "WETH", "BTC": "WBTC", "MATIC": "WPOL", "POL": "WPOL"}


CHANGE = re.compile(r"\b(?:chang\w+|drop\w*|grow\w*|grew|fall\w*|fell|ris(?:e|ing)|rose|"
                    r"trend\w*|24 ?h\w*|last (?:day|week|month|year)|this (?:week|month|year)|yesterday)\b", re.I)
LIMIT = re.compile(r"\b(above|over|exceed\w*|(?:more|greater|higher|larger|bigger) than|below|under|(?:less|lower|smaller) than)\s+(?:usd\s*|us)?\$?\s?(\d[\d,]*(?:\.\d+)?)\s*"
                   r"(k|m|b|t|thousand|million|billion|trillion|bn|mn)?\b", re.I)
SCALE = {"k": 1e3, "t": 1e12, "m": 1e6, "b": 1e9, "thousand": 1e3, "trillion": 1e12}
WITHOUT = re.compile(r"\b(?:exclud\w+|except|without|minus|left out|leaving out|not counting)\b", re.I)
LEFT_OUT = re.compile(r"\bnot\s+(?:the\s+|for\s+|on\s+)?[A-Z][\w.]*(?=\s*(?:,|but\b))")


def decided(question, body):
    """The reply with a yes or no in front when the question sets a limit ("above $10 billion?")."""
    limit = LIMIT.search(question)
    if not limit or body.get("value") is None or not re.search(r"(?:^|[.,;:]\s*)(?:is|are|does|do|has|have)\b", question, re.I):
        return body
    unit = (limit[3] or "").lower()
    bar = float(limit[2].replace(",", "")) * (SCALE.get(unit) or SCALE.get(unit[:1], 1))
    more = re.match(r"above|over|exceed|more|greater|higher|larger|bigger", limit[1], re.I)
    lead = "Yes, " if (body["value"] > bar if more else body["value"] < bar) else "No, "
    return {key: lead + re.sub(r"^The ", "the ", value) if value == body["answer"] and isinstance(value, str) else value for key, value in body.items()}


def money(value):
    for size, word in ((1e12, "trillion"), (1e9, "billion"), (1e6, "million")):
        if value >= size:
            return f"${value / size:,.2f} {word}"
    return f"${value:,.0f}"


def pair_in(text, chain):
    """"WETH/USDC" when both sides are listed tokens of the chain, with ETH read as WETH."""
    for match in PAIR.finditer(text):
        sides = [WRAPPED.get(side.upper(), side.upper()) for side in match.groups()]
        if all(side in evm.listed(chain) for side in sides) and sides[0] != sides[1]:
            return sides
    return None


async def on_chain(client, pools, chain, block, reading, rule, label):
    """The reply for pools read at one block, or None when none of them could be read and priced."""
    read = await asyncio.gather(*(tasik.read_pool(client, chain, pool, block, rule) for pool in pools))
    seen = list(zip(pools, read, strict=True))
    seen = [(pool, found) for pool, found in seen if found and found["liquidity_usd"]]
    if not seen:
        return None
    value = sum(found["liquidity_usd"] for _, found in seen)
    what = label or f"the {'/'.join(symbol for symbol, _, _ in seen[0][1]['tokens'])} pool"
    counted = f" ({len(seen)} on Uniswap)" if len(seen) > 1 else ""
    lead = f"{what[0].upper()}{what[1:]} on {chain.capitalize()}{counted} hold{'' if label else 's'} {money(float(value))} at block {block:,}."
    return reply(lead, value=float(round(value, 2)), unit="USD", method=METHOD, confidence="single",
                 fields={"protocol_or_chain": what, "tvl_usd": float(round(value, 2)), "chain_tvl_usd": None, "as_of": f"block {block}"}, chain=chain,
                 pools=[{"address": pool, "tokens": [symbol for symbol, _, _ in found["tokens"]], "tvl_usd": float(round(found["liquidity_usd"], 2))} for pool, found in seen],
                 evidence=[reading.evidence(block=block)],
                 limitations=["A pool's balance includes uncollected fees and, in v3, tokens outside the current price range.",
                              *(["Only the pools against WETH and USDC on Uniswap are added; other exchanges are not."] if len(seen) > 1 else [])])


async def pool_reply(ask, client, text, named):
    """A pool by address or pair, or a listed token named with no protocol; None when the question is about none of these."""
    rule, goal = ask.options, evm.target(text)
    pair = None if goal.address and evm.ADDRESS.search(text) else pair_in(text, goal.chain)
    alone = not named and not pair and goal.address
    if goal.other_chain or not (evm.ADDRESS.search(text) or pair or alone):
        return None
    block, reading = await evm.head(client, goal.chain)
    if evm.ADDRESS.search(text):
        pools, label = [goal.address], ""
    elif pair:
        found = await tasik.candidates(client, goal.chain, " ".join(pair) + " " + text, block, rule)
        read = await asyncio.gather(*(tasik.read_pool(client, goal.chain, pool, block, rule) for pool in found))
        read = [(held["liquidity_usd"] or 0, pool) for pool, held in zip(found, read, strict=True) if held]
        pools, label = [max(read)[1]] if read else [], ""
    else:
        pools, label = [], f"the {goal.symbol} pools"
        others = [side for side in rule["pair_with"] if side in evm.listed(goal.chain) and side != goal.symbol]
        for some in await asyncio.gather(*(tasik.candidates(client, goal.chain, f"{goal.symbol} {other}", block, rule) for other in others)):
            pools += some
    return await on_chain(client, list(dict.fromkeys(pools)), goal.chain, block, reading, rule, label)


def told(items):
    """One sentence for [(name, dollars)], the first with the full words."""
    (name, value), *more = items
    return f"The current total value locked in {name} is {money(value)}" + "".join(f"; in {other} it is {money(figure)}" for other, figure in more) + "."


def made_of(item):
    """The versions a protocol's figure is the sum of; empty for a single one."""
    if len(item.members) < 2:
        return ""
    return f"{item.name} is the sum of {', '.join(f'{name} {money(value)}' for name, value in item.members[:4])}{' and others' if len(item.members) > 4 else ''}."


async def answer(ask, client):
    return decided(ask.question, await looked_up(ask, client))


async def looked_up(ask, client):
    rule = ask.options
    given, text = ask.get("protocol"), LEFT_OUT.sub(" ", ask.question)
    whole = " ".join(part for part in (given, text) if part)
    if not re.search(r"[A-Za-z0-9]{2}", whole):
        return missing(["the protocol, pool or chain"], EXAMPLE, METHOD)
    if evm.ADDRESS.search(whole):
        return await pool_reply(ask, client, whole, []) or missing(["a protocol, chain or Uniswap pool (the address given is no pool that can be priced)"], EXAMPLE, METHOD)
    if re.search(r"\bpool\b", whole, re.I) and pair_in(whole, evm.target(whole).chain) and (body := await pool_reply(ask, client, whole, [])):
        return body
    (names, listing), (places, chain_reading) = await llama.protocols(client), await llama.chains(client)
    lookup = given or text
    found = llama.said(lookup, [places, names], rule["aliases"], bool(given), set(rule["not_names"]), rule["floor_usd"])
    if not found and not re.search(r"\b(?:pools?|token|liquidity)\b", text, re.I):   # "tvl of hyperliquid", all in small letters: large names only
        found = llama.said(lookup.title(), [names, places], rule["aliases"], False, set(rule["not_names"]), rule["floor_small_letters_usd"])
    if given and text and not any(item.kind == "chain" for item in found):   # the chain may stand in the question only
        found += [item for item in llama.said(text, [places], rule["aliases"], False, set(rule["not_names"]), rule["floor_usd"])][:1]
    on = [item for item in found if item.kind == "chain"]
    held = [item for item in found if item.kind != "chain"]
    if not held and (not found or re.search(r"\b(?:pools?|token|liquidity)\b", whole, re.I)) and (body := await pool_reply(ask, client, whole, held)):
        return body
    stamp, evidence = listing.retrieved_at, [listing.evidence()]
    notes = ["DefiLlama renews its figures about once an hour; value moves with token prices.",
             *(["This is the value now; its change over time is not given."] if CHANGE.search(whole) else [])]
    if held:
        minus = bool(WITHOUT.search(whole))
        first, chain = held[0], on[0] if on and not minus else None
        if minus:
            notes.insert(0, "The part to leave out was not subtracted: this is the whole figure.")
        part = next((value for name, value in first.chains.items() if chain and llama.plain(name) in rule["same_chain"].get(chain.name, [llama.plain(chain.name)])), None)
        if chain and part is None:
            return reply(f"DefiLlama lists no value of {first.name} on {chain.name}. On all its chains {first.name} has {money(first.tvl)} in total value locked.",
                         value=first.tvl, unit="USD", method=METHOD, confidence="partial", evidence=evidence,
                         fields={"protocol_or_chain": first.name, "tvl_usd": round(first.tvl, 2), "chain_tvl_usd": None, "as_of": stamp}, limitations=notes)
        more = [(item.name, item.tvl) for item in dict.fromkeys(held[1:]) if item.name != first.name][:2]
        lead = told([(f"{first.name} on {chain.name}", part) if chain else (first.name, first.tvl), *more])
        beside = f"On all its chains {first.name} has {money(first.tvl)}." if chain else made_of(first)
        notes = [*notes[:minus], *([beside] if beside else []), *notes[minus:]]
        if first.category == "CEX":
            notes.append("This is an exchange that keeps its customers' coins, not a DeFi protocol.")
        figure = part if chain else first.tvl
        return reply(lead, value=round(figure, 2), unit="USD", method=METHOD, confidence="partial" if minus else "single",
                     fields={"protocol_or_chain": first.name, "tvl_usd": round(first.tvl, 2), "chain_tvl_usd": round(part, 2) if chain else None, "as_of": stamp},
                     versions=[{"name": name, "tvl_usd": round(value, 2)} for name, value in first.members], evidence=evidence, limitations=notes)
    if on:
        lead = told([(item.name, item.tvl) for item in on[:3]])
        return reply(lead, value=round(on[0].tvl, 2), unit="USD", method=METHOD, confidence="single",
                     fields={"protocol_or_chain": on[0].name, "tvl_usd": round(on[0].tvl, 2), "chain_tvl_usd": None, "as_of": chain_reading.retrieved_at},
                     evidence=[chain_reading.evidence()], limitations=[*notes, "Liquid staking and value counted twice are left out of a chain's figure."])
    if EVERYTHING.search(whole):
        total = sum(item.tvl for item in places.values())
        return reply(told([("DeFi across all chains", total)]), value=round(total, 2), unit="USD", method=METHOD, confidence="single",
                     fields={"protocol_or_chain": "all chains", "tvl_usd": round(total, 2), "chain_tvl_usd": None, "as_of": chain_reading.retrieved_at},
                     evidence=[chain_reading.evidence()], limitations=[*notes, f"The sum of the {len(places)} chains DefiLlama lists."])
    if given:
        return reply(f"No protocol, chain or pool called {given[:80]} is listed by DefiLlama, so no value is given.", verdict="not_found", method=METHOD, confidence="single",
                     fields={"protocol_or_chain": given[:80], "tvl_usd": None, "chain_tvl_usd": None, "as_of": stamp},
                     evidence=evidence, limitations=["Only listed names are known."])
    return missing(["the protocol, pool or chain (by its name as DefiLlama lists it)"], EXAMPLE, METHOD)
