"""Wash trading: how much of a volume goes round in circles, from trades in the question or from a pool's recent swaps."""
import asyncio
from decimal import Decimal

from teras import arah, evm, pertukaran, petunjukcuci, pindahan, samarata, tandacuci
from teras.balasan import missing, reply
from teras.klien import SourceDown

VERSION = "1.2.0"
METHOD = ("Trades become a directed graph of who sent how much to whom. Circular volume = trades with oneself, then round trips between two parties, then "
          "three-party cycles, each taken at its smallest leg in a fixed order. wash_volume_pct = circular volume / total volume x 100. For a token or pool "
          "address, the Uniswap Swap events of the last block window are read: a buy is pool -> recipient, a sale is recipient -> pool, and round trips by "
          "recipients that are contracts (routers, arbitrage and MEV bots) are reported but not counted. On chain the verdict is at most likely_wash_trading. "
          "When the question says which wallets belong together, everything they trade among themselves is counted. When it states how much of the volume went "
          "round, that share is worked out and graded by the same limits. "
          "When it states facts and no list of trades, the signs in them are named: one owner on both sides is wash trading by definition, "
          "other signs only point to it.")
WHY_DISTINCT = "Computes the circular share of the volume itself, from the trades given or from swap events read on chain, and shows every loop it counted."
EXAMPLE = "A sold 500 XYZ to B, B sold 500 XYZ to C and C sold 500 XYZ back to A. Is this wash trading?"


def grade(share, enough, options):
    if not enough:
        return "inconclusive"
    if share >= options["wash_share_pct"]:
        return "wash_trading"
    return "likely_wash_trading" if share >= options["likely_share_pct"] else "organic"


def short(name):
    return f"{name[:6]}…{name[-4:]}" if name.startswith("0x") and len(name) > 14 else name


def amount(value):
    return f"{value:,.6f}".rstrip("0").rstrip(".")


def loop_text(ring, low):
    if len(ring) == 1:
        return f"{short(ring[0])} traded {amount(low)} with itself"
    return f"{' → '.join(short(n) for n in [*ring, ring[0]])} ({amount(low)} each leg)"


def label(verdict):
    return {"wash_trading": "Wash trading", "likely_wash_trading": "Likely wash trading", "organic": "No wash trading found",
            "inconclusive": "Inconclusive"}[verdict]


def from_trades(ask, edges, unread, lost):
    options = ask.options
    parties = {name for edge in edges for name in edge[:2]}
    found = pindahan.analyse(edges, max_cycle=3 if len(parties) <= options["max_parties"] else 2)
    share = round(found["share"], 6)
    verdict = grade(share, found["trades"] >= options["min_trades"], options)
    signals = [loop_text(ring, low) for ring, low in found["loops"]]
    pair = found["top_pair"] or ("", "")
    if found["trades"] >= options["min_trades"] and pair[0] != pair[1] and found["top_pair_share"] >= Decimal(str(options["concentration_share"])):
        signals.append(f"counterparty concentration: {' and '.join(found['top_pair'])} carry {found['top_pair_share'] * 100:.1f} % of the volume")
    head = (f"{label(verdict)}: {share:.2f} % of the volume ({amount(found['circular'])} of {amount(found['total'])}) goes round in circles "
            f"across {found['trades']} trade{'s' if found['trades'] != 1 else ''}.")
    if verdict == "inconclusive":
        head += f" Fewer than {options['min_trades']} trades is too few to judge."
    if lost and verdict in ("organic", "likely_wash_trading"):   # a trade that was not read may close a circle
        verdict = "inconclusive"
        head = f"{label(verdict)}: not every trade in the question could be read, so the share is not known. Of what was read, {head.split(': ', 1)[1]}"
    if signals:
        head += " Loops: " + "; ".join(signals) + "."
    if unread:
        head += " Not read (no trade form recognised): " + " | ".join(f"«{s[:80]}»" for s in unread[:3]) + "."
    alike = pindahan.alike(parties) if len(parties) <= options["max_parties"] else []
    if alike:
        head += " Counted as different parties: " + "; ".join(f"{a} and {b}" for a, b in alike[:3]) + ". If they are the same, the share is higher."
    summary = head.split(". Loops:")[0].rstrip(".") + "."
    return reply(head, method=METHOD, confidence="partial" if unread or alike else "computed", verdict=verdict,
                 fields={"subject": ask.get("subject") or "the trades in the question", "verdict": verdict, "wash_volume_pct": share, "signals": signals,
                         "summary": summary},
                 trades=[{"from": a, "to": b, "amount": v} for a, b, v in edges], circular_volume=found["circular"], total_volume=found["total"],
                 not_read=unread, limitations=["Only the trades written in the question are counted; trades left out change the share.",
                                               "A loop proves circular flow, not intent: market makers can also trade back and forth."])


