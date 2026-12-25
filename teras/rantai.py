"""Talk to Ethereum Sepolia through Foundry's `cast`. Nothing here reads or prints a key except where `signed=True`.

`cast` takes a raw key only as `--private-key`; there is no environment variable for it. The key therefore stays in this process's
memory and in the argument list of the one `cast` child that signs, and every message that leaves this module has it blanked out.
"""
import json
import os
import re
import subprocess
from pathlib import Path

SEPOLIA = 11155111  # fixed in code on purpose: a config edit must not point this project at another chain
ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}")
KEY = re.compile(r"(?:0x)?[0-9a-fA-F]{64}")
REGISTERED = "MinerRegistered(uint256,address,string,bytes32,address,uint256,string[])"


class Refused(Exception):
    """The step was not taken. The message is safe to print and to record."""


def load_key(path, fields):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    for field in fields:
        value = data.get(field) if isinstance(data, dict) else None
        if isinstance(value, str) and KEY.fullmatch(value.strip()):
            value = value.strip()
            return value if value.startswith("0x") else "0x" + value
    raise Refused(f"no 32-byte hex key under any of {fields} in the key file")


def numbers(output):
    """Values printed by `cast call` for a tuple of integers: one per line, maybe followed by a readable form such as [1e6]."""
    return [int(line.split()[0], 0) for line in output.strip().splitlines() if line.strip()]


def intent_array(intents):
    return json.dumps(list(intents), separators=(",", ":"))


class Cast:
    def __init__(self, rpc, binary="cast", timeout=180, key=None, run=subprocess.run):
        self.rpc, self.binary, self.timeout, self._key, self._run = rpc, os.path.expanduser(binary), timeout, key, run

    def blank(self, text):
        if self._key:
            for form in {self._key, self._key.removeprefix("0x")}:
                text = text.replace(form, "<key>")
        return text

    def run(self, *args, signed=False, network=True):
        command = [self.binary, *map(str, args), *(["--rpc-url", self.rpc] if network else [])]
        if signed:
            if not self._key:
                raise Refused("no key was loaded; sending needs --key-file")
            command += ["--private-key", self._key]
        try:
            done = self._run(command, capture_output=True, text=True, timeout=self.timeout)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise Refused(self.blank(f"{args[0]} did not finish: {type(error).__name__}")) from None
        if done.returncode != 0:
            raise Refused(self.blank(f"cast {args[0]} failed: {(done.stderr or done.stdout).strip()[-600:]}"))
        return done.stdout

    def chain_id(self):
        return int(self.run("chain-id").strip())

    def guard(self):
        chain = self.chain_id()
        if chain != SEPOLIA:
            raise Refused(f"the RPC serves chain {chain}; only Ethereum Sepolia ({SEPOLIA}) is allowed")

    def call(self, to, signature, *args, sender=None):
        extra = ["--from", sender] if sender else []
        return self.run("call", to, signature, *args, *extra)

    def signer(self):
        return self.run("wallet", "address", signed=True, network=False).strip()

    def sign_message(self, text):
        """personal_sign (EIP-191) of a text the caller has checked."""
        return self.run("wallet", "sign", text, signed=True, network=False).strip()

    def fees(self, tip, margin):
        """(tip, highest fee) in wei. `cast` alone offers about twice the base fee; on a quiet chain that is less than the tip, and it refuses."""
        return tip, 2 * int(self.run("base-fee").split()[0]) + max(tip, margin)

    def send(self, to, signature, *args, fees):
        receipt = json.loads(self.run("send", to, signature, *args, "--priority-gas-price", fees[0], "--gas-price", fees[1], "--json", signed=True))
        if str(receipt.get("status")) not in ("0x1", "1"):
            raise Refused(f"transaction {receipt.get('transactionHash')} reverted")
        return receipt

    def topic(self, event):
        return self.run("keccak", event, network=False).strip().lower()


def registration_id(receipt, topic, diamond):
    """The id from the MinerRegistered event the Diamond emitted in this receipt."""
    for log in receipt.get("logs", []):
        topics = [value.lower() for value in log.get("topics", [])]
        if topics and topics[0] == topic and str(log.get("address", "")).lower() == diamond.lower() and len(topics) > 1:
            return int(topics[1], 16)
    raise Refused(f"transaction {receipt.get('transactionHash')} has no MinerRegistered event")
