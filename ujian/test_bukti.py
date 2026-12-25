"""chain-proof and validator-duty: hashes, state proofs, bridge transfers and rewards. No network."""
import asyncio
import copy
import hashlib
import json

import pytest

from app import run
from servis import chain_proof
from teras import bukti, katalog, silang
from ukur.rakaman import Replay

MULTICALL = "0xcA11bde05977b3631167028862bE2a173976CA11"
SENDER = "0x" + "11" * 20
USDC = {"ethereum": "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48", "base": "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"}


def ask(name, params, client=None):
    return asyncio.run(run(katalog.live()[name], params, client or Replay(name)))


def test_keccak_known_answers():
    """The empty string and "abc" from the Keccak team, and lengths on both sides of the 136-byte block against each other."""
    assert bukti.keccak(b"").hex() == "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470"
    assert bukti.keccak(b"abc").hex() == "4e03657aea45a94fc7d47ba826c8d667c0d1e6e33a64a036ec44f58fa12d6c45"
    assert len({bukti.keccak(b"a" * size) for size in range(134, 139)}) == 5
    assert bukti.keccak(b"").hex() != hashlib.sha3_256(b"").hexdigest()


@pytest.mark.parametrize("item", [b"", b"\x00", b"\x7f", b"\x80", b"dog", b"a" * 55, b"a" * 56, b"a" * 300, [], [b"cat", [b"dog", []]], [b"a" * 60] * 5])
def test_rlp_round_trip(item):
    assert bukti.decode(bukti.encode(item)) == item


@pytest.mark.parametrize("data", [b"", b"\x83do", b"\xc2\x83a", b"\xb8", b"dog", b"\xc1" * 12 + b"\xc0", b"\xf8\xff"])
def test_broken_rlp_is_refused(data):
    with pytest.raises(bukti.BadProof):
        bukti.decode(data)


def test_empty_trie_value_and_missing_proof():
    leaf = bukti.encode([b"\x20" + bukti.keccak(b"k"), b"value"])
    root = bukti.keccak(leaf)
    assert bukti.walk(root, b"k", [leaf]) == b"value"
    assert bukti.walk(root, b"another key", [leaf]) is None
    with pytest.raises(bukti.BadProof):
        bukti.walk(root, b"k", [])
    with pytest.raises(bukti.BadProof):
        bukti.walk(bytes(32), b"k", [leaf])


def changed(edit):
    """The recording of chain-proof with every JSON-RPC result passed through edit(method, params, result)."""
    replay = Replay("chain-proof")
    replay.data = copy.deepcopy(replay.data)
    for key, held in replay.data["http"].items():
        sent, body = json.loads(key.split(" ", 2)[2]), json.loads(held["body"])
        if body.get("result") is not None:
            body["result"] = edit(sent["method"], sent["params"], body["result"])
            held["body"] = json.dumps(body)
    return replay


def same_code(client=None):
    return ask("chain-proof", {"question": f"Is contract {MULTICALL} the same on Ethereum and Arbitrum?"}, client)


def test_the_untouched_recording_is_consistent():
    assert same_code()["consistent"] is True and same_code(changed(lambda method, params, result: result))["consistent"] is True


def flip(text):
    return text[:-1] + ("0" if text[-1] != "0" else "1")


def proof_node(method, params, result):
    if method == "eth_getProof":
        result["accountProof"][-1] = flip(result["accountProof"][-1])
    return result


def first_node(method, params, result):
    if method == "eth_getProof":
        result["accountProof"][0] = flip(result["accountProof"][0])
    return result


def header_field(method, params, result):
    if method == "eth_getBlockByNumber":
        result["gasUsed"] = hex(int(result["gasUsed"], 16) + 1)
    return result


@pytest.mark.parametrize("edit", [proof_node, first_node, header_field])
def test_an_rpc_that_lies_never_gives_a_verdict(edit):
    """A changed proof node or header field: the answer does not say that the states agree."""
    body = same_code(changed(edit))
    assert body.get("consistent") is not True and body["confidence"] <= 0.5


def test_code_that_does_not_have_the_proven_hash_is_not_compared():
    """Permit2 has other bytes on every chain, so its code is read; code with another hash than the proven one counts for nothing."""
    question = {"question": "Is contract 0x000000000022D473030F116dDEE9F6B43aC78BA3 the same on Ethereum and Base?"}
    assert ask("chain-proof", question)["consistent"] is True
    body = ask("chain-proof", question, changed(lambda method, params, result: flip(result) if method == "eth_getCode" else result))
    assert body.get("consistent") is not True


def test_an_account_with_a_delegation_is_not_a_contract():
    """Regression: the 23 bytes of an EIP-7702 delegation were called "a contract on Ethereum"."""
    body = ask("chain-proof", {"question": "Is 0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045 the same contract on Ethereum and Polygon?"})
    assert "is not a contract on Ethereum and Polygon" in body["answer"] and "is a contract" not in body["answer"]
    assert body["status"] == "delegation differs" and body["consistent"] is False


