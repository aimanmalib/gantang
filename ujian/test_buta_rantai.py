"""Questions about chains that a blind check got wrong: chain-proof, validator-duty, onchain-metric, tx-risk, wash-trading, tx-receipt and token-supply.
Reworded, with other figures and names; each group ends with a question that must not change. No network."""
import asyncio
import datetime as dt
import time
from decimal import Decimal

import pytest
from test_jawapan_3c import GIVER, MOVE, NOW, TAKER, TX, Chain
from test_jawapan_3c import ask as ask_with
from test_rizab import APPROVAL, BAD, FROM, HASH, WHO, Typed, chain, log
from test_rizab import TRANSFER as MOVED
from test_rizab import ask as typed

from servis import onchain_metric, validator_duty
from teras import batas, bukti, evm, jambatan, katalog, masablok, pindahan, tandacuci
from ukur.rakaman import Replay


def opens(body, *starts):
    assert body["answer"].startswith(starts), body["answer"]
    return body


# --- chain-proof: a deposit into the bridge ---

RULE = katalog.live()["chain-proof"].entry["options"]["across"]
USDC = {chain: evm.listed(chain)["USDC"].lower() for chain in ("ethereum", "base")}
SMART, RELAYER, SHOP, ELSE = ("0x" + pair * 20 for pair in ("5a", "6b", "7c", "8d"))
IN, OUT = "0x" + "c1" * 32, "0x" + "c2" * 32
DAY = int(NOW.timestamp())


def words(*values):
    return "0x" + "".join(evm.word(value) for value in values)


def topic(value):
    return "0x" + evm.word(value if isinstance(value, int) else int(value, 16))


def number(address):
    return int(address, 16)


def deposit(goal=8453, spoke=None):
    data = words(number(USDC["ethereum"]), number(USDC["base"]), 41_200_000, 41_000_000, DAY, DAY + 7200, 0, number(SHOP), 0, 12 * 32, 0)
    return {"address": spoke or RULE["pools"]["ethereum"], "topics": [jambatan.DEPOSITED, topic(goal), topic(77), topic(SMART)], "data": data}


class Bridge(Typed):
    """Ethereum with one deposit that a relayer sent for somebody else, and Base, where it has a state."""

    def __init__(self, state=2, now=NOW, status_down=False, **more):
        super().__init__({"ethereum": self.ethereum, "base": self.base})
        self.state, self.moment, self.status_down, self.logs, self.orders = state, now, status_down, [deposit(**more)], []

    def now(self):
        return self.moment

    def common(self, payload):
        if payload["method"] == "eth_blockNumber":
            return hex(9_000_000)
        if payload["method"] == "eth_getBlockByNumber":
            return {"timestamp": hex(DAY - 2 * (9_000_000 - int(payload["params"][0], 16)))}
        return None

    def ethereum(self, params, path, payload):
        held = self.common(payload)
        if payload["method"] == "eth_getTransactionReceipt" and payload["params"][0] == IN:
            held = {"status": "0x1", "blockNumber": hex(9_000_000 - 600), "from": RELAYER, "logs": self.logs}
        return {"result": held}

    def base(self, params, path, payload):
        held = self.common(payload)
        if payload["method"] == "eth_getTransactionReceipt" and payload["params"][0] == OUT:
            held = {"status": "0x1", "blockNumber": hex(9_000_000 - 500), "from": ELSE, "logs": []}
        elif payload["method"] == "eth_call":
            self.orders.append(payload["params"][0]["data"])
            if self.status_down:
                return {"error": {"code": -32000, "message": "busy"}}
            held = words(self.state)
        elif payload["method"] == "eth_getLogs":
            topics = payload["params"][0]["topics"]
            row = {"data": words(0, 0, 0, 0, 1, 0, 0, 0, 0, number(SHOP), 0, 0, 0, 41_000_000, 0), "transactionHash": OUT, "blockNumber": hex(8_999_500)}
            held = [row] if topics == [jambatan.FILLED, topic(1), topic(77)] else []
        return {"result": held}


def bridge(question, client=None):
    return typed("chain-proof", question, client or Bridge())