def from_cluster(ask, edges, held, unread):
    """The reply for trades between wallets of which some belong together: what they trade among themselves is no change of owner, whether or not a loop closes."""
    options, total = ask.options, sum(a for _, _, a in edges)
    inside = [edge for edge in edges if edge[0] in held and edge[1] in held]
    moved = sum((a for _, _, a in inside), Decimal(0))
    share = round(moved * 100 / total, 6)
    verdict = grade(share, len(edges) >= options["min_trades"], options)
    rings = [ring for ring, _ in pindahan.analyse(inside)["loops"]] if inside and len(held) <= options["max_parties"] else []
    loop = f" The transfers close the loop {' → '.join(short(n) for n in [*rings[0], rings[0][0]])}." if rings else " No closed loop was found among them." if inside else ""
    others = sorted({name for edge in edges for name in edge[:2]} - set(held))
    lead = {"wash_trading": "Yes, wash trading", "likely_wash_trading": "Yes, likely wash trading", "organic": "No, organic for the most "
        "part", "inconclusive": label("inconclusive")}[verdict]
    head = (f"{lead}: the affiliated wallets {listed([short(n) for n in held])} moved {amount(moved)} of {amount(total)} among themselves, a wash share "
            f"of {share:.2f} % of the volume.{loop}"
            + (f" Trades with {listed([short(n) for n in others])} are not counted as wash." if others else ""))
    return reply(arah.led(ask.question, head), method=METHOD, confidence="partial" if unread else "computed", verdict=verdict,
                 fields={"subject": ask.get("subject") or "the trades in the question", "verdict": verdict, "wash_volume_pct": share,
                         "signals": [f"{len(inside)} of {len(edges)} trades are between affiliated "
                                     f"wallets", *(loop_text(ring, low) for ring, low in pindahan.analyse(inside)["loops"])],
                         "summary": head}, trades=[{"from": a, "to": b, "amount": v} for a, b, v in edges], circular_volume=moved, total_volume=total, not_read=unread,
                 limitations=["Which wallets belong together is taken from the question.", "Only the trades written in the question are counted."])


def listed(words):
    return ", ".join(words[:-1]) + " and " + words[-1] if len(words) > 1 else words[0]


def from_denials(ask, denied):
    head = f"{label('organic')}: the question states that this does not hold: {listed(denied)}."
    return reply(head, method=METHOD, confidence="partial", verdict="organic", limitations=["The facts are taken as the question states them; no trades were counted."],
                 fields={"subject": ask.get("subject") or "the trading described in the question", "verdict": "organic", "signals": [], "summary": head})


def from_signs(ask, strong, weak, traded=False):
    """The reply for a question that states facts about the trading. One owner on both sides with a second sign is what the term means; the rest is a lead."""
    verdict = "wash_trading" if strong and len(strong) + len(weak) + traded > 1 else "likely_wash_trading" if strong or len(weak) > 1 else "inconclusive"
    part = tandacuci.part(ask.question) if strong else None
    share, some, total = part or (None, None, None)
    given = f", {amount(share)} % of the volume{f' ({amount(some)} of {amount(total)})' if some else ''}" if part else ""
    verdict = "wash_trading" if part and tandacuci.BOTH.search(ask.question) else verdict
    head = f"{label(verdict)}{given}: {listed(strong + weak)}, by the facts in the question."
    return reply(head + (" One such sign also occurs in honest trading." if verdict == "inconclusive" else ""), method=METHOD, confidence="partial", verdict=verdict,
                 fields={"subject": ask.get("subject") or "the trading described in the question", "verdict": verdict, "signals": strong + weak, "summary": head}
                 | ({"wash_volume_pct": share} if part else {}),
                 limitations=["The facts are taken as the question states them; no trades were counted" + ("." if part else " and no share is given.")])


