"""Reserves behind a tokenized asset as its Chainlink Proof of Reserve feed attests them on Ethereum, at a numbered block."""
import datetime as dt
import re
from decimal import Decimal

from teras import bar, evm, lalu, rizab, susunrizab
from teras.balasan import missing, reply
from teras.klien import SourceDown
from teras.nisbah import from_feed, stated

VERSION = "1.4.0"
METHOD = ("The asset is found by its symbol, a listed name, its token contract or its feed. Its Proof of Reserve feed (listed in the configuration, each checked by "
          "description()) is read with latestRoundData() and decimals() through a public Ethereum RPC; the block number is read in the same moment. attested_reserve = "
          "the feed's answer / 10^decimals x 10^6, in micro-units of the underlying asset (BTC, ETH, USD, grams of gold, ounces of silver). A block or day the "
          "question names is read at that block from an archive node. Supply = totalSupply() of the token on Ethereum at the same block. With a reserve and a supply "
          "stated in the question, reserve ratio = (reserve - debts to take off - what two reports both count) / supply; bridged tokens and their copies elsewhere are one "
          "claim when the question says so, and the ratio is held against the coverage promised. An asset without a feed gets its issuer's own statement and no figure.")
WHY_DISTINCT = "Reads the attestation from the Proof of Reserve contract itself, names the block, the round's update time and the auditor kind, with nothing scraped."
EXAMPLE = "What reserves back WBTC according to its Proof of Reserve?"
YES_NO = re.compile(r"(?:^|[.?!,]\s+)(?:is|are|does|do|was|were)\b[^.?!]*\b(?:backed|reserved|collaterali[sz]ed|backing|covered)\b[^.?!]*\?", re.I)
ADDRESS = re.compile(r"\b0x[0-9a-fA-F]{40}\b")


def asset_of(text, rule):
    """(symbol, entry) of the asset the text names: a token contract, else the longest listed symbol or name; None when none is listed."""
    if m := ADDRESS.search(text):
        known = ((symbol, entry) for symbol, entry in rule["assets"].items() if m[0].lower() in (entry.get(key, "").lower() for key in ("contract", "feed")))
        return next(known, (m[0], None))
    found = []
    for symbol, entry in rule["assets"].items():
        for name in [symbol, *entry["names"]]:
            if hit := re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text, re.I):
                found.append((-len(name), hit.start(), symbol))
    if found:
        symbol = min(found)[2]
        return symbol, rule["assets"][symbol]
    return None


async def attested(client, entry, past):
    """(the feed's round, its decimals, block, [readings]) now, or at the block of the past moment asked."""
    if past is None:
        head, seen = await client.rpc("ethereum", "eth_blockNumber", [])
        words, reading = await client.eth_call("ethereum", entry["feed"], "0xfeaf968c")  # latestRoundData()
        block = int(head, 16)
    else:
        block, seen = (past.block, None) if past.block is not None else await lalu.block_of(client, "ethereum", past.moment)
        raw, reading = await lalu.read(client, "ethereum", "eth_call", [{"to": entry["feed"], "data": "0xfeaf968c"}, hex(block)], past=True)
        words = [int(raw[at:at + 64], 16) for at in range(2, len(raw) - 63, 64)]
    decimals, _ = await client.eth_call("ethereum", entry["feed"], "0x313ce567")  # decimals()
    return words, decimals, block, [held for held in (reading, seen) if held]


def from_figures(found, symbol):
    """The reply for a question that states a reserve and a supply."""
    ratio = found.reserve / found.supply * 100
    full = found.reserve >= found.supply
    lead = f"{'Yes, fully backed' if full else 'No, not fully backed'}: " if found.yes_no else ""
    text = lead + f"the reserve ratio is {ratio:.4g} % ({show(found.reserve)} / {show(found.supply)})."
    return reply(text[0].upper() + text[1:], value=float(round(ratio, 6)), unit="%", method=METHOD, confidence="computed",
                 fields={"attested_reserve": float(found.reserve * 10**6), "asset": symbol, "block": None, "source": "figures given in the question"},
                 reserve_ratio=float(round(ratio / 100, 8)), fully_backed=full, limitations=["Computed from the figures in the question; no attestation was read."])


def from_sheet(sheet, symbol):
    """The reply for a sample attestation with its deductions, several chains or a promised coverage (teras/rizab.py)."""
    text, kept = rizab.written(sheet)
    return reply(text, value=float(round(sheet.ratio, 6)), unit="%", method=METHOD, confidence="computed",
                 fields={"attested_reserve": float(sheet.reserve * 10**6), "asset": symbol, "block": None, "source": "figures given in the question"},
                 reserve_ratio=float(round(sheet.ratio / 100, 8)), fully_backed=sheet.ratio >= 100,
                 promised_pct=float(sheet.promised) if sheet.promised else None, promise_kept=kept,
                 limitations=[*sheet.notes, "Computed from the figures in the question; no attestation was read."])


