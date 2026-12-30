"""More shapes of question the node asks in its epochs, in words of our own: transactions, Bitcoin hashprice and yields. No network."""
import asyncio
import datetime as dt
import json
from decimal import Decimal

import pytest
from test_gelombang_2b import Source, row
from test_jawapan_3c import GIVER, HEAD, MOVE, OTHER, TAKER, TX, Chain

from app import run
from teras import blokbtc, hasil, katalog, lalu, resitlembar, resitteks
from teras.klien import SourceDown
from ukur.rakaman import Replay

LIVE = katalog.live()


def said(service, question, client=None, **params):
    return asyncio.run(run(LIVE[service], {"question": question, **params}, client or Replay(service)))


# --- tx-receipt: the chain meant, the figures asked for, each part of a claim ---

@pytest.mark.parametrize(("text", "given", "chains"), [
    ("Status of it on OP Mainnet?", "", ["optimism"]), ("", "OP Mainnet", ["optimism"]), ("Status on Ethereum Sepolia", "", ["sepolia"]),
    ("Status on Polygon mainnet", "", ["polygon"]), ("an ERC-20 transfer on Base", "", ["base"]), ("Status on mainnet", "", ["ethereum"]),
    ("Did it land on Sepolia?", "Ethereum", ["ethereum", "sepolia"]), ("What was its base fee on Ethereum?", "", ["ethereum"]), ("What was the base fee?", "", []),
    ("mainnet transfer", "Polygon", ["polygon"])])
def test_the_chain_a_question_means(text, given, chains):
    assert lalu.chains_in(text, given) == chains


@pytest.mark.parametrize(("chain", "source"), [("OP Mainnet", "archive-optimism"), ("Sepolia", "archive-sepolia")])
def test_a_transaction_is_not_looked_up_on_ethereum_when_another_chain_is_named(chain, source):
    assert said("tx-receipt", f"Status of {TX}?", Chain(chains=(source,)), chain=chain)["verdict"] == "confirmed"
    assert said("tx-receipt", f"Status of {TX}?", Chain(), chain=chain)["verdict"] == "not_found"


def test_figures_asked_one_by_one_are_each_given_in_full():
    client = Chain(value=10**18, l1=10**12)
    client.sent |= {"nonce": "0x7", "gas": "0xc350"}
    told = said("tx-receipt", f"For {TX}: sender, recipient, ETH amount, gas used, gas limit, gas price in gwei, nonce and fee?", client, chain="Ethereum")["answer"]
    for part in (f"sender {GIVER};", f"recipient {TAKER};", "amount 1 ETH;", "gas used 21,000;", "gas limit 50,000;", "effective gas price 1 gwei;", "nonce 7.",
                 "block 991 (26 December 2026", "fee 0.000022 ETH (0.000021 for gas and 0.000001 for data on Ethereum);"):
        assert part in told, part
    assert "confirmations" not in told


def test_one_figure_alone_keeps_its_own_sentence():
    assert said("tx-receipt", f"How much gas was used by {TX}?", Chain())["answer"].startswith("The transaction used 21,000 gas.")
    assert said("tx-receipt", f"Which block holds {TX}, and at what time was it mined?", Chain())["answer"].endswith("no coin or token moved.")
    assert not resitlembar.wanted("Which block holds it, and when was it mined?") and resitlembar.wanted("Who sent it?")
    assert resitlembar.wanted("How much moved, from which address to which address?") and not resitlembar.wanted("Did it revert, and how much gas did it use?")
    assert {"from", "to"} <= set(resitlembar.asked("Return status, block, from, to and value."))
    assert "from" in resitlembar.asked("From which wallet?") and "to" in resitlembar.asked("To what account?")
    assert not {"from", "to"} & set(resitlembar.asked("What moved from it to another?"))


@pytest.mark.parametrize(("claim", "matches", "start", "end"), [
    (f"send 5 COIN to {TAKER} in block 991", True, "Yes, the transfer is confirmed", ""),
    (f"send 5 COIN to {TAKER} in block 992", False,
     "No, transaction 0xa1a1…a1a1 is in Ethereum block 991 on 26 December 2026, not in block 992. The transfer itself is right", ""),
    (f"send 5 COIN to {OTHER} in block 991", False, "No, the receiver is wrong: transaction 0xa1a1…a1a1 moved 5 COIN from", "The amount and the block are right."),
    (f"send 5 COIN to {OTHER} in block 992", False, "No, the receiver and the block are wrong:", "The amount is right."),
    (f"send 6 COIN to {TAKER}", False, "No, the amount is wrong:", "The receiver is right."),
    (f"send 6 COIN to {OTHER}", False, "No, the receiver and the amount are wrong:", "on 26 December 2026."),
    (f"send 5 COIN from {TAKER} to {GIVER}", False, "No, the transfer went the other way: transaction 0xa1a1…a1a1 moved 5 COIN from", "The amount is right."),
    (f"send 6 COIN from {TAKER} to {GIVER}", False, "No, the sender, the receiver and the amount are wrong:", "on 26 December 2026.")])
