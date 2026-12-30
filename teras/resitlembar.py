"""The figures of a transaction that a question asks for one by one ("status, block, sender, recipient, gas used and fee"), each written out in full."""
import re
from decimal import Decimal

HASH = re.compile(r"0x[0-9a-fA-F]{40,}")
ITEMS = {   # what is asked: the words for it. The first five stand in the usual sentence already.
    "status": r"status|succe(?:ss\w*|ed\w*)|revert\w*|fail\w*|confirmed",
    "block": r"block(?: ?number| height)?",
    "when": r"when|time(?:stamp)?|date|what day",
    "value": r"amount|value|how much(?! (?:gas|did|was the fee|in fees))|transferred",
    "depth": r"confirmations",
    "from": r"sender|who sent|from address|sent by|who (?:paid|signed|made|initiated)|originat\w+|from (?:which|what) (?:address|wallet|account)|from ?(?:,|/|and) ?to",
    "to": r"recipient|receiver|to whom|to address|who received|destination|which contract|to (?:which|what) (?:address|wallet|account)|from ?(?:,|/|and) ?to",
    "gas": r"gas (?:units? )?(?:used|consumed)|gas usage|how much gas|gas units?",
    "limit": r"gas limit",
    "price": r"(?:effective )?gas price|price (?:of|per) gas|gwei",
    "fee": r"fees?|gas cost|transaction cost",
    "nonce": r"nonce"}
USUAL = ("status", "block", "when", "value", "depth")
ORDER = ("status", "block", "from", "to", "value", "gas", "limit", "price", "fee", "nonce", "depth")
FORMS = {name: re.compile(rf"\b(?:{words})\b", re.I) for name, words in ITEMS.items()}
FIELD = re.compile(r"\b[a-z]+(?:_[a-z0-9]+)+\b\s*[:=]|[\"'][A-Za-z_]+[\"']\s*:|\b\w+\s*[:=]\s*(?:0x|\d)|=== ", re.I)   # where a pasted receipt starts


def asked(question):
    """The items asked for, in the order they are written out here. The part of the question that is a pasted receipt asks nothing."""
    text = HASH.sub(" ", question)
    start = FIELD.search(text)
    text = text[:start.start()] if start and start.start() > 20 else text
    return [name for name in ORDER if FORMS[name].search(text)] + (["when"] if FORMS["when"].search(text) else [])


def wanted(question):
    """True when the usual sentence would leave out something asked for: an address in full, a gas figure, the nonce, or a fee among other items."""
    names = [name for name in asked(question) if name not in USUAL]
    return bool({"from", "to", "limit", "price", "nonce"} & set(names)) or len(names) > 1 or (bool(names) and len(asked(question)) > 2)


def coins(amount):
    return f"{amount:,.18f}".rstrip("0").rstrip(".")


def gwei(wei):
    return f"{Decimal(wei).scaleb(-9):,.9f}".rstrip("0").rstrip(".")


def sheet(held, names, coin):
    """"status confirmed; block 131,477,777 (3 February 2025, 03:45:31 UTC); from 0x…; …" for the figures held; what is not known is left out."""
    when = held.get("when")
    stamp = f" ({when.day} {when:%B %Y, %H:%M:%S} UTC)" if when else ""
    layer = held.get("l1_fee")
    told = {
        "status": held.get("status") and f"status {held['status']}" + (" (success)" if held["status"] == "confirmed" else ""),
        "block": held.get("block") is not None and f"block {held['block']:,}{stamp}",
        "from": held.get("from") and f"sender {held['from']}",
        "to": held.get("to") and f"recipient {held['to']}",
        "value": held.get("value") is not None and f"amount {coins(held['value'])} {coin}",
        "gas": held.get("gas") is not None and f"gas used {held['gas']:,}",
        "limit": held.get("limit") is not None and f"gas limit {held['limit']:,}",
        "price": held.get("price") is not None and f"effective gas price {gwei(held['price'])} gwei",
        "fee": held.get("fee") is not None and f"fee {coins(held['fee'])} {coin}"
               + (f" ({coins(held['fee'] - layer)} for gas and {coins(layer)} for data on Ethereum)" if layer else ""),
        "nonce": held.get("nonce") is not None and f"nonce {held['nonce']:,}",
        "depth": held.get("depth") is not None and f"{held['depth']:,} confirmations"}
    order = [name for name in ORDER if name in ("status", "block") or name in names]
    return "; ".join(told[name] for name in order if told[name])
