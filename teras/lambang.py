"""Which listed token a parameter or a question means: its symbol, its full name, or one of several in a row."""

import re

from teras import evm, lalu

ABOUT = r"(?:balances?|tokens?|holdings?|coins?)"


def tidy(token):
    """The symbol of "USDC token", "USD Coin" and "Tether (USDT)", in capitals."""
    text = re.sub(r"\s+", " ", token.strip().removeprefix("$"))
    names = lalu.settings()["token_names"]
    if inside := re.fullmatch(r"(.+?)\s*\(\s*\$?([\w.]+)\s*\)", text):   # "Tether (USDT)", "USDC (ERC-20)"
        text = inside[1] if re.fullmatch(r"(?i)(?:erc|bep|trc|spl)-?\d*|native|token|coin", inside[2]) else inside[2]
    text = names.get(text.lower(), text)
    if short := re.fullmatch(rf"(?i)(\S+) (?:{ABOUT}|\(?erc-?20\)?)", text):
        text = short[1]
    return text.upper()


def several(token):
    """The tokens of "USDC, USDT and DAI", or [] when only one is named."""
    parts = [part.strip() for part in re.split(r"\s*(?:,|/|&|\+|;|\band\b)\s*", token) if part.strip()]
    return parts[:5] if len(parts) > 1 else []


def asked_in(question, symbols):
    """The listed symbol a question asks the balance of, or "". Many symbols are words too (LINK, HEX, ENS), so capitals and a word about a holding are needed."""
    for symbol in sorted(symbols, key=len, reverse=True):
        name = rf"(?P<symbol>{re.escape(symbol)})"
        for pattern in (rf"(?<![\w-])\$?{name}\s+{ABOUT}\b", rf"\b(?:how (?:much|many)|balances? (?:of|in)|amount of|holds?|holding)\s+\$?{name}(?![\w-])"):
            if any(sum(map(str.isupper, match["symbol"])) >= 2 for match in re.finditer(pattern, question, re.I)):
                return symbol
    return ""


def written(question, chain):
    """The symbol of a token of this chain that the question names: a listed one anywhere, or a full name ("the USD Coin balance"), or ""."""
    held = lalu.tokens(chain)
    if found := asked_in(question, held.keys() - evm.listed(chain).keys()):
        return found
    low = question.lower()
    return next((symbol for name, symbol in lalu.settings()["token_names"].items() if symbol in held and re.search(rf"\b{re.escape(name)} {ABOUT}\b", low)), "")
