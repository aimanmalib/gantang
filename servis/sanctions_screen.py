"""Sanctions screening: a name compared with every name and alias on the OFAC, EU and UK lists, or a wallet address with those the lists name."""
import datetime as dt
import re

from teras import dompetsaring, pasangannama, sebutan, sekatan, tapisan
from teras.balasan import missing, reply
from teras.tetapan import limits

VERSION = "1.3.0"
METHOD = ("The name is compared word by word with every name and alias on the lists, in any order, without case, accents, punctuation and legal suffixes. Score 1 = the same "
          "words; small spelling differences in longer words lower it, and so does every word that only one of the two "
          "names has. matched = score of 0.92 or more and, when a date of birth is given, a listed year of "
          "birth that fits. A wallet address is compared with the addresses that the entries of the lists name, "
          "an IMO number with those of the OFAC and UK entries. UN designations are read from the UK list, which "
          "carries them.")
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
PLURAL = re.compile(r"\b(?:are|were|both|have|these|either|each|names)\b", re.I)
ALSO = re.compile(r"\s*(?:and\s+)?(?:what|how)\s+about\s+|\s*and\s+(?=[A-Z])", re.I)  # "Is Rosneft sanctioned? What about Lukoil?"
SUFFIX = re.compile(r",\s+(?=(?:Ltd|Limited|Inc|LLC|Corp|S\.A|GmbH)\b)")  # "Huawei Technologies Co., Ltd" is one name
PLACED = re.compile(r"(?<!invest )(?<!invested )(?<!stake )(?<!shares )(?<!interest )\b(?:in|near)\s+$")
THERE = re.compile(r"\b(?:are|is|were)\s+there\s+(?:[a-z.]+\s+){0,4}?sanctions?\s+(?:[a-z]+\s+){0,2}?(?:against|on|upon)\s+(?!a\s|the\s+list)([^?.;]{2,120})", re.I)
ALIASES = re.compile(r"\s+/\s+|\s*[()]\s*")   # "Red Cross / Committee of the Red Cross (ICRC)": three names
SHORT = 4  # letters of an abbreviation inside a name: St, Inc, Corp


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
    parts = parts_of(THERE.sub(r"Is \1 on a sanctions list", text), drop)
    for part in parts:
        for frame in FRAME.finditer(part):
            found = own_words(ASIDE.split(frame.group(1), maxsplit=1)[0], drop)
            if found and not set(found.lower().split()) <= no_one and not NOBODY.match(found):
                others = [trimmed(match.group(), drop) for other in parts if ALSO.match(other) for match in RUN.finditer(ALSO.sub("", other))]
                return list(dict.fromkeys([found, *filter(None, others)]))
    plain = [SUFFIX.sub(" ", sebutan.without_adjectives(part)) for part in parts]
    runs = [(trimmed(match.group(), drop), bool(PLACED.search(part[:match.start()]))) for part in plain for match in RUN.finditer(part)]
    runs = [run for run in runs if run[0] and run[0].lower() not in sebutan.countries()]
    return list(dict.fromkeys([name for name, placed in runs if not placed] or [name for name, _ in runs]))  # "Acme Ltd in Dubai" asks about Acme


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
    extra = f", listed as {hit['name']}" if hit["matched_name"] != hit.get("name", hit["matched_name"]) else ""
    return f"{hit['matched_name']} ({hit['list']}, {hit['reference']}{extra})"


def outdated(lists, today, days):
    return [entry["name"] for entry in lists if (today - dt.date.fromisoformat(entry["read_at"][:10])).days > days]