def test_each_part_of_a_claim_is_judged(claim, matches, start, end):
    body = said("tx-receipt", f"Did {TX} {claim} on Ethereum?", Chain(transfers=MOVE))
    assert body["matches_claim"] is matches and body["answer"].startswith(start) and body["answer"].endswith(end), body["answer"]


def test_a_block_alone_is_a_claim():
    assert said("tx-receipt", f"Is {TX} in block 991 on Ethereum?", Chain())["matches_claim"] is True
    assert said("tx-receipt", f"Is {TX} in block 992 on Ethereum?", Chain())["answer"].startswith("No, transaction")


def test_an_amount_with_many_decimals_is_a_rounded_one():
    client = Chain(value=2950549547719658)
    assert said("tx-receipt", f"Did {TX} send 0.00295055 ETH?", client)["matches_claim"] is True
    assert said("tx-receipt", f"Did {TX} send 0.00295054 ETH?", client)["matches_claim"] is False
    assert said("tx-receipt", f"Did {TX} send 0.003 ETH?", client)["matches_claim"] is False


DUMP = (f"=== receipt dump [{TX}] === value_raw: 0x2386f26fc10000 (10000000000000000 wei) gas_used_hex: 0x5208 / limit 0x7530 status_flag: 0x1 "
        f"effective_gas_price: 0x3b9aca00 sender_from: {GIVER} block_hex: 0x1979fa4 (2026-12-20 08:15:30 UTC) recipient_to: {TAKER}")


def test_a_dump_with_its_own_field_names_is_read():
    held = resitteks.quoted("Give status, block, sender and fee. " + DUMP)
    assert (held["block"], held["status"], held["fee_wei"], held["value"], held["from"], held["to"]) == (26714020, "confirmed", 21000 * 10**9, Decimal("0.01"), GIVER, TAKER)
    assert resitlembar.asked("Which block is it in? " + DUMP + " nonce: 5") == ["block"]
    assert resitteks.quoted(DUMP + " l1_fee: 0x64")["fee_wei"] == 21000 * 10**9 + 100
    assert held["when"] == dt.datetime(2026, 12, 20, 8, 15, 30, tzinfo=dt.UTC)
    assert resitteks.quoted("block number: 5 value: 7")["value"] is None and resitteks.quoted("block 0x1979fa4, status 0x0")["status"] == "reverted"


def test_the_quoted_receipt_stands_in_when_no_node_has_the_transaction():
    question = f"Pull status, block, sender, recipient, amount, gas used and fee of {TX} from this excerpt. {DUMP}"
    for client in (Chain(chains=()), Chain(down=("archive-optimism", "archive-optimism-2", "optimism"))):
        body = said("tx-receipt", question, client, chain="OP Mainnet")
        assert body["answer"] == (f"By the receipt quoted in the question, on Optimism: status confirmed (success); block 26,714,020 (20 December 2026, "
                                  f"08:15:30 UTC); sender {GIVER}; recipient {TAKER}; amount 0.01 ETH; gas used 21,000; fee 0.000021 ETH.")
        assert body["confidence"] <= 0.5 and body["value_eth"] == 0.01
    assert said("tx-receipt", question, Chain(chains=("archive-optimism",)), chain="OP Mainnet")["block_number"] == HEAD - 9


# --- hashprice: two blocks, other units, a claim, a fleet, a day, a price of the right hour ---

@pytest.mark.parametrize(("question", "given", "heights"), [
    ("from block 887,510 to block 898,600?", 887510, [887510, 898600]), ("between blocks 750000 and 800000", None, [750000, 800000]),
    ("at height 880000 versus 900000", 880000, [880000, 900000]),
    ("at block 880000, 57,200 sats per PH?", None, [880000]), ("at block 880000, 3.125 BTC subsidy", 880000, [880000]),
    ("at block 880000 with 144 blocks a day", 880000, [880000]), ("at block 900000", 880000, [880000, 900000])])
def test_the_heights_a_question_names(question, given, heights):
    assert blokbtc.heights(question, given) == heights


