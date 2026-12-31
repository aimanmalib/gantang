"""Risk of one transaction: named signals with fixed weights, read from the receipt on chain or from the details written in the question."""

import asyncio
import re

from teras import dompetsaring, evm, kelulusanusdt, resit, sekatan, tandatx
from teras.balasan import missing, reply
from teras.klien import SourceDown
from teras.silang import checksum
from teras.tandatx import short

VERSION = "1.1.2"
METHOD = (
    "With a hash: the transaction, its receipt and the code of its receiver are read on the chain that holds it, and tested for an address on the OFAC sanctions list, "
    "unlimited token approvals, approvals for a whole NFT collection, zero-value token transfers in the name of somebody else (address poisoning), a receiver contract "
    "without published source, a failed call and a large value. With details in words: red flags from a fixed list. Each signal has a fixed weight; risk_score = 1 - "
    "product of (1 - weight), and LOW, MEDIUM, HIGH and CRITICAL are fixed bands of it."
)
WHY_DISTINCT = "Names every signal with the weight it carries, so the score can be worked out by hand, and reads approvals and poisoned transfers from the receipt itself."
EXAMPLE = "What is the risk of transaction 0x5c504ed432cb51138bcf09aa5e8a410dd4a1e204ef84bfed1be16dfba1b22060 on Ethereum?"
HASH = re.compile(r"(?<![0-9a-zA-Z])0x[0-9a-fA-F]{64}(?![0-9a-zA-Z])")
HEXISH = re.compile(r"(?<![0-9a-zA-Z])0x[0-9a-fA-F]+")
TRANSFER, APPROVAL, FOR_ALL = tandatx.TRANSFER, tandatx.APPROVAL, tandatx.FOR_ALL
AMOUNT = re.compile(
    r"(?:(?:US)?[$€£]|\b(?:USD|EUR|GBP)\s?)\s?(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s?(k|m|thousand|million)?\b"
    r"|(?<![\w.,])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s?(k|m|thousand|million)?\s?(?:USD|EUR|GBP|USDC|USDT|dollars|euros|pounds)\b",
    re.I,
)
COINS = re.compile(r"(?<![\w.,])\d[\d,]*(?:\.\d+)?\s?(?:eth|ether|btc|bitcoins?|sol|pol|bnb|xrp|ltc|doge|ada|trx|dai|matic)\b", re.I)
SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6}
ASKS = re.compile(r"\W*(?:is|are|was|could|would|does|do|should|can|what|how|which|risk)\b(?!.*\b(?:if|when|for an?|of an?)\b)", re.I)
HANDED = r"\s+(\d+(?:,\d{3})*(?:\.\d+)?)\s?([A-Za-z]{2,10})\b"
OUT = re.compile(rf"\b(?:send|sends|sent|sending|pay|paid|paying|deposit|deposited|transfer|transferred){HANDED}", re.I)
BACK = re.compile(rf"\b(?:returns?|(?:send|pay|give|get|receive)s? back|sends? me|pays? me){HANDED}", re.I)
PAID_BACK = re.compile(r"\b(?:promis\w+|returns?|returned|doubled?|back|refund\w*)\b[^.;]{0,50}$", re.I)  # "within an hour" then says when money comes back
DENIED = re.compile(r"\b(?:no|not|never|nobody|without|none|isn't|wasn't|nothing)\s+(?:\w+\s+){0,2}$", re.I)


def grade(signals, bands):
    """(score, level) of the signals [(name, weight, detail)]."""
    left = 1.0
    for _, weight, _ in signals:
        left *= 1 - weight
    score = round(1 - left, 2)
    return score, next(label for label, upper in bands if score < upper)


async def find(client, chains, tx_hash):
    """(chain, transaction, receipt, evidence) or (None, chains that did not answer). A null counts only when every node of the chain gives it."""

    async def one(chain):
        sent, source, reading = await resit.find(client, chain, tx_hash)
        if not sent:
            return None
        receipt, _ = await client.rpc(source, "eth_getTransactionReceipt", [tx_hash])
        if not receipt and sent.get("blockNumber"):
            receipt, _ = await client.rpc(source, "eth_getTransactionReceipt", [tx_hash], mark=2)
        return chain, sent, receipt, reading.evidence()

    done = await asyncio.gather(*(one(chain) for chain in chains), return_exceptions=True)
    for item in done:
        if isinstance(item, Exception) and not isinstance(item, SourceDown):
            raise item
    held = next((item for item in done if isinstance(item, tuple)), None)
    return held, [chain for chain, item in zip(chains, done, strict=True) if isinstance(item, SourceDown)]


