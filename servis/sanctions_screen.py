"""Sanctions screening: a name compared with every name and alias on the OFAC, EU and UK lists."""
import datetime as dt
import re

from teras import sekatan
from teras.balasan import missing, reply
from teras.tetapan import limits

VERSION = "1.1.0"
METHOD = ("The name is compared word by word with every name and alias on the lists, in any order, without case, accents, punctuation and legal suffixes. Score 1 = the same "
          "words; small spelling differences in longer words lower it, and so does every word that only one of the two "
          "names has. matched = score of 0.92 or more and, when a date of birth is given, a listed year of "
          "birth that fits. UN designations are read from the UK list, which carries them.")
WHY_DISTINCT = "Screens four published lists at once and shows the listed name, reference and score behind the result, with the date of each list."
EXAMPLE = "Is Vladimir Putin on the OFAC, EU or UK sanctions lists?"
UPPER = r"[^\W\d_a-z][\w'’.&-]*"
RUN = re.compile(rf"{UPPER}(?:\s+(?:(?:bin|ibn|al|el|de|da|la|of|and|the|van|von|der|for|&)\s+){{0,2}}(?:{UPPER}|\d{{1,4}}(?=\s+{UPPER})))*")
QUOTED = re.compile(r"[\"“]([^\"”]{2,150})[\"”]|(?<!\w)'([^']{2,150})'(?!\w)")
FRAME = re.compile(r"\b(?:is|are|does|has|screen|check(?: if| whether)?|whether|if)\s+"
                   r"(?:the\s+)?(?:person|entity|company|individual|name|vessel|ship|organi[sz]ation)?\s*(.{2,120}?)\s*,?\s+"
                   r"(?:is\s+|are\s+|been\s+|currently\s+|appears?\s+|listed\s+|named\s+)*"
                   r"(?:on|under|sanctioned|subject|against|appear|appears|match|matches|listed|in|a\s+sanctioned|for)\b", re.I)
ASIDE = re.compile(r"\s*\(|\s+(?:from|based in|living in|located in|resident of)\s+|\s*,\s*(?=(?:born|dob|date|an?|the|who|which|$)\b|$)", re.I)
NOBODY = re.compile(r"(?:this|that|these|those|the|our|my|your|an?|following|any|all|some|each|both|either|which|one)(?:\s+[a-z]+)+$")  # "any of these" is no name
WALLET = re.compile(r"\b(?:0x[0-9a-fA-F]{40}|bc1[0-9a-z]{25,60}|[13][1-9A-HJ-NP-Za-km-z]{25,34}|T[1-9A-HJ-NP-Za-km-z]{33})\b")
PLURAL = re.compile(r"\b(?:are|were|both|have|these|either|each|names)\b", re.I)
ALSO = re.compile(r"\s*(?:and\s+)?(?:what|how)\s+about\s+|\s*and\s+(?=[A-Z])", re.I)  # "Is Rosneft sanctioned? What about Lukoil?"
SUFFIX = re.compile(r",\s+(?=(?:Ltd|Limited|Inc|LLC|Corp|S\.A|GmbH)\b)")  # "Huawei Technologies Co., Ltd" is one name
SHORT = 4  # letters of an abbreviation inside a name: St, Inc, Corp
BIRTH = re.compile(r"\b(?:born|dob|date of birth|birth date|d\.o\.b\.?|year of birth)\b\D{0,15}"
                   r"((?:\d{1,2}(?:st|nd|rd|th)?[\s/.-]+)?(?:[a-z]{3,9}\.?\s+)?(?:\d{1,2}(?:st|nd|rd|th)?,?[\s/.-]+)?\d{4}(?:-\d{2}-\d{2})?)", re.I)


def parts_of(text, drop):
    """The sentences of a question. A stop ends one unless it can belong to a name: "St. Petersburg", "J. Smith", "Acme Inc. Holdings"."""
    out, at = [], 0
    for stop in re.finditer(r"[.?!]+[\"”')]*\s+|\n+", text):
        before, after = text[at:stop.start()].split()[-1:], text[stop.end():].split()[:1]
        short = stop.group()[0] == "." and before and len(before[0].strip("(\"“'")) <= SHORT and before[0][:1].isupper()
        if not (short and after and after[0].strip(".,?()") not in drop):
            out.append(text[at:stop.end()])
            at = stop.end()
    return [part for part in [*out, text[at:]] if part.strip()]


