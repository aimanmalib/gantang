"""Sanctions lists: comparing names, and reading the SQLite summary that skrip/sekatan_sqlite.py builds from the published files."""
import os
import re
import sqlite3
import unicodedata
from collections import Counter
from contextlib import closing
from functools import cache
from pathlib import Path

import yaml

from teras import syarikat
from teras.klien import SourceDown
from teras.tetapan import ROOT

ONE_CASE = r"bc1[0-9a-z]{25,60}|[a-z]{2,6}1[0-9a-z]{38,100}|(?=[a-z]*\d)[qp][02-9ac-hj-np-z]{41}"   # bech32, and Bitcoin Cash without its prefix; also valid in capitals
CAPITALS = r"BC1[0-9A-Z]{25,60}|[A-Z]{2,6}1[0-9A-Z]{38,100}|(?=[A-Z]*\d)[QP][02-9AC-HJ-NP-Z]{41}"
WALLET = re.compile(rf"(?<![0-9A-Za-z])(?:0[xX][0-9a-fA-F]{{40}}|{ONE_CASE}|{CAPITALS}"
                    r"|(?=[A-Za-z]*\d)(?=[^\Wa-z]*[a-z])(?=[^\WA-Z]*[A-Z])[1-9A-HJ-NP-Za-km-z]{26,110}"
                    r"|(?=(?:[a-z]*[A-Z]){10})(?=[A-Z]*[a-z])[A-HJ-NP-Za-km-z]{26,44})(?![0-9A-Za-z])")   # base58; one without a figure has many capitals, unlike words
LIKE_WALLET = re.compile(r"(?<![0-9A-Za-z])(?:(?:0x|bc1)[0-9a-z]{3,}|(?=[a-z]*\d)[0-9a-z]{25,})(?![0-9A-Za-z])|(?<![\w.-])[\w-]+\.eth\b", re.I)
LONG = re.compile(r"[0-9A-Za-z]{26}")
TX_HASH = re.compile(r"(?:0x)?[0-9a-f]{64}", re.I)
DB_ENV = "GANTANG_SANCTIONS_DB"   # environment variable with the path of the summary


@cache
def settings():
    return yaml.safe_load((ROOT / "config" / "sekatan.yaml").read_text(encoding="utf-8"))


def wallet_key(address):
    """One spelling for an address: hexadecimal and bech32 ones mean the same in capitals, the others do not."""
    low = address.lower()
    return low if low[:2] == "0x" or address in (low, address.upper()) and re.fullmatch(ONE_CASE, low) else address


def wallets_in(text):
    """The wallet addresses in a text, each once: 0x..., bc1..., Bitcoin Cash and base58 ones, which mix figures, capitals and small letters."""
    if not LONG.search(text):   # most rows of the published files; the pattern itself is slow
        return []
    return list({wallet_key(address): address for address in reversed(WALLET.findall(text))}.values())[::-1]


def unread_wallets(text):
    """What looks like a wallet address in a text and is none that can be compared: too short, shortened, a transaction hash, or an ENS name. It is never a person's name."""
    return list(dict.fromkeys(LIKE_WALLET.findall(WALLET.sub(" ", text))))


@cache
def legal_forms():
    """Legal forms as lists of words, longest first."""
    return sorted((form.split() for form in {*settings()["legal_forms"], *syarikat.settings()["suffixes"]}), key=lambda form: (-len(form), form))


