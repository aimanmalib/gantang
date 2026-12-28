"""Areas of the US National Weather Service: a forecast zone, a county, a sea area or a state, as its warnings write them ("Lake, FL; Marion, FL")."""

import csv
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import cache, lru_cache
from itertools import islice

from teras import cuaca, syarikat
from teras.tempat import Place
from teras.tetapan import ROOT

COUNTY = re.compile(r"\s+(?:county|parish|borough|census area|municipality)$|^(?:county|parish)\s+of\s+", re.I)
STATE_AFTER = re.compile(r"^(.*?)(?:\s*,\s*|\s+)([A-Za-z][A-Za-z. ]*)$")
# Where the name of an area ends inside a question.
AFTER = re.compile(
    r"\b(?:for|in|at|near|around|across|of|affecting|covering)\s+(?=((?:the\s+)?[^?!]{1,600}?)(?=\s+(?:(?:over|during)\b|(?:today|tomorrow|tonight|right\s+now|now|within|until|this|as\s+of)\b|"
    r"on\s+(?:the\s+)?(?:\d|[A-Z][a-z]+(?:\s+\d|\?|\s*$))|in\s+the\s+(?:next|coming)|for\s+the\s+(?:next|coming)|(?:in|for|at|from)\s+\d|yesterday\b|(?:is|was|are|were|will|has|given)\b)|[?!]|\.(?:\s|$)|$))")


@dataclass(frozen=True)
class Areas:
    """`place` is the first area; `codes` are those of all areas named; `state` is set when a whole state is asked."""
    place: Place
    codes: tuple = ()
    state: str = ""
    others: int = 0
    choices: tuple = ()   # states that all have an area of this name; nothing is guessed


def fold(name):
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", name.lower().replace("saint ", "st ").replace("&", " and ")).split())


@cache
def table():
    """{(kind, folded name): rows}. A county stands under its plain name, a zone under its name with and without the word county."""
    held = defaultdict(list)
    with open(ROOT / "config" / "kawasan.csv", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            for name in {fold(COUNTY.sub("", row["name"])), fold(row["name"])} if row["kind"] != "sea" else {fold(row["name"])}:
                held[row["kind"], name].append(row)
    return held


@cache
def states():
    """{two letters or full name, folded: two letters}."""
    held = {}
    for code, name in syarikat.settings()["us_states"].items():
        held |= {code.lower(): code.upper(), fold(name): code.upper()}
    return held


def split_state(part):
    """("Suffolk County", "NY") from "Suffolk County, New York"; two letters without a comma count only in capitals."""
    found = STATE_AFTER.match(part)
    for _ in range(3):
        if not found:
            break
        tail = found[2].strip()
        code = states().get(fold(tail))
        if code and (len(tail) > 2 or tail.isupper()):
            return found[1].strip(" ,"), code
        shorter = re.match(r"^(.*\S)\s+(\S+\s+\S+(?:\s+\S+)?)$", part)   # "Lake County New Mexico"
        found = shorter if shorter and found is not shorter else None
    return part, ""


@lru_cache(maxsize=1024)
def matches(part, several):
    """Rows of one name. A bare name is read as an area only in a list or when it is no county, since towns and counties share names."""
    part = re.sub(r"^the\s+|\s+(?:US|USA|United States)$", "", part.strip(" .,;:"), flags=re.I)
    name, state = split_state(part)
    held = table()
    found = held.get(("sea", fold(part)), [])
    if not found and COUNTY.search(name):
        found = held.get(("county", fold(COUNTY.sub("", name))), []) or held.get(("zone", fold(name)), [])
    elif not found:
        found = held.get(("zone", fold(name)), []) + held.get(("zone", fold(part)), []) + (held.get(("county", fold(name)), []) if several else [])
    return [row for row in found or wider(part, name) if not state or row["state"] in ("", state)]


@cache
def words_of():
    """[(kind, words of the name, row)] of zones and sea areas."""
    return [(kind, frozenset(title.split()), row) for (kind, title), rows in table().items() if kind != "county" for row in rows]


def wider(part, name):
    """Zones and sea areas whose name holds every word asked: "Coastal St. Johns" is now four zones, and a sea area may be written without its distance."""
    held = []
    for kind, words in (("sea", set(fold(part).split())), ("zone", set(fold(name).split()))):
        held += [row for other, title, row in words_of() if other == kind and words <= title] if len(words) > 1 else []
    found = list({row["code"]: row for row in held}.values())
    return found if len(found) <= cuaca.settings()["area_names_max"] else []


def written(row):
    named = {code: name.title() for name, code in states().items() if len(name) > 2}
    county = " County" if row["kind"] == "county" and not COUNTY.search(row["name"]) and row["state"] not in ("LA", "AK", "PR") else ""
    state = named.get(row["state"], row["state"])
    return row["name"] + county + (f", {state}" if state and not row["name"].endswith(state) else "")


def read(text, sure=False):
    """The areas a name or list stands for, or None. In a list without states, the state that holds most of the names is meant.
    `sure`: only what cannot be a town, which is a list, a name with the word county and a sea area."""
    parts = [part for part in re.split(r"\s*;\s*", text.strip()) if part.strip(" .")][:cuaca.settings()["area_list_max"]]
    if sure and len(parts) == 1 and not COUNTY.search(split_state(parts[0].strip(" .,"))[0]) and ("sea", fold(re.sub(r"^the\s+", "", parts[0].strip()))) not in table():
        return None
    held = [rows for part in parts if (rows := matches(part, len(parts) > 1))]
    if not held:
        return None
    votes = Counter(state for rows in held for state in {row["state"] for row in rows})
    best = max(votes.values())
    tied = sorted(state for state, count in votes.items() if count == best)
    first = held[0]
    chosen = [[row for row in rows if votes[row["state"]] == best] or rows for rows in held]
    if len({row["state"] for row in first}) > 1 and len(tied) > 1:
        return Areas(None, choices=tuple(tied))
    row = chosen[0][0]
    place = Place(written(row) if row["kind"] == "sea" else f"{written(row)}, United States", float(row["lat"]), float(row["lon"]), "US")
    return Areas(place, tuple(dict.fromkeys(code for rows in chosen for row in rows for code in (row["code"], *row["zones"].split()))), others=len(held) - 1)


def whole_state(name, cities):
    """A US state asked by its name alone, at the middle of its forecast zones. `cities` are state names that mean the city first."""
    plain = re.sub(r"^(?:the\s+)?state\s+of\s+|\s+state$|,?\s+(?:US|USA|United States)$", "", name.strip(" .,"), flags=re.I)
    code = states().get(fold(plain)) if len(plain) > 2 else None
    if not code or (plain == name.strip(" .,") and fold(plain) in cities):
        return None
    spots = [(float(row["lat"]), float(row["lon"])) for (kind, _), rows in table().items() if kind == "zone" for row in rows if row["state"] == code]
    if not spots:
        return None
    lat, lon = (round(sum(axis) / len(axis), 3) for axis in zip(*spots, strict=True))
    return Areas(Place(f"{plain.title()}, United States", lat, lon, "US"), state=code)


def in_text(text):
    """The areas a question names: of all the readings, the one with the most areas. Only what cannot be a town."""
    found = [held for match in islice(AFTER.finditer(text), cuaca.settings()["area_tries_max"]) if (held := read(match[1], sure=True))]
    return max(found, key=lambda held: (held.others, bool(held.place)), default=None)
