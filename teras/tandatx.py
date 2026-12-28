"""What a question asks about one transaction besides its risk grade (an approval, a sanctioned party, a failure, a published source), answered with yes or no."""
import re
from dataclasses import dataclass, field

from teras.silang import checksum

TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
APPROVAL = "0x8c5be1e5ebec7d5bd14f71427d1e84f3dd0314c0f7b2291e5b200ac8c7c3b925"
FOR_ALL = "0x17307eab39ab6107e8899845ad3d59bd9653f200f220920489ca2b5937696c31"
YES_NO = re.compile(r"(?:^|[.!?:,]\s+)(?:is|are|was|were|does|do|did|has|have)\b", re.I)
APPROVE = re.compile(r"\b(?:approv\w*|allowances?|setapprovalforall)\b", re.I)
UNLIMITED = re.compile(r"\b(?:unlimited|infinite|unbounded)\b", re.I)
SANCTION = re.compile(r"\b(?:sanction\w*|ofac)\b", re.I)
FAILED = re.compile(r"\b(?:fail\w*|revert\w*)\b", re.I)
WHAT = re.compile(r"\b(?:what|which|who|whom|how much)\b[^?]{0,120}\bapprov\w*", re.I)
DONE = re.compile(r"\b(?:succeed\w*|success\w*|(?:go|gone|went) through)\b", re.I)
SOURCE = re.compile(r"\b(?:verified|(?:published|open)[- ]source|source code|published)\b", re.I)
POISON = re.compile(r"\bpoison\w*", re.I)


@dataclass(frozen=True)
class Facts:
    subject: str           # "transaction 0x12…34 on Polygon"
    receipt: dict | None
    signals: set
    list_read: bool        # the sanctions list was read
    to_contract: bool
    names: dict = field(default_factory=dict)   # token contract in lower case -> its listed symbol


def short(address):
    return f"{address[:6]}…{address[-4:]}"


def token_of(log, names):
    """"SHIB (0x95aD…C4cE)" for a listed token, else the short address."""
    symbol, at = names.get(log["address"].lower()), short(checksum(log["address"].lower()[2:]))
    return f"{symbol} ({at})" if symbol else at


def open_approvals(receipt):
    """[(signal, event, spender)] of every approval without a limit."""
    found = []
    for log in (receipt or {}).get("logs") or []:
        topics = [topic.lower() for topic in log["topics"]]
        if len(topics) != 3 or topics[0] not in (APPROVAL, FOR_ALL) or not int(topics[2], 16):
            continue
        value = int(log["data"], 16) if len(log["data"]) > 2 else 0
        if value and (topics[0] == FOR_ALL or value >= 2**255):
            found.append(("approval_for_all" if topics[0] == FOR_ALL else "unlimited_approval", log, f"0x{topics[2][-40:]}"))
    return found


def to_wallets(seen, receipt, bare, names):
    """The signals [(name, detail)] with an open approval to an ordinary wallet named as such: a wallet can take the tokens at any moment, no contract rule binds it."""
    out = dict(seen)
    for name, log, spender in open_approvals(receipt):
        if spender in bare and name in out:
            what = "control over every NFT of" if name == "approval_for_all" else "unlimited approval of token"
            out[f"{name}_to_wallet"] = (f"{what} {token_of(log, names)} {'given ' if name == 'approval_for_all' else ''}to {short(checksum(spender[2:]))}, an ordinary wallet "
                                        "without contract code, the usual pattern of approval phishing")
            del out[name]
    return list(out.items())


def approvals(logs, names=None):
    """([every approval in words], [the ones without a limit]). An event with amount zero, or to the zero address, takes an approval back and is not one."""
    given, wide = [], []
    for log in logs:
        topics = [topic.lower() for topic in log["topics"]]
        if len(topics) < 3 or topics[0] not in (APPROVAL, FOR_ALL) or not int(topics[2], 16):
            continue
        value = int(log["data"], 16) if len(log["data"]) > 2 else 0
        token, spender = token_of(log, names or {}), short(checksum(topics[2][-40:]))
        if topics[0] == FOR_ALL or len(topics) == 4:
            said = f"{'every NFT' if topics[0] == FOR_ALL else 'one NFT'} of {token} to {spender}"
            value = value if topics[0] == FOR_ALL else 1
            endless = topics[0] == FOR_ALL
        else:
            endless = value >= 2**255
            said = f"{'an unlimited' if endless else 'a limited'} amount of token {token} to {spender}"
        if value:
            given.append(said)
            wide += [said] if endless else []
    return list(dict.fromkeys(given)), list(dict.fromkeys(wide))


def about_approvals(question, facts):
    logs = facts.receipt.get("logs") or []
    given, wide = approvals(logs, facts.names)
    moved = sum(log["topics"][0].lower() == TRANSFER for log in logs if log["topics"])
    held = f"its receipt holds {moved} token transfer{'' if moved == 1 else 's'}" if moved else "its receipt holds no token transfer either"
    endless = bool(UNLIMITED.search(question))
    if found := wide if endless else given:
        return f"Yes: {facts.subject} approves {'; '.join(found[:3])}{f' and {len(found) - 3} more' if len(found) > 3 else ''}."
    if endless and given:
        return f"No: {facts.subject} gives no unlimited approval, only {'; '.join(given[:3])}."
    return f"No: there is no {'unlimited ' if endless else ''}token approval in {facts.subject}; {held}."


def asked(question, facts):
    """The sentences that answer what is asked with yes or no, "" when the question only asks for the risk."""
    if WHAT.search(question) and facts.receipt:
        told = about_approvals(question, facts).split(": ", 1)[1]
        return told[0].upper() + told[1:]
    if not YES_NO.search(question):
        return ""
    out, seen = [], facts.receipt
    needs = [name for name, pattern in (("approvals", APPROVE), ("the outcome", FAILED), ("the outcome", DONE)) if pattern.search(question)]
    if needs and not seen:
        return f"Cannot tell about {needs[0]}: {facts.subject} has no receipt yet."
    if APPROVE.search(question):
        out.append(about_approvals(question, facts))
    if SANCTION.search(question):
        hit = "sanctioned_address" in facts.signals
        out.append(f"{'Yes' if hit else 'No'}: {'an' if hit else 'no'} address in {facts.subject} is on the OFAC sanctions list." if hit or facts.list_read else
                   f"Cannot tell whether an address in {facts.subject} is sanctioned: the OFAC list could not be read.")
    if FAILED.search(question) or DONE.search(question):
        good = seen.get("status") != "0x0"
        out.append(f"{'Yes' if good == bool(DONE.search(question)) else 'No'}: {facts.subject} {'succeeded' if good else 'failed'}.")
    if SOURCE.search(question):
        shown = facts.to_contract and "unpublished_code" not in facts.signals
        out.append(f"{'Yes' if shown else 'No'}: the receiver of {facts.subject} is "
                   f"{'a contract with published source' if shown else 'a contract without published source' if facts.to_contract else 'no contract'}"
                   f"{' on Sourcify' if facts.to_contract else ''}.")
    if POISON.search(question):
        hit = "poisoning" in facts.signals
        out.append(f"{'Yes' if hit else 'No'}: {facts.subject} holds {'a' if hit else 'no'} zero-value token transfer in the name of somebody else.")
    return " ".join(out)