def test_the_order_is_hashed_as_the_bridge_does_it():
    """A public deposit of December 2026 (Ethereum block 26,725,663); Base answers "filled" for this hash."""
    data = words(number("0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"), number("0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"), 0x1CC0D70, 0x1C9C380, 0x6B31BFCF, 0x6B31DBEF,
                 0x6B31C0CF, number("0x883c45fcfb2ad1ead445a9de9a53665fa9eee575"), number("0xfd03abcadaf3f930fa4e37eb2f6ea3a44a41b7f0"), 0x140, 0)
    event = {"data": data, "topics": [jambatan.DEPOSITED, topic(8453), topic(0x4D7465), topic("0x99ba20b70e8b06df0443247883c843a16769985f")]}
    found = jambatan.read_deposit(event, "ethereum", 1)
    assert found.order == "0x9aa076e61c78f3f9222a6ea535ccef0e9d9d0f7b3da0c8616c50d7c27fa27664" and found.number == 5076069


def test_a_deposit_that_somebody_else_sent_is_followed_to_its_payout():
    body = opens(bridge(f"Was the USDC put into the bridge on Ethereum in {IN} paid out to {SHOP} on Base?"),
                 "Yes. The transfer completed: 41.2 USDC went into Across deposit 77")
    assert "41 USDC was paid out on Base" in body["answer"] and body["destination_tx"] == OUT and body["consistent"] is True and body["confidence"] == 0.85


@pytest.mark.parametrize(("question", "client", "start", "status"), [
    ("Has the money of {IN} from Ethereum arrived on Base?", {"state": 0}, "No, not yet. 41.2 USDC", "waiting"),
    ("Has the money of {IN} from Ethereum arrived on Base?", {"state": 0, "now": NOW + dt.timedelta(days=1)}, "No, not paid out. 41.2 USDC", "expired"),
    ("Did the deposit {IN} on Ethereum reach {ELSE} on Base?", {}, "No, not to 0x8", "paid to another address"),
    ("Did the deposit {IN} on Ethereum arrive on Base?", {"goal": 137},
     "No. 41.2 USDC went into Across deposit 77 on Ethereum, but that deposit goes to Polygon", "other destination"),
    ("Did the deposit {IN} on Ethereum arrive on Base?", {"goal": 10}, "No. 41.2 USDC went into Across deposit 77 on Ethereum, but that deposit goes to the chain with id 10",
     "other destination"),
    ("Is {OUT} on Base the payout of the Ethereum deposit {IN}?", {}, "Yes. The transfer completed", "completed")])
def test_other_ends_of_a_deposit(question, client, start, status):
    body = opens(bridge(question.format(IN=IN, OUT=OUT, ELSE=ELSE), Bridge(**client)), start)
    assert body["status"] == status and body["consistent"] is (status == "completed")


@pytest.mark.parametrize("client", [{"spoke": ELSE}, {"status_down": True}])
def test_an_event_of_another_contract_or_an_unread_state_confirms_nothing(client):
    body = opens(bridge(f"Did the deposit {IN} on Ethereum arrive on Base?", Bridge(**client)),
                 "The source side succeeded; completion on the destination chain is not confirmed")
    assert body["consistent"] is None and body["confidence"] == 0.5


# --- chain-proof: a header in RLP, and balances ---

FIELDS = [b"\x11" * 32, b"\x22" * 32, b"\x33" * 20, b"\x44" * 32, b"\x55" * 32, b"\x66" * 32, b"\x77" * 256, b"",
          (123_456).to_bytes(3, "big"), b"\x01", b"\x02", b"\x03", b"hi",
          b"\x88" * 32, b"\x00" * 8, b"\x07"]
RAW = bukti.encode(FIELDS)


@pytest.mark.parametrize(("claimed", "start"), [("0x" + bukti.keccak(RAW).hex(), "Yes. The header hashes to 0x"), ("0x" + "ee" * 32, "No. The header hashes to 0x"),
                                                 ("", "The header hashes to 0x")])
def test_a_header_written_as_bytes_is_hashed(claimed, start):
    body = opens(typed("chain-proof", f"Is {claimed or 'this'} the hash of the block header 0x{RAW.hex()}?", {}), start)
    assert "header of block 123,456" in body["answer"] and body["confidence"] == 0.99 and body["block_hash"] == "0x" + bukti.keccak(RAW).hex()


def test_bytes_that_are_no_header_are_not_hashed():
    assert typed("chain-proof", f"Is this the header: 0x{RAW.hex()[:-2]}?", {})["verdict"] == "insufficient_input"


VITALIK = "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"


