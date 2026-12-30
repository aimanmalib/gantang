"""Weak points in Solidity source, found by rules on its text: functions are cut out by their braces and each rule looks at one function at a time.

Comments and strings are blanked first, so a word in them is never a finding. A rule reads what is written: it does not follow calls into other functions.
"""

import re
from dataclasses import dataclass

COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/|/\*.*\Z", re.S)
STRING = re.compile(r'"[^"\n]*"|\'[^\'\n]*\'')
HEAD = re.compile(r"\b(?:function\s+(\w+)|(constructor|fallback|receive)(?=\s*\())\s*(\([^)]*\))([^{};]*)([{;])|\bfunction\s*(\(\s*\))([^{};]*)([{;])")
PRAGMA = re.compile(r"\bpragma\s+solidity\s+([^;]{1,60});")
SENDS = re.compile(r"\.call\s*\{[^}]*\bvalue\s*:|\.call\.value\s*\(")
CALLS = re.compile(r"\.call\s*[({]|\.call\.value\s*\(|\.send\s*\(")
STATE = re.compile(r"\b[A-Za-z_]\w*(?:\s*\[[^\];]*\])+(?:\.\w+)?\s*(?:[-+*/]?=(?!=)|--|\+\+)|\bdelete\s+\w+\s*\[|(?:--|\+\+)\s*\w+\s*\[")
CHECKED = re.compile(
    r"\bmsg\.sender\s*(?:==|!=)|\btx\.origin\s*(?:==|!=)|(?:==|!=)\s*tx\.origin\b|\b_msgSender\s*\(\s*\)\s*(?:==|!=)|(?:==|!=)\s*_msgSender\s*\(|"
    r"\b_?(?:is|has|can|check|auth)\w*\s*\(\s*(?:\w+\s*,\s*)?(?:msg\.sender|_msgSender\s*\(\s*\))\s*\)|(?:==|!=)\s*(?:payable\s*\(\s*)?msg\.sender|\b_?(?:check(?:Owner|Role)|only\w+|authorize\w*|requireAuth)\s*\(|\bhasRole\s*\(|\[\s*msg\.sender\s*\]"
)
NO_CONTRACT = re.compile(r"\bmsg\.sender\s*(?:==|!=)\s*tx\.origin\b|\btx\.origin\s*(?:==|!=)\s*msg\.sender\b")   # keeps contracts out; says nothing about who may call
PLAIN = re.compile(
    r"\breturns\s*\([^)]*\)|\boverride\s*(?:\([^)]*\))?|\b(?:public|external|payable|virtual)\b|\s"
)  # what is left of a head after these is a modifier
LOCKED = re.compile(r"\b(?:nonReentrant|noReentran\w*|lock|mutex)\b")
POWER = re.compile(
    r"^(?:mint|_?set[A-Z]\w*|withdraw(?:All|Ether|ETH|Funds|Token\w*)|transferOwnership|changeOwner|setOwner|pause|unpause|kill|destroy|upgrade\w*|init(?:ialize)?|"
    r"emergency\w*|sweep\w*|rescue\w*|drain\w*)$"
)
RANDOM = re.compile(r"(?:block\.(?:timestamp|difficulty|prevrandao|number)|\bblockhash\s*\(|\bnow\b)")
PAYMENT = re.compile(r"\.(?:transfer|safeTransfer|send|sendValue|call)\s*[({]|\b_?(?:pay|send|transfer|distribute|refund|disburse|reward|payout)\w*\s*\(\s*[^)]*\[", re.I)
ARITHMETIC = re.compile(r"[\w\])]\s*(?:\+=|-=|\*=|[-+*](?![-+=]))\s*[\w(]")


@dataclass(frozen=True)
class Function:
    name: str
    inputs: str
    head: str  # visibility and modifiers
    body: str
    line: int


@dataclass(frozen=True)
class Finding:
    rule: str
    severity: str  # Critical | High | Medium | Low
    where: str
    line: int
    says: str