def test_what_a_delegation_looks_like():
    target = "5A7FC11397E9a8AD41BF10bf13F22B0a63f96f6d"
    code = bytes.fromhex("ef0100" + target)
    assert silang.delegate(code) == f"0x{target}"
    assert [silang.delegate(other) for other in (b"", code + b"\x00", code[:-1], b"\x60" + code[1:])] == [None] * 4


@pytest.mark.parametrize(("codes", "status"), [(("d", "d"), "same delegated account"), (("d", "c"), "contract on some chains only"), (("d", "e"), "delegation differs")])
def test_delegations_side_by_side(codes, status):
    held = [silang.Account(chain, 1, "0x1", 1, 0, code, {}) for chain, code in zip(("ethereum", "base"), codes, strict=True)]
    delegated = {item.chain: item.code_hash for item in held if item.code_hash != "c"}
    assert chain_proof.account_text(MULTICALL, held, delegated, codes[0] == codes[1])[0] == status


def test_what_the_rpc_says_beside_its_proof_is_not_used():
    """The RPC repeats the account in plain fields; only the proven values count."""
    def lie(method, params, result):
        return result | {"balance": "0xffffffff", "nonce": "0x999", "codeHash": "0x" + "00" * 32} if method == "eth_getProof" else result
    assert same_code(changed(lie))["answer"] == same_code()["answer"]


def test_every_part_of_one_proof_is_read_afresh():
    """Regression: the newest block number was kept for 60 s, so a proof of a later block had no header among the ones looked at."""
    calls = []

    class Counting(Replay):
        async def _http(self, method, url, headers, body):
            calls.append((url, body))
            return await super()._http(method, url, headers, body)

    async def twice():
        client = Counting("chain-proof")
        await silang.account(client, "ethereum", MULTICALL, 8, 2)
        first = len(calls)
        await silang.account(client, "ethereum", MULTICALL, 8, 2)
        return first
    first = asyncio.run(twice())
    assert first and len(calls) == 2 * first


def test_places_where_code_differs():
    a = bytes(100)
    b = bytes(40) + b"\x01" * 32 + bytes(28)
    assert silang.value_gaps([a, a], 32) == 0
    assert silang.value_gaps([a, b], 32) == 1
    assert silang.value_gaps([a, bytes(40) + b"\x01" * 33 + bytes(27)], 32) != 1   # longer than one value
    assert silang.value_gaps([a, a + b"\x00"], 32) is None
    assert silang.value_gaps([a, b"\x01" + bytes(98) + b"\x01"], 32) == 2


def receipt(chain, amount, sender=SENDER, taker=SENDER, token=None):
    return silang.Receipt(chain, "0x1", True, 1, 1, sender, ((token or USDC[chain], sender if chain == "ethereum" else "0x0", taker, amount),), {})


@pytest.mark.parametrize(("got", "same"), [(1_000_000, True), (999_000, True), (1_000_001, False), (500_000, False), (0, False)])
def test_a_bridge_transfer_may_lose_a_small_fee_and_never_gain(got, same):
    assert bool(silang.same_transfer(receipt("ethereum", 1_000_000), receipt("base", got), 1)) is same


def test_a_bridge_transfer_to_someone_else_or_of_another_token_is_not_the_same():
    out = receipt("ethereum", 1_000_000)
    assert silang.same_transfer(out, receipt("base", 1_000_000, taker="0x" + "22" * 20), 1) is None
    assert silang.same_transfer(out, receipt("base", 1_000_000, token="0x" + "33" * 20), 1) is None


def test_chain_names_longest_first_and_whole_words():
    assert silang.chains_in("from Ethereum to Base, then Arbitrum One") == ["ethereum", "base", "arbitrum"]
    assert silang.chains_in("a database of etherealist baseline") == []


# --- validator-duty -----------------------------------------------------------------------------------------------------------------------

def test_without_rewards_the_state_is_still_given():
    body = ask("validator-duty", {"validator_index": "1"}, Replay("validator-duty", drop=("/rewards/",)))
    assert body["effective_balance"] == 32_000_000_000 and body["attestation_efficiency_pct"] is None
    assert any("no efficiency" in line for line in body["limits"])


def test_a_missed_duty_is_named():
    replay = Replay("validator-duty")
    replay.data = copy.deepcopy(replay.data)
    for key, held in replay.data["http"].items():
        if "/rewards/attestations/" in key and key.endswith('["1"]'):
            body = json.loads(held["body"])
            body["data"]["total_rewards"][0] |= {"head": "0", "target": "-5000"}
            held["body"] = json.dumps(body)
    body = ask("validator-duty", {"validator_index": "1"}, replay)
    assert "missed or was late with: head, target" in body["answer"] and body["attestation_efficiency_pct"] < 50


@pytest.mark.parametrize("text", ["How are Ethereum validators doing in 2026?", "Is my validator healthy?", "-5"])
def test_a_figure_that_is_no_index_is_not_taken(text):
    assert ask("validator-duty", {"question": text})["verdict"] == "insufficient_input"
