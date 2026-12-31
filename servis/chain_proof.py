"""Cross-chain check: one address proven on several chains, or one transfer followed from its source chain to its destination."""
import asyncio
import json
import re
from dataclasses import replace
from decimal import Decimal

from teras import akaunrantai, bukti, evm, jambatan, lalu, sahkepala, silang
from teras.akaunrantai import account_text, amount, listed, title
from teras.balasan import missing, reply
from teras.klien import SourceDown
from teras.soalan import number
from teras.tetapan import limits

VERSION = "1.2.3"
METHOD = ("For an address: each chain's RPC gives a Merkle-Patricia proof of the account; the proof is checked against the state root of a block whose hash is "
          "recomputed from its header, and the proven code hashes are compared. For a transaction: its receipt is read on the chains named, and the token that left the "
          "sender is looked for on the destination chain, same token, same address, amount less a small fee. For a header or proof written in the question: "
          "the hashes are recomputed without any network access.")
WHY_DISTINCT = "Checks the state proof and the block hash itself, so the RPC that supplies them does not have to be trusted."
EXAMPLE = "Is contract 0x000000000022D473030F116dDEE9F6B43aC78BA3 the same on Ethereum and Base?"
FIGURE = r"(?<![\d.,])\d[\d,]{0,30}(?:\.\d{1,20})?(?!\d)"
LEFT, CAME = (
    re.compile(rf"\b(?:{words})\s{{1,3}}(?P<a>{FIGURE})(?:\s{{1,3}}(?-i:(?P<token>[A-Z][A-Za-z]{{1,9}})))?"
               rf"|(?P<b>{FIGURE})(?:\s{{1,3}}[A-Za-z]{{2,10}})?\s{{1,3}}(?:(?:is|are|was|were)\s{{1,3}})?(?:{words})\b", re.I)
    for words in ("locked|burned|burnt|deposited", "minted|released|received|credited")
)
KIND = re.compile(r"\W*(?:is|are)\b[^?]{0,90}\b(?:a|an) (?:smart |deployed )?contracts?\b(?!.*\b(?:same|equal|identical|consistent)\b)", re.I | re.S)  # what the address is
OTHER_HASH = re.compile(r"\b(?:root|message|block hash|proof|leaf)\b", re.I)  # words for a 64-digit value that is no transaction
EMBEDDED = re.compile(r"\{.*\}", re.S)
RAW_HEADER = re.compile(r"\b(?:0x)?f9[0-9a-f]{900,3000}\b", re.I)  # a block header as RLP: 508 bytes and more, so a list with a two-byte length


SUPPLIED = {"method": METHOD, "confidence": "computed", "limitations": ["Only what the question supplies was checked; whether the block is part of a chain was not."]}


def embedded(text):
    match = EMBEDDED.search(text)
    try:
        found = json.loads(match.group()) if match else None
    except (ValueError, RecursionError):
        return None
    return found if isinstance(found, dict) else None


def given_data(data, text):
    """A header or an account proof written in the question. None when the JSON is neither."""
    common = SUPPLIED
    root, proof, address = data.get("stateRoot") or data.get("root"), data.get("accountProof"), str(data.get("address", ""))
    if isinstance(proof, list) and isinstance(root, str) and evm.ADDRESS.fullmatch(address):
        fields = {"address": address, "chains": [], "status": "proof invalid", "consistent": False}
        try:
            held = bukti.account(root, address, proof)
        except (bukti.BadProof, ValueError, TypeError, AttributeError) as reason:
            why = str(reason) if isinstance(reason, bukti.BadProof) else "a node is not hex"
            return reply(f"No. The account proof does not hold against state root {root}: {why}.", verdict="inconsistent", summary=f"Proof invalid: {why}.",
                         fields=fields, **common)
        state = f"nonce {held['nonce']}, balance {amount(held['balance'], 18)}, code hash {held['code_hash']}" if held else "no account at this address"
        return reply(f"Yes. The account proof for {address} holds against state root {root}: {state}.", verdict="consistent", account=held,
                     fields=fields | {"status": "proof valid", "consistent": True, "summary": f"Proof valid: {state}."}, **common)
    claimed = data.get("hash") if isinstance(data.get("hash"), str) else next(iter(silang.HASH.findall(EMBEDDED.sub(" ", text))), None)
    return header_reply(bukti.header_hash(data), claimed, common)