def test_difficulty_alone_keeps_the_reward_of_the_first_block():
    body = said("hashprice", "At an unchanged reward, what did difficulty alone do to BTC per PH/s from block 880,000 to block 925,000?", block_height="880000")
    assert body["answer"].startswith("Difficulty alone changed Bitcoin hashprice by -27.46 % (-0.00015723 BTC per PH/s per day) from block 880,000 to block 925,000: "
                                     "from 0.00057249 to 0.00041526 BTC")
    assert body["value"] == pytest.approx(57248.878075 * (1 + body["difficulty_only_change_pct"] / 100), abs=0.01) and body["second_block_height"] == 925000
    both = said("hashprice", "Compare hashprice at block 880000 with block 925000.")
    assert both["answer"].startswith("The Bitcoin hashprice was 0.00057249 BTC") and both["value"] == 41381.978282


@pytest.mark.parametrize(("question", "part"), [
    ("Hashprice in BTC per TH/s per day at block 880000?", "That is 0.0000005725 BTC per TH/s per day."),
    ("Hashprice in USD/EH at block 880000?", "per EH/s per day."),
    ("Was hashprice at block 880000 60,000 sats/PH/day?", "No, it was 57,248.88 sats per PH/s per day"),
    ("Was hashprice at block 880000 57,200 sats/PH/day?", "Yes, it was 57,248.88 sats per PH/s per day"),
    ("Was hashprice at block 880000 above 50,000 sats/PH/day?", "Yes, it was 57,248.88 sats"), ("Was hashprice at block 880000 below 50,000 sats/PH/day?", "No, it was"),
    ("Verify: at block 880000 hashprice was 57,200 sats/PH/day.", "Yes, it was 57,248.88 sats"),
    ("What does a 2 PH/s miner earn a day at block 880000?", "2 PH/s earned 0.00114498 BTC a day"),
    ("How lucrative was mining at block 880000, in sats/PH/day and EH/s?", "an implied network hashrate of 790.65 EH/s."),
    ("What share of the reward at block 880000 was fees?", "Fees were 0.01830352 BTC, 0.58 % of the reward."),
    ("Hashprice at block 880000 on the subsidy alone?", "On the subsidy alone the hashprice would be 56,915.52 sats")])
def test_what_else_a_hashprice_question_asks(question, part):
    assert part in said("hashprice", question)["answer"]


def test_a_question_without_extras_gets_none():
    told = said("hashprice", "What was the Bitcoin hashprice at block 880000?")["answer"]
    assert told.startswith("The Bitcoin hashprice at block 880000 was 57,248.88 sats") and told.endswith("790.65 EH/s.")


class Priced(Replay):
    """The recorded block, with prices that are `away` seconds from it in the first source and `near` in the second."""

    def __init__(self, away, near=None):
        super().__init__("hashprice")
        self.away, self.near = away, near

    async def _http(self, method, url, headers, body):
        if "historical-price" in url:
            return 200, json.dumps({"prices": [{"time": 1737337343 - self.away, "USD": 90000}]}).encode()
        if "coins.llama.fi" in url:
            if self.near is None:
                raise SourceDown("no reply")
            return 200, json.dumps({"coins": {"coingecko:bitcoin": {"price": 100450, "timestamp": 1737337343 - self.near}}}).encode()
        return await super()._http(method, url, headers, body)


@pytest.mark.parametrize(("client", "text"), [
    (Priced(600, 0), "at $90,000 per BTC)"), (Priced(200000, 20), "at $100,450 per BTC)"), (Priced(200000), "at $90,000 per BTC on 17 January 2025)"),
    (Priced(200000, 300000), "at $90,000 per BTC on 17 January 2025)")])
def test_the_dollar_price_is_of_the_hour_of_the_block(client, text):
    body = said("hashprice", "What was the Bitcoin hashprice at block 880000?", client)
    assert text in body["answer"] and any("nearest BTC/USD price" in line for line in body["limits"]) is (" on 17" in text)


def test_a_day_stands_for_its_last_block():
    class Day(Replay):
        async def _http(self, method, url, headers, body):
            if "/blocks/timestamp/" in url:
                assert url.endswith(f"/{int(dt.datetime(2025, 1, 20, tzinfo=dt.UTC).timestamp()) - 1}")
                return 200, b'{"height": 880000}'
            return await super()._http(method, url, headers, body)
    body = said("hashprice", "What was the bitcoin hashprice on 2025-01-19?", Day("hashprice"))
    assert body["answer"].startswith("The Bitcoin hashprice at block 880000, the last one of 19 January 2025, was 57,248.88 sats") and body["block_height"] == 880000


# --- defi-yield: the whole APY, pools side by side, two days, stated rates, an amount ---

