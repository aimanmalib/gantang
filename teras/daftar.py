"""Register a service on the Telegraph network, or update its registration in place.

    uv run python -m teras.daftar <name> --wallet-file W [--key-file K] [--dry-run] [--intents register|all]

Every send follows the same steps: the RPC must serve Ethereum Sepolia; the intents must be leaf ids from our set; the YAML in
`rekod/yaml/` must be the one `teras/yaml_jana.py` would write now and the public address must serve the same bytes (the sha256 is
taken from the downloaded bytes); the call is dry-run with `cast call`; an intent line goes into `state/daftar.jsonl` before the
transaction and a result line after it. All of it happens under `flock state/dompet.lock`.

A service that already has an id is updated on that id, or left alone when its YAML and intents are unchanged. A send whose
result was never recorded blocks the service until someone looks at the chain: sending again could register it twice.
`--dry-run` (kering) reads only, records nothing and needs no key.
"""
import argparse
import datetime as dt
import fcntl
import json
import os
import sys
from contextlib import contextmanager, nullcontext
from pathlib import Path

import httpx

from skrip.semak_gas import Refused as WalletRefused
from skrip.semak_gas import wallet_address
from teras import pintu, yaml_jana
from teras.rantai import REGISTERED, Cast, Refused, intent_array, load_key, numbers, registration_id
from teras.semak_pisah import leaf_problems
from teras.tetapan import ROOT, intent_sets, limits, registration

REGISTER = "registerMiner(string,bytes32,address,uint256,string[])"
UPDATE = "updateMiner(uint256,string,bytes32,address,uint256,string[])"
ENDED = ("deregistered", "superseded")
FAILURES = (Refused, httpx.HTTPError, yaml_jana.Invalid, KeyError, OSError, ValueError)  # one service fails, the others go on


def now():
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


def reason(error):
    return str(error) if isinstance(error, Refused) else f"{type(error).__name__}: {error}"


class Records:
    """Append-only log of what was about to be sent and what came of it."""

    def __init__(self, path):
        self.path = Path(path)

    def lines(self):
        if not self.path.is_file():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def add(self, **row):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as out:
            out.write(json.dumps({"at": now(), **row}, sort_keys=True) + "\n")
            out.flush()
            os.fsync(out.fileno())

    def state(self, name):
        """{"id", "sha", "intents", "open"} for one service; open = an intent line with no result after it."""
        found = {"id": None, "sha": None, "intents": [], "open": None}
        for row in self.lines():
            if row.get("service") != name:
                continue
            if row["kind"] == "intent":
                found["open"] = row
            elif row["kind"] in ("result", "failed"):
                found["open"] = None
                if row["kind"] == "result":
                    found.update(id=row["registration_id"], sha=row["sha"], intents=sorted(row["intents"]))
        return found

    def registered(self):
        return {row["service"]: row["registration_id"] for row in self.lines() if row["kind"] == "result" and row.get("service")}


