"""What a link shows by itself, before any list is asked: a brand's name on a domain that is not the brand's, a name hidden before an @, a program on a bare
address. And the scan result that a question already gives ("12 of 90 vendors flag it")."""

import re
from urllib.parse import urlsplit

LEET = str.maketrans("013457", "oleast")
OF = r"\s*(?:/|of|out of)\s*(?:the\s+|its\s+)?(\d{1,3})"
ENGINES = r"(?:vendors?|engines?|scanners?|databases?|blocklists?|blacklists?|sources|feeds|detections)"
GIVEN = (
    re.compile(rf"\b(\d{{1,3}}){OF}\s+(?:[a-z-]+\s+){{0,3}}?{ENGINES}\b", re.I),
    re.compile(rf"\b(?:flagged|detected|listed|marked|reported)\s+(?:\w+\s+){{0,3}}?by\s+(\d{{1,3}})\b(?:{OF}\b)?", re.I),
    re.compile(rf"\b(?:virustotal|detections?|detection ratio|positives)\b\W{{0,4}}(?:(?:is|was|shows?|score|ratio|count|reports?)\s+)?(\d{{1,3}})\b(?:{OF}\b)?", re.I),
)


def scanned(question):
    """(detections, engines or None) that the question states, or None."""
    text = re.sub(r"https?://\S+", " ", question)
    for pattern in GIVEN:
        if (found := pattern.search(text)) and (not found[2] or int(found[1]) <= int(found[2])):
            return int(found[1]), int(found[2]) if found[2] else None
    return None


def on_shared(host, rule):
    return any(host == shared or host.endswith(f".{shared}") for shared in rule["shared_hosts"])


def signs(written, host, literal, rule):
    """[sentence] for each sign of deceit in the link; [] for an ordinary one."""
    found, link = [], urlsplit(re.sub(r"^hxxp", "http", written if "://" in written else f"http://{written}", flags=re.I))
    if link.username and "." in link.username:
        found.append(f"the link shows {link.username} but leads to {host}")
    if literal and link.path.lower().endswith(tuple(rule["programs"])):
        found.append("it offers a program from a bare IP address")
    labels = host.lower().rstrip(".").split(".")
    owner = labels[-3] if len(labels) > 2 and labels[-2] in rule["second_level"] else labels[-2] if len(labels) > 1 else ""
    if on_shared(host, rule) and (word := next((word for word in re.split(r"[^a-z0-9]+", link.path.lower()) if word in rule["brands"]), None)):
        return [*found, f"a page about {word.capitalize()} stands on {host}, where anybody can put a page"]
    if literal or any(host == own or host.endswith(f".{own}") for own in rule["own_names"]):
        return found
    for word in dict.fromkeys(re.split(r"[-.]", ".".join(labels[:-1]))):
        brand = word.translate(LEET).replace("rn", "m") if word not in rule["brands"] else word
        if brand in rule["brands"] and owner != brand:
            found.append(f"it uses the name {brand.capitalize()} on the domain {'.'.join(labels[labels.index(owner) :])}, which is not that company's")
            break
    return found
