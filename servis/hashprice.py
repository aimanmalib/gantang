"""Bitcoin hashprice at a block: what one PH/s of hashing earns in a day at that block's reward (subsidy + fees) and difficulty."""
import datetime as dt
import re
from decimal import Decimal

from teras import lalu
from teras.balasan import missing, reply
from teras.blokbtc import TWO_32, block, btc, compared, dollars, height_at, heights, show

VERSION = "1.2.0"
METHOD = ("The block at the height asked is read from the mempool.space Esplora API (Blockstream's as fallback): its difficulty, time and coinbase "
          "transaction. reward = the coinbase outputs (subsidy + the block's fees, in sats). hashprice = reward x 86,400 s x 10^15 / (difficulty x 2^32), "
          "the sats one PH/s earns in a day when every block pays that reward at that difficulty. Implied hashrate = difficulty x 2^32 / 600 s. With two "
          "heights, both blocks are read: the effect of difficulty alone keeps the first block's reward and changes only the difficulty. A day without a height stands "
          "for its last block. USD = "
          "hashprice x the BTC/USD price mempool.space reports for the block's hour, "
          "or DefiLlama's when that price is hours away from the block. With a network hashrate or difficulty stated in the question, no block is "
          "read: hashprice = reward x blocks per day (144, or 86,400 x hashrate / (difficulty x 2^32)) / hashrate.")
WHY_DISTINCT = ("Computes hashprice from the block itself (coinbase outputs and difficulty), shows the subsidy and fee parts, the implied hashrate and "
                "the USD value at that hour.")
EXAMPLE = "What was the Bitcoin hashprice at block 880000?"
NUMBER = r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
HASHRATE = re.compile(rf"{NUMBER}\s*(EH|ZH)(?:/s|ash)?", re.I)
DIFFICULTY = re.compile(rf"\bdifficulty\b(?:(?!\b(?:fees?|reward|subsidy)\b)[^\d$]){{0,20}}{NUMBER}\s*(T|trillion)?\b", re.I)
PRICE = re.compile(rf"[$]\s?{NUMBER}\s*(k)?\b", re.I)
REWARD = re.compile(rf"\b(?:reward|subsidy)\b\D{{0,20}}{NUMBER}\s*BTC|{NUMBER}\s*BTC\s+(?:block\s+)?(?:reward|subsidy)|{NUMBER}\s*BTC\s+per\s+block", re.I)
FEES = (re.compile(rf"\bfees?\b\D{{0,20}}{NUMBER}\s*BTC", re.I),   # "3.125 BTC plus fees" is no figure for the fees
        re.compile(rf"{NUMBER}\s*BTC\s+(?:in\s+|of\s+)?(?:(?!(?:plus|and|excluding|excl|without|before|not)\b)\w+\s+)?fees?\b", re.I))

FEE_BEFORE = re.compile(r"\bfees?\b\D{0,20}$", re.I)
REWARD_NEAR, REWARD_AFTER = re.compile(r"\b(?:reward|subsidy)\b", re.I), re.compile(r"\s+(?:block\s+)?(?:reward|subsidy)\b", re.I)


# The amount of such a question is the whole reward.
WITH_FEES = re.compile(r"(?<!not )(?<!without )\b(?:includ(?:es?|ing)|incl\.?|inclusive\s+of|of\s+which)(?=(?:[^.?!;]|\.\d){0,40}\bfees?\b)"
                       r"|(?<!no )(?<!without )\bfees?\s+(?:are\s+)?(?:already\s+)?includ", re.I)
AMOUNT = re.compile(rf"{NUMBER}\s*BTC\b", re.I)
BLOCKS = re.compile(rf"{NUMBER}\s+blocks\s+(?:a|per|each|every)\s+day\b", re.I)


