"""Ethereum validator: state, balances, slashing, and how much of the possible attestation reward it earned."""
import asyncio
import datetime as dt
import re
from decimal import Decimal

from teras import batas, lalu, tempoh, validatorlampau
from teras.balasan import missing, reply
from teras.klien import SourceDown
from teras.validatorlampau import EPOCH, FAR, GENESIS, SECONDS, SLOTS, ether

VERSION = "1.1.0"
METHOD = ("Status, balance, effective balance and slashing are read from the newest beacon state. Attestation efficiency = head + target + source rewards received / the "
          "ideal rewards for the same effective balance, both computed by the beacon node, for the newest finalized "
          "epoch (6.4 minutes), not a history. For an epoch, slot or day of the past that the question names, "
          "the beacon state of its first slot is read from an archive node; efficiency is not given for the past.")
WHY_DISTINCT = "Compares the rewards a validator received with the ideal ones for its balance, for an epoch it names, instead of repeating a score from a website."
EXAMPLE = "What is the effective balance of Ethereum validator 1?"
KEY = re.compile(r"\b0x[0-9a-fA-F]{96}\b")
INDEX = [re.compile(r"\b(?:validators?|index|indices)\b\W{0,3}(?:(?:index|indices|number|no|id|is|of|with)\b\W{0,3}){0,3}#?(\d[\d,]*)\b", re.I), re.compile(r"#(\d+)\b")]
GWEI = Decimal(10**9)
STATES = {"active_ongoing": "active", "active_exiting": "active and leaving", "active_slashed": "slashed and leaving", "exited_unslashed": "exited", "exited_slashed":
          "exited after slashing", "withdrawal_possible": "exited, its balance can be withdrawn", "withdrawal_done": "exited and withdrawn", "pending_initialized":
          "waiting for enough deposit", "pending_queued": "waiting in the activation queue"}

# What a question asks about; the first sentence answers that. A question about none of these gets the effective balance, the figure of the intent.
RATE = re.compile(r"\b(?:efficien\w+|effective(?:ness|ly)|attestation (?:rate|score|performance|rewards?)|participation rate|perform\w*|uptime|missed)\b", re.I)
DUTY = re.compile(r"\b(?:attest(?:s|ing)?|online|offline)\b", re.I)
ACTIVE = re.compile(r"\b(?:active|inactive|running|validating|exit(?:ed|ing)?|withdrawn|activated)\b", re.I)
AWAY = re.compile(r"\b(?:offline|inactive|exit(?:ed|ing)?|withdrawn)\b", re.I)   # yes and no change places
BALANCE = re.compile(r"(?<!effective )\bbalance\b", re.I)
YES_NO = re.compile(r"(?:^|[.!?:,]\s+)(?:is|are|was|were|has|have|had|does|did|do)\b", re.I)
UNREAD = re.compile(r"\bpropos(?:ed?|es|als?|ing)\b|\bsync committees?\b|\b(?:earn(?:s|ed|ings?)?|income|AP[RY]|yield|MEV)\b", re.I)
STATE_THEN = re.compile(r"\bbalance\b|\bslashed\b|\bstatus\b|\bslot\b", re.I)
SPAN = re.compile(r"\b(?:average|mean|history|historical|long[- ]term|over time|all[- ]time|so far)\b", re.I)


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


def date_of(epoch):
    return f"{epoch:,} ({epoch_date(epoch):%Y-%m-%d})"


def period(text, now, epoch):
    """The time in the past that the question names, in words, or None when it asks about now or about the epoch that is read."""
    text = KEY.sub(" ", text)
    if named := EPOCH.search(text):
        number = int(named[1].replace(",", ""))
        return None if number == epoch else f"epoch {number:,}"
    past = lalu.asked(re.sub(r"\bblock\b", " ", text, flags=re.I), now)
    if past and past.moment:
        day = past.moment
        return f"{day:%B %Y}" if past.vague == "month" else f"{day:%Y}" if past.vague else f"{day.day} {day:%B %Y}"
    if (held := tempoh.LAST.search(text)) or (held := SPAN.search(text)):
        return f"a longer time (\"{held.group()}\")"
    return None


