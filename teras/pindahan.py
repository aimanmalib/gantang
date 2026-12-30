"""Trades as a directed graph: who sent how much to whom, and how much of it came back.

Reading is narrow (decision D27): six sentence forms are understood, and a sentence with a figure in none of them is named back, not guessed.
Circular volume follows one fixed order so the same trades always give the same share: trades with oneself, then round trips between two
parties, then three-party cycles, each taken at the smallest leg.
"""
import re
from collections import defaultdict
from decimal import Decimal
from itertools import permutations

from teras import patahbaris
from teras.soalan import sentences

ROLE = r"(?i:wallet|account|address|trader|user|desk|entity)"
MORE = r"(?:\s+(?:(?:of|de|&)\s+)?[A-Z][\w-]{0,30}){0,3}"  # "Acme Capital", "Bank of America"
PARTY = rf"({ROLE}\s+[A-Za-z0-9][\w-]{{0,30}}{MORE}|0x[0-9a-fA-F]{{4,40}}|[A-Z][\w-]{{0,30}}{MORE})"  # a role word may name a party by number ("Account 2")
CUT_BEFORE = re.compile(r"(?:(?:^|\s)[A-Z0-9][^\s,;:)]*|&|\bof|\bde|\w[.'’])\s*$")  # the name began earlier than what was read
CUT_AFTER = re.compile(r"^(?:\s+(?:[A-Z]|&|of\b|de\b)|\.[A-Z]|['’&])")  # the name goes on after what was read
AMOUNT = r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s?(k|m|thousand|million)?\b"
THING = r"[A-Za-z$][\w.$]{0,11}"
UNIT = rf"(?:\s+{THING}(?:['’]s?)?)?(?:\s+worth)?(?:\s+of\s+(?:the\s+)?{THING})?(?:\s+(?:tokens?|coins?|units?|shares?))?"   # "30,000 USDT worth", "500 dollars' worth of XYZ"
COIN = r"[$€£]?"
SOLD = r"(?:sold|sells|sent|sends|transferred|transfers|paid|pays|moved|moves)"
GOT = r"(?:bought|buys|received|receives|got|gets)"
GOODS = r"(?:(?:it|them|back|an?|the|one|same)\s+){0,3}(?:(?:NFTs?|tokens?|coins?|items?|shares?)\s+)?(?:back\s+)?"
FILLER = r"(?:(?:back|the same|another|a further)\s+)?"
SCALE = {"k": 1000, "thousand": 1000, "m": 10**6, "million": 10**6}
FORMS = [  # (pattern, sender group, receiver group, amount group); earlier forms claim their words first
    (re.compile(rf"\b{PARTY}\s+{SOLD}\s+{FILLER}{COIN}{AMOUNT}{UNIT}\s+(?:back\s+)?to\s+{PARTY}"), 1, 4, 2),
    (re.compile(rf"\b{PARTY}\s+{GOT}\s+{FILLER}{COIN}{AMOUNT}{UNIT}\s+(?:back\s+)?from\s+{PARTY}"), 4, 1, 2),
    (re.compile(rf"\b{PARTY}\s+{SOLD}\s+{GOODS}to\s+{PARTY}\s*[:,]?\s*(?:for\s+)?{COIN}{AMOUNT}"), 1, 2, 3),   # the money alone: "A sold to B for 12,000"
    (re.compile(rf"\b{PARTY}\s+{GOT}\s+{GOODS}from\s+{PARTY}\s*[:,]?\s*(?:for\s+)?{COIN}{AMOUNT}"), 2, 1, 3),
    (re.compile(rf"\b{AMOUNT}{UNIT}\s+from\s+{PARTY}\s+to\s+{PARTY}"), 3, 4, 1),
    (re.compile(rf"\b{PARTY}\s*(?:->|→|=>|to)\s*{PARTY}\s*[:,=]?\s*(?:for\s+)?{COIN}{AMOUNT}"), 1, 2, 3),
]
ARROW = re.compile(r"\s*(->|→|=>)\s*")
COLUMNS = {"buyer": r"buyer|to|receiver|recipient|buyer wallet", "seller": r"seller|from|sender|seller "
    r"wallet", "amount": r"amount|volume|value|size|quantity|(?:amount|value|volume) \W?\w+\W?"}
TRADED = re.compile(r"\b(?:sold|sells|bought|buys|sent|sends|transferred|transfers|traded|trades with|swapped)\b", re.I)


DAY = r"\d{4}-\d{2}-\d{2}|\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*(?: \d{4})?"
TIME = r"\d{1,2}:\d{2}(?::\d{2})?"
CLOCK = re.compile(rf"(?:\b(?:at|on)\s+)?\b(?:(?:{DAY})(?:[T\s,]+(?:at\s+)?{TIME})?|{TIME})Z?(?:\s*(?:UTC|GMT|EST|EDT|[ap]m)\b)?:?", re.I)
PRICE = re.compile(r"\s+(?:at|for|@)\s+(?:a\s+price\s+of\s+)?[$€£]?\d[\d,]*(?:\.\d+)?(?:\s*(?:USD[CT]?|dollars|ETH|each|per\s+\w+))*", re.I)


def amount_of(match, at):
    value = Decimal(match.group(at).replace(",", ""))
    scale = match.group(at + 1)
    return value * SCALE.get(scale.lower(), 1) if scale else value


