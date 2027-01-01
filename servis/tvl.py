"""Total value locked in a DeFi protocol, a chain or one Uniswap pool, in US dollars."""
import asyncio
import datetime as dt
import re

from teras import evm, lalu, llama, satukolam, tasik, ubahtvl
from teras.ambang import decided
from teras.balasan import missing, reply
from teras.klien import SourceDown

VERSION = "2.1.0"
METHOD = ("A protocol's value is the figure DefiLlama lists for it; a protocol with several versions (Aave V1, V2, V3 ...) is the sum of them, each given. "
          "Borrowed amounts, staked governance tokens and pool2 are not added. On a chain: the part of the protocol on that chain. A chain's value is the "
          "sum of the protocols on it as DefiLlama counts it. For a past day the figure is DefiLlama's daily history: the last reading not after 00:00 UTC of the day, or "
          "the time, asked. A change over 1, 7 or 30 days is the figure against "
          "the one that many days before. A pool named by its address or by a pair, or a token named alone, is read on chain at one block: the "
          "tokens the Uniswap pool contract holds x their prices (stablecoins 1, Chainlink ETH/USD and BTC/USD, else the pool's own price).")
WHY_DISTINCT = "Adds up a protocol's versions and shows each, gives the part on one chain apart, and reads a single pool from its contract at a numbered block."
EXAMPLE = "What was the TVL of Aave on Arbitrum on 1 June 2025?"
PAIR = re.compile(r"\b([A-Za-z][A-Za-z0-9.]{1,9})\s?[/-]\s?([A-Za-z][A-Za-z0-9.]{1,9})\b")
POOL = re.compile(r"\bpool\b", re.I)
SOLANA = re.compile(r"\b[1-9A-HJ-NP-Za-km-z]{32,44}\b")   # an account of Solana in base 58
TICKERS = re.compile(r"(?<![\w/])(?!TVL)[a-z]{0,4}[A-Z][A-Za-z0-9.]{1,9}/(?!TVL)[a-z]{0,4}[A-Z][A-Za-z0-9.]{1,9}\b(?!/)")   # "SOL/USDC": a pair not read here
ELSEWHERE = re.compile(r"\b(?:on|of|at)\s+(?!Uniswap|Ethereum|Arbitrum|Base|Optimism|Polygon)[A-Z][a-z]+\b")   # "on Curve": not the Uniswap pool of that pair
EVERYTHING = re.compile(r"\b(?:total|whole|entire|overall|all)\b.*\b(?:defi|chains)\b|\bdefi\b.*\b(?:total|overall|tvl)\b", re.I)
WRAPPED = {"ETH": "WETH", "BTC": "WBTC", "MATIC": "WPOL", "POL": "WPOL"}


UNCHANGED = "This is the value now; its change over time is not given."
CHANGE = re.compile(r"\b(?:chang\w+|drop\w*|grow\w*|grew|fall\w*|fell|ris(?:e|ing)|rose|"
                    r"trend\w*|24 ?h\w*|last (?:day|week|month|year)|this (?:week|month|year)|yesterday)\b", re.I)
WITHOUT = re.compile(r"\b(?:exclud\w+|except|without|minus|left out|leaving out|not counting)\b", re.I)
SORT = re.compile(r"\s*\(([A-Za-z][\w &/-]{1,30})\)")
LEFT_OUT = re.compile(r"\bnot\s+(?:the\s+|for\s+|on\s+)?[A-Z][\w.]*(?=\s*(?:,|but\b))")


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
    past = lalu.asked(ask.question, client.now())
    if past and (past.block is not None or past.moment and (client.now() - past.moment).total_seconds() > rule["pool_now_s"]):
        return unread("past value of a single pool", None)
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


def told_past(what, seen):
    """The sentence for one day, or for two days with the change between them. `seen` = [(moment, dollars)]."""
    days = [f"{moment.day} {moment:%B %Y}" for moment, _ in seen]
    if len(seen) == 1:
        return f"{what}: {money(seen[0][1])} on {days[0]}."
    first, last = seen[0][1], seen[1][1]
    change = f", {'up' if last >= first else 'down'} {money(abs(last - first))} ({abs(last / first - 1) * 100:.1f}%)" if first else ""
    return f"The total value locked in {what} was {money(first)} on {days[0]} and {money(last)} on {days[1]}{change}."


