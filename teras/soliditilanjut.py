"""More weak points in Solidity source than teras/solidity.py looks for: signatures that can be used twice, swaps without a minimum, tokens taken from an address
the caller names, prices of one pool, payments open to anybody. Also what protects a function, for the answer that finds nothing."""
import re
from functools import cache

import yaml

from teras.keadaankontrak import one_way, reopened
from teras.solidity import LOCKED, ORDER, PLAIN, SENDS, Finding, blanked, functions, is_open
from teras.solidity import findings as first_rules
from teras.tetapan import ROOT

VIEW = re.compile(r"\b(?:view|pure|constant|internal|private)\b")
SIGNED = re.compile(r"\becrecover\s*\(|\.?\brecover\s*\(|\bisValidSignature\w*\s*\(", re.I)
USED = re.compile(r"\w*(?:nonce|used|claimed|spent|processed|executed|redeemed|consumed|invalidat)\w*", re.I)
SWAP = re.compile(r"\bswapExact\w+\s*(?:\{[^}]*\}\s*)?\(\s*[^,()]+(?:\([^()]*\))?\s*,\s*0\s*,|\bamountOutMin\w*\s*[:=]\s*0\b|\bswapExactETH\w+\s*\{[^}]*\}\s*\(\s*0\s*,")
TAKES = re.compile(r"\.\s*(?:safeT|t)ransferFrom\s*\(\s*(?:\w+\s*,\s*)??(\w+)\s*,")
IGNORED_APPROVAL = re.compile(r"(?:^|[;{}])\s*(?:IERC20\s*\(\s*\w+\s*\)|\w+)\s*\.\s*approve\s*\((?:[^;()]|\([^()]*\))*\)\s*;")
APPROVES = re.compile(r"\b(?:(?:require|assert)\s*\(|bool\s+\w+\s*=)\s*(?:IERC20\s*\(\s*\w+\s*\)|\w+)\s*\.\s*approve\s*\(\s*(\w+)\s*,")
IGNORED = re.compile(r"(?:^|[;{}])\s*(?:IERC20\s*\(\s*\w+\s*\)|\w+)\s*\.\s*transfer(?:From)?\s*\((?:[^;()]|\([^()]*\))*,(?:[^;()]|\([^()]*\))*\)\s*;")
SPOT = re.compile(r"\bgetReserves\s*\(|\bslot0\s*\(|\bgetAmountsOut\s*\(|\bbalanceOf\s*\(\s*(?:address\s*\(\s*)?(?:pair|pool|lp)\w*", re.I)
PRICED = re.compile(r"price|\bcollateral\w*|\bborrow\w*|\bvalue\w*\s*=|\bmint\w*|\bliquidat\w*", re.I)
FEED = re.compile(r"\blatestAnswer\s*\(|\blatestRoundData\s*\(")
FRESH = re.compile(r"\bupdatedAt\b|\bblock\.timestamp\s*-|\bstale\w*|\bheartbeat\b", re.I)
PAYS = re.compile(r"\.\s*(?:transfer|send)\s*\(\s*(\w+)\s*\)|\.call\s*\{\s*value\s*:\s*(\w+)\s*\}|\.call\.value\s*\(\s*(\w+)\s*\)")
ALL_OUT = re.compile(r"(?:\.\s*(?:transfer|send)\s*\(|\bvalue\s*:|\.value\s*\()\s*(?:payable\s*\(\s*)?address\s*\(\s*this\s*\)\s*\.\s*balance")
OWNS = re.compile(r"(?<![\w.])_?(?:owner|admin|governor|governance|minter|operator)\s*=(?!=)")
UNCHECKED = re.compile(r"\bunchecked\s*\{([^{}]*)\}")
TAKEN = re.compile(r"-=|(?<![-\w])\w[\w\].\[]*\s*-\s*\w|(?:\+=|\*=)")
LIMIT = re.compile(r"\b(?:require|if|assert)\s*\([^;]*(?:>=?|<=?)")
ORDERED = re.compile(r"(?<![\w.])\(?\s*[\w.\[\]]+\s*/\s*[\w.\[\]]+\s*\)?\s*\*\s*\w")
EQUAL = re.compile(r"\baddress\s*\(\s*this\s*\)\s*\.\s*balance\s*(?:==|!=)|(?:==|!=)\s*address\s*\(\s*this\s*\)\s*\.\s*balance")
PACKED = re.compile(r"\babi\.encodePacked\s*\(([^;]*?)\)\s*\)")
VALUE_LOOP = re.compile(r"\b(?:for|while)\s*\([^{]*\{[^}]*\bmsg\.value\b")
SCALAR = re.compile(r"(?:^|[;{}])\s*(\w+)\s*(?:=(?!=)|-=|\+=)")
SHOWN = re.compile(r"\b(?:public|external)\b")
MODIFIER = re.compile(r"\b(only\w+|requiresAuth|auth|whenNotPaused|initializer|nonReentrant)\b")


