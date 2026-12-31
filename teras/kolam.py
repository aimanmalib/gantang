"""Yield pools as DefiLlama lists them, and the pools a question means: project, asset, chain."""

import asyncio
import datetime as dt
import re
from dataclasses import dataclass
from functools import lru_cache

FAMILY = re.compile(r"-(?:v\d+|finance|protocol|lending|lend|dex|amm.*|earn|money|core-pool)$")


@dataclass(frozen=True)
class Pool:
    id: str
    project: str
    symbol: str
    chain: str
    meta: str
    tvl: float
    base: float | None
    reward: float | None
    total: float
    mean30: float | None
    single: bool
    loss: bool  # impermanent loss is possible


@lru_cache(maxsize=2)
def _rows(reading):
    return [
        Pool(
            row["pool"],
            row["project"],
            row["symbol"].upper().replace("₮", "T"),   # Tether writes its bridged dollar "USD₮0"
            row["chain"],
            row.get("poolMeta") or "",
            row["tvlUsd"] or 0,
            row["apyBase"],
            row["apyReward"],
            row["apy"] or 0,
            row.get("apyMean30d"),
            row["exposure"] == "single",
            row["ilRisk"] == "yes",
        )
        for row in reading.json()["data"]
    ]


async def listed(client):
    """Every pool, and the reading. 13 MB of JSON: read in a thread, and once per reading."""
    reading = await client.fetch("defillama-yields")
    return await asyncio.to_thread(_rows, reading), reading


@dataclass(frozen=True)
class Day:
    at: dt.datetime
    base: float | None
    reward: float | None
    total: float
    tvl: float


async def history(client, pool_id):
    """([Day], reading): one reading a day of one pool, oldest first."""
    reading = await client.fetch("defillama-yield-chart", path=f"/{pool_id}")
    rows = [
        Day(dt.datetime.fromisoformat(row["timestamp"]), row.get("apyBase"), row.get("apyReward"), row.get("apy") or 0, row.get("tvlUsd") or 0)
        for row in reading.json().get("data") or []
    ]
    return sorted(rows, key=lambda row: row.at), reading


def on_day(rows, past):
    """The last reading of the day named, or the last one in the 24 hours up to a time of day; None when there is none."""
    end = past.until or past.moment
    held = [row for row in rows if end - dt.timedelta(days=1) <= row.at < end]
    return held[-1] if held else None


def plain(text):
    return " " + re.sub(r"[^a-z0-9]+", " ", text.lower()).strip() + " "


def projects(text, pools, aliases, given):
    """Project ids named in the text: the whole id ("aave v3"), else a configured everyday name, else the family ("aave" = aave-v3, aave-v2, ...). In a question
    (`given` false) a single word counts only when it is written as a name, because many projects are called after common words."""
    names, places = {pool.project for pool in pools}, {plain(pool.chain) for pool in pools}
    words = plain(text)
    proper = (
        words if given else " " + " ".join(plain(word).strip() for word in re.findall(r"\S+", text) if word.strip("\"'(")[:1].isupper() or re.search(r"\w-\w|\d", word)) + " "
    )

    def said(name):
        return plain(name) in (words if len(plain(name).split()) > 1 else proper) and plain(name) not in places

    whole = [name for name in names if said(name)]
    longest = max((len(plain(name).split()) for name in whole), default=0)
    if longest > 1:
        return sorted(name for name in whole if len(plain(name).split()) == longest)
    everyday = [name for alias, held in aliases.items() if said(alias) for name in held if name in names]
    if everyday:
        return sorted(set(everyday))
    families = {}
    for name in names:
        root = FAMILY.sub("", name)
        while root != (shorter := FAMILY.sub("", root)):
            root = shorter
        families.setdefault(root, []).append(name)
    return sorted(set(whole) | {name for root, members in families.items() if said(root) for name in members})


def chains(text, pools, aliases):
    words, names = plain(text), {pool.chain for pool in pools}
    found = {alias_of for alias, alias_of in aliases.items() if plain(alias) in words}
    return found | {name for name in names if plain(name) in words and not any(plain(name) in plain(other) and name != other and plain(other) in words for other in names)}


def symbols(text, pools, not_symbols, everyday):
    """Assets named: a word that is the symbol of a listed pool, written in capitals or mixed case ("USDC", "stETH"), a pair ("WETH-USDC"),
    or one of the `everyday` assets in any case ("usdc")."""
    known = {pool.symbol for pool in pools}
    found = [
        word
        for word in re.findall(r"[A-Za-z0-9][\w.+]*(?:[-/][A-Za-z0-9][\w.+]*)*", text)
        if word.upper().replace("/", "-").rstrip(".") in known
        and (any(char.isupper() for char in word[1:]) or word.upper().rstrip(".") in everyday)
        and word not in not_symbols
    ]
    return list(dict.fromkeys(word.upper().replace("/", "-").rstrip(".") for word in found))


def pair_named(text, symbol):
    """The pair that the question writes for a pool of the one coin in the parameter: "USDC" beside "the USDC/AERO pool" is "USDC-AERO"."""
    if not symbol or "-" in symbol or not re.search(r"\b(?:LP|pool|pair|liquidity)\b", text, re.I):
        return symbol
    pairs = {f"{one}-{two}".upper() for one, two in re.findall(r"(?<![\w/-])([A-Za-z][\w.]{1,9})\s?[/–-]\s?([A-Za-z][\w.]{1,9})(?![\w/-])", text)
             if symbol in (one.upper(), two.upper()) and one.upper() != two.upper() and any(char.isupper() for char in two[1:] + one[1:])}
    return pairs.pop() if len(pairs) == 1 else symbol
