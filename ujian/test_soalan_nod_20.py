"""A place, a token in a protocol and a silent agency: none of them gets the figure of something larger. Every test goes through the whole service and looks at the reply."""
import asyncio
import json
import re
from decimal import Decimal

import pytest

from teras import satukolam, statistikas, tempatdalam
from teras.klien import Client, SourceDown
from teras.llama import Item
from teras.tetapan import sources
from ujian import test_soalan_nod_19 as nineteen
from ujian.pantas import filled, within
from ujian.test_soalan_nod_7 import LIVE, said
from ukur.rakaman import FOLDER

OPTIONS = {name: LIVE[name].entry["options"] for name in ("tvl", "macro-print")}
MORE = {"compound finance": Item("Compound Finance", "compound-finance", "family", 2e9), "lido": Item("Lido", "lido", "protocol", 3e10),
        "morpho": Item("Morpho", "morpho", "protocol", 6e9)}
PLACES = [("TUR", "TR", "Turkiye"), ("SAU", "SA", "Saudi Arabia"), ("GBR", "GB", "United Kingdom"), ("EMU", "XC", "Euro area"),
          ("MYS", "MY", "Malaysia"), ("KOR", "KR", "Korea, Rep.")]


@pytest.fixture(autouse=True)
def longer_lists(monkeypatch):
    monkeypatch.setattr(nineteen, "NAMES", nineteen.NAMES | MORE)
    monkeypatch.setattr(nineteen, "COUNTRIES", nineteen.COUNTRIES + PLACES)


# --- macro-print: a city is not its country ---

@pytest.mark.parametrize("question", [
    "US unemployment rate 2023 (Nashville)", "US inflation 2023 Seattle", "US inflation in 2023, Seattle", "US unemployment 2024, phoenix metro area",
    "inflation rate in Miami, US in 2023",
    "inflation in Seattle, United States in 2023",
    "US inflation for the Phoenix metro area in 2023",
    "What was inflation in San Diego, USA in 2024?",
    "Miami inflation rate, US, 2023",
    "us inflation in miami in 2023",
    "what was the unemployment rate in boston, us in 2024?",
    "Unemployment rate in St. Louis, United States, 2023?",
    "US unemployment rate in the Denver area in 2024",
    "unemployment in the city of Tampa, US, 2024",
    "US CPI inflation for Atlanta, 2023",
    "Inflation in Munich, Germany in 2023?",
    "Unemployment in Bavaria, Germany, 2024?",
    "unemployment rate in Osaka, Japan in 2023",
    "Cook County unemployment rate in the US in 2023",
    "US unemployment in the Bay Area in 2023",
    "Unemployment rate for Salt Lake City, US 2023",
    "What was the unemployment rate in Philadelphia in May 2026, US?",
    "US inflation in the Midwest in 2023",
    "Dallas-Fort Worth unemployment in the US, 2024",
    "Unemployment rate of Minneapolis, Minnesota, United States, 2023",
    "In Cleveland, US, what was unemployment in 2023?"])
def test_a_place_inside_a_country_gets_no_figure_of_the_country(question):
    body = nineteen.macro(question)
    assert body.get("verdict") in ("not_covered", "insufficient_input", None) and body.get("rate_pct") is None and "value" not in body
    assert "2.5" not in body["answer"], body["answer"]


def test_no_country_of_the_world_bank_is_taken_for_a_place():
    held = json.loads((FOLDER / "macro-print.json").read_text(encoding="utf-8"))["http"]
    names = [row["name"].strip() for row in json.loads(next(row["body"] for key, row in held.items() if "/country?" in key))[1]]
    options = OPTIONS["macro-print"]
    known = {word for name in names for word in re.findall(r"[a-z-]+", name.lower())} | {word for name in options["country_aliases"] for word in name.split()}
    wrong = [(name, found) for name in [*names, *(alias.title() for alias in options["country_aliases"])]
             for found in [tempatdalam.place_in(f"in {name}. What was inflation in {name} in 2023? And unemployment for {name}?", options["us"], known)] if found]
    assert len(names) > 200 and not wrong


def test_the_place_is_named_and_may_stand_in_the_parameter():
    assert "inflation rate of Miami is not read here" in nineteen.macro("Inflation rate in Miami, US in 2023?")["answer"]
    assert nineteen.macro("What was inflation in 2023?", country="Tucson, United States")["verdict"] == "not_covered"


