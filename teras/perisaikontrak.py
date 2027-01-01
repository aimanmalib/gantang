"""Questions about a protection that a contract is said to have: the checked arithmetic of Solidity 0.8 and later, and a reentrancy guard. No code is read."""
import re

VERSION = re.compile(r"\b(?:solidity|solc|pragma|compiler(?:\s+version)?)\s*(?:version\s*|solidity\s*)?[\^~>=v ]*(\d+)\.(\d+)(?:\.(\d+|x))?", re.I)
FLOW = re.compile(r"\b(?:over|under)flow\w*", re.I)
RAW = re.compile(r"\bunchecked\b|\bassembly\b|\byul\b|\bcast\w*|\bdowncast\w*|\btruncat\w*|\buint(?:8|16|32|64|96|128)\b|\bbefore\b|\b(?:upgrad|migrat)\w*\s+from\b", re.I)
GUARDED = re.compile(r"\b(?:has|have|uses?|with|carries|got|adds?|added)\s+(?:a\s+|an\s+|the\s+)?(?:openzeppelin(?:['’]s)?\s+)?(?:re-?entrancy\s?guard|nonreentrant)\b"
                     r"|\bis\s+(?:marked\s+|protected\s+(?:by|with)\s+)?(?:a\s+)?(?:nonreentrant|re-?entrancy\s?guard\w*)\b"
                     r"|\bnonreentrant\s+(?:modifier\s+)?on\s+(?:all|every|each)\b", re.I)
LACKS = re.compile(r"\b(?:no|not|without|lacks?|missing|never|n['’]t\s+have)\b[^.?!]{0,25}\b(?:guard|nonreentrant)\b", re.I)
SAFE = re.compile(r"\b(?:safe|secure|enough|sufficient|protect\w*|prevent\w*|rule\s+out|guarantee\w*|stop)\b[^.!]*\?", re.I)


INTO = re.compile(r"\b(?:prevent|stop|against|block|protect\w*)\s+(?:\w+\s+){0,3}?re-?entran\w*[^.!]*\?", re.I)


def read(text):
    """(id of the matter, verdict, sentence) or None."""
    versions = {(int(m[1]), int(m[2])) for m in VERSION.finditer(text)}
    if FLOW.search(text) and len(versions) == 1 and versions.pop() >= (0, 8) and not RAW.search(text):
        held = "Yes, for ordinary arithmetic:" if SAFE.search(text) else "No, not in ordinary arithmetic:"
        return ("overflow", "no_findings", f"{held} since Solidity 0.8 an integer overflow or underflow reverts the transaction. "
                "It can still wrap silently inside an unchecked block, in inline assembly or when a value is cast to a smaller type, so look for those three.")
    if GUARDED.search(text) and not LACKS.search(text) and SAFE.search(text):
        lead = "Only for the functions that carry it." if INTO.search(text) else "No, not by itself."
        return ("reentrancy", "warnings", f"{lead} A reentrancy guard only stops calls back into the functions that carry it. "
                "Ether can still be drained through an unguarded function "
                "that shares the same balance, a wrong balance calculation, a missing balance update or missing access control, "
                "so update the balance before the transfer and check those too.")
    return None