async def sanctioned(client, currencies):
    """({address in lower case}, [evidence]) of the EVM addresses in the published copy of the OFAC list, one file per currency."""
    readings = await asyncio.gather(*(client.fetch("ofac-addresses", path=f"/sanctioned_addresses_{code}.txt") for code in currencies))
    held = {line.strip().lower() for reading in readings for line in reading.body.decode("ascii", "replace").splitlines()}
    return {line for line in held if evm.ADDRESS.fullmatch(line)}, [readings[0].evidence()]


def from_logs(logs, sender):
    """What the receipt's events show: [(signal, detail)], and every address in a transfer or approval."""
    found, parties = [], set()
    for log in logs:
        topics = [topic.lower() for topic in log["topics"]]
        if len(topics) < 3 or topics[0] not in (TRANSFER, APPROVAL, FOR_ALL):
            continue
        first, second = f"0x{topics[1][-40:]}", f"0x{topics[2][-40:]}"
        parties |= {first, second}
        value = int(log["data"], 16) if len(log["data"]) > 2 else 0
        token = short(checksum(log["address"][2:]))
        if topics[0] == APPROVAL and len(topics) == 3 and value >= 2**255:
            found.append(("unlimited_approval", f"unlimited approval of token {token} to {short(checksum(second[2:]))}"))
        elif topics[0] == FOR_ALL and value:
            found.append(("approval_for_all", f"control over every NFT of {token} given to {short(checksum(second[2:]))}"))
        elif topics[0] == TRANSFER and len(topics) == 3 and value == 0 and first != sender and int(first, 16):
            found.append(("poisoning", f"a zero-value transfer of token {token} in the name of {short(checksum(first[2:]))}, who did not send it"))
    kept = {}
    for name, detail in found:
        kept.setdefault(name, detail)  # one signal of a kind counts once, however many events repeat it
    return list(kept.items()), parties


async def bare(client, source, grants, most):
    """The spenders of open approvals that are ordinary wallets: no code, or only the pointer of a delegated account (EIP-7702)."""
    spenders = list(dict.fromkeys(spender for _, _, spender in grants))[:most]
    codes = await asyncio.gather(*(client.rpc(source, "eth_getCode", [spender, "latest"]) for spender in spenders))
    return {spender for spender, (code, _) in zip(spenders, codes, strict=True) if code is not None and (len(code) <= 2 or code.startswith("0xef0100"))}


