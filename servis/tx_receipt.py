"""One transaction by its hash: confirmed or not, in which block, who sent what to whom, the fee, and whether it is the transfer the question claims."""
import asyncio
import re
from decimal import Decimal

from teras import evm, lalu, resit, resitteks
from teras.balasan import missing, reply
from teras.klien import SourceDown

VERSION = "1.1.2"
METHOD = ("eth_getTransactionByHash and eth_getTransactionReceipt on the chain named (ten can be), else on Ethereum, Polygon, Base and Arbitrum until one "
          "knows the hash. Status is the receipt's status bit; confirmations = newest block - its block + 1; fee = gasUsed x effectiveGasPrice (plus l1Fee where "
          "the receipt has one). Token movements are the ERC-20 Transfer events of the receipt, divided by each token's own decimals. When the question claims a "
          "sender, a receiver or an amount, each claim is compared with those movements. A receipt quoted in the question is read as quoted when its hash is not "
          "whole or its chain is not read here.")
WHY_DISTINCT = "Checks each claim of a payment (sender, receiver, amount, token) against the movements in the receipt, not only that the hash exists."
EXAMPLE = "What is the status of transaction 0x5c504ed432cb51138bcf09aa5e8a410dd4a1e204ef84bfed1be16dfba1b22060 on Ethereum?"
HASH = re.compile(r"(?<![0-9a-zA-Z])0x[0-9a-fA-F]{64}(?![0-9a-zA-Z])")
CLAIMED = re.compile(r"(?<![\w.,])\$?(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*([A-Za-z][A-Za-z.]{1,9}\d?)\b")
BOUND = re.compile(r"\b(?:(at least|no less than|a minimum of|minimum)|(more than|over|above)|(at most|no more than|up to)|(less than|under|below)"
                   r"|(about|around|approximately|roughly))\s*[$~]?$", re.I)
YES_NO = re.compile(r"(?:^|[.!?]\s+|,\s*)(?:please\s+)?(?:did|was|is|has|have|does|do|were|can you (?:confirm|verify)|confirm|verify|check (?:if|whether|that))\b", re.I)
FEE = re.compile(r"\b(?:fees?|costs?|(?:cost|pay|paid|spen[dt]) (?:in|on|for|as) gas)\b", re.I)
FEE_CLAIM = re.compile(rf"{FEE.pattern}[^.?!;]{{0,40}}?\d", re.I)   # "was the fee more than 1 POL": the amount is the fee
GAS = re.compile(r"\bgas\b[^.?!]{0,30}\b(?:used?|consumed?|units?|burn(?:ed|t)?)\b|\b(?:used?|consumed?|units? of)\s+gas\b|\bhow much gas\b", re.I)
DEPTH = re.compile(r"\bhow many (?:\w+ )?confirmations\b|\bnumber of confirmations\b", re.I)
WHEN = re.compile(r"\b(?:when|what (?:time|date|day)|(?:which|on what) (?:date|day))\b", re.I)


def short(address):
    return f"{address[:6]}…{address[-4:]}"


def shown(amount):
    text = f"{amount:,.18f}".rstrip("0").rstrip(".") if amount < 1 else f"{amount:,.6f}".rstrip("0").rstrip(".")
    return text


def claims_in(text, symbols, native, not_tokens):
    """{"sender", "receiver", "party", "amount", "symbol"} written in the question. An amount counts only with a symbol the chain or the receipt knows."""
    rest, found = HASH.sub(" ", text), {}
    for match in evm.ADDRESS.finditer(rest):
        before = rest[:match.start()].lower().rstrip(" :(\"'")
        if re.search(r"\b(?:from|sender|by|wallet)(?: (?:address|wallet))?$", before) and "sender" not in found:
            found["sender"] = match.group().lower()
        elif re.search(r"\b(?:to|receiver|recipient)(?: (?:address|wallet))?$", before) and "receiver" not in found:
            found["receiver"] = match.group().lower()
        elif re.match(r"\W*(?:send|sent|pay|paid|transfer)", rest[match.end():], re.I):
            found["sender"] = match.group().lower()
        else:
            found["party"] = match.group().lower()
    for match in CLAIMED.finditer(evm.ADDRESS.sub(" ", rest)):
        if match[2].lower().rstrip(".") == "wei":
            found |= {"amount": Decimal(match[1].replace(",", "")).scaleb(-18), "symbol": native}
            break
        word = match[2].rstrip(".")   # "7 FOO" is a claim about a token that did not move; "12 UTC" is no claim
        if word.upper() in symbols or (re.fullmatch(r"[A-Z]{3,6}", word) and word not in not_tokens):
            found |= {"amount": Decimal(match[1].replace(",", "")), "symbol": match[2].upper().rstrip(".")}
            if bound := BOUND.search(evm.ADDRESS.sub(" ", rest)[:match.start()].rstrip()):
                found["bound"] = ("least", "more", "most", "less", "about")[bound.lastindex - 1]
            break
    return found