def given_header(text):
    """The reply about a block header written in the question as RLP bytes, or None when there is none."""
    found = RAW_HEADER.search(text)
    if not found or len(found.group()) % 2:
        return None
    held = bukti.raw(found.group().lower())
    try:
        fields = bukti.decode(held)
    except bukti.BadProof:
        return None
    if len(fields) < len(bukti.HEADER) or not all(isinstance(field, bytes) for field in fields):
        return None
    claimed = next(iter(silang.HASH.findall(RAW_HEADER.sub(" ", text))), None)
    return header_reply("0x" + bukti.keccak(held).hex(), claimed, SUPPLIED, f" It is the header of block {int.from_bytes(fields[8], 'big'):,}, by its own number field.")


def header_reply(computed, claimed, common, more=""):
    """What a header hashes to, against the hash claimed for it. None when it has no hash."""
    if computed is None:
        return None
    if claimed is None:
        return reply(f"The header hashes to {computed}. No claimed block hash was given to compare it with.{more}", verdict="computed", block_hash=computed,
                     fields={"address": computed, "chains": [], "status": "hash computed", "consistent": None, "summary": f"The header hashes to {computed}."}, **common)
    same = claimed.lower() == computed
    head = (f"Yes. The header hashes to {computed}, the block hash claimed." if same else f"No. The header hashes to {computed}, not to the claimed {claimed}.")
    return reply(head + more, verdict="consistent" if same else "inconsistent", block_hash=computed,
                 fields={"address": claimed, "chains": [], "status": "hash matches" if same else "hash differs", "consistent": same, "summary": head}, **common)


async def address_check(ask, client, address, chains):
    done = await asyncio.gather(*(silang.account(client, chain, address, ask.options["proof_blocks"], ask.options["proof_tries"]) for chain in chains), return_exceptions=True)
    down = []
    for chain, item in zip(chains, done, strict=True):
        if isinstance(item, SourceDown | bukti.BadProof):
            down.append(f"{title(chain)}: {item}")
        elif isinstance(item, BaseException):
            raise item
    held = [item for item in done if isinstance(item, silang.Account)]
    if not held:
        raise SourceDown("; ".join(down))
    try:
        read = await silang.codes_of(client, held, address)
    except SourceDown as reason:
        read = {}
        down.append(str(reason))
    codes = {item.code_hash for item in held}
    delegated = {item.chain: target for item in held if (target := silang.delegate(read.get(item.code_hash, b"")))}
    with_code = [item.chain for item in held if item.code_hash]
    complete = not down and len(held) > 1
    same, places = len(codes) == 1 if complete else None, None
    if same is False and None not in codes and not delegated:
        places = silang.value_gaps(list(read.values()), ask.options["value_bytes"])
        same = places is not None and places <= ask.options["value_places_max"]
    if not complete:
        status, head = "incomplete", f"Only partly answered: {listed([i.chain for i in held])} was read, not every chain. {'; '.join(down)}."
    elif delegated:
        status, head = account_text(address, held, delegated, same)
    elif same and places:
        status = "same contract code apart from embedded values"
        head = (f"Yes. {address} holds the same contract on {listed(chains)}: the code has the same length and differs only in {places} "
                f"place{'s' if places > 1 else ''} of at most {ask.options['value_bytes']} bytes, values written in at deployment such as the chain id.")
    elif same and with_code:
        status, head = "same contract code", f"Yes. {address} holds the same contract code on {listed(chains)} (code hash {codes.pop()})."
    elif same:
        status, head = "no contract code", f"Yes, consistent: {address} has no contract code on {listed(chains)}; it is a plain account on each of them."
    elif None in codes:
        bare = [item.chain for item in held if not item.code_hash]
        status, head = "deployed on some chains only", f"No. {address} is a contract on {listed(with_code)} but has no code on {listed(bare)}."
    else:
        status, head = "different contract code", f"No. {address} is a contract on {listed(chains)}, but the code is not the same."
    if complete and KIND.match(ask.question) and len(with_code) == len(delegated):   # "is it a contract?" is not "is it the same?"
        head = "No: " + head.removeprefix("Yes, consistent: ").removeprefix("No, the state is not the same. ")
    if complete and (told := akaunrantai.state_text(address, held, ask.question)):
        status, same, head = told
    details = " ".join(f"{title(i.chain)} block {i.block:,}: nonce {i.nonce}, balance {amount(i.balance, 18)} {evm.settings()['chains'][i.chain]['native']}." for i in held)
    return reply(f"{head} {details} Each account was checked with a Merkle proof against the block's state root.",
                 verdict="incomplete" if same is None else "consistent" if same else "inconsistent", method=METHOD, confidence="agreed" if complete else "partial",
                 fields={"address": address, "chains": chains, "status": status, "consistent": same, "summary": head}, evidence=[i.evidence for i in held],
                 accounts=[{"chain": i.chain, "block": i.block, "block_hash": i.block_hash, "nonce": i.nonce, "balance": Decimal(i.balance).scaleb(-18),
                            "code_hash": i.code_hash} for i in held],
                 limitations=["Equal code does not mean equal storage: owners, settings and balances inside the contract can differ.",
                              "A proxy contract can have equal code here and point to different implementations."])


