"""Which ports a text names. The words that can be names are sent to PortWatch in one request, and only rows whose name or code stands in the text count.

A match that is part of a longer name ("London" in "East London", "Suez" in "Suez Canal") is not taken, and of two ports with one name the country in the text decides.
"""
import re

WORD = re.compile(r"[^\W\d_]+(?:['’](?!s\b)[^\W\d_]+)*")
JOIN = re.compile(r" |-|(?<=\b[Ss]t)\. |(?<=\b[Ff]t)\. ")
CODE = re.compile(r"\b[A-Z]{2}[A-Z2-9]{3}\b")
SMALL = ("de", "la", "of", "al", "el", "du", "di", "es")
TWO = re.compile(r"\b(?:more|less|versus|vs|or|and|compared?|which|rank\w*|both|most|least)\b|[/&]", re.I)
MOST, NAMES = 4, 48   # words in a name, names in one request


def literal(name):
    return name.upper().replace("'", "''")


def words_of(text, rule, loose):
    """[(start, end, word, whether it can begin or end a name)], with ordinary words left out of names."""
    found = [(held.start(), held.end(), held[0]) for held in WORD.finditer(text)]
    told = [word for at, (_, _, word) in enumerate(found) if at and word[0].isupper() and word.lower() not in rule["plain"]]
    loose = loose or not told or text.isupper()
    return [(start, end, word, (loose or word[0].isupper()) and (word.lower() not in rule["plain"] or text[:start].lower().endswith("port of ")))
            for start, end, word in found]


def spans(text, rule, loose=False):
    """{name in lower case: [(start, end)]} of everything in the text that can be a port's name, longest first."""
    words, found = words_of(text, rule, loose), {}
    for size in range(MOST, 0, -1):
        for at in range(len(words) - size + 1):
            run = words[at:at + size]
            if not all(JOIN.fullmatch(text, a[1], b[0]) for a, b in zip(run, run[1:], strict=False)):
                continue
            begins = run[0][3] or (size > 1 and run[0][2].lower() == "port")
            inner = all(row[3] or row[2].lower() in SMALL for row in run[1:-1])
            if begins and run[-1][3] and inner and (size > 1 or len(run[0][2]) > 2 or (run[0][2].isupper() and run[0][2].lower() in rule["names"])):
                beside = [words[at - 1]] if at and JOIN.fullmatch(text, words[at - 1][1], run[0][0]) else []
                beside += [words[at + size]] if at + size < len(words) and JOIN.fullmatch(text, run[-1][1], words[at + size][0]) else []
                name = text[run[0][0]:run[-1][1]].lower()
                found.setdefault(name, []).append((run[0][0], run[-1][1], [row[2] for row in beside if row[3]]))
    return found


def request(names, codes, rule):
    """The where clause: the names as they stand, names the list writes otherwise, and names with an addition such as "Houston (US-TX)"."""
    asked = list(dict.fromkeys([*names, *(f"port {name}" for name in names), *(f"{name} port" for name in names)]))
    parts = [f"UPPER(portname) IN ({','.join(f"'{literal(name)}'" for name in asked)})"] if asked else []
    parts += [f"UPPER(portname) LIKE '{literal(name)}{mark}%'" for name in names for mark in (" (", "-")]
    parts += [f"UPPER(portname) LIKE '{literal(rule['names'][name])}%'" for name in names if name in rule["names"]]
    parts += [f"LOCODE IN ({','.join(f"'{code}','{code[:2]} {code[2:]}'" for code in codes)})"] if codes else []
    return " OR ".join(parts)


def same(row, name, rule):
    """Whether a row of the list is the port that a name in the text means."""
    held, bare = row["portname"].lower(), rule["names"].get(name, "").lower()
    return held in (name, f"port {name}", f"{name} port") or held.startswith((f"{name} (", f"{name}-")) or bool(bare) and re.match(rf"{re.escape(bare)}(?![^\W\d_])", held)


def words_for(row, rule):
    return [row["country"], *(word for word, land in rule["lands"].items() if land == row["country"])]


def in_country(row, text, rule):
    """Whether the text names the country of a row, by its name or by a word for it ("UK", "Scotland", "Texas")."""
    return any(re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text, re.I if len(word) > 3 else 0) for word in words_for(row, rule))


def belongs(row, word, rule):
    """Whether one word beside a name is part of its country: "Newcastle Australia", "Vancouver BC"."""
    return any(word.lower() in name.lower().split() for name in words_for(row, rule))


async def read(client, text, rule, loose=False):
    """([(port, its namesakes)] in the order of the text, names that no port has, reading or None)."""
    found, codes = spans(text, rule, loose), sorted(set(CODE.findall(text if loose or not text.isupper() else "")))
    if loose and re.fullmatch(r"\s*[A-Za-z]{2} ?[A-Za-z2-9]{3}\s*", text):
        codes = [text.replace(" ", "").strip().upper()]
    names = list(found)[:NAMES]
    if not names and not codes:
        return [], [], None
    reading = await client.fetch("portwatch-ports", params={"where": request(names, codes, rule), "outFields": "portid,portname,country,lat,lon,LOCODE,vessel_count_total",
                                                            "returnGeometry": "false", "f": "json"})
    rows = sorted((row["attributes"] for row in reading.json().get("features") or []), key=lambda row: (-(row.get("vessel_count_total") or 0), row["portid"]))
    taken, ports = [], []
    for name in names:
        here = [row for row in rows if same(row, name, rule)]
        for start, end, longer in found[name] if here else []:
            if any(start < b and a < end for a, b, _ in taken) or any(not any(belongs(row, word, rule) for row in here) for word in longer):
                continue
            taken.append((start, end, name))
            exact = [row for row in here if row["portname"].lower() == name] or here
            ports.append((start, end, sorted(exact, key=lambda row: not in_country(row, text, rule))))
    for code in codes:
        here = [row for row in rows if (row["LOCODE"] or "").replace(" ", "") == code]
        ports += [(text.upper().replace(" ", "").find(code), -1, here[:1])] if here else []
    ports.sort(key=lambda row: row[0])
    if len(ports) == 2 and re.fullmatch(r",\s*", text[ports[0][1]:ports[1][0]]) and not TWO.search(text):
        ports.pop()   # "Portland, Victoria": the second name says where the first one is
    once = {row[2][0]["portid"]: (row[2][0], row[2][1:]) for row in reversed(ports)}
    lost = [name for name in names if not any(a < end and start < b for start, end, _ in found[name] for a, b, _ in taken)]
    lost = [name for name in lost if not any(name != other and name in other for other in lost) and not any(in_country(row, name, rule) for row in rows)]
    return list(reversed(once.values())), [text[found[name][0][0]:found[name][0][1]] for name in lost], reading
