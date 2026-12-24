#!/usr/bin/env python3
"""Check that the three intent sets stay apart, here and on the node.

    python3 teras/semak_pisah.py [--set-file F] [--compare COPY] [--address 0x…] [--offline]

M + R are the intents our miners answer, K the intents we write evaluation rows for, A the intents we train evaluators for. No intent
and no family may sit in two of them. Other repositories keep a byte-identical copy of the set file and call this script with
`--compare <their copy>` before they register or upload anything.

Against the node's public data: every intent in the sets must be canonical there, and when `--address` is given, no registration of
that wallet may carry an intent from K or A.

Standard library only, so any repository on the host can run it. Exit codes: 0 apart, 1 overlap or mismatch, 2 the node could not be read.
"""
import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SET_FILE = HERE / "set-intent.json"
NODE = "https://devnode.telegraphprotocol.com"
GROUPS = {"M+R": ("M", "R"), "K": ("K",), "A": ("A",)}


class Unreadable(Exception):
    """The node did not give an answer that can be checked."""


def groups(sets):
    """Group name -> {intent ids and family names}."""
    return {name: {value for key in keys for row in sets[key] for value in (row["intent"], row["family"])} for name, keys in GROUPS.items()}


def overlaps(sets):
    found = []
    named = groups(sets)
    names = list(named)
    for i, first in enumerate(names):
        for second in names[i + 1:]:
            for value in sorted(named[first] & named[second]):
                found.append(f"{value} is in both {first} and {second}")
    return found


def leaf_problems(intents, sets):
    """Problems with intents we are about to register: they must be leaf ids from M or R, never a family name standing in for a leaf."""
    ours = {row["intent"]: row for key in GROUPS["M+R"] for row in sets[key]}
    families = {row["family"]: row["intent"] for key in sets if key in "MRKA" for row in sets[key]}
    others = groups(sets)["K"] | groups(sets)["A"]
    found = []
    for intent in intents:
        if intent in ours:
            continue
        if intent in families and families[intent] != intent:
            found.append(f"{intent} is a family name; register the leaf id {families[intent]}")
        elif intent in others:
            found.append(f"{intent} belongs to K or A, which our miners never register")
        else:
            found.append(f"{intent} is not in M or R")
    return found


def get_json(url, timeout=20):
    request = urllib.request.Request(url, headers={"User-Agent": "gantang/0.1", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            return json.load(reply)
    except (OSError, ValueError, urllib.error.URLError) as error:
        raise Unreadable(f"{url}: {error}") from error


def node_problems(sets, fetch, node=NODE, address=None):
    listing = fetch(f"{node}/engine/v1/intents")
    if not isinstance(listing, dict) or not isinstance(listing.get("intents"), list):
        raise Unreadable("the intent list has an unknown shape")
    canonical = {row.get("intent_id") for row in listing["intents"] if row.get("canonical", True)}
    found = [f"{row['intent']} ({key}) is not a canonical intent on the node" for key in "MRKA" for row in sets[key] if row["intent"] not in canonical]
    if address:
        forbidden = groups(sets)["K"] | groups(sets)["A"]
        mine = fetch(f"{node}/miner-dispatcher/miners/address/{address.lower()}/yamls")
        for row in (mine or {}).get("yamls", []):
            if row.get("activation_status") in ("deregistered", "superseded"):
                continue
            miner = (fetch(f"{node}/api/miners/{row['registration_id']}") or {}).get("miner", {})
            intents = miner.get("supported_intents") or (miner.get("semantics") or {}).get("supported_intents") or []
            found += [f"registration {row['registration_id']} ({row.get('slug')}) carries {intent} from K or A" for intent in intents if intent in forbidden]
    return found


def main(argv=None, fetch=get_json):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--set-file", type=Path, default=SET_FILE)
    parser.add_argument("--compare", type=Path, help="another repository's copy; it must be byte-identical")
    parser.add_argument("--address", help="wallet whose registrations are checked on the node")
    parser.add_argument("--node", default=NODE)
    parser.add_argument("--offline", action="store_true", help="skip the node (local checks only)")
    args = parser.parse_args(argv)
    raw = args.set_file.read_bytes()
    problems = []
    if args.compare and args.compare.read_bytes() != raw:
        problems.append(f"{args.compare} differs from {args.set_file}")
    sets = json.loads(raw)
    problems += overlaps(sets)
    if not args.offline:
        try:
            problems += node_problems(sets, fetch, args.node, args.address)
        except Unreadable as error:
            print(f"semak_pisah: node not readable: {error}", file=sys.stderr)
            return 2
    for problem in problems:
        print(f"semak_pisah: {problem}", file=sys.stderr)
    if problems:
        return 1
    counts = ", ".join(f"{name} {len([r for key in keys for r in sets[key]])}" for name, keys in GROUPS.items())
    print(f"semak_pisah: apart ({counts}){'' if args.offline else ', checked against the node'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