@pytest.mark.parametrize(("question", "starts"), [
    (f"What is the balance of {VITALIK} on Ethereum and on Polygon?", (f"The balance of {VITALIK} is ",)),
    (f"Is the balance of {VITALIK} higher on Ethereum than on Polygon?", (f"Yes. The balance of {VITALIK} is ", f"No. The balance of {VITALIK} is ")),
    (f"Is {VITALIK} a smart contract on Ethereum and Polygon?", (f"No: {VITALIK} is not a contract",)),
    (f"Is the balance of {VITALIK} the same on Ethereum and Polygon?", ("No. The balances of",))])   # the last one is as before
def test_balances_and_the_kind_of_an_account(question, starts):
    opens(ask_with("chain-proof", question, Replay("chain-proof")), *starts)


# --- validator-duty ---

def duty(question, **more):
    return ask_with("validator-duty", {"question": question} | more, Replay("validator-duty"))


@pytest.mark.parametrize(("question", "start", "sure"), [
    ("What was the mean attestation efficiency of validator 1 in all of October 2026?", "Cannot tell for October 2026: ", 0.5),
    ("How well did validator 1 perform over the last 90 days?", 'Cannot tell for a longer time ("last 90 days"): ', 0.5),
    ("What was the efficiency of validator 1 in epoch 300,000?", "Cannot tell for epoch 300,000: ", 0.5),
    ("What was the effective balance of validator 1 on 3 March 2025?", "Cannot tell the balance at the start of epoch 349,313 (2025-03-03 00:03 UTC)", 0.5),
    ("How many blocks did validator 1 propose?", "Cannot tell: block proposals", 0.5),
    ("What attestation efficiency does validator 5 have in the newest finalized epoch?", "The attestation efficiency of validator 5 is 100 %: in epoch ", 0.85),
    ("Is the attestation efficiency of validator 5 below 90%?", "No: the attestation efficiency of validator 5 is 100 %", 0.85),
    ("Is validator 5 still active and attesting?", "Yes: validator 5 is active since epoch 0", 0.85),
    ("Is validator 5 offline?", "No: validator 5 is active", 0.85),
    ("Is validator 500000 still active and attesting?", "No: validator 500000 is no longer active: it is exited and withdrawn", 0.85),
    ("Has validator 500000 exited?", "Yes: validator 500000 is no longer active", 0.85),
    ("Was validator 5 active on 1 June 2024?", "Yes: validator 5 was active on 1 June 2024", 0.85),
    ("What is the balance of validator 5?", "The balance of validator 5 is ", 0.85),
    ("Is the effective balance of validator 5 more than 32 ETH?", "No: the effective balance of validator 5 is 32 ETH.", 0.85),
    ("Is validator #20075 slashed?", "Yes: validator 20075 has been slashed. The effective balance", 0.85),
    ("What is the effective balance of validator 5?", "The effective balance of validator 5 is 32,000,000,000 gwei", 0.85)])   # the last two are as before
def test_the_first_sentence_answers_what_is_asked_about_a_validator(question, start, sure):
    assert opens(duty(question), start)["confidence"] == sure


def test_a_validator_in_a_parameter_is_asked_about_in_the_question():
    opens(duty("Is this validator still active on mainnet?", validator_index="500000"), "No: validator 500000")


def test_a_duty_that_could_not_be_read_gets_no_yes():
    body = ask_with("validator-duty", "Is validator 5 attesting?", Replay("validator-duty", drop=("/rewards/",)))
    assert opens(body, "Validator 5 is active, but whether it attests could not be read.")["confidence"] == 0.5


@pytest.mark.parametrize(("question", "was"), [
    ("in May 2025", "active for a part of the time"), ("in 2024", "not active"), ("in June 2025", "active"), ("on 1 May 2025", "not active")])
def test_activity_in_the_past_comes_from_the_epochs_of_the_state(question, was):
    state = {"activation_epoch": "363241", "exit_epoch": str(validator_duty.FAR)}   # 3 May 2025
    assert validator_duty.then_active(state, f"Was validator 9 active {question}?", NOW) == was


# --- onchain-metric ---

EARLY, LATE = 20_000_000, 20_050_000


def ledger(params, path, payload):
    """1 block = 12 s; 90 ETH and 40 transactions up to the later block, 50 ETH and 45 after it."""
    method, asked = payload["method"], payload["params"]
    if method == "eth_blockNumber":
        return {"result": hex(21_000_000)}
    if method == "eth_getBlockByNumber":
        return {"result": {"timestamp": hex(DAY - 12 * (21_000_000 - int(asked[0], 16)))}}
    late = int(asked[1], 16) >= LATE
    return {"result": hex((50 if late else 90) * 10**18) if method == "eth_getBalance" else hex(45 if late else 40)}


