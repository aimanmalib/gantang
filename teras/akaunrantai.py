"""What an account proven on several chains is, in words: its kind, and its balance or nonce on one chain against the other."""
import re
from decimal import Decimal

from teras import evm, silang

STATE_WORD = re.compile(r"\b(balance|nonce)s?\b|\b(?:holds?|has|have|own)\b[^.?!]{0,30}\b(?-i:ETH|POL)\b", re.I)  # the figure a question compares instead of the code
MORE = re.compile(r"\b(?:(more|higher|larger|greater|bigger)|(less|fewer|lower|smaller))\b[^.?!]{0,60}\bthan\b", re.I)
FIGURE = re.compile(r"\W*(?:what|how much|how many|give|show|tell|list)\b(?!.*\b(?:same|equal|match\w*|differ\w*|consistent)\b)", re.I | re.S)


def title(chain):
    return {"arbitrum": "Arbitrum One"}.get(chain, chain.capitalize())


def listed(chains):
    names = [title(chain) for chain in chains]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def amount(raw, decimals):
    return f"{Decimal(raw).scaleb(-decimals):,.6f}".rstrip("0").rstrip(".")


def account_text(address, held, delegated, same):
    """(status, sentence) when the address is an account with a key that delegates its calls (EIP-7702) on at least one chain."""
    to = "; ".join(f"on {title(chain)} it delegates to the contract {target}" for chain, target in delegated.items())
    contracts = [item.chain for item in held if item.code_hash and item.chain not in delegated]
    bare = [item.chain for item in held if not item.code_hash]
    if contracts:
        return "contract on some chains only", f"No. {address} is a contract on {listed(contracts)}, but an account with a delegation (EIP-7702) elsewhere: {to}."
    kind = f"{address} is not a contract on {listed([item.chain for item in held])}: it is an account controlled by a key"
    if same:
        return "same delegated account", f"Yes, consistent: {kind}, with the same EIP-7702 delegation on each of them ({to})."
    return "delegation differs", f"No, the state is not the same. {kind}, and its EIP-7702 delegation differs: {to}" + (f"; on {listed(bare)} it has none." if bare else ".")


def state_text(address, held, question):
    """(status, whether the figures agree with the question, sentence) for a question about the balances or nonces, or None for any other."""
    if not (asked := STATE_WORD.search(question)):
        return None
    word = (asked[1] or "balance").lower()
    value = {item.chain: getattr(item, word) for item in held}
    order = [chain for chain in silang.chains_in(question) if chain in value] or list(value)
    told = {chain: f"{amount(value[chain], 18)} {evm.settings()['chains'][chain]['native']}" if word == "balance" else f"{value[chain]:,}" for chain in order}
    same = len(set(value.values())) == 1
    status = f"{word}s {'equal' if same else 'differ'}"
    if (more := MORE.search(question)) and len(order) == 2:
        first, second = order
        true = value[first] > value[second] if more[1] else value[first] < value[second]
        return status, true, f"{'Yes' if true else 'No'}. The {word} of {address} is {told[first]} on {title(first)} and {told[second]} on {title(second)}."
    if FIGURE.match(question):
        return status, same, f"The {word} of {address} is {' and '.join(f'{told[chain]} on {title(chain)}' for chain in order)}."
    return status, same, f"{'Yes' if same else 'No'}. The {word}s of {address} on {listed(order)} are {'equal' if same else 'not equal'}."
