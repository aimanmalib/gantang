#!/usr/bin/env python3
"""Watch the test wallet and keep a marker file while it holds gas on Ethereum Sepolia.

    python3 skrip/semak_gas.py --wallet-file <wallet.json> [--on-change]

The wallet file holds addresses only; this script never reads a key and never sends a transaction. Every endpoint has to report
the Sepolia chain id before its balance counts. The marker appears as soon as one endpoint sees a balance. It is removed only
when enough endpoints agree on zero, so one lagging or unreachable endpoint cannot stop registrations.

Exit codes: 0 gas present, 1 no gas yet (0 with --on-change, where waiting is normal), 2 bad configuration or no usable
reading (the marker is left as it was).
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEPOLIA = 11155111  # fixed in code on purpose: a config edit must not point this project at another chain
ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}")


class Refused(Exception):
    """The configuration or the wallet file cannot be used."""


def load_config(path):
    cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    if cfg.get("chain_id") != SEPOLIA:
        raise Refused(f"chain id {cfg.get('chain_id')} refused: only {SEPOLIA} is allowed")
    return cfg


def wallet_address(path, network_key):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    for wallet in data.get("dompet", []):
        if network_key in wallet.get("rangkaian", []) and ADDRESS.fullmatch(wallet.get("alamat", "")):
            return wallet["alamat"]
    raise Refused(f"no {network_key} address in the wallet file")


def rpc_call(url, method, params, timeout):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    request = urllib.request.Request(url, body, {"Content-Type": "application/json", "User-Agent": "gantang/0.1"})
    with urllib.request.urlopen(request, timeout=timeout) as reply:
        return int(json.load(reply)["result"], 16)


def read_balance(url, address, timeout, call=rpc_call):
    """Balance in wei, or None when the endpoint fails or serves another chain."""
    try:
        if call(url, "eth_chainId", [], timeout) != SEPOLIA:
            return None
        return call(url, "eth_getBalance", [address, "latest"], timeout)
    except (OSError, ValueError, KeyError, TypeError):
        return None


def decide(readings, min_zero):
    """Balance to act on, or None when the readings are not enough to decide."""
    seen = [r for r in readings if r is not None]
    if any(seen):
        return max(seen)
    return 0 if len(seen) >= min_zero else None


def write_marker(path, address, balance):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=path.name)
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        out.write(f"address={address}\nbalance_wei={balance}\nread_at={now}\n")
    os.replace(temporary, path)


def run(cfg, address, marker, call=rpc_call):
    """Returns (exit code, message, whether the marker appeared or disappeared)."""
    with ThreadPoolExecutor(len(cfg["rpc"])) as pool:
        readings = list(pool.map(lambda url: read_balance(url, address, cfg["rpc_timeout_s"], call), cfg["rpc"]))
    balance = decide(readings, cfg["min_zero_readings"])
    had = marker.exists()
    if balance is None:
        return 2, f"undecided: {sum(r is not None for r in readings)} of {len(readings)} endpoints usable", False
    if balance:
        write_marker(marker, address, balance)
        return 0, f"gas present: {balance} wei at {address}", not had
    marker.unlink(missing_ok=True)
    return 1, f"no gas yet at {address}", had


def main(argv=None, call=rpc_call):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--wallet-file", required=True)
    parser.add_argument("--config", default=ROOT / "config" / "rantaian.json")
    parser.add_argument("--marker", help="override the marker path from the config")
    parser.add_argument("--on-change", action="store_true", help="for scheduled runs: print only changes and failures")
    args = parser.parse_args(argv)
    try:
        cfg = load_config(args.config)
        address = wallet_address(args.wallet_file, cfg["wallet_network_key"])
    except (Refused, OSError, ValueError) as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    code, message, changed = run(cfg, address, Path(args.marker) if args.marker else ROOT / cfg["gas_marker"], call)
    if changed or code == 2 or not args.on_change:
        print(f"{dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')} {message}")
    return 0 if args.on_change and code == 1 else code


if __name__ == "__main__":
    sys.exit(main())
