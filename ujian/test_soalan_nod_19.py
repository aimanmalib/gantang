"""A figure that is not read must be named as such in the reply itself, never replaced by a nearby one: the core rate by the rate of all items, a state by the country, one
pool by its protocol, bars and tokens of unread weight by a plain division. Every test goes through the whole service."""
import asyncio
import datetime as dt
import json

import pytest

from app import run
from servis import tvl
from teras import bar, satukolam
from teras.klien import Reading, SourceDown
from teras.llama import Item
from ujian.pantas import filled, within
from ujian.test_soalan_nod_7 import LIVE, said

COUNTRIES = [("USA", "US", "United States"), ("DEU", "DE", "Germany"), ("GEO", "GE", "Georgia"), ("JPN", "JP", "Japan")]


class Sources:
    """The World Bank holds 2.5 for every series of 2024 and 2023; the agencies hold May 2026 only, or are down."""
    def __init__(self, down=False):
        self.down = down

    def now(self):
        return dt.datetime(2027, 1, 1, 6, tzinfo=dt.UTC)

    async def fetch(self, source, params=None, payload=None, path="", **_):
        if source in ("bls", "treasury-debt") and self.down:
            raise SourceDown("down")
        if source == "worldbank-countries":
            body = [{}, [{"id": one, "iso2Code": two, "name": name} for one, two, name in COUNTRIES]]
        elif source == "worldbank":
            title = "Central government debt, total (% of GDP)" if "GC.DOD" in path else "Series (annual %)"
            body = [{"lastupdated": "2026-12-16"}, [{"date": year, "value": 2.5, "indicator": {"value": title}} for year in ("2024", "2023")]]
        elif source == "treasury-debt":
            body = {"data": [{"record_date": params["filter"].rsplit(":", 1)[1], "tot_pub_debt_out_amt": "37000000000000.00"}]}
        else:
            body = {"Results": {"series": [{"data": [{"year": "2026", "period": "M05", "value": "4.1"}]}]}}
        return Reading(source, source, "https://source.example", json.dumps(body).encode(), "2027-01-01T06:00:00Z")


def macro(question, down=False, **params):
    return asyncio.run(run(LIVE["macro-print"], {"question": question, **params}, Sources(down)))


@pytest.mark.parametrize("question, params, says", [
    ("What was US core CPI inflation in December 2024?", {}, '"core"'), ("Core CPI, 2024?", {"country": "United States"}, '"Core"'),
    ("What was it in 2024?", {"country": "US", "indicator": "core inflation"}, '"core"'), ("Core inflation in Germany in 2023?", {}, '"Core"'),
    ("US inflation excluding food and energy in 2024?", {}, '"excluding food"'), ("US month-over-month CPI change in June 2024?", {}, "month-over-month"),
    ("How much did US consumer prices rise from May to June 2024?", {}, "from May to June"),
    ("US monthly inflation in June 2024?", {}, '"monthly"'), ("US PCE inflation in 2024?", {}, '"PCE"'), ("US shelter inflation in 2024?", {}, "shelter"),
    ("What was tuition inflation in the US in 2024?", {}, "tuition inflation"), ("Airfare inflation in the US, 2024?", {}, "Airfare inflation"),
    ("Unemployment rate in Texas in 2024?", {"country": "United States"}, "of Texas"),
    ("US unemployment among dockers in 2024?", {}, "dockers"),
    ("Black unemployment rate in the US in 2024?", {}, '"Black"'), ("US U-6 unemployment rate in 2024?", {}, '"U-6"'),
    ("How many people were unemployed in the US in 2024?", {}, "How many people were unemployed"),
    ("Women's labour force participation rate in Japan in 2024?", {}, "Women"), ("Annualized US GDP growth in 2024?", {}, "Annualized")])
def test_another_figure_than_the_yearly_one_is_named_and_not_given(question, params, says):
    body = macro(question, **params)
    assert body["verdict"] == "not_covered" and body["rate_pct"] is None and "value" not in body and body["confidence"] == 0, body["answer"]
    assert says in body["answer"] and "2.5" not in body["answer"]


@pytest.mark.parametrize("question", [
    "What was US inflation in 2024?", "Headline US inflation in 2024, not core?",
    "Average annual consumer price inflation in Germany for 2023?", "Inflation in Georgia in 2024?", "what was germany inflation in 2024?",
    "Did german inflation in Germany exceed 2 % in 2024?", "How high was unemployment in Japan in 2024?",
    "US youth unemployment rate in 2024?", "GDP growth of Japan in 2024?",
    "US national debt as a percentage of GDP in 2024?", "State the US unemployment rate for 2024 as a percentage."])
