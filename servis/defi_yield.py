"""Supply yield of a DeFi pool: base yield and reward yield apart, in basis points, with the size of the pool."""

import re
from decimal import ROUND_HALF_UP, Decimal

from teras import kolam, lalu
from teras.arah import STARTS, compared
from teras.balasan import missing, reply

VERSION = "1.1.2"
METHOD = (
    "The pool is found by protocol, asset and chain in the DefiLlama list; when several fit, the largest one is used and the others are counted. supply_apy = the base APY "
    "(paid by borrowers or by the protocol itself) x 100, in basis points. Reward tokens are given apart, because they can stop at any time; a pool that pays only "
    "rewards is given by its rewards, and that is said. For a past day, the last reading of that day in the pool's daily history at DefiLlama is given."
)
WHY_DISTINCT = "Separates the base yield from the reward tokens, gives the pool's size and 30-day mean next to the rate, and names every other pool that fits the question."
EXAMPLE = "What is the current supply APY of the aave-v3 USDC pool on Ethereum?"
POOL_ID = re.compile(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b")
BEST = re.compile(r"\b(?:best|highest|top|most|maximum|max)\b", re.I)
BORROW = re.compile(r"\bborrow(?:ing)?\s+(?:rate|apy|apr|cost|interest)\b", re.I)


def points(percent):
    """Percent to basis points without binary noise."""
    return (Decimal(str(percent)) * 100).quantize(Decimal("0.01"), ROUND_HALF_UP)


def percent(value):
    return f"{Decimal(str(value)):.2f} %"


def size(tvl):
    return f"${tvl / 1e9:.2f} billion" if tvl >= 1e9 else f"${tvl / 1e6:.1f} million" if tvl >= 1e6 else f"${tvl:,.0f}"


def called(pool):
    return f"{pool.project} {pool.symbol} pool on {pool.chain}" + (f" ({pool.meta})" if pool.meta else "")


def wanted(ask, pools, rule):
    """{project, symbol, chain}: the ids meant, from the parameters first. An empty set means not named."""
    text = ask.question
    symbol = re.sub(r"\s*[/–]\s*", "-", ask.get("symbol").strip().upper())
    chain = ask.get("chain")
    project = kolam.projects(ask.get("project") or text, pools, rule["projects"], bool(ask.get("project")))
    asset = [symbol] if symbol else kolam.symbols(without(text, rule["chains"]), pools, set(rule["not_symbols"]), set(rule["assets"]))
    return {"project": set(project), "symbol": set(asset), "chain": kolam.chains(chain or text, pools, rule["chains"])}


def without(text, names):
    """"BNB Chain" names a chain, not the asset BNB."""
    for name in (name for name in names if " " in name):
        text = re.sub(rf"\b{re.escape(name)}\b", " ", text, flags=re.I)
    return text


def native(symbols, rule):
    """A chain's own coin is listed under its wrapped name."""
    return symbols | {rule["wrapped"][symbol] for symbol in symbols if symbol in rule["wrapped"]}


def coins(symbol, rule):
    """The coins of a pair in any order, a chain's own coin and its wrapped form as one: "ETH-USDC" is "USDC-WETH"."""
    return frozenset(rule["wrapped"].get(part, part) for part in symbol.split("-"))


def fitting(pools, want, rule):
    pairs = {coins(symbol, rule) for symbol in want["symbol"] if "-" in symbol}
    return [
        pool
        for pool in pools
        if (not want["project"] or pool.project in want["project"])
        and (not want["symbol"] or pool.symbol in want["symbol"] or ("-" in pool.symbol and coins(pool.symbol, rule) in pairs))
        and (not want["chain"] or pool.chain in want["chain"])
    ]


def rate_text(pool):
    if pool.base is None and pool.reward:
        return f"{points(pool.reward):,f} basis points ({percent(pool.reward)} APY), all of it paid in reward tokens"
    text = f"{points(pool.base or 0):,f} basis points ({percent(pool.base or 0)} APY)"
    return text + (f", plus {percent(pool.reward)} in reward tokens ({percent(pool.total)} together)" if pool.reward else "")


async def was(client, pool, past, notes):
    """The rate of one pool on a past day, from its daily history."""
    rows, reading = await kolam.history(client, pool.id)
    found, since = kolam.on_day(rows, past), f"; its history starts on {rows[0].at.day} {rows[0].at:%B %Y}" if rows else ""
    day = f"{past.moment.day} {past.moment:%B %Y}"
    evidence = [reading.evidence(pool_url=f"https://defillama.com/yields/pool/{pool.id}")]
    known = {"project": pool.project, "symbol": pool.symbol, "chain": pool.chain, "pool": pool.id}
    if found is None:
        return reply(f"DefiLlama has no rate of the {called(pool)} for {day}{since}.", verdict="not_found", method=METHOD, confidence="single", fields={"supply_apy": None},
                     evidence=evidence, limitations=[*notes, "No rate of a neighbouring day is given in its place."], **known)
    whole = found.base is None
    figure = found.total if whole else found.base
    text = f"The supply APY of the {called(pool)} was {percent(figure)} ({points(figure):,f} basis points) on {day}."
    if whole:
        notes = [*notes, "The history gives only the whole rate for that day, rewards included."]
    if found.reward:
        text += f" Reward tokens paid {percent(found.reward)}{' of it' if whole else ' more'}."
    return reply(text, value=points(figure), unit="basis points", method=METHOD, confidence="partial" if notes else "single", fields={"supply_apy": points(figure)},
                 base_apy_pct=found.base, reward_apy_pct=found.reward, total_apy_pct=found.total, tvl_usd=round(found.tvl), as_of=found.at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                 evidence=evidence, limitations=[*notes, *past.note(), "DefiLlama keeps one reading a day; the rate moved within the day."], **known)


async def answer(ask, client):
    rule = ask.options
    text = " ".join([ask.question, *ask.params.values()])
    if not re.search(r"[A-Za-z]{2}", text):
        return missing(["the project, the symbol (asset) and the chain"], EXAMPLE, METHOD)
    pools, reading = await kolam.listed(client)
    named = POOL_ID.search(text.lower())
    want = wanted(ask, pools, rule)
    if not named and not want["project"] and not want["symbol"]:
        return missing(["the project (lending protocol)", "the symbol (asset of the pool)"], EXAMPLE, METHOD)
    found = [pool for pool in pools if pool.id == named.group()] if named else fitting(pools, want, rule)
    if not found and want["symbol"] and not named:
        found = fitting(pools, want | {"symbol": native(want["symbol"], rule)}, rule)
    unread = [name for name in ("project", "symbol", "chain") if ask.get(name) and not want[name]]
    if not found or unread:
        what = named.group() if named else " / ".join(ask.get(k) or ", ".join(sorted(want[k])) for k in ("project", "symbol", "chain") if ask.get(k) or want[k])
        return reply(
            f"No pool listed for {what}. DefiLlama lists {len(pools):,} pools and none fits, so no rate is given.",
            verdict="not_found",
            method=METHOD,
            confidence="single",
            fields={"supply_apy": None},
            evidence=[reading.evidence()],
            limitations=["Only pools listed by DefiLlama are known."],
        )
    best = bool(BEST.search(ask.question)) and not named
    if best:
        safe = [pool for pool in found if pool.tvl >= rule["best_min_tvl_usd"] and pool.single and not pool.loss]
        found = sorted(safe or found, key=lambda pool: -(pool.base or 0))
    else:
        found.sort(key=lambda pool: (pool.base is None, -pool.tvl))  # a pool with a base yield before a pure reward pool
    pool, others = found[0], found[1:]
    past = lalu.asked(ask.question, client.now())
    if past and past.block is None:
        doubts = [f"{len(found)} pools fit; this is the {'one with the highest rate' if best else 'largest'} today."] if others else []
        doubts += ["The question asks for a borrowing rate; the history holds what suppliers earned."] if BORROW.search(ask.question) else []
        return await was(client, pool, past, doubts)
    read = f"in the DefiLlama list read on {reading.retrieved_at[:10]} at {reading.retrieved_at[11:16]} UTC"   # the list lags the contract by up to an hour or more
    lead = (
        f"The {'highest base' if best else 'current'} supply APY of the {called(pool)} is {rate_text(pool)}, {read}."
        if not best
        else f"The highest base yield that fits is {rate_text(pool)}, in the {called(pool)}, {read}."
    )
    more = f" The pool holds {size(pool.tvl)}" + (f" and its 30-day mean is {percent(pool.mean30)}." if pool.mean30 is not None else ".")
    if best:
        more += f" Compared: {len(found)} single-asset pools of at least {size(rule['best_min_tvl_usd'])}." if pool.tvl >= rule["best_min_tvl_usd"] else ""
    if others:
        label = "Next" if best else f"It is the largest of {len(found)} pools that fit; next"
        more += (
            f" {label}: " + "; ".join(f"{called(other)} {percent(other.base if other.base is not None else other.total)}" for other in others[: rule["others_shown"]]) + "."
        )
    notes = []
    if not named and not want["project"] and not best:
        more += " No protocol was recognised in the question, so the largest pool is given."
    if BORROW.search(ask.question):
        notes.append("borrowing rate")
        more += " The question asks for a borrowing rate, which this list does not carry; the figure is what suppliers earn."
    if not named and not want["symbol"]:
        more += " No asset was recognised in the question; name it (such as USDC) for its own rate."
    if pool.tvl < rule["small_tvl_usd"]:
        notes.append("small pool")
        more += f" It holds less than {size(rule['small_tvl_usd'])}, so its rate may not be a usable one."
    against = pool.base if re.search(r"\d\s*(?:%|percent\b)", ask.question) else None   # "is it above 3 %?"
    if not best and STARTS.match(ask.question) and (word := compared(ask.question, against)):
        lead = f"{word}, the{lead[3:]}"
    full = named or all(want.values()) and len({(p.project, p.symbol, p.chain) for p in found}) == 1
    rates = [other.base for other in found if other.base is not None]
    apart = bool(full and not named and pool.meta and rates and max(rates) - min(rates) > rule["spread_pp"])
    if apart:
        more += " These pools pay different rates; name the market for a certain answer."
    figure = pool.base if pool.base is not None or not pool.reward else pool.reward
    return reply(
        lead + more,
        value=points(figure or 0),
        unit="basis points",
        method=METHOD,
        confidence="differs" if apart and not notes else "single" if full and not notes else "partial",
        fields={"supply_apy": points(figure or 0)},
        base_apy_pct=pool.base,
        reward_apy_pct=pool.reward,
        total_apy_pct=pool.total,
        mean_30d_apy_pct=pool.mean30,
        tvl_usd=round(pool.tvl),
        project=pool.project,
        symbol=pool.symbol,
        chain=pool.chain,
        pool=pool.id,
        pools_that_fit=len(found),
        evidence=[reading.evidence(pool_url=f"https://defillama.com/yields/pool/{pool.id}")],
        limitations=[
            "The rate changes with every block; it is the one in the list at the time of reading, which DefiLlama renews about once an hour, so the contract can already pay "
            "another one.",
            "A high rate says nothing about the risk of the protocol.",
        ],
    )