POOLS = [row("morpho-blue", "USDE", "Base", 2e8, 0, 4.75),
         row("aave-v3", "USDC", "Ethereum", 4e8, 3.5, apyMean30d=3.2),
         row("compound-v3", "USDC", "Ethereum", 6e7, 2.8),
         row("aave-v3", "USDC", "Base", 5e7, 3.9),
         row("current", "USDC", "Sui", 3e7, 9.0), row("mix", "USDC", "Base", 2e7, 4.0, 2.0)]


def pays(question, **params):
    return said("defi-yield", question, Source({"yields.llama.fi": {"data": POOLS}}), **params)


@pytest.mark.parametrize(("question", "params", "start", "value"), [
    ("Look up the morpho USDE APY percentage on Base.", {"project": "morpho", "symbol": "USDE", "chain": "Base"},
     "The current supply APY of the morpho-blue USDE pool on Base is 4.75 % (475.00 basis points), all of it paid in reward tokens", 475),
    ("What supply APY does morpho pay on USDE on Base?", {"project": "morpho"}, "The current supply APY of the morpho-blue USDE pool on Base is 475.00 basis points", 475),
    ("What APY does the mix USDC pool on Base have?", {"project": "mix"},
     "The current whole APY of the mix USDC pool on Base is 600.00 basis points (6.00 % APY): 4.00 % base plus 2.00 %", 600),
    ("What supply APY does the mix USDC pool on Base have?", {"project": "mix"},
     "The current supply APY of the mix USDC pool on Base is 400.00 basis points (4.00 % APY), plus 2.00 %", 400),
    ("Which pays more for USDC on Ethereum, aave-v3 or compound-v3?", {"project": "aave-v3", "symbol": "USDC", "chain": "Ethereum"},
     "The aave-v3 USDC pool on Ethereum pays the highest supply APY, 70.00 basis points more than the compound-v3 USDC pool on Ethereum", 350),
    ("Is the aave-v3 USDC rate higher on Ethereum or Base?", {},
     "The aave-v3 USDC pool on Base pays the highest supply APY, 40.00 basis points more", 390),
    ("How much would 25,000 USDC earn in one year on compound-v3 on Ethereum?", {},
     "25,000 USDC would earn 700.00 USDC in 365 days if the rate stayed the same. The current supply APY", 280),
    ("What would $10,000 earn in 73 days in the aave-v3 USDC pool on Ethereum?", {},
     "$10,000 would earn $69.04 in 73 days", 350),
    ("Current best USDC lending yield on Base?", {}, "The highest base yield that fits is 400.00 basis points (4.00 % APY), plus 2.00 %", 400),
    ("What does it pay on USDC?", {"project": "current"}, "The current supply APY of the current USDC pool on Sui is 900.00", 900),
    ("What would 10,000 USDC earn in one month in the aave-v3 USDC pool on Ethereum?", {},
     "10,000 USDC would earn 28.71 USDC in 30 days if the rate stayed the same. The current supply APY", 350),
    ("What was the average APY of the aave-v3 USDC pool on Ethereum over the last 30 days?", {},
     "The 30-day mean APY of the aave-v3 USDC pool on Ethereum is 3.20 % (320.00", 320)])
def test_what_a_yield_question_asks(question, params, start, value):
    body = pays(question, **params)
    assert body["answer"].startswith(start) and body["value"] == value, body["answer"]


def test_two_past_days_are_compared():
    body = said("defi-yield", "How did the supply APY for USDC on Aave V3 Ethereum change from 30 November 2026 to 2 December 2026?")
    assert body["value"] == body["supply_apy"] and body["difference_bps"] and "on 30 November 2026 and" in body["answer"] and "basis points." in body["answer"]


@pytest.mark.parametrize(("question", "rate"), [
    ("An APR of 5% compounded daily is what APY?", "5.1267"), ("What APY is 12% APR with monthly compounding?", "12.6825"),
    ("APR of 10%, continuously compounded: APY?", "10.5171"),
    ("Base APY 3.2% and reward APY 1.45%: total?", "4.65"), ("Is the APR above 5%?", None), ("Base APY of 3.2% today?", None)])
def test_rates_in_the_question_are_worked_out(question, rate):
    worked = hasil.stated(question)
    assert (worked and str(round(worked[0], len(rate.split(".")[1])))) == rate


def test_an_amount_counts_only_with_the_asset_and_a_question_about_earnings():
    assert hasil.earned("What does 5,000 DAI earn?", 3, "USDC") == "" and hasil.earned("Rate for 5,000 USDC?", 3, "USDC") == ""
    assert hasil.earned("What would 2k USDC earn in 6 months?", 3, "USDC").startswith("2,000 USDC would earn 29.78 USDC in 182 days")