def test_the_yearly_figure_is_still_given_when_it_is_asked(question):
    body = macro(question)
    assert body["value"] == 2.5 and body["confidence"] == 0.85 and "yearly figure" not in body["answer"]


@pytest.mark.parametrize("question, when", [("Inflation rate in Germany in June 2023?", "June 2023"), ("US GDP growth in Q2 2024?", "Q2 2024")])
def test_a_yearly_figure_for_a_month_says_that_it_is_the_one_of_the_year(question, when):
    body = macro(question)
    assert f"This is the yearly figure; no separate one for {when} is read here." in body["answer"] and body["confidence"] == 0.5


@pytest.mark.parametrize("question", [
    "What was the total US public debt on 30 September 2025?", "US public debt on 30 September 2025?",
    "How large was the national debt of the United States on 30 September 2025?",
    "The gross national debt, or rather America's total national debt, on 30 September 2025?"])
def test_the_debt_is_read_in_any_order_of_its_words(question):
    assert macro(question)["value"] == 37e12


@pytest.mark.parametrize("question", [
    "US national debt at the end of fiscal year 2024?", "How much did the US national debt grow between 31 March 2024 and 31 March 2025?",
    "US national debt per person in 2024?"])
def test_an_amount_of_debt_is_not_answered_with_a_share_of_gdp(question):
    body = macro(question)
    assert body["verdict"] == "not_covered" and "GDP" not in body["answer"] and "value" not in body


def test_a_silent_treasury_is_not_replaced_by_a_share_of_gdp():
    body = macro("US national debt on 30 September 2024?", down=True)
    assert body.get("value") is None and "2.5" not in body["answer"] and body.get("verdict") != "not_covered"   # the source is silent: that is another reason


def test_the_month_of_a_plain_rate_is_read_with_the_word_monthly():
    assert macro("What was the monthly US unemployment rate for May 2026?")["value"] == 4.1


# --- tvl: one pool is not its protocol ---

NAMES = {"curve finance": Item("Curve Finance", "curve-finance", "family", 1e9), "rocket pool": Item("Rocket Pool", "rocket-pool", "protocol", 7e8),
         "uniswap v3": Item("Uniswap V3", "uniswap-v3", "protocol", 2e9), "wbtc": Item("WBTC", "wbtc", "protocol", 5e9), "yearn": Item("Yearn", "yearn", "protocol", 3e8),
         "aave": Item("Aave", "aave", "family", 9e9, {"Ethereum": 8e9})}
CHAINS = {"ethereum": Item("Ethereum", "Ethereum", "chain", 5e10)}


def locked(monkeypatch, question, **params):
    held = Reading("defillama", "DefiLlama", "https://source.example", b"[]", "2027-01-01T06:00:00Z")

    async def protocols(client):
        return NAMES, held

    async def chains(client):
        return CHAINS, held

    async def no_pool(*_):
        return None
    monkeypatch.setattr(tvl.llama, "protocols", protocols)
    monkeypatch.setattr(tvl.llama, "chains", chains)
    monkeypatch.setattr(tvl, "pool_reply", no_pool)
    return asyncio.run(run(LIVE["tvl"], {"question": question, **params}, Sources()))


@pytest.mark.parametrize("question, params, name", [
    ("What is the TVL of the 3pool on Curve?", {}, "3pool"), ("What is the TVL of the stETH pool on Curve?", {}, "stETH pool"),
    ("What is the TVL of the tricrypto2 pool on Curve?", {}, "tricrypto2 pool"), ("TVL of Curve's frax usdc pool?", {}, "frax usdc pool"),
    ("How much is in the frxETH pool?", {"protocol": "Curve"}, "frxETH pool"), ("How much is locked?", {"protocol": "Curve 3pool"}, "3pool"),
    ("How much was in the stETH pool of Curve on 1 May 2024?", {}, "stETH pool"), ("TVL of the pool for stETH and ETH on Curve?", {}, "stETH pool"),
    ("TVL of the WBTC pool on Uniswap V3?", {}, "WBTC pool"), ("TVL of the yvUSDC vault on Yearn?", {}, "yvUSDC vault"), ("TVL of the Aave USDC market?", {}, "USDC market"),
    ("TVL of the Aave Prime market on Ethereum?", {}, "Prime market"),
    ("How much USDC is locked in Aave?", {}, "USDC part"), ("What is locked in the DAI/USDC/USDT pool at Curve?", {}, "DAI/USDC/USDT pool"),
    ("TVL of Balancer's USDC/WETH pool?", {}, "USDC/WETH pool"),
    ("TVL of the DAI/USDC/USDT pool?", {}, "DAI/USDC/USDT pool"),
    ("How much DAI does Aave hold?", {}, "DAI part"), ("What is the TVL of pool2 on Curve?", {}, "pool2")])
