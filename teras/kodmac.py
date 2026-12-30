"""A message with a shared secret: the HMAC of the quoted text is worked out with the key in the question and set beside the tag given."""
import hashlib
import hmac
import re

NAMED = re.compile(r"\bhmac[\s_-]*(?:\(?\s*(?:with\s+)?(sha3?[\s_-]?\d{1,3}(?:[-_]\d{3})?|md5)\)?)?", re.I)
HEX = r"(?:0x)?([0-9a-fA-F]{%s})(?![\w+/=-])"
KEY = re.compile(r"\b(?:key|secret)\b[^.;?\"“']{0,40}?(?<![\w+/=-])" + HEX % "16,256" + r"(\s*\((?:hex|ascii|text|utf-?8)[^)]*\))?", re.I)
QUOTED_KEY = re.compile(r"\b(?:key|secret)\b[\s:=]*(?:is\s+)?[\"“'`]([^\"”'`\n]{1,200})[\"”'`]", re.I)
TAG = re.compile(r"\b(?:tag|mac|hmac|digest|code|signature)\b[^.;?\"“]{0,40}?(?<![\w+/=-])" + HEX % "32,128", re.I)
HOW = {"sha1": "sha1", "sha224": "sha224", "sha256": "sha256", "sha384": "sha384", "sha512": "sha512", "md5": "md5", "sha3256": "sha3_256", "sha3512": "sha3_512"}


def read(question):
    """(hash function, key as bytes, tag in small letters, whether the key was hex, question without key and tag), or None when one of them is missing."""
    named = NAMED.search(question)
    if not named:
        return None
    how = HOW.get(re.sub(r"[\s_-]", "", named[1] or "sha256").lower())
    key, quoted = KEY.search(question), QUOTED_KEY.search(question)
    if not how or not (key or quoted):
        return None
    span = quoted.span(1) if quoted else key.span(1)
    text = question[:span[0]] + " " * (span[1] - span[0]) + question[span[1]:]
    tag = next((m for m in TAG.finditer(text) if len(m[1]) == hashlib.new(how).digest_size * 2), None)
    if tag is None:   # no word names it: the one value of the right length
        others = [m for m in re.finditer(r"(?<![\w+/=-])" + HEX % "32,128", text) if len(m[1]) == hashlib.new(how).digest_size * 2]
        if len(others) != 1:
            return None
        tag = others[0]
    raw = not quoted and not re.search(r"ascii|text|utf", key[2] or "", re.I) and len(key[1]) % 2 == 0
    secret = bytes.fromhex(key[1]) if raw else (quoted[1] if quoted else key[1]).encode()
    return how, secret, tag[1].lower(), raw, text[:tag.start(1)] + " " * len(tag[1]) + text[tag.end(1):]


def quoted(text):
    """The one passage in double quotes, when no word such as "message" stands before it."""
    found = {a or b for a, b in re.findall(r"\"([^\"]+)\"|“([^”]+)”", text)}
    return found.pop() if len(found) == 1 else None


def worked(how, secret, data):
    return hmac.new(secret, data, how).hexdigest()
