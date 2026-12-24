"""Which words of a question the reading rules know. An unknown word may change what an amount means, so it lowers the confidence."""
import re
from functools import cache

from teras.kala import tells_of_the_past
from teras.soalan import sentences, tokens
from teras.tetapan import words

WORD = re.compile(r"[A-Za-z][A-Za-z'’-]*")
# "Acme billed us": a name at the start of a sentence.
NAME_FIRST = re.compile(r"\s*(?:&\s*)?(?:[A-Z]|(?:has |have )?(?:invoiced|billed|charged|sent)\b)")
GOODS_BEFORE_PRICE = re.compile(r"(?:\s+[a-z][a-z-]*){1,3}(?=\s*(?:\bat\b|@|x\b|×|\bfor\b|,|\(|=|:)\s*[^\w\s]?\s?\d)", re.I)
# "the plumber billed", "the caterer's invoice": who sent the bill.
WHO_BILLED = re.compile(r"\s+(?:\w+\s+)?(?:billed|invoiced|charged)\b", re.I)
MOST_NAMED = 3  # unknown words given in the reply


@cache
def _known():
    lists = {name: frozenset(text.split()) for name, text in words().items()}
    return lists["general"] | lists["goods"], lists["payment"] | lists["goods"], lists["reduction"] | lists["goods"]


def unknown(text, payments, reductions=frozenset()):
    """Words outside the lists, in order. `payments` are the sentences that give the amount of a payment; they have a list of their own,
    and so have `reductions`, the sentences that give a credit or a discount."""
    general, payment, reduction = _known()
    plain = list(text)
    for token in tokens(text):
        end = token.end
        if token.kind == "quantity" and (goods := GOODS_BEFORE_PRICE.match(text, end)):
            end = goods.end()
        plain[token.start:end] = " " * (end - token.start)
    plain, shouted, found = "".join(plain), text.upper() == text, []
    for start, stop in sentences(text):
        if text[start:stop].rstrip().endswith("?") and not any(char.isdigit() for char in text[start:stop]):
            continue  # "Can you double check?" gives no figure and tells nothing about one
        known = payment if text[start:stop] in payments else reduction if text[start:stop] in reductions else general
        # "Issued by Easter", "issued EOM": in a payment or reduction that is not in the past a capital may begin a time, unless the text gives the name elsewhere too.
        others = None if known is general or tells_of_the_past(text[start:stop]) else text[:start] + " " + text[stop:]
        for index, match in enumerate(WORD.finditer(plain, start, stop)):
            word = match.group()
            named = word[0].isupper() and not shouted and (index or NAME_FIRST.match(plain, match.end()) or word.endswith(("'s", "’s")))
            if named and index and others is not None and word not in others:
                named = False
            low = word.lower().replace("’", "'").strip("'-")
            sender = low.endswith("'s") or (re.search(r"\b(?:the|our|a|an)\s+(?:\w+\s+)?$", plain[max(start, match.start() - 30):match.start()], re.I)
                                            and WHO_BILLED.match(plain, match.end()))
            if not (named or sender or low in known):
                found.append(low)
                if len(found) == MOST_NAMED:
                    return found
    return found