async def looked_up(client, name, born, rule):
    """What the lists hold for one name, by how far it counts: a date of birth that was given must fit, and an entry without one proves nothing."""
    held = await client.local("sanctions", name.lower(), lambda: sekatan.search(name, rule))
    found = {"name": name, "sure": [], "similar": [], "other_age": [], "undated": [], "lists": held["lists"], "part": None, "apart": held.get("apart", []),
             "holding": [hit for hit in held.get("holding", []) if hit["kind"].lower() not in ("individual", "person")]}
    for hit in held["hits"]:
        fit = fits(hit, born, rule["birth_year_slack"]) if born else True
        kind = "similar" if hit["score"] < rule["match_at"] else "sure" if fit else "undated" if fit is None else "other_age"
        found[kind].append(hit)
    if found["sure"]:   # beside an entry whose date fits, one without a date is the same finding
        found["sure"] = [hit for hit in held["hits"] if hit in found["sure"] or hit in found["undated"]]
        found["undated"] = []
    return found


def top(found):
    return max((hit["score"] for kind in ("sure", "other_age", "undated") for hit in found[kind]), default=0)


async def screened(client, phrase, born, rule):
    """The phrase in every way it can be read. When only a doubtful reading is on a list, `part` holds it: that is neither a match nor an all-clear."""
    sure, unsure = sebutan.readings(phrase)
    others = [part for part in ALIASES.split(phrase) if len(part) >= SHORT and part != phrase]
    if len(others) > 1:
        sure = list(dict.fromkeys([phrase, *sure, *(part for part in others if " " in part)]))
        unsure = list(dict.fromkeys([*unsure, *(part for part in others if " " not in part)]))
    tried = [await looked_up(client, name, born, rule) for name in sure]
    best = max(tried, key=top)   # the first one when they are alike
    if top(best):
        return best | ({"name": phrase} if len(others) > 1 else {})
    asked = sekatan.words(phrase)
    inside = [hit for hit in best["similar"] if len(listed := sekatan.words(hit["matched_name"], company=True)) > 1 and set(listed) < set(asked)]
    if inside:   # "Russian Oligarch Oleg Deripaska": a listed name stands inside the words asked
        return best | {"name": phrase, "part": inside[0]}
    for name in unsure:
        found = await looked_up(client, name, born, rule)
        if hits := [hit for hit in found["sure"] + found["undated"] if hit["score"] == 1 and len(name) >= SHORT]:
            return best | {"name": phrase, "part": hits[0]}
    return best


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


def clear_text(found, born, checked, rule):
    name, similar, other_age, longer = found["name"], found["similar"], found["other_age"], found["holding"]
    text, confidence, notes = f"No. {name} does not match any entry on the sanctions lists checked.", "single", [f"Lists checked: {checked}."]
    if other_age:
        text = f"No. {name} is listed only with another date of birth, so it is not counted as a match."
        notes.append(f"The same name is listed ({shown(other_age[0])}), but born {', '.join(other_age[0]['births'][:3])}, not {born}.")
        confidence = "differs"
        if undated := found["undated"]:
            text = (f"No. {name} born {born} is not the person listed with a date of birth ({other_age[0]['births'][0]}); {shown(undated[0])} gives none, "
                    "so it could not be compared.")
            confidence = "partial"
    elif longer:   # one word: "Rostec" is no entry's whole name on a list that has "State Corporation Rostec"
        count = f"{len(longer)} longer listed name{'s' if len(longer) > 1 else ''}"
        text = f"No. {name} alone is no name on the sanctions lists checked, but it stands in {count}, such as {shown(longer[0])}."
        confidence = "differs"
    if similar:
        shown_similar = "; ".join(f"{hit['matched_name']} ({hit['score']:g}, {hit['list']})" for hit in similar[:rule["max_shown"]])
        notes.append(f"Similar names, not counted as a match: {shown_similar}.")
    return text, confidence, notes


def entries(hits):
    return f"{'an entry' if len(hits) == 1 else 'entries'} on the {joined(list(dict.fromkeys(hit['list'] for hit in hits)))}"


