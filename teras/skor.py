"""The node's own scores of our services: for each pair of service and intent the mean of its newest epochs.

The record (`score_file` in config/inventori.yaml) is written from the public page /scores, by `python -m teras.inventori`
or by skrip/skor_nod.py. The README, the page and the inventory all take their figures
from it. An epoch in which the node gave a pair no score is left out; it does not count as 0. The node's order of services is not kept.
"""


def summary(rows, newest):
    """{mean, number of epochs, first and last epoch, time of the last score, the scores themselves} of one pair, or None without a score."""
    held = {row["epoch_id"]: row for row in rows if row["score"] is not None}
    kept = [held[epoch] for epoch in sorted(held)[-newest:]]
    if not kept:
        return None
    return {"purata": round(sum(row["score"] for row in kept) / len(kept), 4), "bilangan": len(kept), "epoch_pertama": kept[0]["epoch_id"],
            "epoch_terakhir": kept[-1]["epoch_id"], "masa_terakhir": kept[-1]["scored_at"], "skor": {str(row["epoch_id"]): row["score"] for row in kept}}


def intents(miner):
    """The intents a registration is for, a refused one included."""
    return list(dict.fromkeys([*miner["supported_intents"], *(row["intent_id"] for row in miner.get("validation") or [])]))


def record(read, cfg, node, read_at):
    """The whole record from [(service, its registration at the node, its rows of /scores)]. `slugs` fill the `{slug}` of `source`, so every mean can be looked up."""
    return {"read_at": read_at, "source": node + cfg["scores"], "newest": cfg["epochs"],
            "slugs": {name: miner["slug"] for name, miner, _ in read},
            "services": {name: {intent: summary([row for row in rows or [] if row["intent_id"] == intent], cfg["epochs"]) for intent in intents(miner)}
                         for name, miner, rows in read}}


def of(held, name, intent):
    """The summary of one pair, or None."""
    return held["services"].get(name, {}).get(intent)


def join(inventory, held):
    """The inventory with the summary of every pair in `skor_epoch`; the single scores stay in the record."""
    for one in inventory["units"]:
        for row in one["pasangan"]:
            found = of(held, one["nama"], row["intent"])
            row["skor_epoch"] = found and {key: value for key, value in found.items() if key != "skor"}
    return inventory


def shown(found):
    """The mean as the README and the page print it."""
    return f"{found['purata']:.2f}"