PER = re.compile(r"\b(BTC|sats?|satoshis?|USD|dollars?)\s*(?:/|per)\s*(TH|PH|EH)(?:/s)?\b|([$])\s*(?:/|per)\s*(TH|PH|EH)(?:/s)?\b", re.I)
IN_UNIT = re.compile(r"\bin (BTC|USD|dollars)\b[^.?!;]{0,30}?\b(?:/|per)\s*(TH|PH|EH)\b", re.I)
FLEET = re.compile(rf"{NUMBER}\s*(TH|PH|EH)(?:/s|ash/s)?\b(?!\s*(?:per|/)\s*day)", re.I)
OWNED = re.compile(r"\b(?:miners?|fleet|farm|rigs?|machines?|asics?|earns?|earned|makes?|my|our)\b", re.I)
IN_DOLLARS = re.compile(r"\b(?:USD|(?:US\s+)?dollars?)\s+(?:per|/|a)\s*PH\b", re.I)
SAID = re.compile(rf"{NUMBER}\s*(BTC|sats?|satoshis?|USD)\s*(?:/|per)\s*(TH|PH|EH)|([$])\s?{NUMBER}\s*(?:/|per)\s*(TH|PH|EH)", re.I)
OVER = re.compile(r"\b(?:(above|over|exceed\w*|more than|higher than|greater than|at least)|below|under|less than|lower than|at most)\s*$", re.I)
SUBSIDY_ONLY = re.compile(r"\bsubsidy (?:alone|only)\b|\b(?:without|excluding|ignoring|before)\s+(?:the\s+|any\s+)?(?:transaction\s+)?fees\b", re.I)
FEE_SHARE = re.compile(r"\bfees?\b[^.?!;]{0,40}\b(?:share|percent\w*|part|portion)\b|\b(?:share|percent\w*|part|portion|how much)\b[^.?!;]{0,40}\bfees?\b", re.I)
SCALE = {"TH": Decimal("0.001"), "PH": Decimal(1), "EH": Decimal(1000)}   # PH/s in one of them


def in_coin(sats, coin, size, price):
    """Sats per PH/s in the coin and size asked for: (figure, text), or None for dollars without a price."""
    coin = "USD" if coin in "$" or coin[0] in "uUdD" else "BTC" if coin.upper() == "BTC" else "sats"
    figure = sats * SCALE[size.upper()]
    if coin == "USD" and not price:
        return None
    figure = figure if coin == "sats" else figure / 10**8 * (price if coin == "USD" else 1)
    text = f"${show(figure, 4)}" if coin == "USD" else f"{figure:.10f} BTC" if coin == "BTC" else f"{show(figure, 2 if size.upper() != 'TH' else 4)} sats"
    return figure, f"{text} per {size.upper()}/s per day"


def beside(question, sats, price):
    """Further sentences the question asks for: another unit, a claimed figure, what a fleet of a given size earns."""
    told, lead = [], ""
    if said := SAID.search(question):
        coin, size = (said[2], said[3]) if said[1] else (said[4], said[6])
        bound = OVER.search(question[:said.start()])
        if (real := in_coin(sats, coin, size, price)) and re.search(r"\?|\bverify\b|\bcheck\b", question, re.I):
            claimed = Decimal((said[1] or said[5]).replace(",", ""))
            holds = abs(claimed - real[0]) * 100 <= real[0] if not bound else real[0] > claimed if bound[1] else real[0] < claimed
            lead = f"{'Yes' if holds else 'No'}, it was {real[1]}, against the {said[0].strip()} in the question. "
    else:
        units = {(found[1] or found[3], (found[2] or found[4]).upper()) for found in PER.finditer(question)}
        units |= {(found[1], found[2].upper()) for found in IN_UNIT.finditer(question)}
        told = [real[1] for coin, size in sorted(units) if (size != "PH" or coin.upper() == "BTC") and (real := in_coin(sats, coin, size, price))]
        told = [f"That is {' or '.join(dict.fromkeys(told))}."] if told else []
    if OWNED.search(question) and (fleet := FLEET.search(SAID.sub(" ", question))):
        earned = sats * number(fleet) * SCALE[fleet[2].upper()]
        lead += f"{fleet[1]} {fleet[2].upper()}/s earned {btc(earned)} BTC a day" + (f" (${show(earned / 10**8 * price)})" if price else "") + ", before power and pool fees. "
    return lead, told


def whole_reward(question):
    """The amount in BTC that the question says already holds the fees ("pays 3.2 BTC including fees"), or None."""
    held = WITH_FEES.search(question)
    if not held:
        return None
    found = list(AMOUNT.finditer(question))
    return next((match for match in reversed(found) if match.start() < held.start()), found[0] if found else None)