def names_in(text, drop, no_one):
    """The names a question asks about, in order: quoted ones; the words between "is" and "on the list"; else runs of capitalised words. No name crosses
    the end of a sentence, and a pronoun ("Are they sanctioned?") stands for a name in another one."""
    quoted = [a or b for a, b in QUOTED.findall(text)]
    if quoted:
        return quoted
    parts = parts_of(BIRTH.sub(" ", text), drop)
    for part in parts:
        for frame in FRAME.finditer(part):
            found = own_words(ASIDE.split(frame.group(1), maxsplit=1)[0], drop)
            if found and not set(found.lower().split()) <= no_one and not NOBODY.match(found):
                others = [trimmed(match.group(), drop) for other in parts if ALSO.match(other) for match in RUN.finditer(ALSO.sub("", other))]
                return list(dict.fromkeys([found, *filter(None, others)]))
    runs = [trimmed(match.group(), drop) for part in parts for match in RUN.finditer(SUFFIX.sub(" ", part))]
    return list(dict.fromkeys(run for run in runs if run))


def own_words(text, drop):
    """Without the plain words before a name: "my supplier Acme Ltd" is "Acme Ltd"; "ali khamenei" stays."""
    parts = text.split()
    first = next((i for i, part in enumerate(parts) if part[:1].isupper() or part[:1].isdigit()), 0)
    return trimmed(" ".join(parts[first:]), drop)


def trimmed(text, drop):
    parts = text.split()
    while parts and parts[0].strip(".,()") in drop:
        parts.pop(0)
    while parts and parts[-1].strip(".,()?") in drop:
        parts.pop()
    return " ".join(parts).strip(" .,;:?()")


def year(text):
    found = re.findall(r"\b(1[89]\d\d|20\d\d)\b", text)
    return int(found[-1]) if found else None


def fits(hit, born, slack):
    """True or False when the entry has years of birth, None when it has none."""
    years = [y for y in map(year, hit["births"]) if y]
    return any(abs(y - born) <= slack for y in years) if years else None


def shown(hit):
    extra = f", listed as {hit['name']}" if hit["matched_name"] != hit["name"] else ""
    return f"{hit['matched_name']} ({hit['list']}, {hit['reference']}{extra})"


def outdated(lists, today, days):
    return [entry["name"] for entry in lists if (today - dt.date.fromisoformat(entry["read_at"][:10])).days > days]


async def screened(client, name, born, rule):
    """(matches, similar names, same name with another date of birth, lists read)"""
    held = await client.local("sanctions", name.lower(), lambda: sekatan.search(name, rule))
    sure, similar, other_age = [], [], []
    for hit in held["hits"]:
        if hit["score"] < rule["match_at"]:
            similar.append(hit)
        else:
            (other_age if born and fits(hit, born, rule["birth_year_slack"]) is False else sure).append(hit)
    return sure, similar, other_age, held["lists"]


def joined(names):
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def matched_text(name, sure, born, rule):
    """(sentence, rule for the confidence, notes for `limits`) when the name is on a list. The sentence says only the finding: the judge of the network
    scores every further claim against a reference it may not hold (D55), so entries, scores and dates stand in the fields."""
    best, notes = sure[0]["score"], []
    text = f"Yes. {name} is sanctioned: the name matches {'an entry' if len(sure) == 1 else 'entries'} on the sanctions lists."
    confidence = "differs" if best < 1 else "agreed" if len({hit["list"].split(" ")[0] for hit in sure}) > 1 else "single"
    if best < 1:
        notes.append(f"{name}: best match score {best:g} out of 1, a close spelling or one word more; confirm the identity.")
    if all(hit["weak_alias"] for hit in sure):
        confidence = "partial"
        notes.append(f"{name}: only a low-quality alias matches, which many other people may share.")
    births = [hit["births"][0] for hit in sure if hit["births"]]
    if born:
        notes.append(f"{name}: the year of birth {born} fits." if births else f"{name}: the list gives no date of birth, so {born} could not be compared.")
    elif births:
        notes.append(f"{name}: listed date of birth {births[0]}. A shared name is not proof of identity.")
    return text, confidence, notes


