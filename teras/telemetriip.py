"""Questions about an address that carry their own evidence: telemetry with verdict words to choose from, the return code of a DNS blocklist, or a published indicator
with a conclusion to weigh. Nothing is looked up here; the words and codes are in config/dnsbl.yaml."""
import ipaddress
import re
from functools import cache

import yaml

from teras import tarikh
from teras.tetapan import ROOT

CODE = re.compile(r"(?<![\d.])127\.(?:0\.0\.\d{1,3}|255\.255\.\d{1,3})(?![\d.]*\d)")
SHARE = re.compile(r"(\d{1,3}(?:\.\d+)?)\s?%\s*(?:AbuseIPDB\s+|abuse\s+|malicious\s+)*(?:confidence|score|abuse)[\w\s]{0,20}"
                   r"|\b(?:confidence|score)(?:\s+of\s+abuse|\s+score)?\s*(?:of|is|:|=)?\s*(\d{1,3}(?:\.\d+)?)\s?(?:%|/\s?100)", re.I)
HITS = re.compile(r"\b(\d[\d,]*|no|zero)\s+((?:[\w/-]+\s+){0,3}?(?:hits?|attempts?|reports?|attacks?|scans?|detections?|probes?|failed\s+logins?|requests?|engines?"
                  r"|vendors?|blocklists?))\b", re.I)
LISTED = re.compile(r"(?<!not )(?<!never )\blisted\s+(?:on|in|by)\s+(?:the\s+)?((?!no\b|none\b)[A-Z][\w.-]*(?:\s+[A-Z][\w.-]*){0,3})")
CLAIM = re.compile(r"\b(?:conclusion\s+under\s+review|proposed\s+conclusion|proposition|conclusion|claim|statement|assertion"
                   r"|inference)\s*:\s*(.{15,400}?)(?:(?<=[a-z\d)])\.(?=\s|$)|$)", re.I | re.S)
SOURCE = re.compile(r"\b(?:CERTFR-\d{4}-[A-Z]{3}-\d+|AA\d{2}-\d{3}[A-Z]|[A-Z]{2}\d{2}-\d{3}[A-Z]?)\b")
FEED = re.compile(r"\b(?:indicator|ip-dst|ip-src|IOC|publisher|publication|bulletin)\b", re.I)


@cache
def rules():
    return yaml.safe_load((ROOT / "config" / "dnsbl.yaml").read_text(encoding="utf-8"))


def by_code(question):
    """(answer, malicious) for the return code of a DNS blocklist, or None."""
    held = CODE.search(question)
    row = rules()["codes"].get(held[0]) if held and re.search(rules()["zone"], question, re.I) else None
    if row is None:
        return None
    if row["list"] is None:
        return f"{held[0]} is an error code and no listing: {row['says']}. It says nothing about the address that was looked up.", None
    start = "a bad reputation" if row["bad"] else "no bad reputation"
    return f"{held[0]} means that the address is on {row['list']}, {start}: {row['says']}.", row["bad"]


def offered(question):
    """{kind: the word as written} of the verdicts a question lets one choose from; {} with fewer than two kinds."""
    out = {}
    for kind, words in rules()["words"].items():
        for word in words:
            if m := re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", question, re.I if "_" in word else 0):
                out.setdefault(kind, m[0])
    return out if "bad" in out and "good" in out else {}


def by_telemetry(question, address):
    """(answer, malicious) from the figures in the question, in the question's own verdict word when it offers some; None when it holds no such figures."""
    held = ipaddress.ip_address(address)
    words = offered(question)
    kind = "private" if held.is_private and any(held in ipaddress.ip_network(net) for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")) else (
        None if held.is_global else "reserved")
    if kind and kind in words:
        return f"{words[kind]}. {address} is {'a private address (RFC 1918)' if kind == 'private' else 'a reserved address that is not used on the internet'}.", None
    share = SHARE.search(question)
    seen = [(m[0], 0 if m[1].lower() in ("no", "zero") else int(m[1].replace(",", ""))) for m in HITS.finditer(question)]
    lists = LISTED.findall(question) if words else []
    if kind or not share and not (words and (seen or lists)):
        return None
    percent = float(share[1] or share[2]) if share else None
    bad = percent >= rules()["confidence_bad"] if percent is not None else bool(lists) or any(count for _, count in seen)
    said = [*(f"listed on {name}" for name in lists), *([f"{percent:g}% abuse confidence"] if share else []), *(" ".join(text.split()) for text, _ in seen)]
    lead = f"{words['bad' if bad else 'good']}. {address}" if words else f"{'Yes' if bad else 'No'}, {address}"
    return f"{lead} {'has a bad reputation' if bad else 'shows no sign of abuse'} by the figures given: {' and '.join(said[:3])}.", bad


def by_publication(question, address):
    """(answer, holds) for a conclusion drawn from a published indicator: it holds as far as it stays inside what a publisher of indicators can say."""
    claim = CLAIM.search(question)
    if not claim or not FEED.search(question):
        return None
    said, source = " ".join(claim[1].split()), SOURCE.search(question)
    too_far = re.search(rules()["beyond"], said, re.I)
    if re.search(r"\b(?:not|no|never|cannot|n't)\b", said, re.I) or not too_far and not re.search(rules()["within"], said, re.I):
        return None   # a denied claim is not weighed by its words
    dated = tarikh.DATE.search(question, source.end()) if source else None
    where = f" ({source[0]}{f', {dated[0]}' if dated else ''})" if source else ""
    if too_far:
        return (f"No, the publication{where} does not support that conclusion. It records {address} as an indicator seen at that time; a match is a reason to investigate, "
                f"not proof of an intrusion or of who uses the address now."), False
    return (f"Yes, the publication{where} supports that conclusion: it lists {address} as an indicator at that time. It does not say who uses the address now, and a match "
            "alone is no proof of an intrusion."), True