def words(name, company=False):
    """The comparable words of a name: lower case, no accents, no punctuation. For a company the legal suffixes at the end are dropped too; "Se" and "As" are also
    given names, so a person keeps every word."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))
    found = re.sub(r"[^\w\s]|_", " ", plain.lower().replace("&", " and ").replace(".", "")).split()
    forms = legal_forms() if company else []
    while form := next((f for f in forms if len(found) > len(f) and (found[-len(f):] == f or found[:len(f)] == f)), None):  # "Joint Stock Company X", "X PJSC"
        found = found[:-len(form)] if found[-len(form):] == form else found[len(form):]
    return found


def distance(a, b, most):
    """Edit distance with neighbouring letters swapped counted once; `most` + 1 when it is larger than `most`."""
    if abs(len(a) - len(b)) > most:
        return most + 1
    older, before, row = None, None, list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        older, before, row = before, row, [i]
        for j, y in enumerate(b, 1):
            cost = min(before[j] + 1, row[-1] + 1, before[j - 1] + (x != y))
            if older and j > 1 and x == b[j - 2] and a[i - 2] == y:
                cost = min(cost, older[j - 2] + 1)
            row.append(cost)
        if min(row) > most and min(before) > most:
            return most + 1
    return min(row[-1], most + 1)


def allowed(word):
    """How many letters may differ: none in a short word, where one letter makes another name."""
    return 0 if len(word) < 6 else 1 if len(word) < 9 else 2


def likeness(a, b):
    if a == b:
        return 1.0
    most = min(allowed(a), allowed(b))
    apart = distance(a, b, most) if most else 1
    return 1 - apart / max(len(a), len(b)) if apart <= most else 0.0


def telling(names, particles):
    """The words that tell names apart; all of them when there is nothing but particles."""
    return [w for w in names if w not in particles] or names


def score(asked, listed, unmatched_cost, particles):
    """0 to 1: how alike two names are, whatever the order of their words. A word only one of them has costs `unmatched_cost`."""
    left, right = telling(asked, particles), telling(listed, particles)
    if sorted(left) == sorted(right):
        return 1.0
    pairs = sorted(((likeness(a, b), i, j) for i, a in enumerate(left) for j, b in enumerate(right)), key=lambda p: (-p[0], p[1], p[2]))
    used_left, used_right, total, weight = set(), set(), 0.0, 0
    for value, i, j in pairs:
        if value and i not in used_left and j not in used_right:
            used_left.add(i)
            used_right.add(j)
            total, weight = total + value * len(left[i]), weight + len(left[i])
    extra = len(left) + len(right) - 2 * len(used_left)
    if not used_left or (len(used_left) == 1 and extra):  # one shared word is not the same name
        return 0.0
    return max(0.0, total / weight - unmatched_cost * extra)


def near(db, word):
    """Words on the lists that may be the same as `word`. Beyond the exact one, only words that share the first two or the last three letters."""
    found = {word}
    if allowed(word):
        rows = db.execute("SELECT word FROM words WHERE length(word) BETWEEN ? AND ? AND ((word >= ? AND word < ?) OR tail = ?)",
                          (len(word) - 2, len(word) + 2, word[:2], word[:2] + "\U0010ffff", word[-3:]))
        found |= {w for (w,) in rows if likeness(word, w)}
    return sorted(found)


def candidates(db, asked):
    """Rows of `names` that share enough words with the name asked: two, or one when it has only one."""
    shared = {}
    for word in asked:
        for like in near(db, word):
            for (name,) in db.execute("SELECT name_words.name FROM name_words JOIN words ON words.id = name_words.word WHERE words.word = ?", (like,)):
                shared.setdefault(name, set()).add(word)
    wanted = sorted(name for name, seen in shared.items() if len(seen) >= min(2, len(set(asked))))
    for start in range(0, len(wanted), 500):
        part = wanted[start:start + 500]
        yield from db.execute(f"SELECT entry, name, words, weak FROM names WHERE id IN ({','.join('?' * len(part))})", part)


def one_letter_apart(db, asked, particles):
    """Listed names that hold the same words but for one, which differs in one letter ("Hassan" and "Hasan"). They score nothing, and rule out an all-clear."""
    ours, found = telling(asked, particles), []
    if len(set(ours)) < 2:
        return found
    for word in dict.fromkeys(w for w in ours if len(w) > 3):
        rest = sorted(set(ours) - {word})
        same = " AND ".join(["id IN (SELECT name_words.name FROM name_words JOIN words ON words.id = name_words.word WHERE words.word = ?)"] * len(rest))
        for row in db.execute(f"SELECT entry, name, words FROM names WHERE {same}", rest):
            theirs = telling(row["words"].split(), particles)
            left, right = list((Counter(ours) - Counter(theirs)).elements()), list((Counter(theirs) - Counter(ours)).elements())
            if left == [word] and len(right) == 1 and len(right[0]) > 3 and distance(word, right[0], 1) == 1:
                found.append((row["entry"], row["name"]))
    return found


def summary():
    path = os.environ.get(DB_ENV, "")
    if not path or not Path(path).is_file():
        raise SourceDown("the sanctions list file is not mounted")
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def ship(number):
    """{"hits": [...], "lists": [...]}: the entries that carry this IMO number, of a ship or of a shipping company."""
    return naming("ships", "number", number, "IMO numbers")


def wallet(address):
    """{"hits": [...], "lists": [...]}: the entries that name this wallet address."""
    return naming("wallets", "address", wallet_key(address), "wallet addresses")


def naming(table, column, key, what):
    with closing(summary()) as db:
        db.row_factory = sqlite3.Row
        try:
            rows = db.execute(f"SELECT entries.* FROM {table} JOIN entries ON entries.id = {table}.entry WHERE {table}.{column} = ? ORDER BY entries.id", (key,))
        except sqlite3.OperationalError:
            raise SourceDown(f"the summary of the sanctions lists holds no {what} yet") from None
        hits = [dict(row) | {"score": 1.0, "matched_name": row["name"], "weak_alias": False, "births": []} for row in rows]
        return {"hits": hits, "lists": listed(db)}


def listed(db):
    return [dict(row) for row in db.execute("SELECT key, name, url, dated, read_at, entries FROM lists ORDER BY key")]


def search(name, options):
    """{"hits": [...], "holding": [...], "apart": [...], "lists": [...]}: the best name of every entry that scores at or above `possible_at`, best first. `holding` is filled
    for a name of one word that is no entry's whole name: the entries whose name has that word among others ("Rostec" in "State Corporation Rostec")."""
    forms, particles, best, holding = [words(name), words(name, company=True)], set(options["particles"]), {}, {}
    with closing(summary()) as db:
        db.row_factory = sqlite3.Row
        lists = listed(db)
        for row in candidates(db, telling(forms[1], particles)):
            value = round(max(score(form, row["words"].split(), options["unmatched_cost"], particles) for form in forms), 2)
            if value >= options["possible_at"] and value > best.get(row["entry"], (0,))[0]:
                best[row["entry"]] = (value, row["name"], bool(row["weak"]))
            elif len(forms[1]) == 1 and forms[1][0] in row["words"].split():
                holding.setdefault(row["entry"], row["name"])
        hits = []
        for entry, (value, matched, weak) in best.items():
            row = dict(db.execute("SELECT * FROM entries WHERE id = ?", (entry,)).fetchone())
            hits.append(row | {"score": value, "matched_name": matched, "weak_alias": weak, "births": row["births"].split("|") if row["births"] else []})
        inside = [dict(db.execute("SELECT list, reference, kind FROM entries WHERE id = ?", (entry,)).fetchone()) | {"matched_name": listed}
                  for entry, listed in sorted(holding.items())[:50] if entry not in best]
        apart = [dict(db.execute("SELECT list, reference FROM entries WHERE id = ?", (entry,)).fetchone()) | {"matched_name": listed}
                 for entry, listed in one_letter_apart(db, forms[1], particles)[:50] if entry not in best]
    return {"apart": apart, "hits": sorted(hits, key=lambda h: (-h["score"], h["id"]))[:50], "holding": inside, "lists": lists}