def from_parts(made, symbol):
    """The reply for a reserve whose parts are held against the currency and deposit rules of MiCA (teras/susunrizab.py)."""
    return reply(made.text, value=float(round(made.ratio, 6)), unit="%", method=METHOD, confidence="computed",
                 fields={"attested_reserve": float(made.reserve * 10**6), "asset": symbol, "block": None, "source": "figures given in the question"},
                 reserve_ratio=float(round(made.ratio / 100, 8)), fully_backed=made.ratio >= 100, same_currency_reserve=float(made.matched), rules_met=made.complies,
                 limitations=["Computed from the figures in the question; no attestation was read.",
                              "Only the currency of the assets and the minimum bank deposit of Article 54 of Regulation (EU) 2023/1114 are tested."])


def show(value):
    return f"{value:,.8f}".rstrip("0").rstrip(".")


ABOUT_RATIO = re.compile(r"\b(?:ratio|back(?:ed|ing)|collaterali[sz]\w*|supply|supplies|circulat\w+|outstanding|fully|1:1|cover\w*|(?:over|under)-?reserved)\b", re.I)


async def on_ethereum(client, contract, block, past):
    """(tokens issued on Ethereum at a block, reading), or (None, None) when the contract gives none."""
    abi, at = evm.settings()["abi"], hex(block)
    try:
        raw, reading = await lalu.read(client, "ethereum", "eth_call", [{"to": contract, "data": abi["total_supply"]}, at], past)
        places, _ = await lalu.read(client, "ethereum", "eth_call", [{"to": contract, "data": abi["decimals"]}, at], past)
        return Decimal(evm.words_of(raw)[0]).scaleb(-evm.words_of(places)[0]), reading
    except (SourceDown, IndexError):
        return None, None


def raw_answer(reserve, symbol):
    """The reply for a feed's raw answer with its decimals."""
    fields = {"attested_reserve": float(reserve * 10**6), "asset": symbol, "block": None, "source": "figures given in the question"}
    return reply(f"The attested reserve is {show(reserve)} (the raw answer divided by 10 to the power of the decimals).", value=float(reserve * 10**6), unit="micro-units",
                 method=METHOD, confidence="computed", fields=fields, reserve=float(reserve), limitations=["Converted from the figures in the question; no feed was read."])


async def by_issuer(ask, client, symbol, entry):
    """An asset whose reserves are published by its issuer in reports, not by a feed: who attests, and what is issued on Ethereum."""
    past = lalu.asked(ask.question, client.now())
    if past is None:
        block, _ = await lalu.head(client, "ethereum")
    else:
        block = past.block if past.block is not None else (await lalu.block_of(client, "ethereum", past.moment))[0]
    supply, reading = await on_ethereum(client, entry["contract"], block, bool(past))
    lead = f"According to {entry['issuer']}, yes. " if YES_NO.search(ask.question) and entry.get("claims_full") else ""
    text = f"{lead}{entry['issuer']} publishes the reserves of {symbol} in reports ({entry['says']}); no on-chain Proof of Reserve of it is read here."
    if supply is not None:
        text += f" On Ethereum {supply:,.2f} {symbol} {'were' if past else 'are'} issued {lalu.written(past, block)}."
    return reply(text, verdict="attested_off_chain", method=METHOD, confidence="partial",
                 fields={"attested_reserve": None, "asset": symbol, "block": str(block), "source": entry["url"]},
                 supply_on_ethereum=float(supply) if supply is not None else None,
                 evidence=[{"source": entry["issuer"], "url": entry["url"], "quote": entry["quote"], "retrieved_at": entry["read"]},
                           *([reading.evidence(block=block)] if reading else [])],
                 limitations=["The issuer's statement is quoted, not checked, and no reserve figure is given: send the reserve and the supply of a report to get their ratio.",
                              "Tokens issued on other chains are not counted."])