async def on_chain(ask, client, tx_hash):
    rule, text = ask.options, " ".join((ask.get("transaction"), ask.question))
    named = evm.chains_in(HEXISH.sub(" ", text))
    chains = named or list(evm.settings()["chains"])
    held, down = await find(client, chains, tx_hash)
    if held is None:
        if len(down) == len(chains):
            raise SourceDown("none of the chains could be read")
        where = ", ".join(chain.capitalize() for chain in chains if chain not in down)
        return reply(
            f"No risk grade: transaction {short(tx_hash)} was not found on {where}.",
            verdict="not_found",
            method=METHOD,
            confidence="none",
            fields=dict.fromkeys(("risk_level", "risk_score", "summary")) | {"signals": []},
            limitations=[*([f"Not read: {', '.join(down)}."] if down else []), "It may be on a chain that is not read here, or not yet in a block."],
        )
    chain, sent, receipt, evidence = held
    source, native = evm.settings()["chains"][chain]["source"], evm.settings()["chains"][chain]["native"]
    sender, receiver, value = sent["from"].lower(), (sent.get("to") or "").lower(), int(sent["value"], 16) / 1e18
    seen, parties = from_logs((receipt or {}).get("logs") or [], sender)
    evidence, notes = [evidence], []
    signals, names = [], {address.lower(): symbol for symbol, address in evm.listed(chain).items()}
    try:
        listed, sources = await sanctioned(client, rule["currencies"])
        evidence += sources
        hits = sorted(({sender, receiver} | parties) & listed)
        if hits:
            signals.insert(0, ("sanctioned_address", rule["weights"]["sanctioned_address"], f"{checksum(hits[0][2:])} is on the OFAC sanctions list"))
    except SourceDown as reason:
        notes.append(f"The sanctions list was not read: {reason}.")
    code = (await client.rpc(source, "eth_getCode", [receiver, "latest"]))[0] if receiver else "0x"
    if code and len(code) > 2 or not receiver:   # events of an account without code: its code is gone or was not read, so a missing one says nothing
        try:
            seen = tandatx.to_wallets(seen, receipt, await bare(client, source, tandatx.open_approvals(receipt), rule["max_spenders"]), names)
        except SourceDown:
            notes.append("Whether the approved spender is a contract could not be read.")
    signals = [*signals, *((name, rule["weights"][name], detail) for name, detail in seen)]
    if code and len(code) > 2 and not code.startswith("0xef0100"):
        published = await client.fetch("sourcify", path=f"/{rule['chain_ids'][chain]}/{checksum(receiver[2:])}", empty=404)
        evidence.append(published.evidence())
        if not published.json().get("match"):
            signals.append(
                (
                    "unpublished_code",
                    rule["weights"]["unpublished_code"],
                    f"the receiving contract {short(checksum(receiver[2:]))} has no published source on Sourcify",
                )
            )
    if receipt and receipt.get("status") == "0x0":
        signals.append(("failed", rule["weights"]["failed"], "the transaction failed on chain"))
    if value >= rule["large_native"][native]:
        signals.append(("large_value", rule["weights"]["large_value"], f"a large value, {value:,.4g} {native}"))
    if not sent.get("blockNumber"):
        notes.append("The transaction is not in a block yet, so its events could not be read.")
    subject = f"transaction {short(tx_hash)} on {chain.capitalize()}"
    listed_known = not any(note.startswith("The sanctions list") for note in notes)
    facts = tandatx.Facts(subject, receipt, {name for name, _, _ in signals}, listed_known, bool(code and len(code) > 2), names)
    body = graded(
        subject,
        signals,
        rule,
        evidence,
        notes,
        ["Only what the chain records is judged. Whether the person behind an address is honest is not on the chain."],
        chain=chain,
        tx_hash=tx_hash,
        sender=checksum(sender[2:]),
        receiver=checksum(receiver[2:]) if receiver else None,
        value_native=value,
    )
    fact = tandatx.asked(ask.question, facts)
    return body | {"answer": f"{fact} {body['answer']}"} if fact else body


def told(text):
    """The text without the sentences that only ask ("Is this a scam?"): a word in the question itself is no red flag. A sentence with a figure is kept."""
    parts = re.split(r"(?<=[.?!])\s+", text)
    kept = [part for part in parts if not (part.endswith("?") and ASKS.match(part) and not re.search(r"\d", part))]
    return " ".join(kept) or text


def off(text, hit):
    """True when the words found are denied ("no mismatch"), or are only the time by which money is to come back."""
    before = text[max(0, hit.start() - 70) : hit.start()]
    return DENIED.search(before[-40:]) or (hit.group().lower().startswith("within") and PAID_BACK.search(before))


def more_back(text):
    """"4 ETH back for 2 ETH" when the text promises more of a coin than is sent, or None."""
    sent = {m[2].lower(): float(m[1].replace(",", "")) for m in OUT.finditer(text)}
    for m in BACK.finditer(text):
        given = sent.get(m[2].lower())
        if given is not None and float(m[1].replace(",", "")) > given:
            return f"{m[1]} {m[2]} back for {given:g} {m[2]}"
    return None


def in_words(text, rule):
    """[(signal, weight, detail)] for the red flags written in a description."""
    text = told(text)
    found = []
    for name, flag in rule["red_flags"].items():
        for pattern in flag["words"]:
            hit = next((m for m in re.finditer(rf"\b(?:{pattern})\b", text, re.I) if not off(text, m)), None)
            if hit:
                found.append((name, flag["weight"], f'{flag["says"]} ("{hit.group()}")'))
                break
    promise = rule["red_flags"]["promise"]
    if (gain := more_back(text)) and "promise" not in [name for name, _, _ in found]:
        found.append(("promise", promise["weight"], f"a promise to give back more than is sent ({gain})"))
    amounts = [float((m[1] or m[3]).replace(",", "")) * SCALE.get((m[2] or m[4] or "").lower(), 1) for m in AMOUNT.finditer(text)]
    low, high = rule["just_under"]
    if any(low <= amount < high for amount in amounts):
        found.append(("just_under_limit", rule["weights"]["just_under_limit"], f"an amount just under the usual reporting limit of {high:,}"))
    if any(amount >= rule["large_amount"] for amount in amounts):
        found.append(("large_value", rule["weights"]["large_value"], f"a large amount, {max(amounts):,.0f}"))
    return found, amounts