def blanked(source):
    """The source with comments and strings replaced by spaces of the same length, line breaks kept."""

    def spaces(match):
        return re.sub(r"[^\n]", " ", match.group())

    return STRING.sub(spaces, COMMENT.sub(spaces, source))


def functions(code):
    """Every function with a body. One pass over the braces, so a long file costs the same per character."""
    pairs, stack = {}, []
    for match in re.finditer(r"[{}]", code):
        if match.group() == "{":
            stack.append(match.start())
        elif stack:
            pairs[stack.pop()] = match.start()
    found, starts = [], [0, *(m.end() for m in re.finditer("\n", code))]
    row, heads = 0, list(HEAD.finditer(code))
    for at, match in enumerate(heads):
        opening = match.end() - 1
        if code[opening] != "{":
            continue
        while row + 1 < len(starts) and starts[row + 1] <= match.start():
            row += 1
        end = heads[at + 1].start() if at + 1 < len(heads) else len(code)   # a body that is never closed ends where the next function starts
        found.append(Function(match[1] or match[2] or "fallback", match[3] or "", match[4] or match[7] or "", code[opening + 1 : pairs.get(opening, end)], row + 1))
    return found


def compiler(code):
    """(pragma text, lowest version as a tuple) or ("", None)."""
    found = PRAGMA.search(code)
    number = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", found[1]) if found else None
    return (found[1].strip() if found else ""), tuple(int(part or 0) for part in number.groups()) if number else None


def is_open(function):
    """Anybody can call it, and nothing in it looks at who does. Any modifier counts as a check, because its text may stand in another file. Before Solidity 0.5 a
    function without a visibility was public."""
    return (
        not re.search(r"\b(?:internal|private|view|pure|constant)\b", function.head)
        and not PLAIN.sub("", function.head)
        and not CHECKED.search(NO_CONTRACT.sub(" ", function.body))
    )


def _reentrancy(function):
    for call in SENDS.finditer(function.body):
        if LOCKED.search(function.head):
            return None
        if STATE.search(function.body, call.end()):
            return Finding(
                "reentrancy",
                "High",
                function.name,
                function.line,
                f"{function.name}() sends ether before it updates its balances (reentrancy, SWC-107); update state first or add a reentrancy guard",
            )
    return None


def _destruct(function):
    if not re.search(r"\b(?:selfdestruct|suicide)\s*\(", function.body):
        return None
    if is_open(function):
        return Finding(
            "open_selfdestruct",
            "Critical",
            function.name,
            function.line,
            f"anybody can destroy the contract through {function.name}() (SWC-106); restrict it to the owner",
        )
    return Finding("selfdestruct", "Medium", function.name, function.line, f"{function.name}() can destroy the contract; whoever holds it can end it (SWC-106); remove it")


def _delegate(function):
    found = re.search(r"\b(\w+)\s*\.delegatecall\s*[({]", function.body)
    if found and re.search(rf"\baddress\b[^,)]*\b{found[1]}\b", function.inputs):
        level = "Critical" if is_open(function) else "High"
        return Finding(
            "delegatecall",
            level,
            function.name,
            function.line,
            f"{function.name}() runs code of an address the caller gives (delegatecall, SWC-112); allow known addresses only",
        )
    return None


def _origin(function):
    if re.search(r"\btx\.origin\s*(?:==|!=)|(?:==|!=)\s*tx\.origin\b", function.body) and not re.search(
        r"msg\.sender\s*==\s*tx\.origin|tx\.origin\s*==\s*msg\.sender", function.body
    ):
        return Finding(
            "tx_origin",
            "High",
            function.name,
            function.line,
            f"{function.name}() authorises with tx.origin (SWC-115), so a contract the owner calls can act as the owner (phishing); use msg.sender",
        )
    return None


