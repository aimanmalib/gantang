"""Tokens by symbol, name and in a row; chains without 0x addresses; assets whose reserves only the issuer attests."""

import asyncio
import base64
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app import run
from servis import defi_yield, depth_slippage, endpoint_health, wallet_balance
from teras import bukanevm, evm, katalog, lalu, lambang, perjalanan
from teras.klien import SourceDown
from teras.nisbah import from_feed, stated
from teras.tasik import pair_in

HOLDER = "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"
TRON = "TNXoiAJ3dct8Fjg4M9fkLFh9S2v9TXc32G"
OWNER = "9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVL9zYtAWWM"


class Node:
    """Every chain at block 1,000; a balance of 2,000,000 units, 6 decimals, a supply of 4,000,000 units; feeds attest 5 coins."""

    def __init__(self, account=b""):
        self.account, self.asked = account, []

    @staticmethod
    def now():
        import datetime as dt
        return dt.datetime(2026, 12, 26, 12, tzinfo=dt.UTC)

    async def rpc(self, source, method, params, mark=None):
        self.asked.append((source, method, params))
        reading = SimpleNamespace(evidence=lambda **more: {"source": source, **more}, retrieved_at="now")
        if method == "eth_blockNumber":
            return hex(1000), reading
        if method == "eth_getBalance":
            return hex(3 * 10**18), reading
        if method == "getBalance":
            return {"value": 7 * 10**9, "context": {"slot": 9}}, reading
        if method == "getAccountInfo":
            value = {"data": [base64.b64encode(self.account).decode(), "base64"]} if self.account else None
            return {"value": value, "context": {"slot": 9}}, reading
        data, abi = params[0]["data"], evm.settings()["abi"]
        if data == abi["symbol"]:
            return "0x" + b"TOK".ljust(32, b"\0").hex(), reading
        return "0x" + f"{ {abi['decimals']: 6, abi['total_supply']: 4_000_000}.get(data, 2_000_000):064x}", reading

    async def eth_call(self, chain, address, data):
        words = [1, 5 * 10**8, 0, 1798286400, 1] if data == "0xfeaf968c" else [8]
        return words, SimpleNamespace(evidence=lambda **more: more)


def said(service, node=None, **params):
    return asyncio.run(run(katalog.live()[service], params, node or Node()))


@pytest.mark.parametrize(
    ("token", "symbol"),
    [("usdc", "USDC"), ("$USDC", "USDC"), ("USD Coin", "USDC"), ("Tether (USDT)", "USDT"), ("USDC (ERC-20)", "USDC"), ("USDC token", "USDC"), ("Tether", "USDT"),
     ("weird thing", "WEIRD THING")],
)
def test_a_token_parameter_is_a_symbol_or_a_name(token, symbol):
    assert lambang.tidy(token) == symbol


@pytest.mark.parametrize(("token", "names"), [("USDC, USDT", ["USDC", "USDT"]), ("USDC and DAI", ["USDC", "DAI"]), ("USDC", []), ("USDC/USDT", ["USDC", "USDT"])])
def test_several_tokens(token, names):
    assert lambang.several(token) == names


@pytest.mark.parametrize(
    ("question", "symbol"),
    [
        ("How much ENS does it hold?", "ENS"),
        ("the HEX balance", "HEX"),
        ("The USDe tokens of this wallet", "USDE"),
        ("the balance of the ENS name", ""),
        ("give the raw balance in hex", ""),
        ("Can this wallet sand box", ""),
        ("the Pax Gold balance", "PAXG"),
        ("What is the balance?", ""),
    ],
)
def test_a_symbol_that_is_a_word_needs_a_word_about_a_holding(question, symbol):
    assert lambang.written(question, "ethereum") == symbol


def test_every_listed_address_is_whole_and_every_name_leads_to_a_token():
    for chain in lalu.settings()["chains"]:
        assert all(evm.ADDRESS.fullmatch(address) for address in lalu.tokens(chain).values())
    everywhere = {symbol for chain in lalu.settings()["chains"] for symbol in lalu.tokens(chain)}
    assert set(lalu.settings()["token_names"].values()) <= everywhere
    assert all(bukanevm.tron_hex(contract) for contract, _ in bukanevm.tokens("tron").values())
    assert all(len(bukanevm.from58(mint)) == 32 for mint, _ in bukanevm.tokens("solana").values())


