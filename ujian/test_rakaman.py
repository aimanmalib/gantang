"""The recording format: a recorded request never carries a `name=value` the secret scanner reads as a key."""
import asyncio
import json
import math
import re
from collections import Counter
from urllib.parse import unquote

from skrip.rakam import PAPER, UNREAD_PAPERS, slim_papers
from teras import makalah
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


def test_a_paper_reply_keeps_what_the_service_reads_and_names_what_was_cut():
    paper = {"id": "1", "source": "MED", "title": "On rain", "doi": "10.1000/rain", "pubYear": "2024", "abstractText": "Rain falls.", "citedByCount": 3, "pmid": "1",
             "isOpenAccess": "Y", "authorString": "Doe J.", "journalInfo": {"volume": "2", "journal": {"title": "Weather", "issn": "1"}},
             "pubTypeList": {"pubType": ["Retracted Publication"]}, "grantsList": {"grant": []},
             "authorList": {"author": [{"lastName": "Doe", "firstName": "Jo", "initials": "J", "fullName": "Doe J", "authorAffiliationDetailsList": {}}]}}
    report = {"id": "2", "source": "PPR", "title": "On snow", "authorString": "Roe A.", "bookOrReportDetails": {"publisher": "Preprints", "yearOfPublication": 2024}}
    body = {"version": "6.9", "hitCount": 532, "resultList": {"result": [paper, report]}}
    unread = {**body, "resultList": {"result": [paper, {"id": UNREAD_PAPERS[0], "title": "Not read"}, report]}}
    http = {"GET https://www.ebi.ac.uk/europepmc/a": {"status": 200, "body": json.dumps(body)},
            "GET https://www.ebi.ac.uk/europepmc/b": {"status": 200, "body": json.dumps(unread)},
            "GET https://api.crossref.org/works": {"status": 200, "body": "as received"}, "GET https://www.ebi.ac.uk/europepmc/c": {"status": 503, "body": "busy"}}
    slim_papers(http, [])
    whole, cut, other, down = http.values()
    assert makalah.europe_pmc(json.loads(whole["body"])) == makalah.europe_pmc(json.loads(cut["body"])) == makalah.europe_pmc(body)
    assert "left_out" not in whole and cut["left_out"].startswith(f"1 of the 3 results, {UNREAD_PAPERS[0]}:")
    assert "Affiliation" not in whole["body"] and "grantsList" not in whole["body"]
    assert (other["body"], down["body"]) == ("as received", "busy")


def test_the_recorded_paper_replies_are_slim():
    replies = [held for key, held in Replay("paper-search").data["http"].items() if "europepmc" in key]
    rows = [row for held in replies for row in json.loads(held["body"])["resultList"]["result"]]
    assert rows and {name for row in rows for name in row} <= {*PAPER, "authorList", "journalInfo", "bookOrReportDetails"}
    assert not {row["id"] for row in rows} & set(UNREAD_PAPERS)
    assert {name for row in rows for one in row.get("authorList", {}).get("author", []) for name in one} <= {"lastName", "firstName", "initials"}
