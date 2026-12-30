"""Package versions and leaked secrets named in a security question. Narrow reading (KG12): only the written forms below are read; the rest is reported unread."""

import re
from dataclasses import dataclass

# Forms that name their own ecosystem.
FORMS = [
    ("PyPI", re.compile(r"(?<![\w.-])([A-Za-z][\w.-]*)\s*==\s*v?(\d[\w.+!-]*)")),
    ("Maven", re.compile(r"(?<![\w.-])([a-z][\w.-]*\.[\w.-]+:[\w.-]+):v?(\d[\w.-]*)")),
    ("Go", re.compile(r"(?<![\w./-])((?:github\.com|golang\.org|gopkg\.in|go\.uber\.org|google\.golang\.org|k8s\.io)/[\w./-]+)[\s@]+(v\d[\w.+-]*)")),
    ("npm", re.compile(r"(?<![\w@/.-])(@[a-z0-9][\w.-]*/[\w.-]+|[a-z0-9][\w.-]*)@[\^~=v]?(\d[\w.+-]*)")),
    ("npm", re.compile(r"\"(@?[a-z0-9][\w./-]*)\"\s*:\s*\"[\^~=v]?(\d[\w.+-]*)\"")),
]
# "lodash 4.17.15", "django version 3.2.1": the ecosystem comes from a word in the question, else it is guessed.
PLAIN = re.compile(r"(?<![\w@/.:=-])([A-Za-z][\w.-]{1,60})\s+(?:version\s+|v(?=\d))?(\d+(?:\.\d+){1,3}(?:[-+.][\w.]+)?)(?!\w|\.\w)")
# "the npm package ws at version 8.16.0", "ws (version 8.16.0)", "`ws`, version 8.16.0": words or marks between the name and the version.
NUMBER = r"(\d+(?:\.\d+){1,3}(?:[-+.][\w.]+)?)(?!\w|\.\w)"
JOINED = re.compile(rf"(?<![\w@/.:=-])(@[a-z0-9][\w.-]{{0,40}}/[\w.-]{{1,60}}|[A-Za-z][\w.-]{{1,60}})"
                    rf"[`'\"]?(?:\s+at\s+(?:version\s+)?|,?\s+\(?(?:version|release)\s+|\s+\(|\s+)v?{NUMBER}")
TITLED = re.compile(rf"\b(?:package|library|module|crate|gem)\s+[`'\"]?(@?[A-Za-z][\w./-]{{0,60}})[`'\"]?\s+(?:in|on|with|of)\s+(?:version|release)\s+v?{NUMBER}")
# "version 8.16.0 of the npm package ws"
TURNED = re.compile(rf"(?<![\w.])(?:version\s+|v)?{NUMBER}\s+of\s+(?:the\s+)?"
                    r"(?:(?:npm|pypi|python|node|ruby|rust|php|maven|nuget|go)\s+)?(?:(?:package|library|module|crate|gem)\s+)?"
                    r"[`'\"]?(@?[A-Za-z][\w./-]{1,60})", re.I)
SENTENCE_END = ".-+!_"  # a version never ends in one of these: the mark belongs to the sentence


@dataclass(frozen=True)
class Package:
    name: str
    version: str
    ecosystem: str | None  # None = the question does not say; the caller tries the configured guesses
    written: str


def ecosystem_named(text, words):
    low = text.lower()
    found = [(match.start(), name) for name, listed in words.items() for word in listed for match in re.finditer(rf"(?<![\w-]){re.escape(word)}(?![\w-])", low)]
    return min(found)[1] if found else None


def package(match, ecosystem):
    return Package(match[1], match[2].rstrip(SENTENCE_END), ecosystem, match[0].rstrip(SENTENCE_END))


def packages(text, rule):
    """Every package with a version, in the order written, without repeats; at most `max_packages`."""
    named, found, taken = ecosystem_named(text, rule["ecosystem_words"]), [], []
    for ecosystem, form in FORMS:
        for match in form.finditer(text):
            if any(start <= match.start() < end for start, end in taken):
                continue
            taken.append(match.span())
            found.append((match.start(), package(match, named or ecosystem)))
    for match in TURNED.finditer(text):
        name = match[2].rstrip(SENTENCE_END)
        if name.lower() not in rule["not_packages"] and not any(start <= match.start() < end for start, end in taken):
            taken.append(match.span())
            found.append((match.start(), Package(name, match[1].rstrip(SENTENCE_END), named, match[0].rstrip(SENTENCE_END))))
    for match in PLAIN.finditer(text):
        if any(start < match.end() and match.start() < end for start, end in taken) or match[1].lower() in rule["not_packages"]:
            continue
        item = package(match, named)
        if full := rule["known_names"].get(item.name.lower()) if named in (None, "Maven") else None:
            item = Package(full, item.version, "Maven", item.written)
        found.append((match.start(), item))
    read = {item.version for _, item in found}
    for form in (JOINED, TITLED):
        for match in form.finditer(text):
            name, version = match[1].rstrip(SENTENCE_END), match[2]
            guessed = not named and re.search(r"\(\s*v?\d", match[0])   # "build (1.2.3)" is a package only when the question names an ecosystem
            if not guessed and version.rstrip(SENTENCE_END) not in read and name.lower() not in rule["not_packages"]:
                found.append((match.start(), Package(name, version.rstrip(SENTENCE_END), named, match[0].rstrip(SENTENCE_END))))
    sure = {(item.name.lower(), item.version) for _, item in found if item.ecosystem}   # "django==4.2.0" and later "Django 4.2.0": one package
    found = [(at, item) for at, item in found if item.ecosystem or (item.name.lower(), item.version) not in sure]
    unique = list({(item.name.lower(), item.version, item.ecosystem): item for _, item in sorted(found, key=lambda pair: pair[0])}.values())
    return unique[: rule["max_packages"]], unique[rule["max_packages"] :]


def secrets(text, patterns):
    """[(kind, first four characters)] for every pattern that matches. The rest of the secret is never repeated."""
    hits = []
    for kind, pattern in patterns.items():
        for match in re.finditer(pattern, text):
            hits.append((kind, match[0][:4]))
    return list(dict.fromkeys(hits))


def numbers(version):
    parts = re.findall(r"\d+", version.split("-")[0].split("+")[0])
    return tuple(int(part) for part in parts)


def next_fix(fixes, version):
    """The first fixing version after the one in use: 1.2.6 for 1.2.0, where the older line was fixed in 0.2.4."""
    return next((fix for fix in fixes if numbers(fix) > numbers(version)), None)


def fixed_in(vuln, package):
    """The versions that fix this vulnerability for this package, as the database writes them."""
    return sorted(
        {
            event["fixed"]
            for affected in vuln.get("affected", [])
            if affected.get("package", {}).get("name", "").lower() == package.name.lower()
            for span in affected.get("ranges", [])
            for event in span.get("events", [])
            if "fixed" in event
        },
        key=numbers,
    )
