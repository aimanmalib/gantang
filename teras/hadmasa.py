"""A check that is described, not measured: how long the reply took against the time the monitor waits, and the status that came in the end."""
import re
from decimal import Decimal

from teras.janji import seconds, shown

TIME = r"(?<![\d.])(\d+(?:\.\d+)?)\s*[- ]?(ms|milliseconds?|s|secs?|seconds?|minutes?|mins?)\b"
WAITS = re.compile(rf"\b(?:times?-?\s?out|waits?|gives?\s+up|patience|allows?|limit)\b[^.;?\d]{{0,30}}?{TIME}"
                   rf"|{TIME}\s+(?:monitor\s+|probe\s+|check\s+|client\s+|request\s+)?(?:time-?\s?out|limit)\b", re.I)
TAKES = re.compile(rf"\b(?:takes?|took|taking|needs?|needed|arriv\w+|answers?|answered|responds?|responded|replies|replied|response\s+time|returned"
        rf"|returns?)\b[^.;?\d]{{0,30}}?{TIME}"
                   rf"|\bafter\s+{TIME}", re.I)
CODE = re.compile(r"(?<![\w.,-])([1-5]\d\d)(?!\s*(?:ms|milli|s\b|sec|min)|[\d%]|[.,]\d)")
STAGES = {"TCP": re.compile(r"\bTCP\b[^.;?]{0,40}?\b(succe\w+|works?|connects?|ok|opens?|fail\w*|refused)\b", re.I),
          "TLS": re.compile(r"\bTLS\b[^.;?]{0,40}?\b(succe\w+|works?|completes?|ok|fine|fail\w*)\b", re.I)}
ASKS = re.compile(r"\b(?:availab\w+|up|down|classif\w+|status|healthy|count\w*|outage|uptime|state)\b[^?]*\?", re.I)
RETRIES = re.compile(r"\b(?:retr(?:y|ies|ied)|second\s+(?:try|attempt)|average|median|yesterday|p\d\d)\b", re.I)


def only(found):
    held = [part for part in found.groups() if part]
    return seconds(held[0], held[1])


def read(text):
    """(sentence, whether the check counts as up, status code or None, milliseconds) or None."""
    waits = list(WAITS.finditer(text))
    if len(waits) != 1 or not ASKS.search(text) or RETRIES.search(text):
        return None
    rest = text[:waits[0].start()] + " ; " + text[waits[0].end():]
    took, codes = list(TAKES.finditer(rest)), set(CODE.findall(rest))
    if len(took) != 1 or len(codes) > 1 or len(re.findall(rf"(?<!\w){TIME}", rest)) != 1:
        return None
    lasted, limit, code = only(took[0]), only(waits[0]), int(codes.pop()) if codes else None
    if not limit:
        return None
    ways = [(name, found[1].lower()) for name, form in STAGES.items() if (found := form.search(text))]
    if any(word.startswith(("fail", "refus")) for _, word in ways):
        return None
    reached = f" {' and '.join(name for name, _ in ways)} work{'s' * (len(ways) == 1)}, so the server is reachable; it is too slow, not offline." if ways else ""
    size, most = (f"{shown(value, 3)} s" for value in (lasted, limit))
    late = f" The {code} that comes afterwards does not count." if code and code < 400 else ""
    if lasted > limit:
        text = f"Down for this monitor: the reply takes {size}, longer than the {most} timeout, so the check fails as a timeout.{late}{reached}"
        return text, False, code, int(lasted * 1000)
    if code is None:
        return None
    if code >= 500:
        return f"Down: the reply comes in {size}, inside the {most} timeout, but HTTP {code} is a server error.", False, code, int(lasted * 1000)
    if code >= 400:
        return f"Up but refusing: HTTP {code} comes in {size}, inside the {most} timeout; the server works and rejects this request.", True, code, int(lasted * 1000)
    near = " It is slow, close to the limit." if lasted * Decimal(2) > limit else ""
    return f"Up: HTTP {code} comes in {size}, inside the {most} timeout.{near}", True, code, int(lasted * 1000)