def judged(found, asked, born, checked, rule):
    """(sentence, rule for the confidence, notes, matched) for one name; matched is None when the question cannot be answered from the lists read."""
    name, sure = found["name"], found["sure"]
    here = [hit for hit in sure if not asked.lists or hit["list"] in asked.lists]
    today = f"{name} matches {entries(sure) if sure else 'no entry'}"
    if part := found["part"]:
        return (f"Cannot tell: it is not clear which words are the name. {name} as a whole matches no entry, but {part['matched_name']} ({part['list']}, {part['reference']}) "
                "stands in it. Ask again with the name in quotation marks."), "partial", [], None
    if asked.owner:
        return f"Cannot tell whether {name} is owned by a listed party: ownership is not read. On the lists read, {today}.", "partial", [], None
    if asked.year:
        dates = list(dict.fromkeys(f"{hit['listed']} ({hit['list']})" for hit in here if hit["listed"]))
        return (f"Cannot tell for {asked.year}: only the lists as they stand today are read. Today {today}"
                + (f"; date of listing {joined(dates[:3])}" if dates else "") + "."), "partial", [], None
    if asked.unread and not (here and asked.lists):
        return f"Cannot tell whether {name} is on {joined(list(asked.unread))}: this service does not read it. On the lists it reads, {today}.", "partial", [], None
    if found["undated"] and not sure and not found["other_age"]:
        return (f"Cannot tell: {name} matches {entries(found['undated'])}, which {'gives' if len(found['undated']) == 1 else 'give'} no date of birth, so {born} could not be "
                "compared."), "partial", [], None
    if sure and not here and (longer := [hit for hit in found["holding"] if hit["list"] in asked.lists]):
        return (f"Cannot tell for {joined(list(asked.named))}: {name} matches {entries(sure)}, and on the list asked about it stands only in a longer name, "
                f"{shown(longer[0])}. Ask again with the full name."), "partial", [], None
    if sure and not here:
        return f"No. {name} does not match any entry on {joined(list(asked.named))}, but it matches {entries(sure)}.", "single", [f"Lists checked: {checked}."], False
    if not sure and not found["other_age"] and (apart := [hit for hit in found["apart"] if not asked.lists or hit["list"] in asked.lists]):
        return (f"Cannot tell: no entry has the name {name} in this spelling, but {apart[0]['matched_name']} ({apart[0]['list']}, {apart[0]['reference']}) differs in one "
                "letter only. Compare the date of birth or the full name."), "partial", [f"Lists checked: {checked}."], None
    if not sure:
        return *clear_text(found, born, checked, rule), False
    text, confidence, notes = matched_text(name, sure, born, rule)
    if asked.which:
        text = f"{name} matches {entries(here)}."
    if asked.when:
        dates = list(dict.fromkeys(f"{hit['listed']} ({hit['list']}, {hit['reference']})" for hit in here if hit["listed"]))
        text = f"{name} was listed on {joined(dates[:3])}." if dates else f"Cannot tell the date: {name} matches {entries(here)}, which gives no date of listing."
        confidence = confidence if dates else "partial"
    if asked.unread:
        text, confidence = f"{text} Not read by this service: {joined(list(asked.unread))}.", "partial"
    return text, confidence, notes, True


def usable(name, rule):
    return any(len(word) > 1 for word in sekatan.words(name)) and not set(name.lower().split()) <= set(rule["no_one"])


def several(name, rule, plural):
    """The names in "Acme Ltd, Birch Bank" or, when the question is about more than one, "Rosneft and Lukoil"; [] when it reads as one name: "Doe, John",
    "Is Smith and Wesson ...?"."""
    parts = [part for part in re.split(r"\s*,?\s+(?:and|or)\s+|\s*[,;]\s*", name) if usable(part, rule)]
    listed = (plural and re.search(r"\s(?:and|or)\s", name)) or len(parts) > 2 or all(" " in part for part in parts)
    return parts if len(parts) > 1 and listed and all(part[:1].isupper() for part in parts) else []