def amount_fits(amount, claims):
    """Exactly the claimed amount, or on the right side of it: "at least 10 USDC", "more than", "at most", "less than", "about" (within 1 %)."""
    said = claims.get("amount", amount)
    return {"least": amount >= said, "more": amount > said, "most": amount <= said, "less": amount < said, "about": abs(amount - said) * 100 <= said}.get(
        claims.get("bound"), amount == said)


def fits(move, claims):
    return (claims.get("sender", move.sender) == move.sender and claims.get("receiver", move.receiver) == move.receiver
            and claims.get("party", move.sender) in (move.sender, move.receiver)
            and claims.get("symbol", move.symbol.upper()) == move.symbol.upper() and amount_fits(move.amount, claims))


def moved(move, name=short):
    return f"{shown(move.amount)} {move.symbol} from {name(resit.show(move.sender))} to {name(resit.show(move.receiver)) if move.receiver else 'a new contract'}"


def described(found, tx_hash):
    """What the transaction did, in one sentence without a yes or no."""
    place = f"{lalu.label(found.chain)} block {found.block:,}" if found.block else lalu.label(found.chain)
    when = f" on {found.when.day} {found.when:%B %Y at %H:%M} UTC" if found.when else ""
    if found.status == "reverted":
        return f"reverted: transaction {short(tx_hash)} failed in {place}{when}, so nothing was transferred; only the fee was paid"
    if found.created:
        did = f"it created contract {short(resit.show(found.created))}"
    elif found.moves:
        did = "it moved " + " and ".join(moved(move) for move in found.moves[:2]) + (f" and {len(found.moves) - 2} more" if len(found.moves) > 2 else "")
    else:
        did = f"{short(resit.show(found.sender))} called {short(resit.show(found.receiver))} and no coin or token moved"
    return f"confirmed: transaction {short(tx_hash)} is in {place}{when}, with {found.confirmations:,} confirmations; {did}"


def sentence(found, tx_hash, claims, match, asks):
    if found.status == "pending":
        text = f"pending: transaction {short(tx_hash)} is known on {lalu.label(found.chain)} but not in a block yet"
        return f"{'No, it is ' if asks else ''}{text}." if asks else text[0].upper() + text[1:] + "."
    done = described(found, tx_hash)
    if found.status == "reverted":
        return (f"No, it {done}" if asks or claims else done[0].upper() + done[1:]) + "."
    place = f"in {lalu.label(found.chain)} block {found.block:,}" + (f" on {found.when.day} {found.when:%B %Y}" if found.when else "")
    if claims and match:
        return f"Yes, the transfer is confirmed: {moved(match)}, {place}, with {found.confirmations:,} confirmations."
    if claims:
        held = " and ".join(moved(move, str) for move in found.moves[:2]) or "no coin or token"
        return f"No, the transfer does not match: transaction {short(tx_hash)} is confirmed {place}, but it moved {held}."
    return (f"Yes, {done}" if asks else done[0].upper() + done[1:]) + "."


def fee_agrees(fee, claims):
    """A fee is written with a few digits: "0.0477 POL" agrees when the fee rounds to it."""
    said = claims["amount"]
    return amount_fits(fee, claims) if "bound" in claims else round(fee, max(-said.as_tuple().exponent, 0)) == said


def asked_figure(found, question, claims, native):
    """(sentence, whether a claimed fee agrees or None) for a question about the fee, the gas, the confirmations or the time; ("", None) for any other."""
    if found.status == "pending":
        return "", None
    if FEE.search(question) and found.fee is not None:
        text = f"network fee was {shown(found.fee)} {native}"
        if claims.get("symbol") != native or not YES_NO.search(question) or not FEE_CLAIM.search(HASH.sub(" ", question)):
            return f"The {text}.", None
        agrees = fee_agrees(found.fee, claims)
        return f"{'Yes' if agrees else 'No'}, the {text}.", agrees
    if GAS.search(question) and found.gas is not None:
        return f"The transaction used {found.gas:,} gas.", None
    if DEPTH.search(question):
        return f"The transaction has {found.confirmations:,} confirmations.", None
    if WHEN.search(question) and found.when:
        return f"The transaction went into a block on {found.when.day} {found.when:%B %Y at %H:%M:%S} UTC.", None
    return "", None


async def search(client, chains, tx_hash, most):
    """(what was found or None, [chains that did not answer])."""
    done = await asyncio.gather(*(resit.look(client, chain, tx_hash, most) for chain in chains), return_exceptions=True)
    for item in done:
        if isinstance(item, Exception) and not isinstance(item, SourceDown):
            raise item
    down = [chain for chain, item in zip(chains, done, strict=True) if isinstance(item, SourceDown)]
    held = [item for item in done if isinstance(item, resit.Found)]
    return next((item for item in held if item.block), held[0] if held else None), down, done