def from_ratios(ask, told):
    """The reply for figures written as name=value: the share of round trips decides, a common funder beside it makes it certain."""
    verdict = grade(told.circular, True, ask.options)
    if verdict == "likely_wash_trading" and (told.funded or 0) >= ask.options["wash_share_pct"]:
        verdict = "wash_trading"
    head = f"{label(verdict)}: {listed(told.signs)}, by the figures in the question."
    return reply(arah.led(ask.question, head), method=METHOD, confidence="partial", verdict=verdict,
                 fields={"subject": ask.get("subject") or "the trading described in the question", "verdict": verdict, "wash_volume_pct": round(told.circular, 6),
                         "signals": told.signs, "summary": head},
                 limitations=[f"The figures are taken as the question states them. {ask.options['wash_share_pct']} % and more is called wash trading, "
                              f"{ask.options['likely_share_pct']} % and more likely wash trading.", "A pattern is a lead, not proof of intent."])


def from_figures(ask, share, some, total):
    """The reply for a question that says itself how much of the volume went round."""
    options, share = ask.options, round(share, 6)
    verdict = grade(share, True, options)
    figures = f" ({amount(some)} of {amount(total)})" if some else ""
    lead = {"wash_trading": "Yes, wash trading", "likely_wash_trading": "Yes, likely wash trading", "organic": "No, the volume as a whole is not wash traded"}[verdict]
    head = f"{lead}: {share:.2f} % of the volume{figures} is circular, by the figures in the question"
    if verdict == "organic":
        head += (f". That part shows the pattern of wash trading; the other {100 - share:.2f} % does not, and the share is below the {options['likely_share_pct']} % from "
                 "which a volume is called likely wash traded here")
    return reply(arah.led(ask.question, f"{head}."), method=METHOD, confidence="partial", verdict=verdict,
                 fields={"subject": ask.get("subject") or "the trading described in the question", "verdict": verdict, "wash_volume_pct": share,
                         "signals": [f"circular volume{figures}"], "summary": f"{head}."}, circular_volume=some, total_volume=total,
                 limitations=[f"The figures are taken as the question states them. {options['wash_share_pct']} % and more is called wash trading, "
                              f"{options['likely_share_pct']} % and more likely wash trading.", "A loop proves circular flow, not intent."])


def wallets(edges, names, counted):
    """[(wallet, its round-trip volume)] for counted wallets, largest first."""
    flows = {}
    for sender, receiver, amount in edges:
        trader, pool = (sender, receiver) if receiver in names else (receiver, sender)
        held = flows.setdefault((trader, pool), [Decimal(0), Decimal(0)])
        held[0 if sender == trader else 1] += amount
    out = {}
    for (trader, _), (sold, bought) in flows.items():
        if counted(trader) and trader not in names:
            out[trader] = out.get(trader, Decimal(0)) + 2 * min(sold, bought)
    return sorted(((t, v) for t, v in out.items() if v), key=lambda item: (-item[1], item[0]))


async def older(client, chain, sides, first, rule, wanted, began):
    """([reading of every pool per step], first block then read, whether the time or the node ended it) for the blocks before `first`: step by step, until the
    pools together have `wanted` more swaps or the steps are used up."""
    got, size = [], rule["step"]
    try:
        async with asyncio.timeout_at(began + rule["until_s"]):
            for done in range(0, rule["steps"], rule["together"]):   # so many steps at the same time
                spans = [(max(first - size * (at + 1), 1), first - size * at - 1) for at in range(min(rule["together"], rule["steps"] - done)) if first - size * at > 1]
                read = await asyncio.gather(*(pertukaran.swaps(client, chain, pool, version, side, *span) for span in spans for pool, version, side in sides))
                got += [read[at:at + len(sides)] for at in range(0, len(read), len(sides))]
                first = spans[-1][0]
                if sum(len(part[0]) for step in got for part in step) >= wanted or first == 1:
                    break
    except (SourceDown, TimeoutError):
        return got, first, True
    return got, first, False


