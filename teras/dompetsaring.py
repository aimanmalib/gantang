"""Screening a wallet address: whether an entry of the sanctions lists names it. What the question says about the address is no evidence and is not repeated."""
import re

from teras import sekatan
from teras.balasan import reply

SHORT = re.compile(r"0x|bc1|[\w-]+\.eth\b", re.I)


async def looked_up(client, addresses):
    """[(address, {"hits", "lists"})] for every address."""
    return [(one, await client.local("sanctions-wallets", sekatan.wallet_key(one), lambda one=one: sekatan.wallet(one))) for one in addresses]


async def addresses(client, text):
    """(addresses to screen, what looks like one and is none). A text of any shape counts as an address when an entry names exactly it as one."""
    found, unread = sekatan.wallets_in(text), sekatan.unread_wallets(text)
    listed = [token for token, held in await looked_up(client, unread) if held["hits"]]
    return found + listed, [token for token in unread if token not in listed]


def blocking(unread, names, question):
    """The unreadable address that a question is about, or "": an answer about the names alone would then read as an all-clear for it. A transaction hash or an account
    number beside a name is no such address."""
    about = [token for token in unread if not names or any(token in name for name in names)
             or not sekatan.TX_HASH.fullmatch(token) and (SHORT.match(token) or re.search(r"\b(?:wallet|crypto)", question, re.I))]
    return next(iter(about), "")


def judged(address, held, asked):
    """(sentence, matched) for one address; `asked.lists` limits the answer to the lists the question names."""
    hits = held["hits"]
    here = [hit for hit in hits if not asked.lists or hit["list"] in asked.lists]
    names = "name" if len({hit["list"] for hit in here or hits}) > 1 else "names"
    where = " and the ".join(dict.fromkeys(hit["list"] for hit in here or hits))
    if here:
        return f"Yes. The wallet address {address} is sanctioned: the {where} {names} it as an address of {here[0]['name'].rstrip('.')}.", True
    if hits:
        return f"No. The wallet address {address} is not on {' or '.join(asked.named)}, but the {where} {names} it as an address of {hits[0]['name'].rstrip('.')}.", False
    return f"No. The wallet address {address} does not match any entry on the sanctions lists checked.", False


NOTE = "A list names some addresses only: a wallet of a listed party can be missing from it, and dealings with one are not traced here."


def told(held, person, asked, method, unread, old):
    """The reply about wallet addresses. `person`: a name beside them, only when a list has it: "Ronin bridge exploiter" describes the wallet.
    `unread`: what looks like an address and cannot be compared. `old`: lists whose copy is
    too old, in words."""
    said = [judged(address, found, asked) for address, found in held]
    lists, hits = held[0][1]["lists"], [(address, hit) for address, found in held for hit in found["hits"]]
    names = " ".join(f"The name {found['name']} matches {found['where']}." for found in person)
    text = " ".join([*(sentence for sentence, _ in said), names]).strip()
    if person and not any(matched for _, matched in said):
        text = f"Yes, by the name: {names[9:]} " + " ".join(sentence.removeprefix("No. ") for sentence, _ in said)
    if unread:
        text += f" Not screened: {', '.join(one[:70] for one in unread[:3])}, which is not a complete wallet address."
    matched = bool(person) or any(matched for _, matched in said)
    hits += [(found["name"], hit) for found in person for hit in found["sure"]]
    return reply(text, verdict="match" if matched else "no_match", method=method, confidence="partial" if old or unread else "single",
                 fields={"name": "; ".join([*(address for address, _ in held), *(found["name"] for found in person)]), "matched": matched,
                         "match_score": 1.0 if matched else 0.0, "lists": list(dict.fromkeys(hit["list"] for _, hit in hits)) or [entry["name"] for entry in lists],
                         "matches": [{"name": name, "matched_name": hit["matched_name"], "score": hit["score"], "list": hit["list"], "reference": hit["reference"],
                                      "type": hit["kind"], "program": hit["program"], "listed": hit["listed"] or None} for name, hit in hits[:20]]},
                 evidence=[{"source": entry["name"], "url": entry["url"], "retrieved_at": entry["read_at"], "list_date": entry["dated"],
                            "entries": entry["entries"]} for entry in lists],
                 limitations=[f"Lists checked: {', '.join(entry['name'] for entry in lists)}.", NOTE, *([f"The copy of {old} is too old."] if old else [])])
