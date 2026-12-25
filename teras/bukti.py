"""Keccak-256, RLP and Merkle-Patricia proofs: enough to recompute a block hash from its header and to check a state proof against its state root.

Pure functions on bytes. Nothing here trusts the RPC that supplied the data: a wrong header gives another hash, a wrong node breaks the path.
"""

MASK = (1 << 64) - 1
RATE = 136
HEADER = ("parentHash", "sha3Uncles", "miner", "stateRoot", "transactionsRoot", "receiptsRoot", "logsBloom", "difficulty", "number", "gasLimit", "gasUsed",
          "timestamp", "extraData", "mixHash", "nonce")
LATER = ("baseFeePerGas", "withdrawalsRoot", "blobGasUsed", "excessBlobGas", "parentBeaconBlockRoot", "requestsHash")  # added by later forks, in this order
NUMBERS = {"difficulty", "number", "gasLimit", "gasUsed", "timestamp", "baseFeePerGas", "blobGasUsed", "excessBlobGas"}


class BadProof(Exception):
    """The proof does not hold. The message says where it breaks and is safe to show."""


def _constants():
    """Round constants from the degree-8 LFSR, rotation offsets from the (1, 0) walk, both as the Keccak reference defines them."""
    rounds, state = [], 1
    for _ in range(24):
        constant = 0
        for power in range(7):
            if state & 1:
                constant |= 1 << ((1 << power) - 1)
            state = (state << 1) ^ (0x171 if state & 0x80 else 0)
        rounds.append(constant)
    turns, x, y = [0] * 25, 1, 0
    for step in range(24):
        turns[x + 5 * y] = (step + 1) * (step + 2) // 2 % 64
        x, y = y, (2 * x + 3 * y) % 5
    return rounds, turns


ROUNDS, TURNS = _constants()
MOVES = [(x + 5 * y, y + 5 * ((2 * x + 3 * y) % 5), TURNS[x + 5 * y]) for x in range(5) for y in range(5)]


def _permute(a):
    for constant in ROUNDS:
        c = [a[x] ^ a[x + 5] ^ a[x + 10] ^ a[x + 15] ^ a[x + 20] for x in range(5)]
        d = [c[x - 1] ^ (((c[(x + 1) % 5] << 1) | (c[(x + 1) % 5] >> 63)) & MASK) for x in range(5)]
        b = [0] * 25
        for source, target, turn in MOVES:
            lane = a[source] ^ d[source % 5]
            b[target] = ((lane << turn) | (lane >> (64 - turn))) & MASK
        for y in range(0, 25, 5):
            r0, r1, r2, r3, r4 = b[y:y + 5]
            a[y], a[y + 1], a[y + 2], a[y + 3], a[y + 4] = r0 ^ (~r1 & r2), r1 ^ (~r2 & r3), r2 ^ (~r3 & r4), r3 ^ (~r4 & r0), r4 ^ (~r0 & r1)
        a[0] ^= constant


def keccak(data):
    """Keccak-256 with the original padding, as Ethereum uses it (not the later SHA3-256)."""
    padded = bytearray(data) + b"\x01" + bytes(RATE - 1 - len(data) % RATE)
    padded[-1] |= 0x80
    state = [0] * 25
    for start in range(0, len(padded), RATE):
        for lane in range(RATE // 8):
            state[lane] ^= int.from_bytes(padded[start + 8 * lane:start + 8 * lane + 8], "little")
        _permute(state)
    return b"".join(lane.to_bytes(8, "little") for lane in state[:4])


def raw(text):
    text = text.removeprefix("0x")
    return bytes.fromhex(text if len(text) % 2 == 0 else "0" + text)


def _length(size, offset):
    if size < 56:
        return bytes([offset + size])
    size = size.to_bytes((size.bit_length() + 7) // 8, "big")
    return bytes([offset + 55 + len(size)]) + size


def encode(item):
    if isinstance(item, list):
        body = b"".join(map(encode, item))
        return _length(len(body), 0xC0) + body
    if isinstance(item, int):
        item = item.to_bytes((item.bit_length() + 7) // 8, "big")
    return item if len(item) == 1 and item[0] < 0x80 else _length(len(item), 0x80) + item


def decode(data):
    """One RLP item that fills `data` exactly. Raises BadProof for anything else."""
    try:
        item, end = _decode(data, 0, 0)
    except (IndexError, ValueError):
        raise BadProof("a node is not valid RLP") from None
    if end != len(data):
        raise BadProof("a node is not valid RLP")
    return item


def _decode(data, at, depth):
    if depth > 8:
        raise ValueError
    lead = data[at]
    if lead < 0x80:
        return data[at:at + 1], at + 1
    is_list, base = lead >= 0xC0, 0xC0 if lead >= 0xC0 else 0x80
    size, at = lead - base, at + 1
    if size > 55:
        width = size - 55
        size, at = int.from_bytes(data[at:at + width], "big"), at + width
    end = at + size
    if end > len(data):
        raise ValueError
    if not is_list:
        return data[at:end], end
    items = []
    while at < end:
        item, at = _decode(data, at, depth + 1)
        items.append(item)
    if at != end:
        raise ValueError
    return items, end


def header_hash(block):
    """The hash of a block header given as the JSON an RPC returns; None when a field it needs is missing or not hex."""
    fields = [*HEADER, *(name for name in LATER if block.get(name) is not None)]
    try:
        values = [int(block[name], 16) if name in NUMBERS else raw(block[name]) for name in fields]
    except (KeyError, ValueError, TypeError, AttributeError):
        return None
    return "0x" + keccak(encode(values)).hex()


def nibbles(data):
    return [half for byte in data for half in (byte >> 4, byte & 15)]


def walk(root, key, proof):
    """The value stored under `key` in the trie with this root, or None when the proof shows that nothing is stored there."""
    path, wanted = nibbles(keccak(key)), root
    for index, node_bytes in enumerate(proof):
        if keccak(node_bytes) != wanted:
            raise BadProof(f"node {index} of the proof does not have the hash its parent names")
        node = decode(node_bytes)
        while True:  # a short child is written inside its parent
            if not isinstance(node, list) or len(node) not in (2, 17):
                raise BadProof(f"node {index} of the proof is not a trie node")
            if len(node) == 17:
                if not path:
                    return node[16] or None
                child, path = node[path[0]], path[1:]
            else:
                part = nibbles(node[0]) if isinstance(node[0], bytes) else []
                if not part or part[0] > 3:
                    raise BadProof(f"node {index} of the proof has no valid path")
                leaf, part = part[0] >= 2, part[1 if part[0] % 2 else 2:]
                if path[:len(part)] != part or (leaf and len(path) != len(part)):
                    return None
                if leaf:
                    return node[1]
                child, path = node[1], path[len(part):]
            if child == b"":
                return None
            if not isinstance(child, list):
                break
            node = child
        wanted = child
    raise BadProof("the proof stops before the end of the path" if proof else "the proof has no nodes")


def account(state_root, address, proof):
    """{nonce, balance, storage_root, code_hash} of an address, proven against the state root; None when the address is proven to be empty."""
    value = walk(raw(state_root), raw(address), [raw(node) for node in proof])
    if value is None:
        return None
    fields = decode(value)
    if not isinstance(fields, list) or len(fields) < 4:
        raise BadProof("the proven value is not an account")
    return {"nonce": int.from_bytes(fields[0], "big"), "balance": int.from_bytes(fields[1], "big"), "storage_root": "0x" + fields[2].hex(),
            "code_hash": "0x" + fields[3].hex()}