async def answer(ask, client):
    if pair := pasangannama.read(ask.question):
        return await pair.through(answer, ask, client)
    rule, given, this_year = ask.options, ask.get("name"), client.now().year
    born, question = tapisan.birth_of(ask.question, this_year)
    asked = tapisan.asked_of(question, this_year)
    if given:
        also, given = tapisan.birth_of(given, this_year)
        born = born or also
    wallets, unread = await dompetsaring.addresses(client, f"{given} {question}")
    given, question = (dompetsaring.without(part, wallets) for part in (given, question))
    given = given.strip(" ,;(") if given.count("(") == given.count(")") else given.strip(" ,;()")
    names = [given] if given else names_in(question, set(rule["not_names"]), set(rule["no_one"]))
    names = [name for name in names if usable(name, rule)]
    names = [name for name in names if not any(token in name for token in unread)] or names   # "IBAN GB29..." beside a name is no second name
    if not wallets and (odd := dompetsaring.blocking(unread, names, question)):
        return missing([f"a complete {'IMO number' if odd.startswith('IMO ') else 'wallet address'} ({odd[:70]} cannot be compared with the lists)"], EXAMPLE, METHOD)
    if not names and not wallets:
        return missing(["the name of the person or entity, or a wallet address"], EXAMPLE, METHOD)
    if wallets:
        held = await dompetsaring.looked_up(client, wallets[:rule["max_names"]])
        person = [found | {"where": entries(found["sure"])} for name in names[:1] if (found := await screened(client, name, born, rule))["sure"]]
        return dompetsaring.told(held, person, asked, METHOD, unread, joined(outdated(held[0][1]["lists"], client.now().date(), rule["file_max_age_days"]) or [""]))
    results = [await screened(client, names[0], born, rule)]
    if len(names) == 1 and top(results[0]) < 1 and (parts := several(names[0], rule, bool(PLURAL.search(ask.question)))):
        names, results = parts, []
    names, left_out = names[:rule["max_names"]], names[rule["max_names"]:]
    results += [await screened(client, name, born, rule) for name in names[len(results):]]
    lists = results[0]["lists"]
    checked = ", ".join(entry["name"] for entry in lists)
    texts = [judged(found, asked, born, checked, rule) for found in results]
    text, confidence = " ".join(row[0] for row in texts), min((row[1] for row in texts), key=lambda r: limits()["confidence"][r])
    notes = [note for row in texts for note in row[2]]
    if left_out:
        confidence = "partial"
        text += f" Not screened: {joined(left_out)}; at most {rule['max_names']} names are read at once."
    if old := outdated(lists, client.now().date(), rule["file_max_age_days"]):
        confidence = "partial"
        notes.append(f"The copy of {joined(old)} is more than {rule['file_max_age_days']} days old.")
    sure = [(found["name"], hit) for found in results for hit in found["sure"]]
    similar = [hit for found in results for hit in [*found["undated"], *found["similar"]]]
    finding = [row[3] for row in texts]
    matched = True if True in finding else None if None in finding else False
    return reply(text, verdict={True: "match", False: "no_match", None: "cannot_tell"}[matched], method=METHOD, confidence=confidence,
                 fields={"name": "; ".join(found["name"] for found in results), "matched": matched,
                         "match_score": max((hit["score"] for hit in [hit for _, hit in sure] or similar), default=0.0),
                         "lists": list(dict.fromkeys(hit["list"] for _, hit in sure)) or [entry["name"] for entry in lists],
                         "matches": [{"name": name, "matched_name": hit["matched_name"], "score": hit["score"], "list": hit["list"], "reference": hit["reference"],
                                      "type": hit["kind"],
                                      "program": hit["program"], "born": hit["births"][:3], "listed": hit["listed"] or None} for name, hit in sure[:20]]},
                 similar=[{"name": hit["matched_name"], "score": hit["score"], "list": hit["list"], "reference": hit["reference"]} for hit in similar[:rule["max_shown"]]],
                 evidence=[{"source": entry["name"], "url": entry["url"], "retrieved_at": entry["read_at"], "list_date": entry["dated"],
                            "entries": entry["entries"]} for entry in lists],
                 limitations=[*notes, "A name match is a reason to check further, not a finding about a person: compare date of birth, nationality and address.",
                              "Companies owned by a listed party can be sanctioned without being named on a list; ownership is not checked.",
                              "National lists other than those named are not read."])