async def receipts(client, hashes, chains):
    """Every receipt found, and the chains that did not answer."""
    pairs = [(chain, tx_hash) for tx_hash in hashes for chain in chains]
    done = await asyncio.gather(*(silang.receipt(client, chain, tx_hash) for chain, tx_hash in pairs), return_exceptions=True)
    for item in done:
        if isinstance(item, BaseException) and not isinstance(item, SourceDown):
            raise item
    down = list(dict.fromkeys(chain for (chain, _), item in zip(pairs, done, strict=True) if isinstance(item, SourceDown)))
    return [item for item in done if isinstance(item, silang.Receipt)], down


def words(match, chain):
    symbol, sent, got = match[:3]
    decimals = evm.settings()["cross_chain_decimals"].get(symbol)
    if decimals is None:
        return symbol
    return f"{amount(sent, decimals)} {symbol} sent, {amount(got, decimals)} {symbol} received on {title(chain)}"


async def transfer_check(ask, client, hashes, chains):
    found, down = await receipts(client, hashes, chains)
    fields = {"address": hashes[0], "chains": chains}
    limits = ["The two sides are matched by token, address and amount, not by the bridge's own message, so an unrelated equal transfer would look the same.",
              "Only tokens in this service's list are followed; native coins and other recipients are not."]

    def say(head, status, consistent, confidence="partial", **more):
        seen = [item.evidence for item in found]
        return reply(head, verdict={True: "consistent", False: "inconsistent", None: "inconclusive"}[consistent], method=METHOD, confidence=confidence,
                     fields=fields | {"status": status, "consistent": consistent, "summary": head}, limitations=more.pop("limits", limits),
                     evidence=seen + more.pop("evidence", []), **more)

    if not found:
        if down:
            raise SourceDown(f"{listed(down)} did not answer")
        if OTHER_HASH.search(ask.question):
            return say(f"Inconclusive. {hashes[0]} is not a transaction on {listed(chains)}. The question calls it a root, message or proof; this service reads "
                       "transactions and accounts, so send the hash of the transaction that carried it.", "not a transaction", None)
        return say(f"No. Transaction {hashes[0]} does not exist on {listed(chains)}, so no transfer can be confirmed.", "not found", False, "agreed")
    first = min(found, key=lambda r: r.time)
    seen = " ".join(f"{r.tx_hash} {'succeeded' if r.ok else 'failed'} on {title(r.chain)} in block {r.block:,}." for r in found)
    if not all(r.ok for r in found):
        bad = next(r for r in found if not r.ok)
        return say(f"No. Transaction {bad.tx_hash} failed on {title(bad.chain)} (block {bad.block:,}), so the transfer did not complete.", "failed", False, "single")
    if len(hashes) > 1:
        if wrong := jambatan.swapped(ask.question, hashes, {r.tx_hash: r.chain for r in found}):
            return say(f"{wrong} {seen}", "chains swapped", False, "single")
        absent = [h for h in hashes if h not in {r.tx_hash for r in found}]
        if absent:
            return say(f"No. {absent[0]} was not found on {listed(chains)}. {seen}", "one side not found", None if down else False)
        second = next(r for r in found if r.tx_hash != first.tx_hash)   # both can stand in blocks of the same second
        if first.chain == second.chain:
            return say(f"No. Both transactions are on {title(first.chain)}, so they do not show a transfer between chains. {seen}", "same chain", False, "single")
        for one, other in ((first, second), (second, first))[:2 if first.time == second.time else 1]:   # equal times do not tell which side came first
            if match := silang.same_transfer(one, other, ask.options["fee_max_pct"]):
                return say(f"Yes. The transfer completed: {words(match, other.chain)}, {other.time - one.time} s later. {seen}", "completed", True, "single")
        for one, other in ((first, second), (second, first)):
            if bridged := await jambatan.follow(client, one, [other.chain], jambatan.taker(ask.question, one.sender), ask.options, other.tx_hash):
                return say(f"{bridged.pop('head')} {seen}", **bridged)
        return say(f"Both transactions succeeded, but they could not be matched as one transfer. {seen}", "both succeeded, not matched", None)
    others = [chain for chain in chains if chain != first.chain and chain not in down]
    taker, notes = jambatan.taker(ask.question, first.sender), []
    if others and (bridged := await jambatan.follow(client, first, others, taker, ask.options)):
        return say(f"{bridged.pop('head')} {seen}", **bridged)
    if taker:   # what came in at the address named, whoever sent the transaction
        moves = [move for move in first.moves if move[1] == first.sender] or first.moves[:ask.options["moves_max"]]
        first = replace(first, sender=taker, moves=tuple((token, taker, to, raw) for token, _, to, raw in moves))
    for chain in others:
        try:
            match, evidence, note = await silang.arrival(client, chain, first, ask.options)
        except SourceDown as reason:
            match, evidence, note = None, None, str(reason)
        if match:
            head = f"Yes. The transfer completed: {words(match, chain)} in transaction {match[3]} (block {match[4]:,}). {seen}"
            return say(head, "completed", True, "single" if match[1] == match[2] else "partial", evidence=[evidence], destination_tx=match[3])
        notes.append(note)
    return say(f"The source side succeeded; completion on the destination chain is not confirmed: {'; '.join(notes) or 'no second chain could be read'}. {seen}",
               "source succeeded, destination not confirmed", None)