@pytest.mark.parametrize("question", [
    "Report Unemployment Rate (Modeled ILO Estimate) For Germany, 2024", "What was US inflation in 2024?",
    "What Was The Inflation Rate In The United States In 2024?",
    "US inflation rate for calendar year 2024",
    "Unemployment rate in the US in percent in 2024",
    "Cite US BLS Public API v1 official statistic for United States US Unemployment Rate (%, SA) in 2024.",
    "What figure applies to United States on US Unemployment Rate (%, SA) for 2024?",
    "What was the published 2024 unemployment rate (% of total labor force, World Bank SL.UEM.TOTL.ZS) for Germany?",
    "Research desk: I need the 2024 unemployment rate figure for Japan.",
    "Mining & power country file, Germany: what was the unemployment rate for 2024?",
    "Inflation in the Kingdom of Saudi Arabia in 2024",
    "Turkish inflation in Turkey in 2024",
    "Malaysian unemployment rate in Malaysia in 2024",
    "How high was inflation in the UK during 2024?",
    "Unemployment rate for South Korea in 2024, by the snapshot below",
    "Inflation in Georgia in 2024?",
    "According to the World Bank, what was inflation in Germany for the year 2024?",
    "For a comparison of economies in 2024, what was US unemployment?",
    "US inflation in 2024 in real terms of the CPI",
    "Annual Inflation Rate of Germany for Full Year 2024",
    "Retrieve exact 2024 value of Euro Area HICP annual inflation rate (%) published for Euro Area.",
    "How high was U.S. unemployment in 2024?",
    "Was American inflation in the United States of America above 2 % in 2024?",
    "Please give Japan's GDP growth for 2024 in one line",
    "Unemployment rate, United States, 2024"])
def test_the_figure_of_the_country_is_still_given(question):
    body = nineteen.macro(question)
    assert body["value"] == 2.5 and body["confidence"] == 0.85, body["answer"]


# --- macro-print: the agency over its quota ---

REFUSAL = (b'{"status":"REQUEST_NOT_PROCESSED","responseTime":0,"message":["Request could not be serviced, as the daily threshold for total number of requests '
           b'allocated to the user with registration key  has been reached."],"Results":{}}')   # as it came on 1 Jan 2027, with status 200


class Quota(Client):
    def __init__(self):
        super().__init__()
        self.sent, self.body = 0, REFUSAL

    async def _http(self, method, url, headers, body):
        self.sent += 1
        return 200, self.body


def test_a_reply_over_the_quota_is_no_reading_and_the_source_is_left_alone(monkeypatch):
    client = Quota()

    def read():
        return asyncio.run(client.fetch("bls", path="/LNS14000000"))
    for _ in range(3):
        with pytest.raises(SourceDown, match="Labor Statistics"):
            read()
    assert client.sent == 1 and not client._cache
    client.body = REFUSAL.replace(b"REQUEST_NOT_PROCESSED", b"REQUEST_SUCCEEDED")
    client._refused.clear()   # the time of rest is over
    assert read().body == client.body and client.sent == 2
    assert sources()["bls"]["rest_s"] >= 600


@pytest.mark.parametrize("question, value", [("US unemployment rate in May 2023?", 2.5),
                                            ("US unemployment rate in May 2026?", None), ("The latest BLS unemployment rate for the US?", 2.5)])
def test_a_silent_agency_is_said(question, value):
    body = nineteen.macro(question, down=True)
    assert body.get("value") == value and "Bureau of Labor Statistics" in body["answer"] and "did not answer" in body["answer"] and body["confidence"] == 0.5


def test_a_year_is_answered_without_a_word_about_the_agency():
    assert "Labor Statistics" not in nineteen.macro("US unemployment rate in 2024?", down=True)["answer"]


class Spans:
    """Holds 2024 to 2026 in the plain reading and every month in the one with years."""
    def __init__(self):
        self.asked = []

    async def fetch(self, source, params=None, payload=None, path=""):
        self.asked.append(payload and (payload["startyear"], payload["endyear"]))
        first, last = (int(payload["startyear"]), int(payload["endyear"])) if payload else (2024, 2026)
        rows = [{"year": str(year), "period": f"M{month:02d}", "value": f"{100 + year - 2000}.0"} for year in range(first, last + 1) for month in range(1, 13)]
        body = {"Results": {"series": [{"data": rows}]}}
        return nineteen.Reading(source, source, "https://agency.example", json.dumps(body).encode(), "2027-01-01T06:30:00Z")


@pytest.mark.parametrize("question, asked, value", [
    ("US unemployment rate in June 2025?", [None], 125), ("US inflation in June 2025?", [None], 0.8), ("US inflation in June 2024?", [("2018", "2027")], 0.8),
    ("US unemployment rate in June 2019?", [("2018", "2027")], 119), ("US unemployment rate in June 2020?", [("2018", "2027")], 120),
    ("US unemployment rate in June 2012?", [("2009", "2018")], 112), ("US inflation in June 2018?", [("2009", "2018")], 0.9)])
def test_older_months_share_ten_fixed_years(question, asked, value):
    client = Spans()
    told, _ = asyncio.run(statistikas.read(client, "US", "", question, OPTIONS["macro-print"]["us"], nineteen.dt.date(2027, 1, 1)))
    assert client.asked == asked and told.value == value