def then_active(state, question, now):
    """"active", "not active" or "active for a part of the time" at the past time named: the beacon state keeps the epochs in which a validator began and stopped."""
    at = lalu.asked(question, now)
    end = at.until or at.moment
    start = dt.datetime.combine(lalu.stretch(question)[0], dt.time(), dt.UTC) if at.vague else at.moment
    first, last = ((int(moment.timestamp()) - GENESIS) // (SLOTS * SECONDS) for moment in (start, end if at.vague else start))
    began, left = int(state["activation_epoch"]), int(state["exit_epoch"])
    return "active" if began <= first and last < left else "not active" if last < began or first >= left else "active for a part of the time"


def standing(index, status, state):
    """The first sentence about being active, without yes or no."""
    began, left = int(state["activation_epoch"]), int(state["exit_epoch"])
    if status.startswith("active"):
        return f"validator {index} is {STATES[status]}" + (f"; it leaves at epoch {date_of(left)}" if left != FAR else f" since epoch {date_of(began)}")
    if status.startswith("pending"):
        return f"validator {index} is not active yet: it is {STATES[status]}"
    return f"validator {index} is no longer active: it is {STATES.get(status, status)}, since epoch {date_of(left)}"


def did(duty, share):
    """What the validator did in the epoch that was read."""
    return (f"in epoch {duty['epoch']:,} (from {epoch_date(duty['epoch']):%Y-%m-%d %H:%M} UTC) it earned {float(share):g} % of the ideal attestation reward"
            + (f"; it missed or was late with: {', '.join(duty['missed'])}" if duty["missed"] else ", so it attested correctly and on time" if share >= 99 else ""))


def opening(question, index, held, share, duty, now):
    """(first sentence, whether the asked time cannot be answered) for a question about something else than the effective balance, or (None, False)."""
    state, status, yes = held["validator"], held["status"], bool(YES_NO.search(question))
    active, slashed = status.startswith("active"), state["slashed"]
    past = period(question, now, duty and duty["epoch"])
    about_rate, about_active = RATE.search(question), ACTIVE.search(question) or DUTY.search(question)
    if "slashed" in question.lower() and not (past and slashed):
        return f"{'Yes' if slashed else 'No'}: validator {index} {'has been' if slashed else 'has not been'} slashed.", False
    if past and about_active and not about_rate and not DUTY.search(question) and "longer time" not in past and not past.startswith("epoch"):
        was, away, began, left = then_active(state, question, now), AWAY.search(question), int(state["activation_epoch"]), int(state["exit_epoch"])
        lead = "" if not yes or away or "activated" in question.lower() or "part" in was else "Yes: " if was == "active" else "No: "
        return (f"{lead or ''}{'v' if lead else 'V'}alidator {index} was {was} {'on' if past[0].isdigit() and ' ' in past else 'in'} {past}: it "
                f"{f'began at epoch {date_of(began)}' if began != FAR else 'has not begun'} and {f'left at epoch {date_of(left)}' if left != FAR else 'has not left'}."), False
    if past:
        return (f"Cannot tell for {past}: this service reads the newest beacon state and the newest finalized epoch only, not the history of validator {index}. "
                "What follows is the state now."), True
    limit = batas.limit(question)
    if UNREAD.search(question):
        return f"Cannot tell: block proposals, sync committee duty and total earnings are not read here; {standing(index, status, state)}.", True
    if limit and re.match(r"\s*(?:ETH|ether)\b", question[limit.end:], re.I) and "balance" in question.lower():
        name, gwei = ("effective balance", state["effective_balance"]) if "effective balance" in question.lower() else ("balance", held["balance"])
        return f"{'Yes' if limit.holds(int(gwei) / GWEI) else 'No'}: the {name} of validator {index} is {ether(gwei)} ETH.", False
    if about_rate and duty:
        lead = f"{'Yes' if limit.holds(share) else 'No'}: " if limit else ""
        return f"{lead}{'the' if lead else 'The'} attestation efficiency of validator {index} is {float(share):g} %: {did(duty, share)}.", False
    if about_rate and not active:
        return f"There is no attestation efficiency: {standing(index, status, state)}.", False
    if about_rate:
        return f"The attestation efficiency of validator {index} could not be read; {standing(index, status, state)}.", True
    if about_active:
        away, on = bool(AWAY.search(question)), active
        if active and DUTY.search(question):
            if not duty:
                return f"Validator {index} is active, but whether it attests could not be read.", True
            on = share > 0
        lead = f"{'No' if on == away else 'Yes'}: " if yes and not (away and lalu.stretch(question)) else ""   # "did it exit in May 2025?": the date answers
        text = standing(index, status, state) + (f", and {did(duty, share)}" if duty and DUTY.search(question) else "") + "."
        return lead + (text if lead else text[0].upper() + text[1:]), False
    if BALANCE.search(question) and "effective balance" not in question.lower():
        return f"The balance of validator {index} is {ether(held['balance'])} ETH ({int(held['balance']):,} gwei).", False
    return None, False


IN_ETH = re.compile(r"\b(?:in|as)\s+(?:ETH|ether)\b(?!\s+(?:and|or)\s+gwei)|\bnot\s+gwei\b", re.I)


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


async def then(ask, client, held, reading, epoch):
    """The reply about an epoch of the past."""
    index, wait = int(held["index"]), ask.options.get("past_wait_s", 20)
    old, source = await validatorlampau.state(client, index, epoch, wait)
    if old:
        text = validatorlampau.from_state(ask.question, index, epoch, old, STATES)
        effective, status, sure = int(old["validator"]["effective_balance"]), old["status"], "single"
    else:
        text, effective = validatorlampau.without_state(ask.question, index, epoch, held["validator"])
        status, sure = held["status"], "partial"
        if text.startswith("No: "):
            sure = "single"
        elif effective is None:
            text += f" Now its effective balance is {int(held['validator']['effective_balance']):,} gwei ({ether(held['validator']['effective_balance'])} ETH)."
    seen = old or held
    return reply(text, value=effective, unit="gwei", verdict=status, method=METHOD, confidence=sure, fields={"effective_balance": effective}, validator_index=index,
                 public_key=held["validator"]["pubkey"], status=status, slashed=seen["validator"]["slashed"], balance_gwei=int(old["balance"]) if old else None, epoch=epoch,
                 evidence=[source.evidence(epoch=epoch)] if old else [reading.evidence()],
                 limitations=["The balance at the start of the epoch named; it changes a little in every epoch.", "Read from one public beacon node."])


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
    epoch = validatorlampau.named(KEY.sub(" ", ask.question), client.now())
    if epoch is not None and epoch > validatorlampau.epoch_at(client.now()):
        return missing([f"an epoch that has begun ({epoch:,} has not)"], EXAMPLE, METHOD)
    if epoch is not None and epoch < validatorlampau.epoch_at(client.now()) - 3 and (EPOCH.search(ask.question) or STATE_THEN.search(ask.question)) and not (
            RATE.search(ask.question) or DUTY.search(ask.question) or UNREAD.search(ask.question)):
        return await then(ask, client, held, reading, epoch)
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
    if IN_ETH.search(ask.question):
        text = text.replace(f"{effective:,} gwei ({ether(effective)} ETH)", f"{ether(effective)} ETH ({effective:,} gwei)", 1)
    lead, partial = opening(ask.question, index, rows[0], share, duty, client.now())
    if duty and not (lead and did(duty, share) in lead):
        text += f" In{did(duty, share)[2:]}."
    left = int(state["exit_epoch"])
    if left != FAR and not (lead and date_of(left) in lead):
        text += f" Its exit epoch is {date_of(left)}."
    text = f"{lead} {text}" if lead else text
    return reply(text, value=effective, unit="gwei", verdict=status, method=METHOD, confidence="partial" if partial else "single", fields={"effective_balance": effective},
                 validator_index=index,
                 public_key=state["pubkey"], status=status, slashed=state["slashed"], balance_gwei=int(held["balance"]), attestation_efficiency_pct=share, attestation=duty,
                 activation_epoch=None if int(state["activation_epoch"]) == FAR else int(state["activation_epoch"]), exit_epoch=None if left == FAR else left,
                 evidence=[reading.evidence()] + ([more.evidence(epoch=duty["epoch"])] if more else []),
                 limitations=[*notes, "One epoch shows whether the validator is attesting now; it is not a long-run average.",
                              "Block proposals and sync committee duty are not included.", "Read from one public beacon node."])