@contextmanager
def wallet_lock(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def download(url):
    cfg = registration()
    reply = httpx.get(url, headers={"User-Agent": limits()["user_agent"]}, timeout=cfg["download_timeout_s"], follow_redirects=False)
    if reply.status_code != 200:
        raise Refused(f"{url} answered HTTP {reply.status_code}; deploy the YAML first")
    return reply.content


def node_json(path):
    reply = httpx.get(registration()["node"] + path, headers={"User-Agent": limits()["user_agent"]}, timeout=20)
    reply.raise_for_status()
    return reply.json()


def published(name, intents, fetch):
    """(url, sha256) of the newest YAML version, after checking it is current and served publicly byte for byte."""
    doc = yaml_jana.build(name, intents)
    yaml_jana.check(doc, intents)
    existing = yaml_jana.versions(name)
    if not existing or existing[-1][1].read_bytes() != yaml_jana.render(doc):
        raise Refused(f"rekod/yaml has no current YAML for {name}; run `python -m teras.yaml_jana {name}`, commit and deploy")
    url = yaml_jana.public_url(existing[-1][1])
    served = fetch(url)
    if served != existing[-1][1].read_bytes():
        raise Refused(f"{url} serves other bytes than {existing[-1][1].name}; deploy first")
    return url, yaml_jana.sha256(served)


def on_node(slug, address, lookup):
    """Registration ids the node lists for this slug under our wallet (ended ones left out)."""
    try:
        listing = lookup(f"/miner-dispatcher/miners/address/{address.lower()}/yamls")
    except (httpx.HTTPError, ValueError) as error:
        raise Refused(f"the node did not list our registrations: {type(error).__name__}") from None
    return [row["registration_id"] for row in listing.get("yamls", []) if row.get("slug") == slug and row.get("activation_status") not in ENDED]


def ensure_bond(cast, address, new_intents, dry, records):
    """Mint test USDC and approve the Diamond when the next bond would not be covered."""
    cfg = registration()
    covered, _usd, held = numbers(cast.call(cfg["diamond"], "minerBondOf(address)(uint256,uint256,uint256)", address))
    quote = numbers(cast.call(cfg["diamond"], "quoteMinerBond(uint256)(uint256,uint256)", covered + new_intents))[1]
    need = max(0, quote - held)
    balance = numbers(cast.call(cfg["usdc"], "balanceOf(address)(uint256)", address))[0]
    allowance = numbers(cast.call(cfg["usdc"], "allowance(address,address)(uint256)", address, cfg["diamond"]))[0]
    steps = []
    if balance < need:
        steps.append(("mint", "mint(address,uint256)", address, max(cfg["mint_usdc"], need)))
    if allowance < need:
        steps.append(("approve", "approve(address,uint256)", cfg["diamond"], max(cfg["approve_usdc"], need)))
    for action, signature, *args in steps:
        print(f"bond: {action} {args[-1]} (bond needs {need}, balance {balance}, allowance {allowance}){' (dry run, not sent)' if dry else ''}")
        if not dry:
            pintu.ask()
            fees = cast.fees(cfg["priority_fee_wei"], cfg["fee_margin_wei"])
            records.add(kind="bond", action=action, amount=args[-1])
            receipt = cast.send(cfg["usdc"], signature, *args, fees=fees)
            records.add(kind="bond_done", action=action, tx=receipt.get("transactionHash"))
    return steps


def register(name, *, cast, address, records, intents=None, dry=False, fetch=download, lookup=node_json, lock=None):
    """Returns (action, registration id). action: registered, updated, unchanged, dry-register, dry-update."""
    cfg = registration()
    entry = yaml_jana.entry(name)
    intents = list(intents or [entry["register"]])
    problems = leaf_problems(intents, intent_sets())
    if problems:
        raise Refused("; ".join(problems))
    cast.guard()
    url, sha = published(name, intents, fetch)
    with wallet_lock(lock or ROOT / cfg["lock"]) if not dry else nullcontext():
        state = records.state(name)
        if state["open"]:
            raise Refused(f"a {state['open']['action']} of {name} sent at {state['open']['at']} has no recorded result; check the chain and add a result or failed line")
        if state["id"] is None:
            listed = on_node(entry["slug"], address, lookup)
            if listed:
                raise Refused(f"the node already lists {entry['slug']} as {listed}; record that id before anything else is sent")
        elif state["sha"] == sha and state["intents"] == sorted(intents):
            return "unchanged", state["id"]
        signature, head = (REGISTER, []) if state["id"] is None else (UPDATE, [state["id"]])
        args = [*head, url, sha, address, cfg["min_price_usdc"], intent_array(intents)]
        action = "register" if state["id"] is None else "update"
        if ensure_bond(cast, address, len(intents), dry, records) and dry:
            return f"dry-{action} after the bond steps above", None  # the call would only revert on the allowance
        expected = numbers(cast.call(cfg["diamond"], f"{signature}(uint256)", *args, sender=address))[0]  # cast call first, always
        if dry:
            return f"dry-{action}", expected
        pintu.ask()
        fees = cast.fees(cfg["priority_fee_wei"], cfg["fee_margin_wei"])  # read before the intent line: a failure here sent nothing
        records.add(kind="intent", service=name, action=action, url=url, sha=sha, intents=intents, expected_id=expected)
        try:
            receipt = cast.send(cfg["diamond"], signature, *args, fees=fees)
        except Refused as error:
            if "revert" in str(error).lower():  # refused while estimating: nothing was broadcast
                records.add(kind="failed", service=name, action=action, reason=str(error))
            raise
        found = registration_id(receipt, cast.topic(REGISTERED), cfg["diamond"])
        records.add(kind="result", service=name, action=action, registration_id=found, sha=sha, intents=intents, url=url,
                    tx=receipt.get("transactionHash"))
        return ("registered" if action == "register" else "updated"), found


def tools(wallet_file, key_file=None):
    """(Cast, address) from the wallet file (addresses only) and, for sending, the key file."""
    cfg = registration()
    chain = json.loads((ROOT / "config" / "rantaian.json").read_text(encoding="utf-8"))
    try:
        address = wallet_address(wallet_file, chain["wallet_network_key"])
    except WalletRefused as error:
        raise Refused(str(error)) from None
    key = load_key(key_file, cfg["key_fields"]) if key_file else None
    cast = Cast(chain["rpc"][0], cfg["cast"], cfg["cast_timeout_s"], key)
    if key and cast.signer().lower() != address.lower():
        raise Refused("the key file does not belong to the wallet address")
    return cast, address


def main(argv=None):
    parser = argparse.ArgumentParser(description="Register or update services on the Telegraph network (Ethereum Sepolia).")
    parser.add_argument("names", nargs="+")
    parser.add_argument("--wallet-file", default=os.environ.get("GANTANG_WALLET_FILE"), required="GANTANG_WALLET_FILE" not in os.environ)
    parser.add_argument("--key-file", default=os.environ.get("GANTANG_KEY_FILE"))
    parser.add_argument("--dry-run", "--kering", action="store_true", help="cast call only: nothing is sent or recorded")
    parser.add_argument("--intents", choices=["register", "all"], default="register")
    args = parser.parse_args(argv)
    try:
        cast, address = tools(args.wallet_file, None if args.dry_run else args.key_file)
    except Refused as error:
        print(f"daftar: refused: {error}", file=sys.stderr)
        return 2
    records, code = Records(ROOT / registration()["records"]), 0
    for name in args.names:
        try:
            entry = yaml_jana.entry(name)
            intents = [entry["register"]] + (entry.get("later", []) if args.intents == "all" else [])
            action, found = register(name, cast=cast, address=address, records=records, intents=intents, dry=args.dry_run)
            print(f"{name}: {action} id {found}")
        except pintu.Stopped as error:
            print(f"{name}: {error}", file=sys.stderr)
            return pintu.STOPPED_EXIT
        except FAILURES as error:
            print(f"{name}: refused: {reason(error)}", file=sys.stderr)
            code = 1
    return code


if __name__ == "__main__":
    sys.exit(main())