# --- tvl: a token in a protocol, also one that is a protocol itself ---

@pytest.mark.parametrize("question", [
    "In Aave, how much WBTC is deposited?", "How much collateral does Aave hold in WBTC?",
    "What portion of Aave is USDC?", "How much of Aave's TVL is WBTC?", "TVL (USDC only) on Aave?",
    "How much WBTC is locked in Aave?",
    "How much WBTC does Compound hold?",
    "TVL of USDC on Aave",
    "How much WBTC does Aave hold?",
    "What is the value of WBTC in Aave?",
    "TVL of WBTC on Aave",
    "Aave's WBTC TVL?",
    "Aave USDC deposits?",
    "How many WBTC are deposited in Aave?",
    "how much usdc is locked in aave",
    "How much bitcoin is locked in Aave?",
    "How much WBTC and WETH is locked in Aave?",
    "How much stETH is locked in Morpho?",
    "What amount of cbBTC sits in Morpho?",
    "Value of USDT supplied to Aave",
    "How much WBTC, in dollars, is held by Compound?",
    "How much WBTC is locked in Aave on Ethereum?",
    "How much WBTC was locked in Aave on 1 May 2025?",
    "Total USDC TVL in Aave?",
    "USDC Aave TVL",
    "How much of the WBTC has Aave got?",
    "WBTC locked in Compound?",
    "What is the WBTC TVL inside Lido?",
    "TVL in Aave for USDC"])
def test_one_token_of_a_protocol_gets_no_total(monkeypatch, question):
    body = nineteen.locked(monkeypatch, question)
    assert body["verdict"] == "not_covered" and body["tvl_usd"] is None and "$" not in body["answer"] and " part is not one" in body["answer"], body["answer"]


def test_the_token_is_named_as_it_is_listed(monkeypatch):
    assert "the WBTC part is not one" in nineteen.locked(monkeypatch, "How much WBTC does Compound hold?")["answer"]
    assert "the WBTC part is not one" in nineteen.locked(monkeypatch, "How much WBTC is locked?", protocol="Aave")["answer"]


@pytest.mark.parametrize("question", [
    "How much collateral does Aave hold?", "What is the TVL of WBTC?",
    "How much WBTC is locked?",
    "How much WBTC is there on Ethereum?",
    "How much is locked in Aave?",
    "How much value is locked in Aave and in Lido?",
    "Compare the TVL of Aave and Compound",
    "Is Aave bigger than Lido?",
    "Aave vs Lido TVL",
    "TVL of Lido (LDO) in USD?",
    "How much TVL does Aave have on Ethereum?",
    "How much total value locked (TVL) in USD does Aave currently hold on DefiLlama?",
    "Verify Morpho's current lending protocol TVL in USD via DefiLlama.",
    "How much money is in Lido?",
    "How much more TVL does Lido have than Aave?",
    "TVL of Aave, Lido and WBTC",
    "How does Aave compare to Lido on TVL?",
    "Pull the latest TVL for Rocket Pool and its top chains. Be precise with units."])
def test_protocols_side_by_side_and_plain_amounts_keep_their_value(monkeypatch, question):
    assert nineteen.locked(monkeypatch, question)["value"] > 0


# --- reserve-ratio: ounces against grams ---

OUNCE = 480 * Decimal("64.79891") / 1000   # 480 grains of 64.79891 mg: the troy ounce from its definition


@pytest.mark.parametrize("question, ounces, grams", [
    ("The vault holds 1,000 troy ounces of gold. 40,000 tokens are in circulation, each backed by 1 gram. Reserve ratio?", 1000, 40000),
    ("A vault holds 10 gold bars of 400 troy ounces each. 120,000 tokens are in circulation, each backed by one gram. Reserve ratio?", 4000, 120000)])
def test_ounces_against_tokens_of_a_gram(question, ounces, grams):
    body = said("reserve-ratio", question)
    assert body["value"] == pytest.approx(float(ounces * OUNCE / grams * 100), abs=0.006)


# --- time of long questions ---

@pytest.mark.parametrize("part", ["USDC ", "in Aave ", "USDC in ", "how much WBTC ", "WBTC Aave ", "(a ", "Aave has "])
def test_long_questions_about_tokens_are_read_quickly(part):
    within(1.5, lambda text: satukolam.token_in(text, ["Aave", "WBTC"], OPTIONS["tvl"]), "Aave " + filled(part))


@pytest.mark.parametrize("part", ["in Miami ", "Aa ", "in the city of ", "aa metro ", "in miami ", "consumer headline ", "in A.", "the state "])
def test_long_questions_about_places_are_read_quickly(part):
    within(1.5, lambda text: tempatdalam.place_in(text, OPTIONS["macro-print"]["us"]), filled(part))
    within(1.5, lambda text: tempatdalam.place_in(text, OPTIONS["macro-print"]["us"]), "in US " + filled(part.lower()))
