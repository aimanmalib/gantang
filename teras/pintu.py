"""The owner's stop switch. While the stop file exists, nothing is sent to the chain.

NIAT_KELUAR: `teras/daftar.py` asks here first, then writes an intent line, then sends. A stop therefore leaves no open intent behind.
PERANAN_HENTI in the environment names another stop file (tests use this). PERANAN_KELUAR_PY may name a script that keeps a list of refusals.
"""
import os
import subprocess
import sys

from teras.rantai import Refused
from teras.tetapan import registration

GATE = "gantang-daftar"
STOPPED_EXIT = 5


class Stopped(Refused):
    """The owner stopped every outgoing action."""


def ask():
    """Raise Stopped when the stop file exists. The refusal is reported when a reporter is configured; a broken reporter changes nothing."""
    if not os.path.exists(os.environ.get("PERANAN_HENTI") or os.path.expanduser(registration()["stop_file"])):
        return
    reporter = os.environ.get("PERANAN_KELUAR_PY")
    if reporter:
        try:
            subprocess.run([sys.executable, reporter, "tolak", GATE], capture_output=True, timeout=30, check=False)
        except (OSError, subprocess.SubprocessError):
            pass
    raise Stopped("stopped by the owner; nothing is sent until the stop file is removed")