def _open_power(function):
    if POWER.match(function.name) and function.name != "initialize" and is_open(function) and "constructor" not in function.head:
        return Finding(
            "access_control",
            "High",
            function.name,
            function.line,
            f"{function.name}() has no access control (SWC-105), so anybody can call it; add an owner or role check",
        )
    if function.name in ("init", "initialize") and is_open(function):
        return Finding(
            "open_initializer", "High", function.name, function.line, f"{function.name}() can be called by anybody and more than once; add an initializer guard"
        )
    return None


def _unchecked(function):
    for call in CALLS.finditer(function.body):
        before = re.split(r"[;{}]", function.body[max(0, call.start() - 200) : call.start()])[-1]
        after = function.body[call.start() :]
        end = after.find(";")
        if "=" not in before and not re.search(r"\b(?:require|assert|if|return)\b", before) and end >= 0:
            return Finding(
                "unchecked_call",
                "Medium",
                function.name,
                function.line,
                f"{function.name}() ignores the result of a low-level call (SWC-104), so a failed payment passes as done; require the success flag",
            )
    return None


def _randomness(function):
    for source in RANDOM.finditer(function.body):
        near = function.body[max(0, source.start() - 120) : source.end() + 120]
        if re.search(r"keccak256|sha3|%\s*\w|\brandom", near):
            return Finding(
                "weak_randomness",
                "Medium",
                function.name,
                function.line,
                f"{function.name}() draws randomness from block values (SWC-120), which a validator can influence; use a verifiable random function",
            )
    return None


def _signature(function):
    if re.search(r"\becrecover\s*\(", function.body) and not re.search(r"address\s*\(\s*0(?:x0)?\s*\)", function.body):
        return Finding(
            "ecrecover_zero",
            "Medium",
            function.name,
            function.line,
            f"{function.name}() does not refuse the zero address that ecrecover returns for a bad signature (SWC-117); require a signer that is not zero",
        )
    return None


def _loop(function):
    head = re.search(r"\bfor\s*\([^)]*?\b(\w+)\.length", function.body)
    if head and PAYMENT.search(function.body, head.end()):
        return Finding(
            "loop_payments",
            "Medium",
            function.name,
            function.line,
            f"{function.name}() pays everybody in one loop over a list without a limit (denial of service, SWC-113 and SWC-128), so one failing receiver or too much "
            "gas blocks all payments; let each user withdraw alone, or pay in batches of a fixed size",
        )
    if head and not re.search(rf"\b{head[1]}\b", function.inputs) and not re.search(r"\b(?:view|pure|constant)\b", function.head):
        return Finding(
            "unbounded_loop",
            "Medium",
            function.name,
            function.line,
            f"{function.name}() loops over a list that can grow without a limit (denial of service by the block gas limit, SWC-128); "
            "work through it in parts of a fixed size",
        )
    return None


RULES = (_reentrancy, _destruct, _delegate, _origin, _open_power, _unchecked, _randomness, _signature, _loop)
ORDER = ["Critical", "High", "Medium", "Low"]


def findings(source):
    """[Finding], the most severe first, and in the order of the source within one severity."""
    code = blanked(source)
    found = [hit for function in functions(code) if function.name != "constructor" for rule in RULES if (hit := rule(function))]
    pragma, version = compiler(code)
    if version and version < (0, 8, 0) and not re.search(r"\bSafeMath\b", code):
        if any(ARITHMETIC.search(function.body) for function in functions(code)):
            found.append(
                Finding(
                    "overflow",
                    "Medium",
                    "contract",
                    1,
                    f"compiled with Solidity {pragma}, where arithmetic can overflow silently (SWC-101); use 0.8 or SafeMath",
                )
            )
    if pragma and re.match(r"[\^>]", pragma):
        found.append(Finding("floating_pragma", "Low", "contract", 1, f"the compiler version is not fixed ({pragma}, SWC-103); set one exact version"))
    return sorted(found, key=lambda hit: ORDER.index(hit.severity))


def is_source(text):
    return bool(re.search(r"\bfunction\s*\w*\s*\([^)]*\)[^{;]*\{|\bcontract\s+\w+[^{;]*\{", text))