def graded(subject, signals, rule, evidence, notes, limits_, **details):
    score, level = grade(signals, rule["bands"])
    listed = "; ".join(detail for _, _, detail in signals)
    summary = f"{level} risk (score {score:g} of 1) for {subject}: {listed or 'none of the risk signals tested is present'}."
    return reply(
        summary,
        verdict=level,
        method=METHOD,
        confidence="partial" if notes else "single" if evidence else "computed",
        fields={"risk_level": level, "risk_score": score, "signals": [detail for _, _, detail in signals], "summary": summary},
        weights={name: weight for name, weight, _ in signals},
        evidence=evidence,
        limitations=[*notes, *limits_, "The weights are fixed rules of this service, not a probability."],
        **details,
    )


CUT = re.compile(r"\b(?:transaction|tx|txn|hash)(?:\s+(?:hash|id))?\s*[:=]?\s*0x", re.I)   # what is called a transaction and is too short is a cut hash, no wallet


async def of_wallets(ask, client, wallets):
    """The reply for a question about an address alone: whether the published sanctions lists name it."""
    held = await dompetsaring.looked_up(client, wallets)
    hits = [(address, found["hits"][0]) for address, found in held if found["hits"]]
    names = " and ".join(wallets)
    rows = [("sanctioned_address", ask.options["weights"]["sanctioned_address"], f"{address} is on the {hit['list']}, as an address of {hit['name'].rstrip('.')}")
            for address, hit in hits[:3]]
    score, level = grade(rows, ask.options["bands"])
    lists = list({entry["name"]: entry for _, found in held for entry in found["lists"]}.values())
    text = (f"Yes, block it: {'; '.join(detail for *_, detail in rows)}. {level} risk (score {score:g} of 1)." if hits else
            f"No, a sanctions rule does not block {names}: {'it is' if len(wallets) == 1 else 'they are'} on none of the sanctions lists checked "
            f"({', '.join(entry['name'] for entry in lists)}). {level} risk by that test alone.")
    return reply(text, verdict=level, method=METHOD, confidence="partial",
                 fields={"risk_level": level, "risk_score": score, "signals": [detail for *_, detail in rows], "summary": text},
                 evidence=[{"source": entry["name"], "url": entry["url"], "retrieved_at": entry["read_at"], "list_date": entry["dated"]} for entry in lists],
                 limitations=["Only the address itself was held against the lists; its transactions were not read or traced.", dompetsaring.NOTE])


async def answer(ask, client):
    text = " ".join(part for part in (ask.get("transaction"), ask.question) if part)
    if told := kelulusanusdt.read(ask.question):
        return reply(told, verdict="reverts", method=METHOD, confidence="computed", fields={"risk_level": "LOW", "risk_score": 0, "signals": ["non-zero to non-zero "
            r"approve()"], "summary": told},
                     limitations=["Explained from the rule in the contract's code; the transaction itself was not looked up.", "Nothing moves when it reverts; only the "
                         r"fee is lost."])
    if found := HASH.search(text):
        return await on_chain(ask, client, found.group().lower())
    if odd := next((m for m in HEXISH.finditer(text) if len(m.group()) not in (42,) and len(m.group()) > 20), None):
        return missing([f"a whole transaction hash (0x and 64 hex digits; {odd.group()[:10]}… has {len(odd.group()) - 2})"], EXAMPLE, METHOD)
    wallets = [] if CUT.search(text) else sekatan.wallets_in(text)
    signals, amounts = in_words(HEXISH.sub(" ", text), ask.options)
    if 0 < len(wallets) <= ask.options["max_wallets"] and not amounts and not [name for name, *_ in signals if name != "known_bad"]:
        return await of_wallets(ask, client, wallets)
    if not signals and not amounts and not COINS.search(text):
        return missing(["the transaction hash (0x followed by 64 hex digits), or its details: amount, receiver, what is unusual"], EXAMPLE, METHOD)
    notes = ["Judged from the description alone: only red flags written in it can be seen. Nothing was looked up."]
    return graded("the transaction described", signals, ask.options, [], notes, [])