def from_text(held, ask):
    """The reply for a receipt that the question quotes and that no hash leads to."""
    named = lalu.chain_in(ask.question, ask.get("chain"))
    where = f"{lalu.label(named)} " if named else ""
    said = {"confirmed": "Confirmed: the transaction is", "reverted": "It reverted: the transaction failed", None: "The transaction is"}[held["status"]]
    fee = Decimal(held["fee_wei"]).scaleb(-18) if held["fee_wei"] is not None else None
    coin = lalu.native(named) if named else "of the native coin"
    paid = f"The network fee was {shown(fee)} {coin}. " if fee is not None and FEE.search(ask.question) else ""
    return reply(f"{paid}{said} in {where}block {held['block']:,}, by the receipt quoted in the question.",
                 verdict=held["status"] or "quoted", method=METHOD, confidence="partial",
                 fields={"tx_hash": ask.get("tx_hash") or None, "status": held["status"], "from": None, "to": None, "block_number": held["block"], "value_eth": None},
                 chain=named, fee_native=float(fee) if fee is not None else None,
                 limitations=["Read from the text of the question; without a whole transaction hash on a chain read here, no node was asked."])


async def answer(ask, client):
    text = " ".join(part for part in (ask.get("chain"), ask.question) if part)
    given = HASH.search(ask.get("tx_hash")) or HASH.search(ask.question)
    held = resitteks.quoted(ask.question)
    if not given and held:
        return from_text(held, ask)
    if not given:
        return missing(["the transaction hash (0x followed by 64 hex digits)"], EXAMPLE, METHOD)
    tx_hash, named, further = given.group().lower(), evm.chains_in(text), lalu.chain_in(HASH.sub(" ", ask.question), ask.get("chain"))
    if not named and further:   # "eth", "eip155:1", or one of the further chains
        named = [further]
    other = evm.other_chain(HASH.sub(" ", text)) if not named else None
    if other or (not named and ask.get("chain")):
        if held:
            return from_text(held, ask)
        return missing([f"a chain this service reads ({lalu.labels()}; not {other or ask.get('chain')})"], EXAMPLE, METHOD)
    chains = named or list(evm.settings()["chains"])
    found, down, outcome = await search(client, chains, tx_hash, ask.options["tokens_max"])
    if not found and len(down) == len(chains):
        raise next(item for item in outcome if isinstance(item, SourceDown))
    empty = dict.fromkeys(("from", "to", "block_number", "value_eth"))
    where = ", ".join(lalu.label(chain) for chain in chains if chain not in down)
    unread = [f"Not read: {', '.join(lalu.label(chain) for chain in down)}."] if down else []
    asks = bool(YES_NO.search(ask.question))
    if not found:
        lead = "No, transaction" if asks else "Not found: transaction"
        return reply(f"{lead} {short(tx_hash)} does not exist on {where}.", verdict="not_found", method=METHOD, confidence="partial" if down else "single",
                     fields=empty | {"tx_hash": tx_hash, "status": "not_found"}, chains_searched=[c for c in chains if c not in down],
                     limitations=[*unread, "A hash can belong to a chain that is not read here, or to a transaction that was dropped before a block took it."])
    native = evm.entry(found.chain)["native"]
    symbols = {move.symbol.upper() for move in found.moves} | set(evm.listed(found.chain)) | {native}
    claims = claims_in(ask.question, symbols, native, ask.options["not_tokens"])
    figure, agrees = asked_figure(found, ask.question, claims, native)
    if agrees is not None:   # the amount in the question is the fee, not a transfer
        claims = {}
    match = next((move for move in found.moves if fits(move, claims)), None) if claims else None
    notes = [f"Contracts in this transaction not read as tokens: {found.more_tokens}."] if found.more_tokens else []
    notes += [] if found.status_known else ["Receipts from before October 2017 carry no status bit: confirmed means that a block holds it."]
    told = sentence(found, tx_hash, claims, match, asks and not figure)
    told = f"{told} {figure}" if figure and claims and asks else f"{figure} {told}" if figure else told   # a claimed transfer is judged first
    return reply(told, verdict=found.status, method=METHOD, confidence="partial" if unread and not named else "single",
                 fields={"tx_hash": tx_hash, "status": found.status, "from": resit.show(found.sender), "to": resit.show(found.receiver) if found.receiver else None,
                         "block_number": found.block, "value_eth": float(found.value)},
                 chain=found.chain, matches_claim=(match is not None) if claims and found.status == "confirmed" else agrees, confirmations=found.confirmations,
                 time=found.when, fee_native=float(found.fee) if found.fee is not None else None, fee_symbol=native,
                 transfers=[{"token": move.symbol, "amount": float(move.amount), "from": resit.show(move.sender), "to": resit.show(move.receiver) if move.receiver else None,
                             "contract": move.contract} for move in found.moves[:20]],
                 evidence=[found.evidence],
                 limitations=[*unread, *notes, "Coins that a contract passed on inside the transaction (internal transfers) leave no event and are not listed."])