def metric(question):
    return typed("onchain-metric", question, {"ethereum": ledger, "archive-ethereum": ledger})   # the list of block times is down


@pytest.mark.parametrize(("question", "start"), [
    (f"How much did the ETH balance of {WHO} change between Ethereum blocks {EARLY} and {LATE}?", f"The balance of {WHO} fell by 40 ETH "),
    (f"Change of the ETH balance of {WHO} from block {LATE:,} to {EARLY:,}", f"The balance of {WHO} fell by 40 ETH "),
    (f"Did the ETH balance of {WHO} increase between blocks {EARLY} and {LATE}?", f"No, the balance of {WHO} fell by 40 ETH "),
    (f"Did the ETH balance of {WHO} fall by more than 30 ETH between blocks {EARLY} and {LATE}?", "Yes, the balance"),
    (f"Did the ETH balance of {WHO} fall by more than 60 ETH between blocks {EARLY} and {LATE}?", "No, the balance"),
    (f"How many transactions did {WHO} send between blocks {EARLY} and {LATE}?", f"{WHO} sent 5 transactions on Ethereum between block 20,000,000 and block 20,050,000"),
    (f"What was the highest ETH balance of {WHO} at block {EARLY}?", "Cannot tell the highest: "),
    (f"Was the balance of {WHO} zero at block {EARLY}?", f"No, the balance at block {EARLY} was 90,000,000,000 Gwei (90 ETH)"),
    (f"Did {WHO} hold at least 100 ETH at block {EARLY}?", "No, not at least 100 ETH: "),
    (f"What was the ETH balance of {WHO} at block {EARLY}?", f"The balance at block {EARLY} was 90 ETH ")])
def test_two_blocks_and_what_is_asked_of_them(question, start):
    opens(metric(question), start)


def test_a_second_block_that_is_not_there_yet_is_named():
    assert "31,000,000 is not there yet" in metric(f"How did the ETH balance of {WHO} change between blocks {EARLY} and 31000000?")["answer"]


def test_a_day_is_found_on_the_chain_when_the_list_of_block_times_is_down():
    body = opens(metric(f"How much ETH did {WHO} hold on 1 December 2026 at 00:00 UTC?"), "The balance at block ")
    moment = dt.datetime(2026, 12, 1, tzinfo=dt.UTC).timestamp()
    block = int(body["block"])
    assert body["answer"].startswith(f"The balance at block {block} (1 December 2026, 00:00 UTC) was ")
    assert DAY - 12 * (21_000_000 - block) <= moment < DAY - 12 * (21_000_000 - block - 1)
    opens(metric(f"How did the ETH balance of {WHO} change between 1 March 2026 and 1 December 2026?"), f"The balance of {WHO} fell by 40 ETH ")


def test_the_search_for_a_block_is_short_on_an_uneven_chain():
    asked = []

    class Uneven:
        async def rpc(self, source, method, params):
            asked.append(at := int(params[0], 16))
            return {"timestamp": hex(moment(at))}, None

    def moment(at):
        return at * 14 if at < 15_000_000 else 15_000_000 * 14 + (at - 15_000_000) * 12 + at // 7000 * 24

    async def find(goal):
        return await masablok.search(Uneven(), ["a"], goal, 26_000_000)
    for goal in (moment(1), moment(9_123_456) + 3, moment(20_000_001), moment(26_000_000) - 1):
        asked.clear()
        found = asyncio.run(find(goal))
        assert moment(found) <= goal < moment(found + 1) and len(asked) <= 20


# --- tx-risk ---

def risk(question, held=None, **more):
    return typed("tx-risk", {"question": question} | more, held or {})