async def was(client, item, chain, moments, same_chain, slugs, notes, question=""):
    """The figure of a protocol or chain on a past day, or on two. `chain` = only the part on that chain."""
    held, reading = await llama.history(client, item, slugs)
    days, what = held["all"], item.name
    if chain:
        names, what = same_chain.get(chain.name, [llama.plain(chain.name)]), f"{item.name} on {chain.name}"
        days = next((rows for name, rows in held["on"].items() if llama.plain(name) in names), [])
    found = [llama.on_day(days, moment) for moment in moments]
    if not days or None in found:
        first = dt.datetime.fromtimestamp(days[0][0], dt.UTC) if days else None
        since = f"; its history there starts on {first.day} {first:%B %Y}" if first else ""
        return reply(f"DefiLlama has no figure for {what} on that day{since}.", verdict="not_found", method=METHOD, confidence="single", evidence=[reading.evidence()],
                     fields={"protocol_or_chain": item.name, "tvl_usd": None, "chain_tvl_usd": None, "as_of": moments[0].date().isoformat()}, limitations=notes)
    seen = [(moment, value) for moment, (value, _) in zip(moments, found, strict=True)]
    value = seen[-1][1]
    whole = llama.on_day(held["all"], moments[-1]) if chain else found[-1]
    lead = told_past(what, seen)
    changes = ubahtvl.from_days(days, moments[0], value, ubahtvl.spans(question)) if len(seen) == 1 else {}
    if changes:
        lead = f"{lead[:-1]}, {ubahtvl.words(changes)}."
    if not chain and ubahtvl.TOP.search(question):
        on = {name: part[0] for name, rows in held["on"].items() if (part := llama.on_day(rows, moments[-1]))}
        lead = f"{lead} {ubahtvl.largest(on, question, value, money)}".strip()
    return reply(lead, value=round(value, 2), unit="USD", method=METHOD, confidence="partial" if notes else "single",
                 fields={"protocol_or_chain": item.name, "tvl_usd": round(whole[0], 2) if whole else None, "chain_tvl_usd": round(value, 2) if chain else None,
                         "as_of": found[-1][1].strftime("%Y-%m-%dT%H:%M:%SZ")},
                 **ubahtvl.fields(changes), readings=[{"as_of": when.strftime("%Y-%m-%dT%H:%M:%SZ"), "tvl_usd": round(dollars, 2)} for dollars, when in found],
                 evidence=[reading.evidence()],
                 limitations=[*notes, "DefiLlama keeps one figure a day, taken at about 00:00 UTC, and may correct an old one later."])


async def changed(client, item, chain, question, rule, value):
    """{days: per cent} for the changes asked: from the list, else from the history; {} when none is asked or none could be read."""
    asked = ubahtvl.spans(question)
    held = {days: ubahtvl.listed(item, days) for days in asked if days < 30} if asked and not chain and item.kind != "chain" else {}
    if not asked or len(held) == len(asked) and None not in held.values():
        return held
    try:
        history, _ = await llama.history(client, item, rule["history_slug"])
    except SourceDown:
        return {}
    names = rule["same_chain"].get(chain.name, [llama.plain(chain.name)]) if chain else []
    rows = next((part for name, part in history["on"].items() if llama.plain(name) in names), []) if chain else history["all"]
    found = ubahtvl.from_days(rows, client.now(), value, asked)
    found = {days: held[days] if held.get(days) is not None else change for days, change in found.items()}
    return found if any(change is not None for change in found.values()) else {}


def told(items):
    """One sentence for [(name, dollars)], the first with the full words."""
    (name, value), *more = items
    return f"The current total value locked in {name} is {money(value)}" + "".join(f"; in {other} it is {money(figure)}" for other, figure in more) + "."


def made_of(item):
    """The versions a protocol's figure is the sum of; empty for a single one."""
    if len(item.members) < 2:
        return ""
    return f"{item.name} is the sum of {', '.join(f'{name} {money(value)}' for name, value in item.members[:4])}{' and others' if len(item.members) > 4 else ''}."


