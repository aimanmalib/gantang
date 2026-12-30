"""Screening a wallet address: whether an entry of the sanctions lists names it. What the question says about the address is no evidence and is not repeated."""
from teras import sekatan
from teras.balasan import reply


async def looked_up(client, addresses):
    """[(address, {"hits", "lists"})] for every address."""
    return [(one, await client.local("sanctions-wallets", sekatan.wallet_key(one), lambda one=one: sekatan.wallet(one))) for one in addresses]


def judged(address, held, asked):
    """(sentence, matched) for one address; `asked.lists` limits the answer to the lists the question names."""
    hits = held["hits"]
    here = [hit for hit in hits if not asked.lists or hit["list"] in asked.lists]
    names = "name" if len({hit["list"] for hit in here or hits}) > 1 else "names"
    where = " and the ".join(dict.fromkeys(hit["list"] for hit in here or hits))
    if here:
        return f"Yes. The wallet address {address} is sanctioned: the {where} {names} it as an address of {here[0]['name']}.", True
    if hits:
        return f"No. The wallet address {address} is not on {' or '.join(asked.named)}, but the {where} {names} it as an address of {hits[0]['name']}.", False
    return f"No. The wallet address {address} does not match any entry on the sanctions lists checked.", False


NOTE = "A list names some addresses only: a wallet of a listed party can be missing from it, and dealings with one are not traced here."


def told(held, person, asked, method, old):
    """The reply about wallet addresses. `person`: a name beside them, only when a list has it: "Ronin bridge exploiter" describes the wallet. `old`: lists whose copy is
    too old, in words."""
    said = [judged(address, found, asked) for address, found in held]
    lists, hits = held[0][1]["lists"], [(address, hit) for address, found in held for hit in found["hits"]]
    names = " ".join(f"The name {found['name']} matches {found['where']}." for found in person)
    text = " ".join([*(sentence for sentence, _ in said), names]).strip()
    if person and not any(matched for _, matched in said):
        text = f"Yes, by the name: {names[9:]} " + " ".join(sentence.removeprefix("No. ") for sentence, _ in said)
    matched = bool(person) or any(matched for _, matched in said)
    hits += [(found["name"], hit) for found in person for hit in found["sure"]]
    return reply(text, verdict="match" if matched else "no_match", method=method, confidence="partial" if old else "single",
                 fields={"name": "; ".join([*(address for address, _ in held), *(found["name"] for found in person)]), "matched": matched,
                         "match_score": 1.0 if matched else 0.0, "lists": list(dict.fromkeys(hit["list"] for _, hit in hits)) or [entry["name"] for entry in lists],
                         "matches": [{"name": name, "matched_name": hit["matched_name"], "score": hit["score"], "list": hit["list"], "reference": hit["reference"],
                                      "type": hit["kind"], "program": hit["program"], "listed": hit["listed"] or None} for name, hit in hits[:20]]},
                 evidence=[{"source": entry["name"], "url": entry["url"], "retrieved_at": entry["read_at"], "list_date": entry["dated"],
                            "entries": entry["entries"]} for entry in lists],
                 limitations=[f"Lists checked: {', '.join(entry['name'] for entry in lists)}.", NOTE, *([f"The copy of {old} is too old."] if old else [])])