@pytest.mark.parametrize(("question", "held", "start"), [
    ("Does transaction {tx} on Ethereum contain a token approval?", chain([log(MOVED, FROM, BAD, 5)]),
     "No: there is no token approval in transaction 0xabab…abab on Ethereum; its receipt holds 1 "),
    ("Is there an approval in {tx} on Ethereum?", chain([log(APPROVAL, FROM, BAD, 10**6)]), "Yes: transaction 0xabab…abab on Ethereum approves a limited amount of token "),
    ("Is there an approval in {tx} on Ethereum?", chain([log(APPROVAL, FROM, BAD, 0)]), "No: there is no token approval"),
    ("Is there an unlimited approval in {tx} on Ethereum?", chain([log(APPROVAL, FROM, BAD, 10**6)]),
     "No: transaction 0xabab…abab on Ethereum gives no unlimited approval, only a limited"),
    ("Is there an unlimited approval in {tx} on Ethereum?", chain([log(APPROVAL, FROM, BAD, 2**256 - 1)]), "Yes: "),
    ("Did {tx} on Ethereum fail?", chain(status="0x0"), "Yes: transaction 0xabab…abab on Ethereum failed."),
    ("Does {tx} on Ethereum touch a sanctioned address?", chain(), "No: no address in transaction 0xabab…abab on Ethereum is on the OFAC"),
    ("Does {tx} on Ethereum touch a sanctioned address?", chain() | {"ofac-addresses": None}, "Cannot tell whether an address"),
    ("Is the contract called by {tx} on Ethereum verified?", chain(code="0x6000", match=None), "No: the receiver of"),
    ("Is Ethereum transaction {tx} risky?", chain(), "LOW risk (score 0 of 1) for transaction")])   # as before
def test_a_question_about_one_signal_gets_yes_or_no(question, held, start):
    body = opens(risk(question.format(tx=HASH), held), start)
    assert body["risk_level"] and "risk (score" in body["answer"]


def test_a_transaction_without_a_receipt_has_no_yes_or_no():
    whole = chain()

    def waiting(params, path, payload):
        reply = whole["ethereum"](params, path, payload)
        return reply | {"result": None} if payload["method"] == "eth_getTransactionReceipt" else reply
    opens(risk(f"Is there a token approval in {HASH} on Ethereum?", whole | {"ethereum": waiting}), "Cannot tell about approvals: ")


@pytest.mark.parametrize(("text", "flags"), [
    ("Pay 3 SOL to a caller posing as the wallet's help desk; he will send back 9 SOL within an hour, and the offer expires in five minutes.",
     {"impersonation", "promise", "urgency"}),
    ("He promises to return 2 BTC within 20 minutes when I send 1 BTC.", {"promise"}),
    ("I lent her $700 and she returns $700 within an hour.", set()),
    ("Four transfers of $300 to one wallet within an hour.", {"many_tries"}),
    ("$90 paid twice, 2 payments within 5 minutes.", {"quick"})])   # the last two are as before
def test_the_time_of_a_promise_is_not_a_number_of_tries(text, flags):
    assert set(risk("How risky is this?", transaction=text)["weights"]) == flags


# --- wash-trading ---

def wash(question):
    return ask_with("wash-trading", question, Replay("wash-trading"))


@pytest.mark.parametrize(("question", "share", "verdict"), [
    ("Yesterday's trades in dollars: Marlo sold to Finch for 8,000; Finch sold to Marlo for 8,000; Tate sold to Tate for 1,000; Finch sold to Webb for 3,000.",
     85, "wash_trading"),
    ("Trader P bought from trader Q for $600. Trader Q bought from trader P for $600. Trader R bought from trader Q for $800.", 60, "wash_trading"),
    ("The pair had four trades: wallet W1 sent 7,000 USDC worth to W2, W2 sent 7,000 to W3, W3 sent 7,000 to W1, and W1 sent 9,000 to W4.", 70, "wash_trading"),
    ("Wallet A sold an NFT to wallet B for 3 ETH, and wallet B sold it back to wallet A for 3 ETH.", 100, "wash_trading"),
    ("One person is the owner of both the selling and the buying wallet in trades of 90,000 dollars, out of a total volume of 600,000 dollars.", 15, "wash_trading"),
    ("Volume was 800,000 USD, of which 200,000 USD was between accounts with the same owner. Is it wash trading?", 25, "wash_trading"),
    ("Kim sold 40 to Lou. Lou sold 10 to Kim. Max sold 50 to Ned.", 20, "likely_wash_trading")])   # as before
def test_the_share_is_worked_out(question, share, verdict):
    body = wash(question)
    assert (body["wash_volume_pct"], body["verdict"]) == (share, verdict)


def test_a_trade_that_was_not_read_leaves_no_all_clear():
    body = opens(wash("A sold 10 to B. B then sold around a dozen, say 12, on to a friend. C sold 5 to D."), "Inconclusive: not every trade in the question could be read")
    assert body["verdict"] == "inconclusive" and body["confidence"] == 0.5
    assert wash("A sold 10 to B. C sold 5 to D. The price was 3 on both days.")["verdict"] == "organic"