def paid_in(question):
    """The first block reward in the question. An amount that belongs to the fees ("fees of 0.037 BTC per block") is none."""
    return next((m for m in REWARD.finditer(question) if "fee" not in m[0].lower() and (REWARD_NEAR.search(m[0]) or not FEE_BEFORE.search(question[:m.start()]))), None)


def fees_in(question):
    """The first amount of fees in the question. The amount of the reward beside the word ("without fees, reward 3.125 BTC") is none."""
    found = (m for form in FEES for m in form.finditer(question))
    return next((m for m in found if not REWARD_NEAR.search(m[0]) and not REWARD_AFTER.match(question[m.end():])), None)


def number(match):
    return Decimal(next(part for part in match.groups() if part and part[0].isdigit()).replace(",", ""))


def scenario(question):
    """True when the question brings its own difficulty or hashrate, block reward and BTC price: the block it names is then only a label."""
    return bool((HASHRATE.search(question) or DIFFICULTY.search(question)) and paid_in(question) and PRICE.search(question) and not SAID.search(question))


def from_figures(question, rule, height=None):
    """The reply for a network hashrate or difficulty that the question states, or None."""
    rate, hard = HASHRATE.search(question), DIFFICULTY.search(question)
    if not rate and not hard:
        return None
    if rate:
        petahash = number(rate) * (10**6 if rate[2].upper() == "ZH" else 1000)
    else:
        petahash = number(hard) * (10**12 if hard[2] else 1) * TWO_32 / 600 / Decimal(10) ** 15
    whole, dollars, daily = whole_reward(question), PRICE.search(question), BLOCKS.search(question)
    paid, fees = whole or paid_in(question), None if whole else fees_in(question)
    blocks = number(daily) if daily else Decimal(144)
    reward = (number(paid) if paid else Decimal(rule["subsidy_now_btc"])) + (number(fees) if fees else 0)
    sats = reward * 10**8 * blocks / petahash
    price = number(dollars) * (1000 if dollars[2] else 1) if dollars else None
    usd = sats * price / 10**8 if dollars else None
    figures = f"${show(usd)} per PH/s per day ({show(sats)} sats)" if usd is not None and IN_DOLLARS.search(question) else (
        f"{show(sats)} sats per PH/s per day" + (f" (${show(usd)})" if usd is not None else ""))
    text = f"The hashprice is {figures}" + (
        f": {show(reward, 8)} BTC per block{' (fees included)' if whole else ''} x {show(blocks)} blocks a day over {show(petahash / 1000)} EH/s.")
    text = " ".join([text, *beside(question, sats, price)[1]])
    notes = ([] if paid else [f"No block reward was given, so the subsidy of {rule['subsidy_now_btc']} BTC is used."])
    notes += ([] if fees or whole else ["No fees were given; none are counted."])
    return reply(text, value=float(round(sats, 6)), unit="sats per PH/s per day", method=METHOD, confidence="partial" if not paid else "computed",
                 fields={"hashprice_sats_per_ph_day": float(round(sats, 6)), "block_height": height, "hashrate_eh_s": float(round(petahash / 1000, 6)),
                         "hashprice_usd_per_ph_day": None if usd is None else float(round(usd, 6))},
                 limitations=[*notes, f"Computed from the figures in the question at {show(blocks)} blocks a day; no block was read."])


def height_in(ask, rule):
    given = re.sub(r"[,\s]", "", str(ask.get("block_height")))
    if given:
        return int(given) if given.isdigit() else None
    m = re.search(rule["block_words"], ask.question, re.I)
    if m:
        return int(m[1].replace(",", ""))
    return "tip" if re.search(rule["topic_words"], ask.question, re.I) else ""


