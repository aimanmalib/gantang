"""Total supply of an ERC-20 token, read from the contract at a numbered block."""
import asyncio
import re
from dataclasses import replace
from decimal import Decimal

from teras import arkib, bakaran, batas, evm, lalu, lambang, mentah
from teras.balasan import missing, reply

VERSION = "1.3.0"
METHOD = ("total_supply = totalSupply() / 10^decimals(), both read from the token contract at one numbered block through a public RPC. Balances held at "
          "the burn addresses are read at the same block and reported beside it; they are not taken off. A past block or day that the question names is read at "
          "that block (the last one before 00:00 UTC of the day, or before the time given) from an archive node. A raw totalSupply() that the question gives with "
          "its decimals is converted, and no chain is read.")
WHY_DISTINCT = "Reads totalSupply() and decimals() from the contract itself at a block number it names, so anyone can repeat the call and get the same figure."
EXAMPLE = "What is the total supply of USDC on Ethereum?"
SYMBOL = r"\$?([A-Za-z][A-Za-z0-9]{1,9})"
NAMED = [re.compile(form, re.I) for form in (   # the places in a question about a supply where the token stands
    rf"\bsupply\s+(?:of|for)\s+(?:the\s+)?{SYMBOL}\b",
    rf"(?<![\w$]){SYMBOL}(?:['’]s)?\s+(?:tokens?\s+|coins?\s+)?(?:(?:current|total|circulating|max(?:imum)?)\s+){{0,2}}supply\b",
    rf"\bhow\s+(?:many|much)\s+{SYMBOL}\s+(?:tokens?\s+|coins?\s+)?(?:exist|are|is|were|was|have|has|did)\b")]
YES_NO = re.compile(r"(?:^|[.!?:,]\s+)(?:is|are|was|were|does|do|did|has|have)\b", re.I)
CLAIM = re.compile(r"(?<![\w.,])(\d+(?:,\d{3})*(?:\.\d+)?)\s?(million|billion|trillion|mn|bn)\b|(?<!block )(?<!number )(?<![\w.,])(\d{1,3}(?:,\d{3}){2,})\b", re.I)
BURNED = re.compile(r"\bburn(?:ed|t)?\b|\bdead\b|\b0x(?:0+|\.+|…)dEaD\b|\b(?:zero|null) address\b", re.I)
WHY_MOVES = re.compile(r"\b(?:why|how)\b[^?]{0,120}\b(?:balances?|holdings?)\b"
                       r"[^?]{0,80}\b(?:grows?|growing|rises?|rising|increas\w+|chang\w+|goes up|shrinks?|falls?)\b", re.I)
HOW_MANY = re.compile(r"\bhow (?:many|much)\b", re.I)
CIRCULATING = re.compile(r"\bcirculating\b|\bin circulation\b", re.I)


def named_in(question, listed=None):
    """The listed symbol that stands where a question about a supply names its token ("the total supply of crvUSD"), or "". Without a list: whatever is written
    there with two capitals."""
    return next((m[1] if listed is None else m[1].upper() for form in NAMED for m in form.finditer(question)
                 if (sum(map(str.isupper, m[1])) > 1 if listed is None else m[1].upper() in listed)), "")


def agreed(question, supply):
    """"Yes" or "No" for a question whether the supply is above, below or equal to a figure it gives, else ""."""
    if not YES_NO.search(question):
        return ""
    if limit := batas.limit(question):
        return "" if re.match(r"\s*(?:%|percent)", question[limit.end:]) else "Yes" if limit.holds(supply) else "No"
    if not (claim := CLAIM.search(question)):
        return ""
    said, scale = Decimal((claim[1] or claim[3]).replace(",", "")), batas.SCALE.get((claim[2] or "").lower(), 1)
    return "Yes" if round(supply / scale, max(-said.as_tuple().exponent, 0)) == said else "No"


RAW_ASKED = re.compile(r"\b(?:raw|unscaled|base units?|smallest units?|not (?:re)?scaled?)\b|\bnot (?:re)?scale\b", re.I)


def lead_of(question, symbol, moment, burned, burns, past):
    """The first sentence for a question about something else than the supply: what sits at the burn addresses, or why balances move without a transfer; "" otherwise."""
    if BURNED.search(question) and HOW_MANY.search(question):
        dead = "dead" in question.lower() and not re.search(r"\b(?:zero|null) address\b", question, re.I)
        amount, where = (burns[-1], "the burn address 0x000000000000000000000000000000000000dEaD") if dead else (burned, "the burn addresses (zero and 0x...dEaD)")
        return (f"{show(amount)} {symbol} {'sat' if past else 'sit'} at {where} {moment}. totalSupply() {'included' if past else 'includes'} them: "
                "tokens sent there still count until the contract itself burns them.")
    if WHY_MOVES.search(question) and (why := evm.settings()["rebasing"].get(symbol.upper())):
        return f"{why}."
    return ""


def show(value):
    text = f"{value:,.6f}".rstrip("0").rstrip(".")
    return text or "0"


def converted(ask, raw, places):
    """The reply for a raw supply that the question gives with its decimals."""
    supply, symbol = mentah.fraction(raw, places), lambang.tidy(ask.get("token"))[:20]
    of = f" of {symbol}" if re.fullmatch(r"[A-Za-z][A-Za-z0-9.]{1,11}", symbol) else ""
    return reply(f"The supply{of} is {show(supply)} tokens: the raw figure {raw:,} divided by 10^{places}.", method=METHOD, confidence="computed", value=supply,
                 unit=f"{symbol if of else 'tokens'} (whole tokens)", fields={"total_supply": supply}, decimals=places, raw_total_supply=str(raw),
                 limitations=["Converted from the raw figure in the question; no contract was read, so the supply now can be another one."])


