"""The recording format: a recorded request never carries a `name=value` the secret scanner reads as a key."""
import asyncio
import json
import math
import re
from collections import Counter
from urllib.parse import unquote

from ukur.rakaman import FOLDER, Replay, http_key

# The shape of the scanner's generic key rule, narrowed to what a recorded URL can hold: a word with
# key/token/secret/auth/... then `=` or `:` then 10 or more key-like characters of high entropy.
KEYISH = re.compile(r"(?i)[\w.-]{0,50}?(?:access|auth|api|credential|creds|key|passw(?:or)?d|secret|token)[\w.-]{0,20}"
                    r"(?:=|:)([\w.=-]{10,150}|[a-z0-9][a-z0-9+/]{11,}={0,3})")


def entropy(text):
    counts = Counter(text)
    return -sum(n / len(text) * math.log2(n / len(text)) for n in counts.values())


def keyish(url):
    """Read plain and percent-decoded, as the scanner does."""
    return [m.group(1) for text in (url, unquote(url)) for m in KEYISH.finditer(text) if entropy(m.group(1)) >= 3.5]


NAME = "+".join(("Acme", "Widget", "Trading"))  # built here and below, so this file holds no such shape itself
SEARCH = "https://example.org/search?" + "keys" + "Typed=" + NAME + "&forms=8-K"


def test_query_is_kept_as_words():
    assert keyish(SEARCH)                                          # the plain form has the shape
    assert keyish(SEARCH.replace("=", "%3D").replace("+", "%2B"))  # so does the percent-encoded one: scanners decode it
    key = http_key("GET", SEARCH, None)
    assert key == "GET https://example.org/search?keysTyped Acme Widget Trading&forms 8-K"
    assert not keyish(key)
    assert http_key("GET", "https://example.org/a", None) == "GET https://example.org/a"


def test_replay_reads_both_forms():
    for stored in (http_key("GET", SEARCH, None), http_key("GET", SEARCH, None, plain=True)):
        replay = Replay()
        replay.data["http"] = {stored: {"status": 200, "body": "ok"}}
        assert asyncio.run(replay._http("GET", SEARCH, {}, None)) == (200, b"ok")


def test_no_recording_holds_a_keyish_request():
    found = {path.name: hits for path in sorted(FOLDER.glob("*.json"))
             if (hits := [key for key in json.loads(path.read_text(encoding="utf-8"))["http"] if keyish(key)])}
    assert found == {}
