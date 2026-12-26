"""Balances on chains without 0x addresses: Bitcoin through an Esplora explorer, Solana and Tron through public RPCs. Now only: none gives an old balance without a key."""

import base64
import hashlib
import re
from decimal import Decimal

from teras import evm, lalu

BITCOIN = re.compile(r"(?<![\w])(?:bc1[02-9ac-hj-np-z]{11,87}|[13][1-9A-HJ-NP-Za-km-z]{25,34})(?![\w])")
SOLANA = re.compile(r"(?<![\w])[1-9A-HJ-NP-Za-km-z]{32,44}(?![\w])")
TRON = re.compile(r"(?<![\w])T[1-9A-HJ-NP-Za-km-z]{33}(?![\w])")
LETTERS = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
NAMED = {"bitcoin": (r"bitcoin|btc", r"bitcoin", BITCOIN), "solana": (r"solana|sol", r"solana", SOLANA), "tron": (r"tron|trx|trc-?20", r"tron|trc-?20", TRON)}
COINS = {"bitcoin": "BTC", "solana": "SOL", "tron": "TRX"}
CURVE = 2**255 - 19
TOKEN_PROGRAM, ACCOUNT_PROGRAM = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA", "ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL"


def place(text, given):
    """("bitcoin" | "solana" | "tron", address or "") when the chain is named, or a Bitcoin or Tron address stands in the text; else None."""
    word, plain = given.strip().lower(), not evm.ADDRESS.search(text)
    for chain, (parameter, spoken, shape) in NAMED.items():
        if re.search(rf"\b(?:{parameter})\b", word) or (not word and plain and re.search(rf"\b(?:{spoken})\b", text, re.I)):
            contracts = {contract for contract, _ in tokens(chain).values()}
            found = next((match.group() for match in shape.finditer(text) if match.group() not in contracts), "")
            return chain, found
    for chain in ("bitcoin", "tron"):
        if not word and plain and (found := NAMED[chain][2].search(text)):
            return chain, found.group()
    return None


def tokens(chain):
    """{symbol: [contract or mint, decimals]} of the tokens read on this chain."""
    return lalu.settings()["elsewhere"].get(chain, {})


def from58(text):
    """The bytes a base58 text stands for."""
    number = 0
    for letter in text:
        number = number * 58 + LETTERS.index(letter)
    return b"\0" * (len(text) - len(text.lstrip("1"))) + number.to_bytes((number.bit_length() + 7) // 8, "big")


def to58(raw):
    number, text = int.from_bytes(raw, "big"), ""
    while number:
        number, rest = divmod(number, 58)
        text = LETTERS[rest] + text
    return "1" * (len(raw) - len(raw.lstrip(b"\0"))) + text


def tron_hex(address):
    """The 0x form of a Tron address, or None when its checksum is wrong."""
    raw = from58(address)
    good = len(raw) == 25 and raw[0] == 0x41 and hashlib.sha256(hashlib.sha256(raw[:21]).digest()).digest()[:4] == raw[21:]
    return "0x" + raw[1:21].hex() if good else None


def on_curve(raw):
    """Whether 32 bytes are a point of ed25519 (a key somebody can hold); a program's address never is."""
    y = int.from_bytes(raw, "little") & (2**255 - 1)
    square = (y * y - 1) * pow(-121665 * pow(121666, -1, CURVE) * y * y + 1, -1, CURVE) % CURVE
    return square == 0 or pow(square, (CURVE - 1) // 2, CURVE) == 1


def token_account(owner, mint):
    """The associated token account of an owner: the first derived address off the curve."""
    seeds = from58(owner) + from58(TOKEN_PROGRAM) + from58(mint)
    for bump in range(255, -1, -1):
        raw = hashlib.sha256(seeds + bytes([bump]) + from58(ACCOUNT_PROGRAM) + b"ProgramDerivedAddress").digest()
        if not on_curve(raw):
            return to58(raw)
    return None


async def balance(client, chain, address, token=None):
    """(amount, symbol, raw units, decimals, as_of, reading) or None when there is no such address. `token` is a listed symbol, or None for the coin."""
    if chain == "bitcoin":
        reading = await client.fetch("esplora-address", path=f"/{address}", empty=400)
        held = reading.json().get("chain_stats") if reading.body.startswith(b"{") else None
        if held is None:
            return None
        raw = held["funded_txo_sum"] - held["spent_txo_sum"]
        return Decimal(raw).scaleb(-8), "BTC", raw, 8, f"the confirmed chain at {reading.retrieved_at}", reading
    if chain == "tron":
        return await on_tron(client, address, token)
    if len(from58(address)) != 32:
        return None
    if token is None:
        result, reading = await client.rpc("solana", "getBalance", [address])
        if not isinstance(result, dict):
            return None
        return Decimal(result["value"]).scaleb(-9), "SOL", result["value"], 9, f"slot {result['context']['slot']}", reading
    mint, decimals = tokens(chain)[token]
    result, reading = await client.rpc("solana", "getAccountInfo", [token_account(address, mint), {"encoding": "base64"}])
    if not isinstance(result, dict):
        return None
    data = base64.b64decode(result["value"]["data"][0]) if result["value"] else b""
    raw = int.from_bytes(data[64:72], "little") if len(data) >= 72 else 0   # no account = never held
    return Decimal(raw).scaleb(-decimals), token, raw, decimals, f"slot {result['context']['slot']}", reading


async def on_tron(client, address, token):
    """The node takes 0x addresses and the newest block only."""
    if (holder := tron_hex(address)) is None:
        return None
    if token is None:
        symbol, decimals = "TRX", 6
        result, reading = await client.rpc("tron", "eth_getBalance", [holder, "latest"])
    else:
        symbol, (contract, decimals) = token, tokens("tron")[token]
        data = evm.settings()["abi"]["balance_of"] + evm.address_word(holder)
        result, reading = await client.rpc("tron", "eth_call", [{"to": tron_hex(contract), "data": data}, "latest"])
    raw = int(result, 16)
    return Decimal(raw).scaleb(-decimals), symbol, raw, decimals, f"the newest block at {reading.retrieved_at}", reading