async def answer(ask, client):
    rule = ask.options
    height = height_in(ask, rule)
    if height in ("", "tip") and (computed := from_figures(ask.question, rule)):
        return computed
    if isinstance(height, int) and scenario(ask.question):
        return from_figures(ask.question, rule, height)
    if height is None:
        return missing([f"a block height written in digits ({ask.get('block_height')} is not one)"], EXAMPLE, METHOD)
    if height == "":
        return missing(["the Bitcoin block height"], EXAMPLE, METHOD)
    notes, day = [], ""
    past = lalu.asked(ask.question, client.now()) if height == "tip" else None
    if past and past.moment:
        height = await height_at(client, (past.until - dt.timedelta(seconds=1)) if past.until else past.moment)
        day = f", the last one {'of' if past.until else 'before'} {past.moment.day} {past.moment:%B %Y}{'' if past.until else f' at {past.moment:%H:%M} UTC'},"
        notes += past.note()
    if height == "tip":
        tip = await client.fetch("esplora-tip", fresh=True)
        height = int(tip.body.decode().strip())
        notes.append(f"No block height was given, so the newest block, {height}, is used.")
    held, reading = await block(client, height, rule)
    if held is None:
        return reply(f"No hashprice: Bitcoin has no block at height {height} yet.", verdict="not_found", method=METHOD, confidence="single",
                     fields={"block_height": height, "hashprice_sats_per_ph_day": None, "hashrate_eh_s": None, "hashprice_usd_per_ph_day": None},
                     evidence=[reading.evidence()], limitations=["A height above the chain tip has no block."])
    pair = heights(ask.question, height)
    other = (await block(client, pair[1], rule))[0] if len(pair) == 2 else None
    if len(pair) == 2 and other is None:
        notes.append(f"Block {pair[1]:,} does not exist yet, so only block {height:,} is given.")
    hashprice, reward, subsidy = held.price(), held.reward, held.subsidy
    evidence = [held.evidence]
    price, seen, far = await dollars(client, held.time, rule["price_within_s"])   # an extra; the hashprice in sats stands without it
    usd = hashprice * price / Decimal(10) ** 8 if price else None
    if price:
        evidence.append(seen)
    else:
        notes.append("No BTC/USD price could be read, so no dollar figure is given.")
    stale = [f"The nearest BTC/USD price that could be read is of{far[3:]}, not of the block's hour."] if far else []
    if other:
        text, figure = compared(held, other, ask.question)
        evidence.append(other.evidence)
    else:
        lead, told = beside(ask.question, hashprice, price)
        text, figure = f"{lead}The Bitcoin hashprice at block {height}{day} was {show(hashprice)} sats per PH/s per day", hashprice
        text += f" (${show(usd)} at ${show(price, 0)} per BTC{far})." if usd is not None else "."
        text += (f" The block paid {show(Decimal(reward) / 10**8, 8)} BTC ({show(Decimal(subsidy) / 10**8, 8)} subsidy + fees) at difficulty {show(held.difficulty, 0)}, "
                 f"an implied network hashrate of {show(held.exahash)} EH/s.")
        if FEE_SHARE.search(ask.question):
            told.append(f"Fees were {show(Decimal(reward - subsidy) / 10**8, 8)} BTC, {Decimal(reward - subsidy) / reward * 100:.2f} % of the reward.")
        if SUBSIDY_ONLY.search(ask.question):
            told.append(f"On the subsidy alone the hashprice would be {show(held.price(subsidy))} sats per PH/s per day.")
        text = " ".join([text, *told])
    return reply(text, value=float(round(figure, 6)), unit="sats per PH/s per day", method=METHOD, confidence="partial" if notes else "single",
                 fields={"hashprice_sats_per_ph_day": float(round(hashprice, 6)), "block_height": height, "hashrate_eh_s": float(round(held.exahash, 6)),
                         "hashprice_usd_per_ph_day": None if usd is None else float(round(usd, 6))},
                 second_block_height=other.height if other else None,
                 second_hashprice_sats_per_ph_day=float(round(other.price(), 6)) if other else None,
                 difficulty_only_change_pct=float(round((held.difficulty / other.difficulty - 1) * 100, 6)) if other else None,
                 reward_sats=reward, subsidy_sats=subsidy, fees_sats=reward - subsidy, difficulty=float(held.difficulty),
                 block_time=held.time,
                 block_hash=held.hash, btc_usd=None if price is None else float(price), evidence=evidence,
                 limitations=[*notes, *stale, "One block's fees: hashprice indexes that average a day of blocks differ by the fee swings between blocks.",
                              "Implied hashrate assumes the 600-second block target; the real rate around that block may differ."])
