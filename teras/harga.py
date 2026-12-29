"""What the services for the price of a coin and of a share have in common: names in a text, amounts, other currencies, and the first sentence."""
import re
from decimal import Decimal
from functools import cache

from teras import arah, kadar, tarikh
from teras.balasan import reply
from teras.soalan import NUMBER, currency_words, number
from teras.tetapan import coins, currencies

NOW_WORDS = re.compile(r"\b(?:now|currently|current|latest|at the moment|at present|live)\b", re.I)
AHEAD = re.compile(r"\b(?:will|going to|forecast\w*|predict\w*|tomorrow|next (?:week|month|year))\b", re.I)
HOW_MANY = re.compile(r"\bhow (?:many|much)\s+(?:shares?\s+(?:of|in)\s+)?$|\bworth of\s+$", re.I)
AMOUNT = re.compile(rf"(?<![\w.,$€£-])({NUMBER})\s*(k|thousand|million|m)?\s*(?:(?:units?|coins?|tokens?|shares?) (?:of|in)|of)?\s*$", re.I)
DOLLARS = re.compile(rf"\$\s?({NUMBER})\s?(k|thousand|million|m)?\b|(?<![\w.,-])({NUMBER})\s?(k|thousand|million|m)?\s?(?:us )?(?:dollars?|usd[tc]?)\b", re.I)
SCALE = {"k": 1000, "thousand": 1000, "m": 10**6, "million": 10**6}
# The word after "price of": a name in capitals or with one, or a lower-case word that ends the phrase.
PRICED = re.compile(r"(?i:\b(?:price|value|worth|cost|quote)s?\s+(?:now\s+|today\s+)?(?:of|for)\s+(?:one\s+|an?\s+|the\s+)?)[\"'$]?"
                    r"(?P<word>[A-Z][\w.]*\w|\w+(?=\s*(?:[?!,.]|$|(?i:in|now|today|right now|at the moment)\b)))")
BEFORE = re.compile(r"\b(?P<word>[A-Z][\w.]*\w)(?:['’]s)?\s+(?i:(?:shares?|stocks?|coin|token)\s+)?(?i:price|shares?|stock|trad(?:e|es|ing))\b")
CODE = re.compile(r"(?<![\w.$€£/-])\$?(?P<word>[A-Z][A-Z0-9.]{1,9})(?![\w-])")


@cache
def _pattern(table):
    """(one pattern for every name in the table, {lower-case name: symbol}). Longer names come first; a symbol may carry its quote: BTCUSDT, ETH/USD."""
    known, strict = table()["known"], set(table()["capitals_only"])
    names = {name.lower(): symbol for symbol, row in known.items() for name in row["names"]}
    quote = "|".join(coins()["quote_suffixes"])
    longest = sorted(names, key=lambda name: (-len(name), name))
    loose = "|".join(sorted((re.escape(symbol) for symbol in known if symbol not in strict), key=lambda s: (-len(s), s)))
    exact = "|".join(sorted((re.escape(symbol) for symbol in strict), key=lambda s: (-len(s), s)))
    pattern = re.compile(rf"(?<![\w.-])(?:(?P<name>(?i:{'|'.join(map(re.escape, longest))}))s?|(?P<symbol>(?i:{loose})|(?-i:{exact}))(?:\s?[/-]?\s?(?:{quote}))?)(?![\w-])")
    return pattern, names


def named(text, table):
    """[(symbol, start, end)] of what a text names out of a table (coins or shares), each symbol once, in the order written."""
    pattern, names = _pattern(table)
    found = {}
    for match in pattern.finditer(text):
        symbol = names[match["name"].lower()] if match["name"] else match["symbol"].upper()
        found.setdefault(symbol, (symbol, match.start(), match.end()))
    return list(found.values())


def given(word, table):
    """The symbol meant by a parameter, in any case ("btc", "Bitcoin", "$LINK", "ETH-USD"), or None."""
    word = word.strip().strip("$").strip()
    held = named(word, table) or named(word.upper(), table)
    return held[0][0] if held else None


def _bare(word):
    """KNC for KNCUSDT and KNC/USD: a symbol without the currency behind it."""
    return re.sub(rf"(?<=\w)[/-]?(?:{'|'.join(coins()['quote_suffixes'])})$", "", word)


def stranger(question, table, quotes=()):
    """The name a price is asked for that the table does not hold, or None. `quotes` are symbols that may stand for the currency of the price ("KNC in USDT").

    A word straight in front of a known name describes it ("the price of spot BTC"). Without any known name a code in capitals is enough."""
    pattern, names = _pattern(table)
    spans = [(match.start(), match.end(), names[match["name"].lower()] if match["name"] else match["symbol"].upper()) for match in pattern.finditer(question)]
    real = [span for span in spans if span[2] not in quotes]

    def counts(word, start, end):
        plain = word.lower().rstrip(".")
        return not (any(a < end and start < b for a, b, _ in spans) or plain in coins()["not_a_name"] or currency_words().get(plain) or word in currencies()["capitals_only"])
    asked = PRICED.search(question)
    if asked and counts(asked["word"], *asked.span("word")):
        after = asked.end("word")
        if not any(question[after:start].isspace() for start, _, _ in real if start > after) and all(start > after for start, _, _ in real):
            return _bare(asked["word"])
    if real or (question.isupper() and len(question.split()) > 3):   # in a sentence written in capitals every word looks like a code
        return None
    return next((_bare(found["word"]) for form in (CODE, BEFORE) for found in form.finditer(question) if counts(found["word"], *found.span("word"))), None)