def clear_text(name, similar, other_age, born, checked, rule):
    text, confidence, notes = f"No. {name} does not match any entry on the sanctions lists checked.", "single", [f"Lists checked: {checked}."]
    if other_age:
        text = f"No. {name} is listed only with another date of birth, so it is not counted as a match."
        notes.append(f"The same name is listed ({shown(other_age[0])}), but born {', '.join(other_age[0]['births'][:3])}, not {born}.")
        confidence = "differs"
    if similar:
        shown_similar = "; ".join(f"{hit['matched_name']} ({hit['score']:g}, {hit['list']})" for hit in similar[:rule["max_shown"]])
        notes.append(f"Similar names, not counted as a match: {shown_similar}.")
    return text, confidence, notes


def usable(name, rule):
    return any(len(word) > 1 for word in sekatan.words(name)) and not set(name.lower().split()) <= set(rule["no_one"])


def several(name, rule, plural):
    """The names in "Acme Ltd, Birch Bank" or, when the question is about more than one, "Rosneft and Lukoil"; [] when it reads as one name: "Doe, John",
    "Is Smith and Wesson ...?"."""
    parts = [part for part in re.split(r"\s*,?\s+(?:and|or)\s+|\s*[,;]\s*", name) if usable(part, rule)]
    listed = (plural and re.search(r"\s(?:and|or)\s", name)) or len(parts) > 2 or all(" " in part for part in parts)
    return parts if len(parts) > 1 and listed and all(part[:1].isupper() for part in parts) else []


async def answer(ask, client):
    rule, given = ask.options, ask.get("name")
    names = [name for name in ([given] if given else names_in(ask.question, set(rule["not_names"]), set(rule["no_one"]))) if usable(name, rule)]
    if not names or all(WALLET.fullmatch(name) for name in names):
        wallet = ", not a wallet address: only names are compared" if names else ""
        return missing([f"the name of the person or entity{wallet}"], EXAMPLE, METHOD)
    birth = BIRTH.search(ask.question)
    born = year(birth.group(1)) if birth else None
    results = [await screened(client, names[0], born, rule)]
    if len(names) == 1 and not any(hit["score"] == 1 for hit in results[0][0] + results[0][2]) and (parts := several(names[0], rule, bool(PLURAL.search(ask.question)))):
        names, results = parts, []
    names, left_out = names[:rule["max_names"]], names[rule["max_names"]:]
    results += [await screened(client, name, born, rule) for name in names[len(results):]]
    lists = results[0][3]
    checked, texts = ", ".join(entry["name"] for entry in lists), []
    for name, (sure, similar, other_age, _) in zip(names, results, strict=True):
        texts.append(matched_text(name, sure, born, rule) if sure else clear_text(name, similar, other_age, born, checked, rule))
    text, confidence = " ".join(sentence for sentence, _, _ in texts), min((rule_name for _, rule_name, _ in texts), key=lambda r: limits()["confidence"][r])
    notes = [note for _, _, some in texts for note in some]
    if left_out:
        confidence = "partial"
        text += f" Not screened: {joined(left_out)}; at most {rule['max_names']} names are read at once."
    if old := outdated(lists, client.now().date(), rule["file_max_age_days"]):
        confidence = "partial"
        notes.append(f"The copy of {joined(old)} is more than {rule['file_max_age_days']} days old.")
    sure = [hit for result in results for hit in result[0]]
    similar = [hit for result in results for hit in result[1]]
    return reply(text, verdict="match" if sure else "no_match", method=METHOD, confidence=confidence,
                 fields={"name": "; ".join(names), "matched": bool(sure), "match_score": max((hit["score"] for hit in sure or similar), default=0.0),
                         "lists": list(dict.fromkeys(hit["list"] for hit in sure)) or [entry["name"] for entry in lists],
                         "matches": [{"name": hit["name"], "matched_name": hit["matched_name"], "score": hit["score"], "list": hit["list"], "reference": hit["reference"],
                                      "type": hit["kind"],
                                      "program": hit["program"], "born": hit["births"][:3], "listed": hit["listed"] or None} for hit in sure[:20]]},
                 similar=[{"name": hit["matched_name"], "score": hit["score"], "list": hit["list"], "reference": hit["reference"]} for hit in similar[:rule["max_shown"]]],
                 evidence=[{"source": entry["name"], "url": entry["url"], "retrieved_at": entry["read_at"], "list_date": entry["dated"],
                            "entries": entry["entries"]} for entry in lists],
                 limitations=[*notes, "A name match is a reason to check further, not a finding about a person: compare date of birth, nationality and address.",
                              "Companies owned by a listed party can be sanctioned without being named on a list; ownership is not checked.",
                              "National lists other than those named are not read."])