def _said(rule, severity, function, text):
    return Finding(rule, severity, function.name, function.line, f"{function.name}() {text}")


def _params(function, kind):
    return re.findall(rf"\b{kind}\w*(?:\s+(?:payable|memory|calldata))*\s+(\w+)", function.inputs)


def _replay(f):
    if SIGNED.search(f.body) and not USED.search(f.body):
        return _said("replay", "High", f, "accepts the same signature again (signature replay, SWC-121), because nothing marks it as used; sign a nonce, the chain id and the "
                     "contract address, and mark the nonce as used")


def _slippage(f):
    if SWAP.search(f.body):
        return _said("slippage", "High", f, "swaps with a minimum output of 0 (no slippage protection, SWC-114), so a sandwich attack can take most of the value; "
                                            "let the caller "
                     "give a minimum output and a deadline")


def _taken_from(f):
    if (m := TAKES.search(f.body)) and m[1] in _params(f, "address") and not PLAIN.sub("", f.head) and not re.search(rf"\b{m[1]}\s*==\s*msg\.sender"
        rf"|msg\.sender\s*==\s*{m[1]}\b", f.body):
        return _said("arbitrary_from", "High", f, f"takes tokens from any address the caller names ({m[1]}), so everybody who approved the contract can be robbed; take them "
                     "from msg.sender only")


def _ignored_transfer(f):
    if IGNORED.search(f.body):
        return _said("unchecked_transfer", "Medium", f, "ignores the result of an ERC-20 transfer (SWC-104), so a token that returns false passes as paid; use SafeERC20 or "
                     "require the result")


def _approval(f):
    if IGNORED_APPROVAL.search(f.body):
        return _said("approval", "Low", f, "ignores the result of approve(), so a token that returns false leaves the allowance as it was and nobody notices; use "
                     "SafeERC20.forceApprove()")
    if (m := APPROVES.search(f.body)) and not re.search(r"\b(?:safe|force)(?:Increase|Decrease)?(?:Approve|Allowance)\w*\s*\(", f.body):
        given = _params(f, "address")
        open_to = f"; it also approves whatever {m[1]} the caller names" if m[1] in given else ""
        return _said("approval", "Medium", f, "requires a true from approve(), so it reverts for tokens such as USDT that return nothing or refuse to change an allowance "
                     f"that is not zero, and a new allowance can be spent on top of the old one (approval race, SWC-114){open_to}; use SafeERC20.forceApprove(), "
                     "approve the exact amount and reset it to 0 after use" + (f", and allow only known addresses as {m[1]}" if open_to else ""))


def _spot(f):
    if (m := SPOT.search(f.body)) and (PRICED.search(f.body) or PRICED.search(f.name)):
        return _said("oracle", "High", f, f"takes its price from the current state of one pool ({m[0].split('(')[0].strip()}), which a flash loan can move inside one "
                     "transaction (price oracle manipulation); use a time-weighted average price or a decentralised feed")


def _stale(f):
    if FEED.search(f.body) and not FRESH.search(f.body):
        return _said("stale_price", "Medium", f, "does not check how old the price of the feed is, so a stale price is used; check updatedAt against a maximum age")


def _open_payment(f):
    if not is_open(f):
        return None
    amounts = {name for m in PAYS.finditer(f.body) for name in m.groups() if name}
    if ALL_OUT.search(f.body) or amounts & set(_params(f, "uint")):
        return _said("open_payment", "Critical", f, "lets anybody send away the ether of the contract, because nothing checks the caller (missing access control, SWC-105); "
                     "restrict it to the owner, or to the balance of the caller")


def _open_owner(f):
    if OWNS.search(f.body) and is_open(f):
        return _said("open_owner", "Critical", f, "lets anybody change the owner (missing access control, SWC-105); restrict it to the current owner")


def _wraps(f):
    for block in UNCHECKED.finditer(f.body):
        if TAKEN.search(block[1]) and not LIMIT.search(f.body):
            return _said("unchecked_math", "High", f, "calculates in an unchecked block without testing the amount (integer underflow or overflow, SWC-101), so a "
                                                      "balance can wrap "
                         "around; test the amount first or remove the unchecked block")


