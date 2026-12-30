"""A validator at an epoch of the past: which epoch a question names, the beacon state of its first slot, and what still follows without that state."""
import asyncio
import datetime as dt
import re
from decimal import Decimal

from teras import batas, lalu
from teras.klien import SourceDown

SLOTS, SECONDS, GENESIS = 32, 12, 1606824023   # mainnet constants of the consensus specification
FAR = 2**64 - 1
SWEEP = 3400   # epochs, 15 days: withdrawals pass every validator in about nine, so a balance is gone by then
NUMBER = r"#?(\d{1,3}(?:,\d{3})+|\d+)\b"
EPOCH = re.compile(rf"\bepochs?\s+(?:number\s+)?{NUMBER}", re.I)
SLOT = re.compile(rf"\bslots?\s+(?:number\s+)?{NUMBER}", re.I)
SLASHED_ONLY = re.compile(r"\b(?:was|were|had|has|is|did|been)\b[^.?!]{0,120}\bslashed\b", re.I)
BALANCE = re.compile(r"\bbalance\b|\bstake\b|\bgwei\b|\bETH\b", re.I)


def written(epoch):
    """An epoch with the moment it began."""
    return f"epoch {epoch:,} ({dt.datetime.fromtimestamp(GENESIS + epoch * SLOTS * SECONDS, dt.UTC):%Y-%m-%d %H:%M} UTC)"


def epoch_at(moment):
    return (int(moment.timestamp()) - GENESIS) // (SLOTS * SECONDS)


def named(text, now):
    """The epoch that the question names by its number, a slot, or a day; None when it asks about now, a month or a year."""
    if found := EPOCH.search(text):
        return int(found[1].replace(",", ""))
    if found := SLOT.search(text):
        return int(found[1].replace(",", "")) // SLOTS
    past = lalu.asked(re.sub(r"\bblock\b", " ", text, flags=re.I), now)
    if not past or not past.moment or past.vague:
        return None
    return epoch_at(past.moment) + (not past.has_time)   # a day: the first epoch that begins in it


async def state(client, index, epoch, seconds):
    """(the validator in the beacon state at the start of the epoch, reading), or (None, None) when the archive does not answer in time or has dropped the state."""
    try:
        reading = await asyncio.wait_for(client.fetch("beacon-past", path=f"/states/{epoch * SLOTS}/validators/{index}"), seconds)
        held = reading.json()["data"]
        int(held["validator"]["effective_balance"]), int(held["balance"]), held["status"]
        return held, reading
    except (SourceDown, TimeoutError, KeyError, TypeError, ValueError):
        return None, None


def ether(gwei):
    return f"{Decimal(gwei) / 10**9:,.6f}".rstrip("0").rstrip(".")


def from_state(question, index, epoch, held, states):
    """The answer from the state of that epoch."""
    effective, balance, slashed = int(held["validator"]["effective_balance"]), int(held["balance"]), held["validator"]["slashed"]
    condition, limit = f"{'had' if slashed else 'had not'} been slashed", batas.limit(EPOCH.sub(" ", question))
    facts = (f"it {condition}, was {states.get(held['status'], held['status'])} (status {held['status']}) and its balance was {ether(balance)} ETH")
    if limit and re.match(r"\s*(?:ETH|ether)\b", EPOCH.sub(" ", question)[limit.end:], re.I):
        amount = effective if "effective" in question.lower() else balance
        return (f"{'Yes' if limit.holds(Decimal(amount) / 10**9) else 'No'}: the {'effective ' if amount == effective else ''}balance of validator {index} was "
                f"{ether(amount)} ETH at the start of {written(epoch)}; {facts}.")
    if SLASHED_ONLY.search(question) and not BALANCE.search(question):
        return (f"{'Yes' if slashed else 'No'}: validator {index} {condition} at the start of {written(epoch)}. It was {states.get(held['status'], held['status'])}, "
                f"with an effective balance of {effective:,} gwei ({ether(effective)} ETH).")
    return (f"The effective balance of validator {index} was {effective:,} gwei ({ether(effective)} ETH) at the start of {written(epoch)}; {facts}.")


def without_state(question, index, epoch, validator):
    """(what follows for that epoch from the newest state alone, the effective balance when that follows too). Slashing is never undone, and the state keeps the epochs
    in which a validator began and left."""
    began, left, free = (int(validator[key]) for key in ("activation_epoch", "exit_epoch", "withdrawable_epoch"))
    was = "not active yet" if epoch < began else "active" if epoch < left else "no longer active"
    if SLASHED_ONLY.search(question) and not BALANCE.search(question) and not validator["slashed"]:
        return f"No: validator {index} had not been slashed by {written(epoch)}, because it never was. It was {was} then.", None
    told = [f"validator {index} was {was}" + (f" (it left at epoch {left:,})" if was == "no longer active" else "")]
    if not validator["slashed"]:
        told.append("it had not been slashed, because it never was")
    gone = free != FAR and epoch >= free + SWEEP and int(validator["effective_balance"]) == 0
    if gone:
        return (f"At the start of {written(epoch)} the effective balance of validator {index} was 0 gwei (0 ETH): its stake had been withdrawn. "
                f"By then {', and '.join(told)}."), 0
    return f"Cannot tell the balance at the start of {written(epoch)}: no node read here gave that state. What is certain: {', and '.join(told)}.", None