def test_two_tokens_give_two_sentences_and_the_first_figure():
    body = said("wallet-balance", address=HOLDER, chain="ethereum", token="USDC, USDT")
    assert body["value"] == 2.0 and body["answer"].count("holds") == 2


@pytest.mark.parametrize(
    ("chain", "token", "coin"),
    [("polygon", "MATIC", True), ("ethereum", "MATIC", False), ("ethereum", "Ether", True), ("polygon", "Ether", None), ("bsc", "ETH", False)],
)
def test_a_coin_name_counts_only_on_its_own_chain(chain, token, coin):
    body = said("wallet-balance", address=HOLDER, chain=chain, token=token)
    assert body.get("verdict") == "insufficient_input" if coin is None else body["value"] == (3.0 if coin else 2.0)


def test_no_single_token_is_said_so():
    body = said("wallet-balance", address=HOLDER, chain="ethereum", token="all")
    assert (body["unit"], body["confidence"]) == ("ETH", 0.5) and "No single token" in body["limits"][0]


def test_tron_and_its_checksum():
    assert said("wallet-balance", address=TRON, chain="tron", token="USDT")["value"] == 2.0
    assert said("wallet-balance", question=f"USDT balance of {TRON}?")["unit"] == "USDT"
    assert said("wallet-balance", address=TRON)["unit"] == "TRX"
    assert said("wallet-balance", address=TRON[:-1] + "H", chain="tron")["verdict"] == "insufficient_input"
    assert said("wallet-balance", address=TRON, chain="tron", token="WIN")["verdict"] == "insufficient_input"


def test_a_token_on_solana_is_read_from_the_owners_account():
    account = bytes(64) + (1_500_000).to_bytes(8, "little") + bytes(93)
    node = Node(account)
    assert said("wallet-balance", node, address=OWNER, chain="solana", token="USDC")["value"] == 1.5
    assert node.asked[0][2][0] == "FGETo8T8wMcN2wCjav8VK6eh3dLk63evNDPxzLSJra8B"
    assert said("wallet-balance", address=OWNER, chain="solana", token="USDC")["value"] == 0   # no account: never held
    assert said("wallet-balance", address=OWNER, chain="solana")["unit"] == "SOL"


def test_the_mint_in_a_question_is_not_the_owner():
    mint = bukanevm.tokens("solana")["USDC"][0]
    assert bukanevm.place(f"USDC (mint {mint}) of {OWNER} on Solana", "") == ("solana", OWNER)


def test_a_time_on_a_chain_without_a_list_of_block_times():
    assert "name a block" in said("wallet-balance", address=HOLDER, chain="sepolia", question="Balance on 2025-06-15?")["answer"]
    with pytest.raises(SourceDown):
        asyncio.run(lalu.block_of(Node(), "sepolia", Node.now()))


def test_the_reserve_is_set_beside_the_supply_when_backing_is_asked():
    body = said("reserve-ratio", asset="WBTC", question="Is WBTC backed 1:1?")
    assert body["supply_on_ethereum"] == 4.0 and "125.0 % of that supply (at least 1:1" in body["answer"]
    assert "issued" not in said("reserve-ratio", asset="WBTC")["answer"]


@pytest.mark.parametrize(("question", "lead"), [("Is USDC fully backed?", "According to Circle, yes. "), ("What are the reserves of USDC?", "Circle publishes")])
def test_an_issuers_statement_is_no_figure(question, lead):
    body = said("reserve-ratio", asset="USDC", question=question)
    assert body["verdict"] == "attested_off_chain" and body["attested_reserve"] is None and body["answer"].startswith(lead)
    assert body["supply_on_ethereum"] == 4.0 and body["evidence"][0]["quote"]


def test_an_asset_without_a_feed_is_not_missing_input():
    assert said("reserve-ratio", asset="GoldToken")["verdict"] == "not_found"
    assert said("reserve-ratio", question="What are the reserves?")["verdict"] == "insufficient_input"