async def answer(ask, client):
    text = " ".join(part for part in (ask.get("token"), ask.question) if part)
    if given := mentah.supply(ask.question):
        return converted(ask, *given)
    if burn := bakaran.read(ask.question):
        return reply(burn.text, method=METHOD, confidence="computed", value=burn.supply, unit="tokens", fields={"total_supply": burn.supply}, at_burn_addresses=burn.dead,
                     limitations=["Worked out from the figures in the question; no contract was read.", "Tokens the project itself holds may not circulate either."])
    if not text.strip():
        return missing(["the token (symbol or contract address, and its chain)"], EXAMPLE, METHOD)
    text = bakaran.without_dead(text)
    goal = evm.target(text)
    if goal.other_chain:
        return missing([f"a chain this service reads ({evm.chains()}); {goal.other_chain} is not one of them"], EXAMPLE, METHOD)
    if goal.address is None:   # a token of the longer list: the parameter by symbol or name, a question only next to a word about tokens
        more = lalu.tokens(goal.chain)
        symbol = name if (name := lambang.tidy(ask.get("token"))) in more else lambang.written(ask.question, goal.chain) or named_in(ask.question, more)
        goal = replace(goal, address=more[symbol], symbol=symbol) if symbol else goal
    chain_entry = evm.settings()["chains"][goal.chain]
    if goal.address is None:
        if goal.symbol and goal.symbol.upper() == chain_entry["native"] and not evm.listed(goal.chain).get(goal.symbol.upper()):
            return missing([f"a token contract ({goal.symbol} is the native coin of {goal.chain}; it has no totalSupply() to read)"], EXAMPLE, METHOD)
        goal = replace(goal, symbol=goal.symbol or named_in(ask.question) or None)
        named = f"{goal.symbol} is not in the token list for {goal.chain}" if goal.symbol else "no token is named"
        return missing([f"the token contract address ({named}; send the 0x address and the chain)"], EXAMPLE, METHOD)
    past = lalu.asked(ask.question, client.now())
    try:
        client, block, _ = await arkib.at(client, goal.chain, past, feeds=False) if past else (client, *await evm.head(client, goal.chain))
    except arkib.NotYet as reason:
        return missing([str(reason)], EXAMPLE, METHOD)
    found, reading = await evm.token(client, goal.chain, goal.address, block)
    if found is None:
        return reply(f"{goal.address} on {goal.chain} does not answer totalSupply() and decimals() at block {block:,}, so it is not an ERC-20 token there. "
                     "No supply is given.", verdict="not_a_token", method=METHOD, confidence="single", chain=goal.chain, address=goal.address, block=block,
                     evidence=[reading.evidence(block=block)], limitations=["Only ERC-20 contracts are read."])
    burns = await asyncio.gather(*(evm.balance(client, goal.chain, goal.address, holder, block) for holder in evm.settings()["burn"]))
    burned = Decimal(sum(burns)).scaleb(-found.decimals)
    symbol = found.symbol or goal.symbol or "the token"
    head = (f"The total supply of {symbol} on {goal.chain.capitalize()} {'was' if past else 'is'} {show(found.supply)} tokens {lalu.written(past, block)}, "
            f"read from contract {found.address}.")
    if lead := agreed(ask.question, found.supply):
        head = f"{lead}, t{head[1:]}"
    if CIRCULATING.search(ask.question):   # what is in circulation depends on whose holdings are left out
        head = f"The circulating supply is not read here, only the total: {head.removeprefix(f'{lead}, ')[0].lower()}{head.removeprefix(f'{lead}, ')[1:]}"
    scaled = [Decimal(amount).scaleb(-found.decimals) for amount in burns]
    if first := lead_of(ask.question, symbol, lalu.written(past, block), burned, scaled, past):
        head = f"{first} {head}"
    if goal.symbol and found.symbol and found.symbol.upper().removesuffix("0") != goal.symbol.upper().removesuffix("0").removesuffix(".E"):
        head += f" The contract calls itself {found.symbol}."
    if RAW_ASKED.search(ask.question):
        head = (f"The raw totalSupply() of {symbol} on {goal.chain.capitalize()} {'was' if past else 'is'} {found.raw_supply} {lalu.written(past, block)} "
                f"({found.decimals} decimals, so {show(found.supply)} whole tokens), read from contract {found.address}.")
    limitations = [*(past.note() if past else []),
                   *([] if goal.chain_named else [f"No chain was named, so {goal.chain.capitalize()} was read."]),
                   *([f"Of the supply, {show(burned)} {'sat' if past else 'sit'} at burn addresses and cannot move; totalSupply() still counts them."] if burned else []),
                   "totalSupply() is what the contract reports; for bridged tokens it counts only the copies on this chain.",
                   "Minting and burning change the figure from block to block."]
    return reply(head, method=METHOD, confidence="partial" if (past and past.vague) or CIRCULATING.search(ask.question) else "single", value=found.supply,
                 unit=f"{symbol} (whole tokens)", fields={"total_supply": found.supply},
                 token=symbol, chain=goal.chain, address=found.address, decimals=found.decimals, raw_total_supply=str(found.raw_supply), block=block,
                 at_burn_addresses=burned, evidence=[reading.evidence(block=block, call="totalSupply(), decimals(), symbol()")], limitations=limitations)
