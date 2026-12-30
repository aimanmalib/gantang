"""Bitcoin blocks for hashprice: the heights and the day a question names, one block's reward and difficulty, and what changed between two blocks."""
import datetime as dt
import re
from dataclasses import dataclass
from decimal import Decimal

from teras.klien import SourceDown

TWO_32 = Decimal(2) ** 32
PH_DAY = Decimal(86400) * Decimal(10) ** 15
LONG = r"\d{1,3}(?:,\d{3})+|\d{4,8}"
HEIGHTS = re.compile(rf"\b(?:blocks?|heights?)\s*(?:heights?|numbers?|no\.?)?\s*#?\s*({LONG})"
                     rf"(?:\s*(?:and|to|vs\.?|versus|or|with|through|until|[-–,])\s*(?:blocks?\s*|heights?\s*)?#?({LONG}))?"
                     r"(?![\d,]*\s*(?:BTC|sats?|EH|PH|TH|ZH|%))", re.I)
ALONE = re.compile(r"\b(?:difficulty|hash ?rate)\s+(?:alone|only|by itself|on its own)\b|\bonly\s+(?:the\s+)?difficulty\b"
                   r"|\b(?:reward|revenue|subsidy|fees?)\b[^.?!;]{0,40}?\b(?:constant|fixed|unchanged|equal|the same|flat)\b"
                   r"|\b(?:constant|fixed|unchanged|same)\s+(?:block\s+)?reward\b|\bdifficulty\s+(?:effect|part|component)\b", re.I)


def heights(question, given):
    """The heights named, the one of the parameter first, each once and at most two."""
    named = [int(part.replace(",", "")) for found in HEIGHTS.finditer(question) for part in found.groups() if part]
    return list(dict.fromkeys(([given] if isinstance(given, int) else []) + named))[:2]


@dataclass(frozen=True)
class Block:
    height: int
    hash: str
    time: int
    reward: int          # sats
    subsidy: int         # sats
    difficulty: Decimal
    evidence: dict

    def price(self, sats=None):
        """Sats that one PH/s earns in a day at this difficulty when every block pays `sats` (its own reward when not given)."""
        return Decimal(self.reward if sats is None else sats) * PH_DAY / (self.difficulty * TWO_32)

    @property
    def exahash(self):
        return self.difficulty * TWO_32 / 600 / Decimal(10) ** 18


async def block(client, height, rule):
    """(Block or None when the chain has no such height, reading)."""
    found = await client.fetch("esplora", path=f"/block-height/{height}", empty=(400, 404))
    block_hash = found.body.decode().strip()
    if not re.fullmatch(r"[0-9a-f]{64}", block_hash):
        return None, found
    held = (await client.fetch("esplora", path=f"/block/{block_hash}")).json()
    coinbase_id = (await client.fetch("esplora", path=f"/block/{block_hash}/txid/0")).body.decode().strip()
    coinbase = await client.fetch("esplora", path=f"/tx/{coinbase_id}")
    halvings = height // rule["halving_interval"]
    return Block(height, block_hash, held["timestamp"], sum(int(out["value"]) for out in coinbase.json()["vout"]),
                 rule["first_subsidy_sats"] >> halvings if halvings < 64 else 0, Decimal(str(held["difficulty"])), coinbase.evidence(block_hash=block_hash)), coinbase


async def height_at(client, moment):
    """Height of the last block mined up to a moment."""
    held = (await client.fetch("block-by-time", path=f"/{int(moment.timestamp())}")).json()
    if not isinstance(held.get("height"), int):
        raise SourceDown(f"no Bitcoin block is known for {moment:%Y-%m-%d %H:%M} UTC")
    return held["height"]


async def dollars(client, moment, within):
    """(USD per BTC at a moment, evidence, "" or " on <day>" when the nearest price known is further away than `within` seconds). The servers behind the first address
    do not all hold every hour: some answer with a price of days before, so the time of the price is read, and a second source is asked when it is too far off."""
    found = []
    for source, ask in (("btc-price", {"params": {"currency": "USD", "timestamp": moment}}), ("price-at", {"path": f"/{moment}/coingecko:bitcoin"})):
        try:
            reading = await client.fetch(source, **ask)
        except SourceDown:
            continue
        body = reading.json()
        row = (body.get("prices") or [{}])[0] if source == "btc-price" else (body.get("coins") or {}).get("coingecko:bitcoin") or {}
        price, at = row.get("USD") or row.get("price"), row.get("time") or row.get("timestamp")
        if price and at:
            found.append((abs(at - moment), Decimal(str(price)), reading, at))
        if found and found[-1][0] <= within:
            break
    if not found:
        return None, None, ""
    away, price, reading, at = min(found, key=lambda row: row[0])
    day = dt.datetime.fromtimestamp(at, dt.UTC)
    return price, reading.evidence(), "" if away <= within else f" on {day.day} {day:%B %Y}"


def show(value, places=2):
    text = f"{value:,.{places}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def btc(sats):
    return f"{sats / 10**8:.8f}"


def signed(new, old):
    return f"{(new / old - 1) * 100:+.2f} %"


def compared(first, last, question):
    """(what changed from the first block to the last, the figure asked for): the effect of difficulty alone, that of the reward, and both together."""
    before, after, alone = first.price(), last.price(), last.price(first.reward)
    steps = (f"Difficulty went from {show(first.difficulty, 0)} to {show(last.difficulty, 0)} ({signed(last.difficulty, first.difficulty)}); the block reward from "
             f"{show(Decimal(first.reward) / 10**8, 8)} to {show(Decimal(last.reward) / 10**8, 8)} BTC ({signed(Decimal(last.reward), Decimal(first.reward))}).")
    whole = (f"{btc(before)} BTC ({show(before)} sats) per PH/s per day at block {first.height:,} and {btc(after)} BTC ({show(after)} sats) at block {last.height:,}, "
             f"a change of {signed(after, before)}")
    if ALONE.search(question):
        flat = [side.price(first.subsidy) for side in (first, last)]
        text = (f"Difficulty alone changed Bitcoin hashprice by {signed(alone, before)} ({btc(alone - before)} BTC per PH/s per day) from block {first.height:,} to block "
                f"{last.height:,}: from {btc(before)} to {btc(alone)} BTC per PH/s per day ({show(before)} to {show(alone)} sats) with the reward of block {first.height:,} "
                f"held constant; on the subsidy of {show(Decimal(first.subsidy) / 10**8, 8)} BTC alone, from {btc(flat[0])} to {btc(flat[1])} BTC.")
        return f"{text} {steps} With each block's own reward the hashprice was {whole}.", alone
    return f"The Bitcoin hashprice was {whole}. {steps} Difficulty alone accounts for {signed(alone, before)}.", after