@pytest.mark.parametrize(
    ("text", "reserve"),
    [
        ("latestRoundData() returned answer 5000000000000 with 8 decimals", 50000),
        ("The raw answer is 11,749,924 and decimals() is 6", Decimal("11.749924")),
        ("the answer was 5000000000000", None),
        ("the answer was 5000000000000 with 8 decimals", 50000),
        ("a token with 18 decimals", None),
    ],
)
def test_the_raw_answer_of_a_feed(text, reserve):
    assert from_feed(text) == reserve


def test_a_peg_is_no_amount():
    found = stated("The issuer has $980M in reserves for 1B tokens (1:1 peg), is it fully backed?")
    assert (found.reserve, found.supply) == (980 * 10**6, 10**9)


def test_the_balance_service_reads_the_chains_it_names():
    assert "Tron" in wallet_balance.METHOD


def test_a_carrier_without_a_service_level():
    body = said("delivery-window", carrier="FedEx", route="Memphis to Chicago", question="What was the delivery window?")
    assert (body["transit_days_min"], body["transit_days_max"], body["confidence"]) == (1, 5, 0.5) and "2Day 2" in body["answer"]
    assert said("delivery-window", carrier="Ship-It", question="What was the window?")["verdict"] == "not_listed"
    assert said("delivery-window", question="What was the window?")["verdict"] == "insufficient_input"


@pytest.mark.parametrize(
    ("text", "pair"),
    [
        ("ETH/USDC", ("WETH", "USDC")),
        ("the eth-usdc pool", ("WETH", "USDC")),
        ("Uniswap V3 WBTC/ETH 0.3%", ("WBTC", "WETH")),
        ("How much WETH and USDC is in the pool", ("WETH", "USDC")),
        ("a comp of USDC to sand", ()),
        ("WETH/ETH", ()),
        ("USDC/NOSUCH", ()),
    ],
)
def test_the_two_tokens_of_a_pool(text, pair):
    assert pair_in(text, "ethereum") == [lalu.tokens("ethereum")[name] for name in pair]


def test_the_deepest_pool_is_the_one_that_holds_the_most_priced_tokens(monkeypatch):
    held = {"0xa": {"liquidity_usd": Decimal(10) ** 47, "sure_usd": Decimal(1)}, "0xb": {"liquidity_usd": Decimal(200), "sure_usd": Decimal(100)}}
    rest = {"tokens": [("PEPE", 18, Decimal(1)), ("WETH", 18, Decimal(1))], "addresses": ["0x1", "0x2"], "prices": [Decimal(1), Decimal(1)], "priced_by": ["", ""]}

    async def pools(*_):
        return list(held)

    async def read(client, chain, pool, *_):
        return held[pool] | rest

    monkeypatch.setattr(depth_slippage, "candidates", pools)
    monkeypatch.setattr(depth_slippage, "read_pool", read)
    assert said("depth-slippage", pool="PEPE/ETH", chain="ethereum")["value"] == 200
    assert said("depth-slippage", pool="PEPE/ETH", chain="solana")["verdict"] == "insufficient_input"


class Up(Node):
    async def probe(self, url, *_):
        return [{"status": 200, "ms": 5, "json": None, "redirects": 0, "whole": True, "url": url, "type": "text/html", "bytes": 1, "read_at": "now"}] * 3


def test_uptime_from_the_figures_of_the_question():
    body = said("endpoint-health", question="A monitor made 1,440 checks and 3 failed. What is the uptime?")
    assert (round(body["value"], 4), body["up"], body["service"]) == (99.7917, None, "endpoint-health")
    assert said("endpoint-health", question="What is the uptime?")["verdict"] == "insufficient_input"


def test_a_check_today_says_nothing_about_a_past_day():
    body = said("endpoint-health", Up(), question="Was https://example.com up on 2025-06-01?")
    assert body["answer"].startswith("Now ") and "not recorded" in body["answer"] and body["confidence"] == 0.5
    assert "not a record of past uptime" in body["limits"][0]
    assert said("endpoint-health", Up(), question="Is https://example.com up?")["answer"].startswith("Yes, ")


