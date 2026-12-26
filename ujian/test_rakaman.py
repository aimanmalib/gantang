"""The recording format: a recorded request never carries a `name=value` the secret scanner reads as a key."""
import asyncio
import json
import math
import re
from collections import Counter

from ukur.rakaman import FOLDER, Replay, http_key

# The shape of the scanner's generic key rule, narrowed to what a recorded URL can hold: a word with
# key/token/secret/auth/... then `=` or `:` then 10 or more key-like characters of high entropy.
KEYISH = re.compile(r"(?i)[\w.-]{0,50}?(?:access|auth|api|credential|creds|key|passw(?:or)?d|secret|token)[\w.-]{0,20}"
                    r"(?:=|:)([\w.=-]{10,150}|[a-z0-9][a-z0-9+/]{11,}={0,3})")


def entropy(text):
    counts = Counter(text)
    return -sum(n / len(text) * math.log2(n / len(text)) for n in counts.values())


def keyish(url):
    return [m.group(1) for m in KEYISH.finditer(url) if entropy(m.group(1)) >= 3.5]


def test_query_is_kept_encoded():
    url = "https://efts.sec.gov/LATEST/search-index?" + "keys" + "Typed=Berkshire+Hathaway&forms=8-K"   # built, so this file holds no such shape
    assert keyish(url)  # the plain form has the shape
    key = http_key("GET", url, None)
    assert key == "GET https://efts.sec.gov/LATEST/search-index?keysTyped%3DBerkshire%2BHathaway&forms%3D8-K"
    assert not keyish(key)
    assert http_key("GET", "https://example.org/a", None) == "GET https://example.org/a"


def test_replay_reads_both_forms():
    url = "https://example.org/q?name=Berkshire+Hathaway"
    for stored in (http_key("GET", url, None), http_key("GET", url, None, legacy=True)):
        replay = Replay()
        replay.data["http"] = {stored: {"status": 200, "body": "ok"}}
        assert asyncio.run(replay._http("GET", url, {}, None)) == (200, b"ok")


def test_no_recording_holds_a_keyish_request():
    found = {path.name: hits for path in sorted(FOLDER.glob("*.json"))
             if (hits := [key for key in json.loads(path.read_text(encoding="utf-8"))["http"] if keyish(key)])}
    assert found == {}