def test_a_part_of_the_volume_needs_an_owner_on_both_sides():
    assert tandacuci.part("The two accounts are not under common ownership in 50 of 200 trades.") is None
    assert tandacuci.part("12% of the volume comes from accounts controlled by one person.") == (Decimal(12), None, None)
    assert wash("12% of the volume comes from accounts controlled by one person.")["verdict"] == "likely_wash_trading"


# --- tx-receipt ---

FEE = "0.000021 ETH"   # 21,000 gas at 1 gwei


@pytest.mark.parametrize(("question", "start", "matches"), [
    ("How much was the network fee of {tx} on Ethereum?", f"The network fee was {FEE}. Confirmed: ", None),
    ("Was the fee of {tx} on Ethereum more than 1 ETH?", f"No, the network fee was {FEE}. ", False),
    ("Was the fee of {tx} on Ethereum 0.00002 ETH?", f"Yes, the network fee was {FEE}. ", True),
    ("How much gas did {tx} use?", "The transaction used 21,000 gas. Confirmed: ", None),
    ("How many confirmations does {tx} have?", "The transaction has 10 confirmations. Confirmed: ", None),
    ("When was {tx} mined?", "The transaction went into a block on 26 December 2026 at 00:00:00 UTC. ", None),
    ("Did {giver} send 5 COIN to {taker} in {tx}, and what was the fee?", "Yes, the transfer is confirmed: ", True),
    ("What is the status of {tx}?", "Confirmed: transaction 0xa1a1…a1a1 is in ", None)])   # as before
def test_the_figure_asked_for_comes_first(question, start, matches):
    body = opens(ask_with("tx-receipt", question.format(tx=TX, giver=GIVER, taker=TAKER), Chain(transfers=MOVE)), start)
    assert body["matches_claim"] is matches and ("fee" not in question or FEE in body["answer"])


# --- token-supply ---

def supply(question):
    return ask_with("token-supply", question, Chain())   # every token has 10,000 pieces


@pytest.mark.parametrize(("question", "start"), [
    ("Is the total supply of crvUSD on Ethereum above 4 million?", "No, the total supply of COIN on Ethereum is 10,000 tokens"),
    ("Is GHO's total supply on Ethereum at least 10 thousand?", "Yes, the total supply of COIN"),
    ("How many LDO exist on Ethereum?", "The total supply of COIN on Ethereum is 10,000 tokens"),
    ("What is the circulating supply of LDO on Ethereum?", "The circulating supply is not read here, only the total: the total supply of COIN"),
    ("What is the total supply of qqUSD on Ethereum?", "Not enough input: the token contract address (qqUSD is not in the token list for ethereum"),
    ("What is the total supply of USDC on Ethereum?", "The total supply of COIN on Ethereum is 10,000 tokens")])   # as before
def test_a_token_of_the_longer_list_and_a_limit(question, start):
    opens(supply(question), start)


@pytest.mark.parametrize(("text", "figure", "holds"), [("above 3 billion", 3 * 10**9, False), ("at least 3 billion", 3 * 10**9, True), ("under 1.5m", 1_400_000, True),
                                                      ("no more than 2,000", 2001, False)])
def test_a_limit(text, figure, holds):
    assert batas.limit(f"Is it {text}?").holds(figure) is holds


# --- long questions ---

@pytest.mark.parametrize("piece", [
    "A sold it back to ", "A sold to B for ", "5 of the total ", "volume 5 of which ", "did it ", "blocks 5 and ", "same owner 5 of ", "0xf9", "May ", "is a "])
def test_a_long_question_costs_little(piece):
    text = (piece * 8000)[:8000]
    began = time.process_time()
    pindahan.read(text), tandacuci.part(text), batas.limit(text), onchain_metric.blocks_in(text), jambatan.taker(text, "")
    onchain_metric.WENT.match(text), onchain_metric.EMPTY.match(text), validator_duty.period(text, NOW, 5)
    assert time.process_time() - began < 2


def test_the_figure_of_the_intent_stays():
    """The figure of the intent stays the effective balance whatever the first sentence is about."""
    held = duty("Is validator 5 online?")
    assert held["value"] == held["effective_balance"] == 32_000_000_000 and held["unit"] == "gwei"
