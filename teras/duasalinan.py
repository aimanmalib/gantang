"""Two copies of a text in one question: the one that is checked fails the hash, the other one may hold it. Then the words that differ are the change."""
import difflib
import re

from teras import meterai, patahbaris


def blocks(text):
    """Every text that stands between <<< and >>> (or BEGIN and END marks)."""
    return list(dict.fromkeys(found[1] or found[2] for found in meterai.MARKED.finditer(text)))


def changed(old, new):
    """"“30” became “60”", at most three changes, whole words."""
    one, two = old.split(), new.split()
    steps = [step for step in difflib.SequenceMatcher(None, one, two, autojunk=False).get_opcodes() if step[0] != "equal"]
    told = []
    for _, a, b, c, d in steps[:3]:
        before, after, lead = " ".join(one[a:b]), " ".join(two[c:d]), " ".join(one[max(0, a - 2):a])
        where = f" after “{lead}”" if lead else ""
        told.append(f"“{before}” became “{after}”{where}" if before and after else f"“{before}” was left out{where}" if before else f"“{after}” was added{where}")
    return "; ".join(told) + (f"; and {len(steps) - 3} more" if len(steps) > 3 else "")


def compared(text, content, claimed, most):
    """One sentence about the other copy when it does hold the one hash claimed and the checked copy does not, or ""."""
    others = [block for block in blocks(text) if block != content]
    if len(claimed) != 1 or len(others) != 1 or content is None:
        return ""
    def holds(data):
        return bool(meterai.hash_check(data, claimed[0], text).ok)
    if patahbaris.restored(others[0], holds, most) is None:
        return ""
    return f"The other copy in the question does have that hash, so the text checked was changed after it: {re.sub(r'\s+', ' ', changed(others[0], content))}."
