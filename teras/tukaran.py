"""What a trade of a stated size gets from one Uniswap pool at one block, and how far that is from the pool's own price."""
import asyncio
import re
from decimal import Decimal

from teras import evm

NUMBER = r"(?<![\w.,-])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
TRADE = re.compile(r"\b(?:trad\w+|swap\w*|sell\w*|sold|buy\w*|order|slippage|price impact|output|get|receive|fetch\w*|exchang\w*|convert\w*|pay|quote"
                   r"|how (?:many|much)\s+\w+\s+for|would\b[^.?;]{0,30}\b(?:give|bring|return|cost))\b", re.I)
BOUND = re.compile(r"\b(?:at least|at most|more than|less than|over|above|below|under|exceed\w*|minimum(?: of)?|hold\w*|has|have)\s+$", re.I)   # no trade
SIZE = re.compile(rf"{NUMBER}\s*(k|m|thousand|million)?\s+([A-Za-z][A-Za-z0-9.]{{1,9}})\b", re.I)
BUYS = re.compile(r"\b(?:buy(?:ing)?|pay for|purchas\w+|to (?:get|receive))\s+(?:\w+\s+)?$", re.I)
TIMES = {"k": 1000, "thousand": 1000, "m": 10**6, "million": 10**6}
SAME = {"ETH": "WETH", "ETHER": "WETH", "BTC": "WBTC", "POL": "WPOL", "MATIC": "WPOL"}


def size_in(question, symbols):
    """(amount, place of its token, whether that token is bought) of the one trade a question names in a token of the pool, else None."""
    if not TRADE.search(question):
        return None
    held, found = [symbol.upper() for symbol in symbols], set()
    for match in SIZE.finditer(question):
        if BOUND.search(question[max(0, match.start() - 20):match.start()]):
            continue
        name = match[3].upper().rstrip(".")
        name = name if name in held else SAME.get(name)
        if name in held:
            found.add((Decimal(match[1].replace(",", "")) * TIMES.get((match[2] or "").lower(), 1), held.index(name), bool(BUYS.search(question[:match.start()]))))
    return found.pop() if len(found) == 1 and all(amount > 0 for amount, _, _ in found) else None


async def quoted(client, chain, pool, found, trade, block, rule):
    """{"sold", "bought", "amount", "out", "exact", "off_pct", "fee_pct"} for the trade, or None when the pool cannot be asked for it or holds too little."""
    given, side, buys = trade
    side = 1 - side if buys else side   # from here on: the token that is sold
    symbols, decimals = ([token[place] for token in found["tokens"]] for place in (0, 1))
    raw = int(given.scaleb(decimals[1 - side if buys else side]))
    slot, fee = (evm.words_of(result) for result, _ in await asyncio.gather(*(evm.call(client, chain, pool, rule[key], block) for key in ("slot0", "fee"))))
    if slot and slot[0]:
        price = (Decimal(slot[0]) / Decimal(2**96)) ** 2 * Decimal(10) ** (decimals[0] - decimals[1])
        price = price if side == 0 else 1 / price
        quoter = rule["quoters"].get(chain)
        if not fee or not quoter:
            return None
        ask = rule["quote_out" if buys else "quote"] + "".join(evm.address_word(found["addresses"][place]) for place in (side, 1 - side))
        words = evm.words_of((await evm.call(client, chain, quoter, ask + "".join(evm.word(hex(value)) for value in (raw, fee[0], 0)), block))[0])
        other, share = Decimal(words[0]) if words else Decimal(0), Decimal(fee[0]) / 10**6
    else:   # a v2 pair: x * y = k after the fee of 0.3 %
        ours, theirs = (int(found["tokens"][place][2].scaleb(decimals[place])) for place in (side, 1 - side))
        if not ours or not theirs or buys and raw >= theirs:
            return None
        other = Decimal(ours * raw * 1000 // ((theirs - raw) * 997) + 1 if buys else raw * 997 * theirs // (ours * 1000 + raw * 997))
        price, share = (Decimal(theirs) / Decimal(ours)) * Decimal(10) ** (decimals[side] - decimals[1 - side]), Decimal("0.003")
    other = other.scaleb(-decimals[side if buys else 1 - side])
    if not other:
        return None
    sold, bought = (other, given) if buys else (given, other)
    off = sold * price / bought - 1 if buys else 1 - bought / (sold * price)
    return {"sold": symbols[side], "bought": symbols[1 - side], "amount": sold, "out": bought,
            "exact": "out" if buys else "in", "off_pct": off * 100, "fee_pct": share * 100}


def told(trade, past):
    """The sentence: what the trade gives or costs, then the distance from the pool's price with the fee named apart."""
    def show(value):
        return f"{round(value, 2 if value >= 1000 else 6):,f}".rstrip("0").rstrip(".")

    given, other = ((trade["out"], trade["bought"]), (trade["amount"], trade["sold"])) if trade["exact"] == "out" else \
        ((trade["amount"], trade["sold"]), (trade["out"], trade["bought"]))
    verb = ("cost" if past else "costs") if trade["exact"] == "out" else "gave" if past else "gives"
    impact = max(trade["off_pct"] - trade["fee_pct"], Decimal(0))
    return (f"{show(given[0])} {given[1]} {verb} {show(other[0])} {other[1]}, with {trade['off_pct']:.2f}% slippage "
            f"against the pool's price: {trade['fee_pct']:.2f}% is the fee and {impact:.2f}% the price impact.")