def party(name, skip=()):
    """The name without opening words that are no name ("Then Acme Capital") and without its role word. Empty = no name was there."""
    words = name.split()
    while words and words[0] in skip:
        words = words[1:]
    name = re.sub(rf"^{ROLE}\s+", "", " ".join(words))
    return name.lower() if name.lower().startswith("0x") else name


def cut(piece, match, group):
    """True when the words around a name show that only a part of it was read ("J.P. Morgan", "Bank of the West")."""
    return bool(CUT_BEFORE.search(piece[:match.start(group)]) or CUT_AFTER.search(piece[match.end(group):]))


def alike(names):
    """Pairs that may be one party written in two ways: the same letters in another case, or one name inside the other at either end."""
    held = [(name, name.lower().split()) for name in sorted(names)]
    return [(a, b) for i, (a, x) in enumerate(held) for b, y in held[i + 1:]
            if x == y or (len(x) != len(y) and min(x, y, key=len) in (max(x, y, key=len)[:min(len(x), len(y))], max(x, y, key=len)[-min(len(x), len(y)):]))]


def listed_trades(text):
    """A table with | whose header names a buyer, a seller and an amount, written out as sentences; any other text as it is."""
    rows = patahbaris.rows(text)
    if len(rows) < 2:
        return text
    at = {key: next((i for i, cell in enumerate(rows[0]) if re.fullmatch(form, cell, re.I)), None) for key, form in COLUMNS.items()}
    if None in at.values() or not all(re.search(r"\d", row[at["amount"]]) for row in rows[1:]):
        return text
    said = " ".join(f"{role(row[at['seller']])} sold {row[at['amount']]} to {role(row[at['buyer']])}." for row in rows[1:])
    return f"{text[:text.index('|')]} {said} {text[text.rindex('|') + 1:]}"


def role(name):
    return name if name[:1].isupper() or name.startswith("0x") else f"wallet {name}"


def parse(text, not_parties=()):
    """The trades and the unread sentences of read()."""
    return read(text, not_parties)[:2]


def read(text, not_parties=()):
    """([(sender, receiver, amount)], [sentences with a figure that no form read], [those of them that tell of a trade]).
    `not_parties`: capitalised words that start a sentence, not a name."""
    skip = set(not_parties)
    text = ARROW.sub(r" \1 ", listed_trades(text))
    # When a trade took place says nothing about who traded with whom.
    text = CLOCK.sub(lambda found: " " * (len(found.group()) - 1) + (":" if found.group().endswith(":") else " "), text)
    edges, unread, lost = [], [], []
    for start, end in sentences(text):
        piece, taken = text[start:end], [False] * (end - start)
        for pattern, sender, receiver, at in FORMS:
            for match in pattern.finditer(piece):
                if any(taken[match.start():match.end()]):
                    continue
                who, whom = party(match.group(sender), skip), party(match.group(receiver), skip)
                if not who or not whom or cut(piece, match, sender) or cut(piece, match, receiver):
                    continue
                edges.append((who, whom, amount_of(match, at)))
                end_of = price.end() if (price := PRICE.match(piece, match.end())) else match.end()
                taken[match.start():end_of] = [True] * (end_of - match.start())
        rest = "".join(" " if used else char for char, used in zip(piece, taken, strict=True))
        if re.search(r"\d", re.sub(r"0x[0-9a-fA-F]+", "", rest)):
            unread.append(" ".join(piece.split()))
            lost += unread[-1:] if TRADED.search(rest) else []
    return edges, unread, lost


def analyse(edges, counted=None, max_cycle=3):
    """Circular share of the volume. `counted(party)` false = round trips of that party are reported but not counted (contracts on chain)."""
    counted = counted or (lambda _: True)
    weight = defaultdict(Decimal)
    for sender, receiver, amount in edges:
        weight[(sender, receiver)] += amount
    total = sum(weight.values(), Decimal(0))
    found = {"self": Decimal(0), "round_trip": Decimal(0), "cycle": Decimal(0), "uncounted": Decimal(0)}
    loops = []
    for (sender, receiver), amount in list(weight.items()):
        if sender == receiver:
            found["self" if counted(sender) else "uncounted"] += amount
            loops.append(([sender], amount))
            weight[(sender, receiver)] = Decimal(0)
    names = sorted({name for pair, amount in weight.items() if amount for name in pair})
    for size in range(2, max_cycle + 1):
        for first in names:
            for rest in permutations([n for n in names if n > first], size - 1):
                ring = [first, *rest]
                legs = list(zip(ring, ring[1:] + ring[:1], strict=True))
                low = min(weight[leg] for leg in legs)
                if low <= 0:
                    continue
                for leg in legs:
                    weight[leg] -= low
                key = "round_trip" if size == 2 else "cycle"
                found[key if all(counted(n) for n in ring) else "uncounted"] += low * size
                loops.append((ring, low))
    circular = found["self"] + found["round_trip"] + found["cycle"]
    share = circular / total * 100 if total else Decimal(0)
    pairs = defaultdict(Decimal)
    for sender, receiver, amount in edges:
        pairs[tuple(sorted((sender, receiver)))] += amount
    top = max(pairs.items(), key=lambda item: (item[1], item[0]), default=(None, Decimal(0)))
    return {"total": total, "circular": circular, "share": share, "parts": found, "loops": loops, "trades": len(edges),
            "top_pair": top[0], "top_pair_share": top[1] / total if total else Decimal(0)}