async def on_chain(ask, client, goal):
    options, chain, began = ask.options, goal.chain, asyncio.get_running_loop().time()
    if "wash_blocks" not in evm.settings()["chains"][chain]:
        return reply(f"Inconclusive: swap events on {chain.capitalize()} cannot be read through the free public RPCs this service uses, so no share is given.",
                     method=METHOD, confidence="none", verdict="inconclusive", fields={"subject": goal.symbol or goal.address, "verdict": "inconclusive",
                     "signals": [], "summary": "Swap events could not be read on this chain."}, chain=chain, evidence=[],
                     limitations=["Swap events are read on the chains in config/token.yaml that have a block window."])
    block, _ = await evm.head(client, chain)
    version, pair = await pertukaran.kind(client, chain, goal.address, block)
    if version:
        pools, measured = [(goal.address.lower(), version, pair)], pair[0]
    else:
        found = await pertukaran.pools_for(client, chain, goal.address, block)
        kinds = await asyncio.gather(*(pertukaran.kind(client, chain, pool, block) for pool, _ in found))
        pools, measured = [(pool, v, p) for (pool, v), (_, p) in zip(found, kinds, strict=True) if p], goal.address.lower()
    subject = goal.symbol or goal.address
    if not pools:
        return reply(f"Inconclusive: no Uniswap pool for {subject} on {chain} was found, so there are no swaps to read.", method=METHOD, confidence="single",
                     verdict="inconclusive", fields={"subject": subject, "verdict": "inconclusive", "signals": [], "summary": "No pool found."}, chain=chain,
                     block=block, evidence=[], limitations=["Only Uniswap v2 and v3 pools paired with the configured tokens are looked for."])
    first = block - evm.settings()["chains"][chain]["wash_blocks"] + 1
    read = await asyncio.gather(*(pertukaran.swaps(client, chain, pool, v, int(p[1].lower() == measured), first, block) for pool, v, p in pools))
    edges, more, cut = [edge for got in read for edge in got[0]], [], False
    if len(edges) < options["min_swaps"] and chain in options["quiet"]:   # a quiet pool is read over a longer time before it is called inconclusive
        sides = [(pool, v, int(p[1].lower() == measured)) for pool, v, p in pools]
        more, first, cut = await older(client, chain, sides, first, options["quiet"][chain], options["min_swaps"] - len(edges), began)
        edges = [edge for step in reversed(more) for got in step for edge in got[0]] + edges
    names = {pool for pool, _, _ in pools}
    sellers, buyers = {a for a, _, _ in edges if a not in names}, {b for _, b, _ in edges if b not in names}
    both = sorted(sellers & buyers)[:options["max_code_checks"]]
    held = await pertukaran.contracts(client, chain, both, block)
    counted = lambda n: n in names or (held is not None and n in both and n not in held)  # noqa: E731
    found = pindahan.analyse(edges, counted=counted, max_cycle=2)
    share = round(found["share"], 6)
    enough = found["trades"] >= options["min_swaps"] and held is not None
    # A swap log cannot tell a wash trader from an arbitrage or market-making bot that trades from a plain wallet: on chain the verdict stops at "likely".
    verdict = {"wash_trading": "likely_wash_trading"}.get(grade(share, enough, options), grade(share, enough, options))
    top = wallets(edges, names, counted)[:3]
    uncounted = found["parts"]["uncounted"] / found["total"] * 100 if found["total"] else Decimal(0)
    signals = [f"{len(both)} recipient{'s' if len(both) != 1 else ''} both bought and sold", f"round trips by contracts, not counted: {uncounted:.2f} % of the volume"]
    if both and held is not None:
        signals.insert(1, f"round trips by wallets that are not contracts: {share:.2f} % of the volume")
        signals += [f"{w} round-tripped {v / found['total'] * 100:.2f} % of the volume" for w, v in top]
    lasted = f"about {(block - first + 1) * options['quiet'][chain]['block_s'] / 3600:.0f} hours, " if more else ""
    head = (f"{label(verdict)}: {share:.2f} % of the {short(subject)} volume in {len(pools)} Uniswap pool{'s' if len(pools) > 1 else ''} on {chain} was bought and sold back "
            f"by the same wallet over blocks {first:,}–{block:,} ({lasted}{found['trades']} swaps).").replace(f" on {chain} ", f" on {chain.capitalize()} ")
    if held is None:
        head += " The check for contracts failed, so no verdict is given."
    elif not enough:
        head += f" Fewer than {options['min_swaps']} swaps is too few to judge."
    if verdict == "likely_wash_trading" and top:
        head += (f" Most of it is {', '.join(short(w) for w, _ in top)}; an arbitrage or market-making bot that trades from a plain wallet looks the same in a swap "
                 "log, so this is a lead to check, not a finding.")
    head += f" Round trips by contracts (routers, arbitrage and MEV bots) were {uncounted:.2f} % and are not counted."
    return reply(head, method=METHOD, confidence="single" if enough and verdict == "organic" else "partial", verdict=verdict,
                 fields={"subject": subject, "verdict": verdict, "wash_volume_pct": share, "signals": signals, "summary": head.split(" Round trips by")[0]},
                 chain=chain, pools=[{"address": pool, "version": v, "tokens": list(p)} for pool, v, p in pools], from_block=first, to_block=block,
                 swaps=found["trades"], evidence=[got[2].evidence(blocks=f"{first}-{block}", pool=pool) for got, (pool, _, _) in zip(read, pools, strict=True)],
                 limitations=[*(["Older blocks could not be read in full, so the window is shorter than a day."] if cut else []),
                              "The recipient in a Swap event is the trader only for direct swaps; through a router it may be the router (a contract, not counted).",
                              "One recent block window: wash trading outside it, or through other venues, is not seen.",
                              "Several wallets controlled by one person look like different traders here."])


