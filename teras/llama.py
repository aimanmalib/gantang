"""Value locked as DefiLlama lists it: protocols, families of protocols and chains, and which of them a question names."""
import asyncio
import re
from dataclasses import dataclass, field
from functools import lru_cache
from threading import Lock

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
        item = Item(row["name"], row["slug"], "protocol", row.get("tvl") or 0, locked(row), category=row.get("category") or "")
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
        whole = Item(label, parent, "family", sum(item.tvl for item in members), chains, tuple((item.name, item.tvl) for item in members if item.tvl > 0))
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
    words = [(match.group(), match.start(), match.end()) for match in re.finditer(r"[A-Za-z0-9][\w.&'’+]*(?:-[\w.]+)*", text)]
    for size in range(min(longest, len(words)), 0, -1):
        for at in range(len(words) - size + 1):
            run = words[at:at + size]
            yield (plain(" ".join(re.sub(r"['’]s?$", "", word) for word, _, _ in run)), run[0][1], run[-1][2],
                   any(word[:1].isupper() or re.search(r"\d", word) for word, _, _ in run))


def said(text, tables, aliases, given, skip, floor):
    """Items named in the text, longest names first and each word used once. `tables` are searched in order. In a question (`given` false) a name
    has to be written as one (a capital or a digit) or be a configured alias, and hold at least `floor` dollars: many protocols carry common words."""
    used, found = [], []
    for words, start, end, proper in phrases(text):
        if not words or (words in skip and not given) or any(start < b and a < end for a, b in used):
            continue
        key = plain(aliases.get(words, words))
        item = next((table[key] for table in tables if key in table), None)
        if item is None or not (given or words in aliases or (proper and item.tvl >= floor)):
            continue
        used.append((start, end))
        found.append((start, item))
    return [item for _, item in sorted(found, key=lambda row: row[0])]