def told_transfer(text):
    """An answer from the two amounts the question itself gives ("locked 500 USDC on Ethereum, minted 550 on Polygon"), or None."""
    sides = []
    for form in (LEFT, CAME):
        found = [(number((m["a"] or m["b"]).rstrip(",")), m["token"]) for m in form.finditer(text)]
        if len(found) != 1:
            return None
        sides.append(found[0])
    (out, token), (came, _) = sides
    chains = silang.chains_in(text)
    if len(chains) < 2:
        return None
    even, unit = out == came, f" {token}" if token else ""
    head = (f"{'Yes, consistent' if even else 'No, not consistent'}: {out:,f}{unit} left {title(chains[0])} and {came:,f}{unit} arrived on {title(chains[1])}"
            + ("." if even else f", {abs(came - out):,f}{unit} {'more' if came > out else 'less'} than was locked."))
    return reply(head, verdict="consistent" if even else "inconsistent", method=METHOD, confidence="partial",
                 fields={"address": None, "chains": chains, "status": "amounts equal" if even else "amounts differ", "consistent": even, "summary": head},
                 limitations=["Only the two amounts in the question were compared; no transaction or contract was given to read on either chain.",
                              "A bridge fee can explain a smaller amount on arrival."])


async def answer(ask, client):
    text = " ".join(part for part in (ask.get("reference"), ask.get("chains"), ask.question) if part)
    data = embedded(text)
    if data and (body := given_data(data, text)):
        return body
    if body := given_header(text):
        return body
    hashes = list(dict.fromkeys(h.lower() for h in silang.HASH.findall(text)))[:ask.options["max_hashes"]]
    address = evm.ADDRESS.search(text)
    if not hashes and not address and (body := told_transfer(text)):
        return body
    if not hashes and not address and (told := sahkepala.read(ask.question)):
        return reply(told.text, verdict="final" if told.safe else "not_final", method=METHOD, confidence="computed", confirmations=told.depth,
                     fields={"address": None, "chains": ["bitcoin"], "status": "described", "consistent": None, "summary": told.text},
                     limitations=["Judged from the description; no header was checked. Six confirmations are the usual rule for Bitcoin, not a guarantee."])
    if not hashes and not address:
        return missing(["the reference (a 0x address or a transaction hash)"], EXAMPLE, METHOD)
    chains = silang.chains_in(ask.get("chains") or text)
    unread = silang.others_in(ask.get("chains") or text, ask.options["other_chains"])
    if unread:
        return missing([f"chains this service reads ({evm.chains()}); {listed(unread)} {'is' if len(unread) == 1 else 'are'} not"], EXAMPLE, METHOD)
    if len(chains) < 2:
        return missing([f"two chains to compare ({evm.chains()})"], EXAMPLE, METHOD)
    if hashes:
        return await transfer_check(ask, client, hashes, chains)
    body = await address_check(ask, client, address.group(), chains)
    if lalu.asked(ask.question, client.now()):   # public nodes prove recent blocks only
        body |= {"answer": f"Only the present state can be proven here, not the past one asked for. {body['answer']}",
                 "confidence": min(body["confidence"], limits()["confidence"]["partial"]), "confidence_rule": "partial"}
    return body