def _precision(f):
    if ORDERED.search(f.body):
        return _said("precision", "Medium", f, "divides before it multiplies, so the rounding loses value; multiply first and divide last")


def _equality(f):
    if EQUAL.search(f.body):
        return _said("strict_balance", "Medium", f, "compares its ether balance with == (SWC-132), so ether that somebody forces in blocks it for good; count deposits in a "
                     "variable or compare with >=")


def _collision(f):
    if (m := PACKED.search(f.body)) and len({name for kind in ("string", "bytes(?!\\d)") for name in _params(f, kind)} & set(re.findall(r"\w+", m[1]))) > 1:
        return _said("packed_collision", "Medium", f, "hashes several values of variable length with abi.encodePacked (SWC-133), so different inputs can give the "
                                                      "same hash; use "
                     "abi.encode")


def _value_loop(f):
    if VALUE_LOOP.search(f.body):
        return _said("value_in_loop", "High", f, "counts msg.value again in every turn of a loop, so one payment is credited many times; add up what was used and "
                                                 "compare it once")


def _late_scalar(f):
    """Reentrancy where the state is one variable and no mapping."""
    if LOCKED.search(f.head) or not (call := SENDS.search(f.body)):
        return None
    late = {m[1] for m in SCALAR.finditer(f.body, f.body.find(";", call.end()))} - {"ok", "success", "sent"}
    if any(not re.search(rf"\b(?:u?int\d*|bool|address|bytes\d*|string)(?:\s+\w+)?\s+{name}\b", f.body + f.inputs) for name in late):
        return _said("reentrancy", "High", f, "sends ether before it updates its state (reentrancy, SWC-107); update state first or add a reentrancy guard")


def _callback(f):
    m = re.search(r"\b_safeMint\s*\(", f.body)
    if m and not LOCKED.search(f.head) and re.search(r"(?:\+\+|--|[-+]?=(?!=))", f.body[m.end():]):
        return _said("callback", "Medium", f, "calls the receiver through _safeMint before it updates its state (reentrancy, SWC-107); update state first or add a reentrancy "
                     "guard")


RULES = (_replay, _slippage, _taken_from, _ignored_transfer, _approval, _spot, _stale, _open_payment, _open_owner, _wraps, _precision, _equality, _collision, _value_loop,
         _late_scalar, _callback)
COVERS = {"open_payment": {"access_control", "unchecked_call"}, "open_owner": {"access_control"}, "replay": {"ecrecover_zero"}}   # the wider finding says it all


def findings(source):
    """[Finding] of both sets of rules, the most severe first."""
    found = first_rules(source)
    for function in functions(blanked(source)):
        if function.name == "constructor" or VIEW.search(function.head) and not SPOT.search(function.body) and not FEED.search(function.body):
            continue
        for rule in RULES:
            hit = rule(function)
            if hit and not any(old.rule == hit.rule and old.where == hit.where for old in found):
                found = [old for old in found if old.where != hit.where or old.rule not in COVERS.get(hit.rule, ())] + [hit]
    found += reopened(source)
    return sorted(found, key=lambda hit: ORDER.index(hit.severity))


def guards(source):
    """What protects the functions that can be called from outside, in words; at most three."""
    said = []
    for f in functions(blanked(source)):
        if VIEW.search(f.head) and not SHOWN.search(f.head):
            continue
        if m := MODIFIER.search(f.head):
            said.append(f"{f.name}() is guarded by {m[1]}")
        call = SENDS.search(f.body)
        if call and re.search(r"[-+]?=(?!=)", f.body[:call.start()]):
            said.append(f"{f.name}() updates its state before it sends ether")
        if call and re.search(r"\brequire\s*\(\s*\w+|\bif\s*\(\s*!", f.body[call.end():]):
            said.append("the result of the call is checked")
        if SIGNED.search(f.body) and USED.search(f.body):
            said.append("a signature works only once")
        if re.search(r"\brequire\s*\([^;]*\[\s*msg\.sender\s*\]\s*>=", f.body):
            said.append("the balance of the caller is checked")
    if one_way(source):
        said.insert(0, "every step accepts one state only, so a finished one cannot start again")
    return list(dict.fromkeys(said))[:3]


@cache
def _names():
    return yaml.safe_load((ROOT / "config" / "solidity.yaml").read_text(encoding="utf-8"))["names"]


def named(rule):
    """The usual name of a weakness, for the head of an answer."""
    return _names()[rule]


def parted(says):
    """(the weakness, its repair) of a finding."""
    head, _, tail = says.rpartition("; ")
    return (head, tail) if head else (says, "")
