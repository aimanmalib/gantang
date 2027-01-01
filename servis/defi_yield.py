"""Supply yield of a DeFi pool: base yield and reward yield apart, in basis points, with the size of the pool."""

import datetime as dt
import re
from decimal import ROUND_HALF_UP, Decimal

from teras import hasil, jadualapy, kolam, lalu
from teras.arah import STARTS, compared
from teras.balasan import missing, reply

VERSION = "1.4.0"
METHOD = (
    "The pool is found by protocol, asset and chain in the DefiLlama list; when several fit, the largest one is used and the others are counted. supply_apy = the base APY "
    "(paid by borrowers or by the protocol itself) x 100, in basis points. Reward tokens are given apart, because they can stop at any time; a pool that pays only "
    "rewards is given by its rewards, and that is said; when the question asks for the APY as a whole, the whole is given first and its parts after it. Pools set side by "
    "side are each read and their difference given. An APR stated in the question is compounded as it says: "
    "(1 + r / n)^n - 1, and a stated rate that rises or falls by a stated step is worked out. For a past day, the last reading of that day in the pool's daily "
    "history at DefiLlama is given."
)
WHY_DISTINCT = "Separates the base yield from the reward tokens, gives the pool's size and 30-day mean next to the rate, and names every other pool that fits the question."
EXAMPLE = "What is the current supply APY of the aave-v3 USDC pool on Ethereum?"
POOL_ID = re.compile(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b")
BEST = re.compile(r"\b(?:best|highest|top|most|maximum|max)\b", re.I)
BORROW = re.compile(r"\bborrow(?:ing)?\s+(?:rate|apy|apr|cost|interest)\b", re.I)


PARTS = re.compile(r"\b(?:base\s+(?:supply|apy|apr|yield|rate)|supply\w*|lend\w*|deposit\w*|organic|reward\w*|borrow\w*)\b", re.I)   # a part is meant, not the whole
MEAN = re.compile(r"\b(?:average|mean|avg)\b", re.I)
MONTH = re.compile(r"\b(?:30[- ]?days?|thirty days|month\w*)\b", re.I)
PERCENT = re.compile(r"%|\bpercent\w*\b", re.I)
POINTS = re.compile(r"\b(?:basis points?|bps)\b", re.I)
SIZE = re.compile(r"\b(?:TVL|size|total value locked|how (?:big|large))\b", re.I)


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
    symbol = kolam.pair_named(text, re.sub(r"\s*[/–]\s*", "-", ask.get("symbol").strip().upper()))
    chain = ask.get("chain")
    project = kolam.projects(ask.get("project"), pools, rule["projects"], True) if ask.get("project") else in_text(text, pools, rule)
    asset = [symbol] if symbol else kolam.symbols(without(text, rule["chains"]), pools, set(rule["not_symbols"]), set(rule["assets"]))
    return {"project": set(project), "symbol": set(asset), "chain": kolam.chains(chain or text, pools, rule["chains"])}


def in_text(text, pools, rule):
    """Projects named in a question. A project called "current" is not meant by the first word of "Current best USDC yield"."""
    return [name for name in kolam.projects(text, pools, rule["projects"], False) if name not in rule["not_projects"]]


def reads(rule):
    """A reader of one part of a question: the ids it names, by kind."""
    def read(part, pools):
        return {"project": set(in_text(part, pools, rule)), "chain": kolam.chains(part, pools, rule["chains"]),
                "symbol": set(kolam.symbols(without(part, rule["chains"]), pools, set(rule["not_symbols"]), set(rule["assets"])))}
    return read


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


def is_whole(pool, question):
    """True when the figure to give first is base and rewards together: the APY is asked without naming a part, or nothing but rewards is paid."""
    return bool(pool.reward) and (not pool.base or (bool(question) and not PARTS.search(question)))


def figure_of(pool, question):
    return pool.total if is_whole(pool, question) else pool.base or 0


def rate_text(pool, question=""):
    rate = figure_of(pool, question)
    text = f"{points(rate):,f} basis points ({percent(rate)} APY)"
    if PERCENT.search(question) and not POINTS.search(question):
        text = f"{percent(rate)} ({points(rate):,f} basis points)"
    if not is_whole(pool, question):
        return text + (f", plus {percent(pool.reward)} in reward tokens ({percent(pool.total)} together)" if pool.reward else "")
    return text + (f": {percent(pool.base)} base plus {percent(pool.reward)} in reward tokens" if pool.base else ", all of it paid in reward tokens")


def side_by_side(pools, question, read, evidence):
    """Two or more pools the question compares, the one that pays most first."""
    ranked = sorted(pools, key=lambda pool: -figure_of(pool, question))
    first, last = ranked[0], ranked[-1]
    rows = "; ".join(f"the {called(pool)} pays {rate_text(pool, question)}" for pool in ranked)
    gap = points(figure_of(first, question)) - points(figure_of(last, question))
    word = "whole" if is_whole(first, question) else "supply"
    text = f"The {called(first)} pays the highest {word} APY, {gap:,f} basis points more than the {called(last)}: {rows}, {read}."
    return reply(text, value=points(figure_of(first, question)), unit="basis points", method=METHOD, confidence="single",
                 fields={"supply_apy": points(first.base or first.total)},
                 difference_bps=gap, compared=[{"project": pool.project, "symbol": pool.symbol, "chain": pool.chain, "base_apy_pct": pool.base, "reward_apy_pct": pool.reward,
                                                "total_apy_pct": pool.total, "tvl_usd": round(pool.tvl), "pool": pool.id} for pool in ranked],
                 evidence=evidence, limitations=["For each side the largest pool that fits is read.", "The rates change with every block."])


async def moved(client, pool, days):
    """The change of one pool's rate between two past days, or None when a day is missing."""
    rows, reading = await kolam.history(client, pool.id)
    held = [kolam.on_day(rows, lalu.Past(moment=day, has_time=False, until=day + dt.timedelta(days=1))) for day in days]
    if None in held:
        return None
    rates = [points(row.total if row.base is None else row.base) for row in held]
    told = [f"{rate / 100:.2f} % ({rate:,f} basis points) on {day.day} {day:%B %Y}" for rate, day in zip(rates, days, strict=True)]
    step = rates[1] - rates[0]
    text = (f"The supply APY of the {called(pool)} was {told[0]} and {told[1]}: "
            + ("no change." if not step else f"{'up' if step > 0 else 'down'} {abs(step):,f} basis points."))
    return reply(text, value=rates[1], unit="basis points", method=METHOD, confidence="single", fields={"supply_apy": rates[1]}, difference_bps=step, project=pool.project,
                 symbol=pool.symbol, chain=pool.chain, pool=pool.id, evidence=[reading.evidence(pool_url=f"https://defillama.com/yields/pool/{pool.id}")],
                 limitations=["DefiLlama keeps one reading a day; the rate moved within the day."])


async def was(client, pool, past, notes, question):
    """The rate of one pool on a past day, from its daily history."""
    rows, reading = await kolam.history(client, pool.id)
    found, since = kolam.on_day(rows, past), f"; its history starts on {rows[0].at.day} {rows[0].at:%B %Y}" if rows else ""
    day = f"{past.moment.day} {past.moment:%B %Y}"
    evidence = [reading.evidence(pool_url=f"https://defillama.com/yields/pool/{pool.id}")]
    known = {"project": pool.project, "symbol": pool.symbol, "chain": pool.chain, "pool": pool.id}
    if found is None:
        return reply(f"DefiLlama has no rate of the {called(pool)} for {day}{since}.", verdict="not_found", method=METHOD, confidence="single", fields={"supply_apy": None},
                     evidence=evidence, limitations=[*notes, "No rate of a neighbouring day is given in its place."], **known)
    whole = found.base is None or is_whole(found, question)
    figure = found.total if whole else found.base
    text = f"The {'whole' if whole and found.base is not None else 'supply'} APY of the {called(pool)} was {percent(figure)} ({points(figure):,f} basis points) on {day}."
    if found.base is None:
        notes = [*notes, "The history gives only the whole rate for that day, rewards included."]
    if found.reward:
        text += f" Reward tokens paid {percent(found.reward)}{' of it' if whole else ' more'}."
    if SIZE.search(question) and found.tvl:
        text += f" The pool held {size(found.tvl)}."
    return reply(text, value=points(figure), unit="basis points", method=METHOD, confidence="partial" if notes else "single", fields={"supply_apy": points(figure)},
                 base_apy_pct=found.base, reward_apy_pct=found.reward, total_apy_pct=found.total, tvl_usd=round(found.tvl), as_of=found.at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                 evidence=evidence, limitations=[*notes, *past.note(), "DefiLlama keeps one reading a day; the rate moved within the day."], **known)


async def answer(ask, client):
    rule = ask.options
    text = " ".join([ask.question, *ask.params.values()])
    if not re.search(r"[A-Za-z]{2}", text):
        return missing(["the project, the symbol (asset) and the chain"], EXAMPLE, METHOD)
    row = jadualapy.read(ask.question, client.now().date())
    if (row is None or row.more.pop("open", False)) and (worked := hasil.stated(ask.question)):
        rate, told = worked
        return reply(told, value=points(rate), unit="basis points", method=METHOD, confidence="computed", fields={"supply_apy": points(rate)},
                     limitations=["Computed from the rates in the question; no pool was read."])
    if row:
        return reply(row.text, value=row.points, unit=None if row.points is None else "basis points", verdict="unknown" if row.points is None else None, method=METHOD,
                     confidence="unplaced" if row.points is None else "computed", fields={"supply_apy": row.more.get("base_bps")}, **row.more,
                     limitations=["Read from the table in the question, rounded half up to whole basis points; no pool was read."])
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
        if len(days := lalu.two(ask.question, client.now())) == 2 and (told := await moved(client, pool, days)):
            return told
        return await was(client, pool, past, doubts, ask.question)
    read = f"in the DefiLlama list read on {reading.retrieved_at[:10]} at {reading.retrieved_at[11:16]} UTC"   # the list lags the contract by up to an hour or more
    if not named and not best and not past:
        pairs = hasil.sides(ask.question, pools, want, reads(rule), lambda held, need: fitting(held, need, rule)
                            or fitting(held, need | {"symbol": native(need["symbol"], rule)}, rule))
        if len(pairs) > 1:
            return side_by_side(pairs, ask.question, read, [reading.evidence()])
    lead = (
        f"The current {'whole' if pool.base and is_whole(pool, ask.question) else 'supply'} APY of the {called(pool)} is {rate_text(pool, ask.question)}, "
        f"{read}."
        if not best
        else f"The highest base yield that fits is {rate_text(pool)}, in the {called(pool)}, {read}."
    )
    more = f" The pool holds {size(pool.tvl)}" + (f" and its 30-day mean is {percent(pool.mean30)}." if pool.mean30 is not None else ".")
    if best:
        more += f" Compared: {len(found)} single-asset pools of at least {size(rule['best_min_tvl_usd'])}." if pool.tvl >= rule["best_min_tvl_usd"] else ""
    if others:
        label = "Next" if best else f"It is the largest of {len(found)} pools that fit; next"
        more += (
            f" {label}: " + "; ".join(f"{called(other)} {percent(figure_of(other, '' if best else ask.question))}" for other in others[: rule["others_shown"]]) + "."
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
    figure = figure_of(pool, "" if best else ask.question)
    if MEAN.search(ask.question) and MONTH.search(ask.question) and pool.mean30 is not None and not best:
        lead, figure = f"The 30-day mean APY of the {called(pool)} is {percent(pool.mean30)} ({points(pool.mean30):,f} basis points). {lead}", pool.mean30
    lead = ("" if best else hasil.earned(ask.question, figure, pool.symbol)) + lead
    return reply(
        lead + more,
        value=points(figure or 0),
        unit="basis points",
        method=METHOD,
        confidence="differs" if apart and not notes else "single" if full and not notes else "partial",
        fields={"supply_apy": points(pool.base or pool.reward or 0)},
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