def test_a_named_service_on_a_past_day_is_looked_up_on_its_status_page(monkeypatch):
    async def found(*_):
        return {"answer": "from the page", "method": "m", "evidence": [], "confidence": 0.85, "limits": []}

    monkeypatch.setattr(endpoint_health, "uptime", found)
    assert said("endpoint-health", Up(), question="What was the uptime of GitHub on 2025-06-01, in %?")["answer"] == "from the page"
    assert said("endpoint-health", Up(), question="Is GitHub down?")["answer"] != "from the page"
    monkeypatch.setattr(endpoint_health.halaman, "incidents", found)
    assert said("endpoint-health", Up(), question="Was GitHub down on 2025-06-01?")["answer"] == "from the page"


def test_travel_a_route_of_codes_a_past_day_and_an_unknown_place(monkeypatch):
    async def faa(_):
        return {}, {"retrieved_at": "2026-12-26T12:00:00Z"}

    monkeypatch.setattr(perjalanan, "faa", faa)
    assert said("travel-disruption", route_or_flight="JFK-LAX")["answer"].endswith("New York JFK or Los Angeles (LAX).")
    past = said("travel-disruption", question="Was JFK delayed on 2025-07-01?")
    assert past["answer"].startswith("Now: ") and past["confidence"] == 0.5
    assert said("travel-disruption", route_or_flight="Eurostar London-Paris")["verdict"] == "not_available"


@pytest.mark.parametrize(("asked", "found"), [("ETH-USDC", ["USDC-WETH", "ETH-USDC"]), ("USDC-WETH", ["USDC-WETH", "ETH-USDC"]), ("USDC", ["USDC"]), ("DAI-USDC", [])])
def test_a_pair_of_coins_has_no_order(asked, found):
    rule = katalog.live()["defi-yield"].entry["options"]
    pools = [SimpleNamespace(project="p", chain="c", symbol=symbol) for symbol in ("USDC-WETH", "ETH-USDC", "USDC", "WETH")]
    assert [pool.symbol for pool in defi_yield.fitting(pools, {"project": set(), "symbol": {asked}, "chain": set()}, rule)] == found


@pytest.mark.parametrize(
    ("params", "start"),
    [
        ({"bin": "021000021", "question": "Which bank has this routing number?"}, "Yes, the routing number 021000021"),
        ({"bin": "021000021"}, "Yes, the routing number 021000021"),
        ({"bin": "GB82 WEST 1234 5698 7654 32", "question": "Is it valid?"}, "Yes, the IBAN"),
        ({"bin": "411111", "question": "Which network?"}, "Yes, BIN 411111"),
        ({"bin": "4111111111111111"}, "Yes, the card number"),
    ],
)
def test_the_one_parameter_of_payment_id_holds_any_identifier(params, start):
    assert said("payment-id", **params)["answer"].startswith(start)


@pytest.mark.parametrize(
    ("question", "sats", "usd"),
    [
        ("Hashprice at a network hashrate of 800 EH/s and BTC at $100,000?", 56250, 56.25),
        ("Block reward 3.125 BTC plus 0.05 BTC in fees, hashrate 1 ZH/s, BTC at $50k. Hashprice?", 45720, 22.86),
        ("Reward 3.125 BTC at difficulty 100 T: hashprice?", 62864.27, None),
    ],
)
def test_the_hashprice_of_stated_figures(question, sats, usd):
    body = said("hashprice", question=question)
    assert (round(body["value"], 2), body["hashprice_usd_per_ph_day"]) == (sats, usd)


def test_the_supply_of_a_day_and_of_a_token_by_its_full_name():
    assert said("token-supply", token="Pax Gold", question="On Ethereum at block 900?")["answer"].startswith("The total supply of TOK on Ethereum was 4 tokens at block 900, ")
    assert " is 4 tokens at block 1,000, " in said("token-supply", token="USDC")["answer"]
    assert said("token-supply", token="USDC", question="Supply at block 2000?")["verdict"] == "insufficient_input"
