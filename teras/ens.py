"""ENS names on Ethereum: namehash (EIP-137), the registry's resolver for the name, and the resolver's addr() record. Read only."""
import re

from teras import evm
from teras.bukti import keccak

NAME = re.compile(r"(?<![\w.-])((?:[a-z0-9-]+\.)+eth)(?![\w-])", re.I)
REGISTRY = "0x00000000000C2E074eC69A0dFb2997BA6C7d2e1e"   # ENS registry, the same address since 2020 (docs.ens.domains)
RESOLVER = "0x0178b8bf"                                    # resolver(bytes32)
ADDR = "0x3b3b57de"                                        # addr(bytes32)


class NotAscii(Exception):
    """A name outside plain ASCII needs ENSIP-15 normalisation, which is not done here."""


def namehash(name):
    if not name.isascii():
        raise NotAscii(name)
    node = bytes(32)
    for label in reversed(name.lower().split(".")):
        node = keccak(node + keccak(label.encode()))
    return node.hex()


async def resolve(client, name, block):
    """(address or None, reason) of the name's addr() record at the block on Ethereum."""
    node = namehash(name)
    result, _ = await evm.call(client, "ethereum", REGISTRY, RESOLVER + node, block)
    words = evm.words_of(result)
    if not words or words[0] == 0:
        return None, f"{name} has no resolver in the ENS registry"
    resolver = f"0x{words[0]:040x}"
    result, _ = await evm.call(client, "ethereum", resolver, ADDR + node, block)
    words = evm.words_of(result)
    if not words or words[0] == 0:
        return None, f"{name} has a resolver but no Ethereum address record"
    return f"0x{words[0]:040x}", ""
