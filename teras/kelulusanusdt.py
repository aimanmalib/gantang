"""Why a second approve() of the old Tether contract fails: it wants an allowance of zero before it sets another one."""
import re

TETHER = re.compile(r"\bUSDT\b|\bTether\b|0xdac17f958d2ee523a2206206994597c13d831ec7", re.I)
CALL = re.compile(r"\bapprove\s*\(\s*(?P<who>[\w.]{1,60})\s*,\s*(?P<sum>\d[\d_,]{0,30})\s*\)", re.I)
HELD = re.compile(r"\b(?:previous|existing|current|old|earlier|prior|remaining|active)\s+(?:non-?zero\s+)?(?:allowance|approval)\b(?:\s+(?:of|is"
    r"|was)\s+(?P<sum>\d[\d_,]{0,30}))?"
                  r"|\ballowance\b[^.?!]{0,30}\b(?:of|is|was|=)\s*(?P<more>\d[\d_,]{0,30})", re.I)
WHY = re.compile(r"\b(?:revert\w*|fail\w*|why|safe|remed\w+|fix)\b", re.I)
ELSEWHERE = re.compile(r"\b(?:polygon|arbitrum|optimism|base|bnb|bsc|avalanche|tron|solana)\b", re.I)


def whole(text):
    return int(re.sub(r"[_,]", "", text))


def read(question):
    """The answer for approve(spender, more than zero) on USDT with an allowance that is not used up, or None."""
    call, held = CALL.search(question), HELD.search(question)
    if not call or not held or not TETHER.search(question) or not WHY.search(question) or ELSEWHERE.search(question):
        return None
    now = whole(held["sum"] or held["more"]) if held["sum"] or held["more"] else None
    wanted = whole(call["sum"])
    if not wanted or now == 0:
        return None
    return (f"It reverts because USDT on Ethereum refuses to change one non-zero allowance into another: its approve() requires that the new amount or the current "
        f"allowance is 0, "
            f"a guard against the approval race, and here {f'{now:,}' if now else 'an earlier allowance'} is still active. Safe remedy: send approve({call['who']}, 0) first, "
            f"wait until it is confirmed, then approve({call['who']}, {wanted}) ({wanted / 10**6:,.6f}".rstrip("0").rstrip(".") + " USDT). "
            "In a contract, OpenZeppelin's SafeERC20.forceApprove does both steps. Approve only the amount needed, and check the router's address.")
