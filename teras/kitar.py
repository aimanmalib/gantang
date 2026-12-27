"""One round of the registration queue (decision KG5), run every 10 minutes by cron on the host.

    uv run python -m teras.kitar --wallet-file W --key-file K

1. No gas marker = nothing is sent; the round only reads the node.
2. `teras/semak_pisah.py` must exit 0, or the round stops before any send.
3. Each service named in `state/sedia-daftar.json` (written only for services that passed the local judge) and not yet registered is
   registered with its single `register` intent. Whatever goes wrong with one service is printed and the next one is tried.
4. `teras/pantau.py` reads the node for every registration, also after a round in which something failed.

A service that already has an id is never registered again here; repairs go through `teras/daftar.py` by hand.
"""
import argparse
import json
import os
import sys
from pathlib import Path

from teras import pantau, pintu, semak_pisah
from teras.daftar import FAILURES, Records, now, reason, register, tools
from teras.rantai import Refused
from teras.tetapan import ROOT, registration


def queued(path):
    path = Path(path)
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    names = data.get("services", []) if isinstance(data, dict) else data
    return [name for name in names if isinstance(name, str)]


def cycle(root, make_tools, *, check=semak_pisah.main, get=pantau.http_get, send=register, out=print):
    """Returns the exit code: 0 round done, 1 the sets overlap, 2 the sets could not be checked, 5 stopped by the owner."""
    cfg, ended = registration(), 0
    records = Records(root / cfg["records"])
    waiting = [name for name in queued(root / cfg["queue"]) if records.state(name)["id"] is None]
    if not (root / cfg["gas_marker"]).is_file():
        out(f"kitar: no gas marker; {len(waiting)} waiting")
    elif waiting:
        try:
            cast, address = make_tools()
        except Refused as error:
            out(f"kitar: refused: {error}")
            pantau.poll(records, root / cfg["status"], get=get, out=out, board=root / cfg["board"])
            return 2
        code = check(["--address", address])
        if code != 0:
            out(f"kitar: semak_pisah exit {code}; nothing sent")
            return code
        for name in waiting:
            try:
                action, found = send(name, cast=cast, address=address, records=records, lock=root / cfg["lock"])
                out(f"kitar: {name} {action} id {found}")
            except pintu.Stopped as error:
                out(f"kitar: {error}")
                ended = pintu.STOPPED_EXIT
                break
            except FAILURES as error:
                out(f"kitar: {name} refused: {reason(error)}")
    pantau.poll(records, root / cfg["status"], get=get, out=out, board=root / cfg["board"])
    return ended


def main(argv=None):
    parser = argparse.ArgumentParser(description="One round of the registration queue.")
    parser.add_argument("--wallet-file", default=os.environ.get("GANTANG_WALLET_FILE"))
    parser.add_argument("--key-file", default=os.environ.get("GANTANG_KEY_FILE"))
    args = parser.parse_args(argv)

    def make_tools():
        if not args.wallet_file or not args.key_file:
            raise Refused("sending needs --wallet-file and --key-file")
        return tools(args.wallet_file, args.key_file)

    code = cycle(ROOT, make_tools)
    records = Records(ROOT / registration()["records"])
    print(f"kitar: {now()} round done, exit {code}, {len(records.registered())} registered, {len(queued(ROOT / registration()['queue']))} in the queue file")
    return code


if __name__ == "__main__":
    sys.exit(main())
