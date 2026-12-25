"""Ethereum validator: state, balances, slashing, and how much of the possible attestation reward it earned."""
import asyncio
import datetime as dt
import re
from decimal import Decimal

from teras.balasan import missing, reply
from teras.klien import SourceDown

VERSION = "1.0.0"
METHOD = ("Status, balance, effective balance and slashing are read from the newest beacon state. Attestation efficiency = head + target + source rewards received / the "
          "ideal rewards for the same effective balance, both computed by the beacon node, for the newest finalized "
          "epoch. Public nodes keep only that epoch's state, so it is one "
          "epoch (6.4 minutes), not a history.")
WHY_DISTINCT = "Compares the rewards a validator received with the ideal ones for its balance, for an epoch it names, instead of repeating a score from a website."
EXAMPLE = "What is the effective balance of Ethereum validator 1?"
KEY = re.compile(r"\b0x[0-9a-fA-F]{96}\b")
INDEX = [re.compile(r"\b(?:validators?|index|indices)\b\W{0,3}(?:(?:index|indices|number|no|id|is|of|with)\b\W{0,3}){0,3}#?(\d[\d,]*)\b", re.I), re.compile(r"#(\d+)\b")]
FAR = 2**64 - 1
SLOTS, SECONDS, GENESIS = 32, 12, 1606824023   # mainnet constants of the consensus specification
GWEI = Decimal(10**9)
STATES = {"active_ongoing": "active", "active_exiting": "active and leaving", "active_slashed": "slashed and leaving", "exited_unslashed": "exited", "exited_slashed":
          "exited after slashing", "withdrawal_possible": "exited, its balance can be withdrawn", "withdrawal_done": "exited and withdrawn", "pending_initialized":
          "waiting for enough deposit", "pending_queued": "waiting in the activation queue"}


def wanted(ask):
    """The index or public key asked about. A bare number counts only when it is the whole parameter or the only number in the question."""
    given = ask.get("validator_index").replace(",", "")
    if given:
        return given if given.isdigit() or KEY.fullmatch(given) else None
    text = ask.question
    if key := KEY.search(text):
        return key.group()
    for pattern in INDEX:
        if match := pattern.search(text):
            return match.group(1).replace(",", "")
    return None


def epoch_date(epoch):
    return dt.datetime.fromtimestamp(GENESIS + epoch * SLOTS * SECONDS, dt.UTC)


def ether(gwei):
    return f"{Decimal(gwei) / GWEI:,.6f}".rstrip("0").rstrip(".")


async def rewards(client, index, effective):
    """(efficiency in percent, {received, ideal, epoch, missed}, reading) for the newest finalized epoch."""
    checkpoints = (await client.fetch("beacon", path="/states/head/finality_checkpoints")).json()["data"]
    epoch = int(checkpoints["finalized"]["epoch"])
    reading = await client.fetch("beacon", path=f"/rewards/attestations/{epoch}", payload=[str(index)])
    data = reading.json()["data"]
    row = next((r for r in data["total_rewards"] if r["validator_index"] == str(index)), None)
    ideal = next((r for r in data["ideal_rewards"] if r["effective_balance"] == str(effective)), None)
    if not row or not ideal:
        raise SourceDown("the beacon node gave no rewards for this validator")
    got = {part: int(row[part]) for part in ("head", "target", "source")}
    best = sum(int(ideal[part]) for part in got)
    if best <= 0:
        raise SourceDown("the ideal reward for this balance is zero")
    return round(Decimal(sum(got.values())) * 100 / best, 2), {"epoch": epoch, "received_gwei": sum(got.values()), "ideal_gwei": best,
                                                               "missed": [part for part, value in got.items() if value <= 0]}, reading


async def answer(ask, client):
    who = wanted(ask)
    if who is None:
        return missing(["the validator_index (a whole number) or the validator's public key"], EXAMPLE, METHOD)
    if not who.startswith("0x") and int(who) > FAR:
        return missing(["a validator_index that fits the beacon chain (below 2^64)"], EXAMPLE, METHOD)
    reading = await client.fetch("beacon", path="/states/head/validators", params={"id": who})
    rows = reading.json().get("data") or []
    if not rows:
        return reply(f"Validator {who} does not exist on the Ethereum beacon chain.", verdict="not_found", method=METHOD, confidence="single",
                     fields={"effective_balance": None}, evidence=[reading.evidence()],
                     limitations=["Read from the newest beacon state; a deposit made in the last hours may not be there yet."])
    held, state = rows[0], rows[0]["validator"]
    index, effective, status = int(held["index"]), int(state["effective_balance"]), held["status"]
    active = status.startswith("active")
    share, duty, more, notes = None, None, None, []
    if active:
        try:
            share, duty, more = await asyncio.wait_for(rewards(client, index, effective), ask.options.get("rewards_wait_s", 9))
        except (SourceDown, TimeoutError, KeyError, ValueError):
            notes.append("The public node could not give the attestation rewards of the newest finalized epoch, so no efficiency is given.")
    text = (f"The effective balance of validator {index} is {effective:,} gwei ({ether(effective)} ETH). It is {STATES.get(status, status)} (status {status}) and "
            f"{'has been slashed' if state['slashed'] else 'has not been slashed'}; its balance is {ether(held['balance'])} ETH.")
    if "slashed" in ask.question.lower():
        text = f"{'Yes' if state['slashed'] else 'No'}: validator {index} {'has been' if state['slashed'] else 'has not been'} slashed. {text}"
    if duty:
        text += (f" In epoch {duty['epoch']:,} (from {epoch_date(duty['epoch']):%Y-%m-%d %H:%M} UTC) it earned {float(share):g} % of the ideal attestation reward"
                 + (f"; it missed or was late with: {', '.join(duty['missed'])}." if duty["missed"] else ", so it attested correctly and on time."
                    if share >= 99 else "."))
    left = int(state["exit_epoch"])
    if left != FAR:
        text += f" Its exit epoch is {left:,} ({epoch_date(left):%Y-%m-%d})."
    return reply(text, value=effective, unit="gwei", verdict=status, method=METHOD, confidence="single", fields={"effective_balance": effective}, validator_index=index,
                 public_key=state["pubkey"], status=status, slashed=state["slashed"], balance_gwei=int(held["balance"]), attestation_efficiency_pct=share, attestation=duty,
                 activation_epoch=None if int(state["activation_epoch"]) == FAR else int(state["activation_epoch"]), exit_epoch=None if left == FAR else left,
                 evidence=[reading.evidence()] + ([more.evidence(epoch=duty["epoch"])] if more else []),
                 limitations=[*notes, "One epoch shows whether the validator is attesting now; it is not a long-run average.",
                              "Block proposals and sync committee duty are not included.", "Read from one public beacon node."])