def unread(what, name):
    """The reply for one pool or vault that is not read here."""
    return reply(f"Cannot tell: the {what} is not one of those read here, so its value locked is not given.", verdict="not_covered", method=METHOD,
                 confidence="none", fields={"protocol_or_chain": name, "tvl_usd": None, "chain_tvl_usd": None, "as_of": None},
                 limitations=["The value of the whole protocol is not the value of one pool, so it is not given in its place.",
                              "Single pools are read from Uniswap contracts on Ethereum and its rollups only."])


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
    if POOL.search(whole) and (other := satukolam.elsewhere(whole, rule)):   # the Uniswap pool of the same pair is another pool
        return unread(other, other)
    if re.search(r"\bpool\b", whole, re.I) and pair_in(whole, evm.target(whole).chain) and (body := await pool_reply(ask, client, whole, [])):
        return body
    if POOL.search(whole) and (pool := next((m[0] for m in SOLANA.finditer(whole) if all(re.search(kind, m[0]) for kind in ("[0-9]", "[A-Z]", "[a-z]"))), None)
                                or (pair := TICKERS.search(whole)) and (not pair_in(whole, evm.target(whole).chain) or ELSEWHERE.search(whole)) and pair[0]):
        return unread(f"pool {pool}", pool)
    (names, listing), (places, chain_reading) = await llama.protocols(client), await llama.chains(client)
    sorts = {item.category.lower() for item in names.values() if item.category}   # "Venus Core (Lending)": the sort of protocol is no second name
    given, text = (SORT.sub(lambda m: " " if m[1].lower() in sorts or m[1].lower().rstrip("s") in sorts else m[0], part) for part in (given, text))
    if second := llama.second_name(given or text, [places, names], rule["aliases"]):   # "Compound V3 (Comet)": the brackets name the same thing again
        given, text = given.replace(second, " "), text.replace(second, " ")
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
    own = [item.name for item in held]
    if found and (single := satukolam.named(whole, [item.name for item in found], rule, own) or satukolam.token_in(whole, own, rule)):
        return unread(single, single)
    past = lalu.asked(ask.question, client.now())
    if past and past.moment and found and not WITHOUT.search(whole):
        moments = lalu.two(ask.question, client.now()) or [past.moment]
        return await was(client, (held or on)[0], on[0] if held and on else None, moments, rule["same_chain"], rule["history_slug"],
                         past.note() if len(moments) == 1 else [], ask.question)
    stamp, evidence = listing.retrieved_at, [listing.evidence()]
    notes = ["DefiLlama renews its figures about once an hour; value moves with token prices.",
             *(["This is the value now, not the value at the block named."] if past and past.block is not None else []),
             *([UNCHANGED] if CHANGE.search(whole) else [])]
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
        changes = await changed(client, first, chain, ask.question, rule, figure)
        if changes:
            lead = f"{lead} {first.name} is {ubahtvl.words(changes)}." if more else f"{lead[:-1]}, {ubahtvl.words(changes)}."
            notes = [note for note in notes if note != UNCHANGED]
        if not chain and ubahtvl.TOP.search(ask.question) and (tops := ubahtvl.largest(first.chains, ask.question, first.tvl, money)):
            lead = f"{lead} {tops}"
        return reply(lead, value=round(figure, 2), unit="USD", method=METHOD, confidence="partial" if minus else "single",
                     fields={"protocol_or_chain": first.name, "tvl_usd": round(first.tvl, 2), "chain_tvl_usd": round(part, 2) if chain else None, "as_of": stamp},
                     **ubahtvl.fields(changes), versions=[{"name": name, "tvl_usd": round(value, 2)} for name, value in first.members], evidence=evidence, limitations=notes)
    if on:
        lead = told([(item.name, item.tvl) for item in on[:3]])
        if len(on) == 1 and (changes := await changed(client, on[0], None, ask.question, rule, on[0].tvl)):
            lead, notes = f"{lead[:-1]}, {ubahtvl.words(changes)}.", [note for note in notes if note != UNCHANGED]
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