async def answer(ask, client):
    rule = ask.options
    text = " ".join(part for part in (ask.get("asset"), ask.question) if part)
    found = asset_of(text, rule)
    if made := susunrizab.read(ask.question):
        return from_parts(made, found[0] if found else ask.get("asset") or None)
    sheet, in_bars = bar.read(ask.question, rizab.read)
    if sheet and (in_bars or not sheet.simple):
        return from_sheet(sheet, found[0] if found else ask.get("asset") or None)
    figures = stated(ask.question)
    if (figures or found is None) and bar.unclear(ask.question):
        return reply("Cannot tell: the weight of the bars or of one token in the question is not understood, so no reserve ratio is given.", verdict="unknown", method=METHOD,
                     confidence="unplaced", fields={"attested_reserve": None, "asset": found[0] if found else ask.get("asset") or None, "block": None,
                                                     "source": "figures given in the question"},
                     limitations=["Send the whole weight of the reserve, the number of tokens, and the weight behind one token."])
    if figures:
        return from_figures(figures, found[0] if found else ask.get("asset") or None)
    if (raw := from_feed(ask.question)) is not None:
        return raw_answer(raw, found[0] if found else ask.get("asset") or None)
    if (found is None or found[1] is None) and (issued := asset_of(text, {"assets": rule["by_issuer"]})) and issued[1]:
        return await by_issuer(ask, client, *issued)
    if found is None and (asset := ask.get("asset")[:60]):
        return reply(f"No Proof of Reserve feed is listed for {asset}, so no attested reserve is given.", verdict="not_found", method=METHOD,
                     confidence="none", fields={"attested_reserve": None, "asset": asset, "block": None, "source": None},
                     limitations=[f"Assets with a feed that is read: {', '.join(rule['assets'])}. With a reserve and a supply in the question, their ratio is computed."])
    if found is None:
        return missing([f"the asset (one of {', '.join(rule['assets'])}, or its token contract)"], EXAMPLE, METHOD)
    symbol, entry = found
    if entry is None:
        return reply(f"No Proof of Reserve feed is listed for the contract {symbol}. No reserve is given.", verdict="not_found", method=METHOD,
                     confidence="single", fields={"attested_reserve": None, "asset": symbol, "block": None, "source": None},
                     limitations=[f"Listed assets: {', '.join(rule['assets'])}."])
    past = lalu.asked(ask.question, client.now())
    words, decimals_words, block, (reading, *others) = await attested(client, entry, past)
    if len(words) < 4 or not decimals_words or words[1] <= 0:
        return reply(f"The Proof of Reserve feed of {symbol} gave no reserve figure. No reserve is given.", verdict="not_found", method=METHOD,
                     confidence="single", fields={"attested_reserve": None, "asset": symbol, "block": None, "source": entry["feed"]},
                     evidence=[reading.evidence()], limitations=["A feed that answers nothing usable is not read as zero."])
    reserve = Decimal(words[1]).scaleb(-decimals_words[0])
    updated = dt.datetime.fromtimestamp(words[3], dt.UTC)
    age_h = (client.now() - updated).total_seconds() / 3600
    late = past is None and age_h > entry["heartbeat_h"]
    notes = [f"The feed was last updated {age_h:.0f} hours ago, more than its heartbeat of {entry['heartbeat_h']} hours."] if late else []
    unit = entry["unit"]
    text = f"The attested reserve of {symbol} {'was' if past else 'is'} {show(reserve)} {unit} ({show(reserve * 10**6)} micro-units), at Ethereum block {block:,}."
    supply = None
    if ABOUT_RATIO.search(ask.question) and entry.get("contract"):
        supply, counted = await on_ethereum(client, entry["contract"], block, bool(past))
        others += [counted] if counted else []
    if supply:
        text += (f" {supply:,.2f} {symbol} {'were' if past else 'are'} issued on Ethereum, so the reserve is {reserve / supply * 100:.4g} % of that supply"
                 f" ({'at least' if reserve >= supply else 'less than'} 1:1 for the tokens on this chain).")
    return reply(text, value=float(reserve * 10**6), unit=f"micro-{unit}", method=METHOD, confidence="partial" if notes else "single",
                 fields={"attested_reserve": float(reserve * 10**6), "asset": symbol, "block": str(block),
                         "source": f"Chainlink Proof of Reserve feed {entry['feed']} on Ethereum"},
                 reserve=float(reserve), reserve_unit=unit, updated_at=updated.isoformat().replace("+00:00", "Z"), attested_by=entry["kind"],
                 supply_on_ethereum=float(supply) if supply else None,
                 evidence=[reading.evidence(block=block, round_updated=updated.isoformat().replace("+00:00", "Z")), *(held.evidence() for held in others)],
                 limitations=[*notes, f"What the feed counts is set by its publisher ({entry['kind']}); the figure is the attestation, not an audit by this service.",
                              "A reserve that backs tokens on several chains is larger than the supply on Ethereum alone; supply on other chains is not counted."])
