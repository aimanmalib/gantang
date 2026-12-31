"""Value locked as DefiLlama lists it: protocols, families of protocols and chains, and which of them a question names."""
import asyncio
import datetime as dt
import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from threading import Lock
from urllib.parse import quote

from teras.klien import SourceDown

PARSING = Lock()   # questions that arrive together parse a new 10 MB list once
NOT_LOCKED = {"borrowed", "staking", "pool2", "vesting", "offers", "treasury", "OwnTokens"}   # listed beside the TVL, not part of it


@dataclass(frozen=True)
class Item:
    """One protocol, or a family (Aave = V1 + V2 + V3 ...) whose value is the sum of its members."""
    name: str
    slug: str
    kind: str                 # protocol | family | chain
    tvl: float
    chains: dict = field(default_factory=dict, compare=False)
    members: tuple = ()
    category: str = ""
    change: dict = field(default_factory=dict, compare=False)   # {1: per cent in one day, 7: in seven}
    moves: tuple = field(default=(), compare=False)             # of a family: (dollars, change) of each member


def plain(text):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def locked(row):
    """{chain: dollars} without the borrowed, staked and pool2 lines."""
    return {name: value for name, value in (row.get("chainTvls") or {}).items() if name not in NOT_LOCKED and name.rsplit("-", 1)[-1] not in NOT_LOCKED}


@lru_cache(maxsize=2)
def _table(reading):
    """{plain name: Item}: protocols by name and slug, families by the parent's id. The larger one keeps a name that two share."""
    held, families = {}, {}
    for row in reading.json():
        item = Item(row["name"], row["slug"], "protocol", row.get("tvl") or 0, locked(row), category=row.get("category") or "",
                    change={1: row.get("change_1d"), 7: row.get("change_7d")})
        for key in {plain(row["name"]), plain(row["slug"])}:
            if key and (key not in held or held[key].tvl < item.tvl):
                held[key] = item
        if parent := row.get("parentProtocol"):
            families.setdefault(parent.removeprefix("parent#"), []).append(item)
    for parent, members in families.items():
        members.sort(key=lambda item: -item.tvl)
        chains = {}
        for item in members:
            for name, value in item.chains.items():
                chains[name] = chains.get(name, 0) + value
        label = " ".join(part.capitalize() if part.islower() else part for part in re.split(r"[-_]", parent))
        whole = Item(label, parent, "family", sum(item.tvl for item in members), chains, tuple((item.name, item.tvl) for item in members if item.tvl > 0),
                     moves=tuple((item.tvl, item.change) for item in members))
        if whole.tvl >= held.get(plain(parent), Item("", "", "", -1)).tvl:
            held[plain(parent)] = whole
    return held


def _protocols(reading):
    with PARSING:
        return _table(reading)


async def protocols(client):
    reading = await client.fetch("defillama-protocols")
    return await asyncio.to_thread(_protocols, reading), reading


async def chains(client):
    reading = await client.fetch("defillama-chains")
    return {plain(row["name"]): Item(row["name"], row["name"], "chain", row.get("tvl") or 0) for row in reading.json()}, reading


def phrases(text, longest=5):
    """(plain words, start, end, written like a name) for every run of up to `longest` words."""
    words = [(plain(re.sub(r"['’]s?$", "", word)), match.start(), match.end(), word[:1].isupper() or bool(re.search(r"\d", word)))
             for match in re.finditer(r"[A-Za-z0-9][\w.&'’+]*(?:-[\w.]+)*", text) for word in (match.group(),)]
    for size in range(min(longest, len(words)), 0, -1):
        for at in range(len(words) - size + 1):
            run = words[at:at + size]
            yield " ".join(word for word, _, _, _ in run if word), run[0][1], run[-1][2], any(proper for _, _, _, proper in run)


def said(text, tables, aliases, given, skip, floor):
    """Items named in the text, longest names first and each word used once. `tables` are searched in order. In a question (`given` false) a name
    has to be written as one (a capital or a digit) or be a configured alias, and hold at least `floor` dollars: many protocols carry common words."""
    used, found = [], []
    for words, start, end, proper in phrases(text):
        if not words or (words in skip and not given) or any(start < b and a < end for a, b in used):
            continue
        key = plain(aliases[words]) if words in aliases else words
        item = next((table[key] for table in tables if key in table), None)
        if item is None or not (given or words in aliases or (proper and item.tvl >= floor)):
            continue
        used.append((start, end))
        found.append((start, item))
    return [item for _, item in sorted(found, key=lambda row: row[0])]


AGAIN = re.compile(r"\s*\(([A-Za-z][\w .-]{1,30})\)")


def second_name(text, tables, aliases):
    """The brackets of "Compound V3 (Comet)" when they hold another protocol's name behind a listed one, else "". A version or a chain in brackets narrows the first
    name and stays."""
    m = AGAIN.search(text)
    if not m or re.match(r"v\d", m[1], re.I) or not (inside := said(m[1], tables, aliases, True, set(), 0)) or inside[0].kind == "chain":
        return ""
    first = said(text[:m.start()], tables, aliases, True, set(), 0)
    return m[0] if first and first[-1].kind != "chain" else ""


def slim_history(content):
    """{"all": [[day, dollars]], "on": {chain: [[day, dollars]]}} of one protocol's history: 32 MB of token amounts become some hundred kB."""
    with PARSING:
        try:
            body = json.loads(content)
            days = [[row["date"], row["totalLiquidityUSD"]] for row in body["tvl"]]
            on = {name: [[row["date"], row["totalLiquidityUSD"]] for row in part["tvl"]] for name, part in body["chainTvls"].items()
                  if name not in NOT_LOCKED and name.rsplit("-", 1)[-1] not in NOT_LOCKED}
        except (ValueError, KeyError, TypeError):
            raise SourceDown("DefiLlama gave no history for this protocol") from None
        return json.dumps({"all": days, "on": on}).encode()


async def history(client, item, slugs):
    """({"all": days, "on": {chain: days}}, reading) of a protocol, a family or a chain; days are [Unix time, dollars]. `slugs` holds the families
    whose history stands under another name."""
    if item.kind == "chain":
        reading = await client.fetch("defillama-chain-history", path=f"/{quote(item.name)}")
        return {"all": [[row["date"], row["tvl"]] for row in reading.json()], "on": {}}, reading
    reading = await client.fetch("defillama-protocol", path=f"/{quote(slugs.get(item.slug, item.slug))}", shrink=slim_history)
    return reading.json(), reading


def on_day(days, moment):
    """(dollars, time of the reading) of the last reading not after the moment and at most two days older; None when the history does not reach it."""
    found = max((row for row in days if row[0] <= moment.timestamp()), default=None)
    if found is None or moment.timestamp() - found[0] > 2 * 86400:
        return None
    return found[1], dt.datetime.fromtimestamp(found[0], dt.UTC)
