"""Read ERC-20 tokens and Uniswap pools on the public chains in config/token.yaml. Read only: nothing here signs or sends.

Text is read narrowly (decision D27): a 0x address, a chain named by one of its aliases, a symbol listed for that chain. Anything else is
named back to the caller, never guessed.
"""
import asyncio
import re
from dataclasses import dataclass
from decimal import Decimal
from functools import cache

import yaml

from teras.tetapan import ROOT

ADDRESS = re.compile(r"\b0x[0-9a-fA-F]{40}\b")
TICKER = re.compile(r"(?<![\w$.])\$?([A-Za-z][A-Za-z0-9]{1,9}(?:\.[eE])?)(?![\w.])")


@cache
def settings():
    return yaml.safe_load((ROOT / "config" / "token.yaml").read_text(encoding="utf-8"))


@cache
def entry(chain):
    """{source, native, others} of a chain in the list, or of one of the further chains in config/nod.yaml: those are read only when a caller names them."""
    if held := settings()["chains"].get(chain):
        return {"source": held["source"], "native": held["native"], "others": settings()["other_nodes"][chain]}
    further = yaml.safe_load((ROOT / "config" / "nod.yaml").read_text(encoding="utf-8"))["chains"][chain]
    return {"source": further["past"][0], "native": further["native"], "others": [*further["past"][1:], *further["now"]]}   # the public node there has no old receipts


@dataclass(frozen=True)
class Target:
    chain: str
    address: str | None   # None = a symbol that is not listed
    symbol: str | None
    chain_named: bool
    other_chain: str | None = None   # a place named after "on" that is not a chain in the list


def elsewhere(text, held=()):
    """Names of networks that are not read, longest first in the pattern; `held` are those that the caller does read."""
    names = "|".join(map(re.escape, sorted(settings()["elsewhere"], key=len, reverse=True)))
    return [match for match in re.finditer(rf"(?<![\w-])(?:{names})(?![\w-])", text, re.I) if match.group().lower() not in held]


def without_elsewhere(text, held=()):
    """The text without them, so that the chain inside such a name ("Ethereum" in "Ethereum Sepolia") does not count."""
    for match in reversed(elsewhere(text, held)):
        text = f"{text[:match.start()]} {text[match.end():]}"
    return text


def chains_in(text):
    """Every chain named in the text, the one with the longest alias first."""
    found, text = [], without_elsewhere(text)
    for chain, entry in settings()["chains"].items():
        for alias in entry["aliases"]:
            match = re.search(rf"(?<![\w-]){re.escape(alias)}(?![\w-])", text, re.I)
            if match:
                found.append((-len(alias), match.start(), chain))
    return list(dict.fromkeys(chain for _, _, chain in sorted(found)))


def chain_in(text):
    """The chain named in the text, by its longest alias, or None."""
    return next(iter(chains_in(text)), None)


def chains():
    return ", ".join(name.capitalize() for name in settings()["chains"])


def other_chain(text):
    """The name in "USDC on Solana" when no listed chain is named: the figure of another chain would answer another question. Days and months are no chains."""
    if away := elsewhere(text):
        return away[0].group()
    for match in re.finditer(r"\bon\s+(?:the\s+)?([A-Z][A-Za-z]+(?:\s+(?:Chain|Smart Chain|Network))?)", text):
        word = match.group(1).split()[0].lower()
        if word[:3] not in settings()["calendar"] and word not in settings()["not_chains"]:
            return match.group(1)
    return None


def listed(chain):
    return {symbol.upper(): address for symbol, address in settings()["tokens"].get(chain, {}).items()}


def target(text):
    """What the text points at: (chain, contract or None, symbol). Unlisted symbols come back with address None."""
    chain = chain_in(text)
    if chain is None and (other := other_chain(text)):
        return Target(settings()["default_chain"], None, None, False, other)
    named, chain = chain is not None, chain or settings()["default_chain"]
    address = ADDRESS.search(text)
    if address:
        return Target(chain, address.group(), None, named)
    aliases = {alias.lower() for entry in settings()["chains"].values() for alias in entry["aliases"] if " " not in alias}
    words = [m.group(1) for m in TICKER.finditer(text) if m.group(1).lower() not in aliases]
    tokens = listed(chain)
    hit = next((w for w in words if w.upper() in tokens), None)
    if hit:
        return Target(chain, tokens[hit.upper()], hit.upper(), named)
    capitals = [w for w in words if w.isupper() and len(w) >= 2]
    return Target(chain, None, (capitals or [None])[0], named)


def word(value):
    return f"{int(value, 16) if isinstance(value, str) else value:064x}"


def address_word(address):
    return address.lower().removeprefix("0x").rjust(64, "0")


def words_of(result):
    result = result or "0x"
    return [int(result[i:i + 64], 16) for i in range(2, len(result) - 63, 64)]


def text_of(result):
    """An ABI string, or a bytes32 written by older tokens."""
    raw = bytes.fromhex((result or "0x")[2:])
    if len(raw) == 32:
        return raw.rstrip(b"\0").decode("utf-8", "replace")
    if len(raw) < 64:
        return ""
    size = int.from_bytes(raw[32:64], "big")
    return raw[64:64 + size].decode("utf-8", "replace")


async def head(client, chain):
    """(block number, reading) of the newest block the RPC knows."""
    result, reading = await client.rpc(entry(chain)["source"], "eth_blockNumber", [])
    return int(result, 16), reading


async def call(client, chain, to, data, block):
    result, reading = await client.rpc(entry(chain)["source"], "eth_call", [{"to": to, "data": data}, hex(block)])
    return result, reading


@dataclass(frozen=True)
class Token:
    address: str
    symbol: str
    decimals: int
    raw_supply: int

    @property
    def supply(self):
        return Decimal(self.raw_supply).scaleb(-self.decimals)


async def token(client, chain, address, block):
    """totalSupply, decimals and symbol at one block. None when the address answers none of them (not a token)."""
    abi = settings()["abi"]
    (supply, reading), (decimals, _), (symbol, _) = await asyncio.gather(*(call(client, chain, address, abi[key], block)
                                                                         for key in ("total_supply", "decimals", "symbol")))
    supply, decimals = words_of(supply), words_of(decimals)
    if not supply or not decimals or decimals[0] > 36:
        return None, reading
    return Token(address, text_of(symbol), decimals[0], supply[0]), reading


async def balance(client, chain, token_address, holder, block):
    result, _ = await call(client, chain, token_address, settings()["abi"]["balance_of"] + address_word(holder), block)
    found = words_of(result)
    return found[0] if found else 0