async def answer(ask, client):
    text = " ".join(part for part in (ask.get("subject"), ask.question) if part)
    edges, unread, lost = pindahan.read(ask.question, ask.options["not_parties"])
    if not edges and (listed := samarata.written(ask.question)):
        edges, unread, lost = pindahan.read(listed, ask.options["not_parties"])
    if not edges:
        edges, unread, lost = pindahan.read(text, ask.options["not_parties"])
    strong, weak, denied = tandacuci.stated(ask.question, ask.options["concentration_share"] * 100)
    held = tandacuci.cluster(ask.question, {name for edge in edges for name in edge[:2]})
    if len(held) > 1 and not lost:
        return from_cluster(ask, edges, held, unread)
    if edges:
        body = from_trades(ask, edges, unread, lost)
        return from_signs(ask, strong, weak, traded=True) if strong and body["verdict"] in ("organic", "inconclusive") else body
    if told := tandacuci.looped(ask.question):
        return from_figures(ask, *told)
    if ratios := petunjukcuci.read(ask.question):
        return from_ratios(ask, ratios)
    if strong or weak:
        return from_signs(ask, strong, weak)
    if denied and not evm.ADDRESS.search(text):
        return from_denials(ask, denied)
    if not text.strip():
        return missing(["the subject (trades, or a token or pool address)"], EXAMPLE, METHOD)
    goal = evm.target(text)
    if goal.other_chain:
        return missing([f"a chain this service reads ({evm.chains()}); {goal.other_chain} is not one of them"], EXAMPLE, METHOD)
    if goal.address is None:
        named = f"{goal.symbol} is not in the token list" if goal.symbol else "no trades and no token were found"
        return missing([f"the trades (who sold how much to whom) or a token or pool contract address ({named})"], EXAMPLE, METHOD)
    return await on_chain(ask, client, goal)