def show(value, digits=6):
    """Two decimals from one dollar up, else six significant digits, never in exponent form."""
    value = Decimal(value)
    if value >= 1 or not value:
        return f"{value:,.2f}"
    return f"{value:.{digits - 1 - value.adjusted()}f}".rstrip("0")


def scaled(figure, scale):
    return number(figure) * SCALE.get((scale or "").lower(), 1)


def written(day):
    return f"{day.day} {day:%B %Y}"


def clock(moment):
    return f"{moment:%H:%M} UTC on {written(moment)}"


def stamped(moment):
    return moment.replace(tzinfo=None).isoformat(timespec="seconds") + "Z"


def other_currency(text, spans):
    """The currency other than the US dollar in which the price is asked, or None. The names of what is priced are taken out first."""
    for _, start, end in spans:
        text = text[:start] + " " * (end - start) + text[end:]
    found = []
    for word in re.finditer(r"(?<![\w-])[A-Za-z][\w.]*(?: [A-Za-z][\w.]*){0,2}", text):
        parts = word.group().split(" ")
        for first in range(len(parts)):
            for last in range(len(parts), first, -1):
                said = " ".join(parts[first:last])
                code = currency_words().get(said.lower().rstrip(".")) or currency_words().get(said.lower().rstrip(".s"))
                if code and code != "USD" and (code not in currencies()["capitals_only"] or said.upper() != code or said.isupper()):
                    found.append(code)
    signs = [code for sign, code in currencies()["symbols"].items() if code != "USD" and sign in text]
    return next(iter([*found, *signs]), None)


def plain_figures(question):
    """The question with "$50k" and "50,000" written as 50000, for a comparison."""
    text = re.sub(r"(?<=\d),(?=\d{3})", "", re.sub(r"[$€£¥]\s?(?=\d)", "", question))
    return re.sub(r"\b(\d+(?:\.\d+)?)\s?(k|thousand|million)\b", lambda m: f"{scaled(m[1], m[2]).normalize():f}", text, flags=re.I)


def verdict(question, value):
    """Yes or no for "is it above 50k?", None for any other question."""
    return arah.compared(plain_figures(question), value) if arah.STARTS.match(question) else None


def amount_of(question, start):
    """("units", n) for "0.5 BTC", ("dollars", n) for "how many BTC is $1,000", else (None, None). `start` is where the name begins."""
    if HOW_MANY.search(question[:start]) and (money := DOLLARS.search(question)):
        return "dollars", scaled(money[1] or money[3], money[2] or money[4])
    held = AMOUNT.search(question[max(0, start - 60):start])
    if held and scaled(held[1], held[2]) > 0 and not tarikh.DATE.search(question[max(0, start - 60):start]):
        return "units", scaled(held[1], held[2])
    return None, None


def untold(method, first, *limitations):
    return reply(first, verdict="not_covered", method=method, confidence="none", fields={"price_usd": None},
                 limitations=[*limitations, "The price of now is not given in its place; ask for the current price to get it."])


async def rate_of(client, code):
    """(dollars for one unit of the currency, evidence) or None."""
    found = (await kadar.read(client, [code], 100))[code]
    if not found:
        return None
    middle, votes = kadar.middle(found)
    return middle, [vote.evidence for vote in votes]


def spoken(question, start, usd, exchange, *, subject, units, each, verb="is"):
    """The first sentence: yes or no, an amount, or the price; with the fields of an amount. `exchange` is (code, dollars for one unit) or None."""
    code, unit = (exchange[0], usd / exchange[1]) if exchange else (None, usd)
    kind, amount = amount_of(question, start)
    single = f"${show(usd)}" + (f" ({show(unit)} {code})" if code else "")
    if kind == "dollars":
        return f"${show(amount)} buys {show(amount / usd)} {units} at the current price of ${show(usd)} per {each}", {"amount": amount / usd, "total_usd": amount}
    if kind == "units" and amount != 1:
        total = f"${show(amount * usd)}" + (f" ({show(amount * unit)} {code})" if code else "")
        return f"{amount.normalize():,f} {units} {verb} worth {total} at the current price of {single} per {each}", {"amount": amount, "total_usd": amount * usd}
    held = verdict(question, unit)
    return f"{held + ', the' if held else 'The'} current {subject} is {single}", {}


def left_out(question, words):
    """The first of `words` (something other than a price) that the question asks for, or None."""
    padded = f" {re.sub(r'[^a-z0-9-]+', ' ', question.lower())} "
    return next((word for word in words if f" {word} " in padded), None)