def test_one_pool_does_not_get_the_value_of_its_protocol(monkeypatch, question, params, name):
    body = locked(monkeypatch, question, **params)
    assert body["verdict"] == "not_covered" and body["tvl_usd"] is None and "$" not in body["answer"] and f"the {name} is not one" in body["answer"]


@pytest.mark.parametrize("question, value", [
    ("What is the TVL of Curve?", 1e9), ("What is the TVL of Rocket Pool?", 7e8), ("What is the TVL of the Aave pool on Ethereum?", 8e9),
    ("How much value do all pools of Curve hold together?", 1e9), ("Is Rocket Pool a staking pool, and what is its TVL?", 7e8), ("How much USD is locked in Aave?", 9e9),
    ("TVL of Curve against the market?", 1e9), ("TVL of Aave. Crypto market leaders only.", 9e9)])
def test_a_protocol_keeps_its_value(monkeypatch, question, value):
    assert locked(monkeypatch, question)["value"] == value


@pytest.mark.parametrize("question", ["TVL of the DAI/USDC pool on Ethereum on 5 June 2025?", "TVL of the DAI/USDC pool on Ethereum at block 22000000?"])
def test_a_pool_in_the_past_is_not_given_the_value_of_now(question):
    body = asyncio.run(run(LIVE["tvl"], {"question": question}, Sources()))
    assert body["verdict"] == "not_covered" and "past value" in body["answer"] and "$" not in body["answer"]


# --- reserve-ratio: bars and tokens with a weight ---

def test_bars_against_tokens_of_one_ounce():
    body = said("reserve-ratio", "A vault holds 120 gold bars of 400 troy ounces each. 50,000 tokens are in circulation, each backed by one ounce. What is the reserve ratio?")
    assert body["value"] == 96 and "48,000 ounces against 50,000 ounces" in body["answer"]


@pytest.mark.parametrize("question", [
    "120 bars of 400 oz each back 50,000 tokens. Each token stands for a heap. Ratio?",
    "A vault holds 120 gold bars of 400 troy ounces each and 50,000 tokens are in circulation. Ratio?",
    "Reserves of 900 kg of gold, supply of 800,000 tokens, every token mirrors one gram. Ratio?"])
def test_a_weight_that_is_not_understood_gives_a_doubt(question):
    body = said("reserve-ratio", question)
    assert body["verdict"] == "unknown" and body["confidence"] < 0.5 and "%" not in body["answer"]


@pytest.mark.parametrize("question, value", [
    ("400,000 fine troy ounces in custody and 400,000 tokens outstanding. One token is one ounce. Ratio?", 100),
    ("Reserves of 900 kg of gold, supply of 800,000 tokens, every token gives a claim on one gram. Ratio?", 112.5)])
def test_the_weight_behind_one_token_may_be_told_in_words(question, value):
    assert said("reserve-ratio", question)["value"] == value


def test_a_plain_reserve_and_supply_keep_their_ratio():
    assert said("reserve-ratio", "Reserves are $105 million and 100 million tokens circulate. Ratio?")["value"] == 105


@pytest.mark.parametrize("part", ["a pool ", "stETH ", "80% ", "pool of ", "abc12", "a-", "how much "])
def test_long_questions_about_pools_are_read_quickly(part):
    within(1.5, lambda text: satukolam.named(text, ["Aave"], LIVE["tvl"].entry["options"]), "Aave pool " + filled(part))


@pytest.mark.parametrize("part", ["each ", "one ounce ", "each 1 "])
def test_long_questions_about_bars_are_read_quickly(part):
    within(1.5, bar.unclear, "token " + filled(part))


@pytest.mark.parametrize("part", ["inflation for ", "how many ", "core-", "unemployment among ", "US total "])
def test_long_questions_about_rates_are_read_quickly(part):
    within(3, macro, "US inflation in 2024 " + filled(part))
