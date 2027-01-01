"""Causes of low scores on 1 January 2027: confirmations at a stated block, a pasted receipt, the issuer of a card, a British system price, a month of HICP, a DOI
with its journal, two copies of a contract. Names and figures are our own."""
import asyncio
import datetime as dt
import hashlib
import json
import re
from decimal import Decimal
from urllib.parse import parse_qs, urlsplit

import pytest

from servis import tx_receipt
from teras import daftarbin, hargagb, petikdoi, resitlembar, statistikas
from teras.klien import SourceDown
from teras.makalah import Paper
from teras.resit import Found, Move
from teras.tetapan import sources
from ujian.test_soalan_nod_7 import LIVE, Silent, run

HASH = "0x" + "4b" * 32
GIVER, TAKER = "0x" + "a1" * 20, "0x" + "b2" * 20


class Holds(Silent):
    """Answers the addresses that contain one of the given words; every other source is down."""

    def __init__(self, held):
        super().__init__()
        self.held, self.sent = held, []

    async def _http(self, method, url, headers, body):
        self.sent.append((method, url, headers, body))
        for words, reply in self.held.items():
            if words in url:
                return 200, reply if isinstance(reply, bytes) else json.dumps(reply).encode()
        raise SourceDown("not held")


def told(service, question, held=None, **params):
    return asyncio.run(run(LIVE[service], {"question": question, **params}, Holds(held or {})))


# --- tx-receipt ---

def transaction(monkeypatch, **more):
    found = Found("ethereum", "confirmed", GIVER, TAKER, Decimal(0), {}, block=21_000_000, confirmations=900, when=dt.datetime(2024, 10, 19, 4, 5, 6, tzinfo=dt.UTC),
                  fee=Decimal("0.00123"), gas=61_234, gas_limit=90_000, gas_price=20_087_000_000, burned=Decimal("0.0011"), nonce=7,
                  moves=[Move("USDT", Decimal("812.5"), GIVER, TAKER, GIVER)])

    async def held(*_):
        return Found(**(vars(found) | more)), [], []
    monkeypatch.setattr(tx_receipt, "search", held)


@pytest.mark.parametrize("words, count", [
    ("how many confirmations at block 21,000,099?", "100 confirmations at block 21,000,099"),
    ("Count its depth in confirmations with the chain head 21000099, both ends included.", "100 confirmations at block 21,000,099"),
    ("Say what the fee was, with the confirmations as of snapshot 21,500,000.", "500,001 confirmations at block 21,500,000"),
    ("Give the confirmations as of block 21000099, head minus block.", "99 confirmations at block 21,000,099"),
    ("Give the confirmations at block 20,999,000.", "no confirmations at block 20,999,000")])
def test_confirmations_are_counted_at_the_block_named(monkeypatch, words, count):
    transaction(monkeypatch)
    answer = told("tx-receipt", f"Ethereum transaction {HASH}: did it succeed? {words}", chain="Ethereum")["answer"]
    assert count in answer and "900 confirmations" not in answer, answer
    assert all(part in answer for part in ("status confirmed", "gas used 61,234", "fee 0.00123 ETH", "amount 0 ETH")), answer


def test_without_a_named_block_the_newest_one_counts(monkeypatch):
    transaction(monkeypatch)
    answer = told("tx-receipt", f"How many confirmations does {HASH} have on Ethereum? Add its cost in gas.")["answer"]
    assert "900 confirmations" in answer and "gas used 61,234" in answer and "fee 0.00123 ETH" in answer


def test_addresses_in_a_pasted_receipt_are_no_claim(monkeypatch):
    transaction(monkeypatch, status="reverted", moves=[])
    question = (f"Decode the record below for {HASH}: execution status, block height, sender, recipient, gas used and fee in ETH. Record: status_flag=0x0 | "
                f"gas_used_hex=0xef32 | sender_from={GIVER} | recipient_to={TAKER} | block_hex=0x1406f40")
    answer = told("tx-receipt", question, chain="Ethereum")["answer"]
    assert "status reverted" in answer and "gas used 61,234" in answer and answer.lower().count("0xa1a1") == 1, answer


@pytest.mark.parametrize("words", ["Verify it in block 21000000. Use exact ETH amounts and include its sender and gas used.",
                                   "Give the status, sender, ETH transfer amount and gas used."])
def test_a_right_block_or_a_coin_name_does_not_hide_the_figures_asked(monkeypatch, words):
    transaction(monkeypatch)
    answer = told("tx-receipt", f"Ethereum transaction {HASH}. {words}")["answer"]
    assert "gas used 61,234" in answer and "amount 0 ETH" in answer and resitlembar.sheet({"from": GIVER}, ["from"], "ETH")[7:12] in answer.lower(), answer


def test_a_wrong_block_is_still_refused(monkeypatch):
    transaction(monkeypatch)
    answer = told("tx-receipt", f"Was {HASH} on Ethereum mined in block 21,000,007? Give its sender and gas used.")["answer"]
    assert answer.startswith("No") and "not in block 21,000,007" in answer, answer


def test_zero_coins_are_no_claim_and_the_burned_fee_is_told(monkeypatch):
    transaction(monkeypatch)
    answer = told("tx-receipt", f"Whether {HASH} on Ethereum transferred 0 ETH, its sender, and the base fee burn?")["answer"]
    assert "amount 0 ETH" in answer and "base fee burned 0.0011 ETH" in answer and not answer.startswith("No"), answer


class Node(Silent):
    """One Ethereum node that holds one transaction: 1.5 ETH, 21,000 gas at 12 gwei, a base fee of 10 gwei, three blocks under the head."""
    RESULTS = {"eth_getTransactionByHash": {"from": GIVER, "to": TAKER, "value": hex(15 * 10**17), "blockNumber": "0x1406f40", "gasPrice": hex(12 * 10**9), "gas": hex(30_000),
                                            "nonce": "0x7"},
               "eth_getTransactionReceipt": {"status": "0x1", "gasUsed": hex(21_000), "effectiveGasPrice": hex(12 * 10**9), "logs": []},
               "eth_getBlockByNumber": {"timestamp": "0x67132e02", "baseFeePerGas": hex(10 * 10**9)}, "eth_blockNumber": "0x1406f42"}

    async def _http(self, method, url, headers, body):
        asked = json.loads(body)
        return 200, json.dumps({"jsonrpc": "2.0", "id": asked["id"], "result": self.RESULTS[asked["method"]]}).encode()


def test_coins_read_from_a_node_are_told_in_ether():
    answer = asyncio.run(run(LIVE["tx-receipt"], {"question": f"For {HASH} on Ethereum give the amount, sender, fee and the base fee burned."}, Node()))["answer"]
    assert "amount 1.5 ETH" in answer and "fee 0.000252 ETH" in answer and "base fee burned 0.00021 ETH" in answer, answer


def test_two_stated_heads_are_not_chosen_between():
    assert resitlembar.head_in("confirmations at block 500,000 or at block 600,000, snapshot 700000") is None


# --- payment-id ---

CSV = "BIN,Brand,Type,Category,Issuer,IssuerPhone,IssuerUrl,isoCode2,isoCode3,CountryName\n" + "".join(
    f'{number},VISA,{"DEBIT" if number % 2 else "CREDIT"},CLASSIC,"BANK {number}, LTD",,,NO,NOR,NORWAY\n' for number in range(400000, 404000, 3))


class Pieces(Silent):
    async def _http(self, method, url, headers, body):
        start, end = map(int, re.fullmatch(r"bytes=(\d+)-(\d+)", headers["Range"]).groups())
        return (206, CSV.encode()[start:end + 1]) if start < len(CSV) else (416, b"")


@pytest.mark.parametrize("number", [*range(400000, 404000, 21), 403999])
def test_the_row_of_a_bin_is_found_in_pieces(number):
    row, _ = asyncio.run(daftarbin.looked_up(Pieces(), str(number), 2_000_000, 4096, 8))
    assert row and (row.number, row.issuer) == (str(number), f"BANK {number}, LTD")


@pytest.mark.parametrize("number", ["400001", "403997", "100000", "999999"])
def test_a_bin_that_is_not_listed_gives_none(number):
    assert asyncio.run(daftarbin.looked_up(Pieces(), number, 2_000_000, 4096, 8))[0] is None


def test_the_issuer_is_named_with_its_list():
    body = asyncio.run(run(LIVE["payment-id"], {"question": "Which bank issued BIN 400002, and in which country?", "bin": "400002"}, Pieces()))
    assert "Cannot tell which bank" in body["answer"] and body["issuing_bank"] is None
    body = asyncio.run(run(LIVE["payment-id"], {"question": "Which bank issued BIN 400003, and in which country?", "bin": "400003"}, Pieces()))
    assert body["issuing_bank"] == "BANK 400003, LTD" and "in Norway" in body["answer"] and "community list" in body["answer"] and "Cannot tell" not in body["answer"]


def test_a_list_in_the_question_comes_first():
    rows = json.dumps([{"bin": "411773", "Scheme": "VISA", "Type": "DEBIT", "Issuer": "FJORD BANK", "Country": {"A2": "NO", "Name": "Norway"}},
                       {"bin": "522222", "Type": "CREDIT", "Scheme": "MASTERCARD", "Issuer": "LAKE BANK", "Country": {"A2": "FI", "Name": "Finland"}}])
    body = told("payment-id", f"Who is the issuing bank of 522222, in what country, debit or credit? {rows}", bin="522222")
    assert "LAKE BANK in Finland" in body["answer"] and "FJORD" not in body["answer"] and "the list in the question" in body["answer"]


def test_without_the_list_nothing_is_named():
    body = told("payment-id", "Which bank issued BIN 400003?", bin="400003")
    assert body["issuing_bank"] is None and "Cannot tell which bank" in body["answer"]


# --- grid-price ---

PRICE = {"system-prices/2026-05-12/20": {"data": [{"systemSellPrice": 81.5, "systemBuyPrice": 81.5, "netImbalanceVolume": 12.0}]}}


@pytest.mark.parametrize("question, params", [
    ("GB, 12 May 2026, settlement period 20: which system price did Elexon publish?", {"node_or_zone": "GB", "interval_start": "2026-05-12"}),
    ("GB imbalance price on 12 May 2026 at 09:30?", {}),
    ("Elexon system price, 12 May 2026, 08:30 UTC", {})])
def test_the_british_system_price(question, params):
    body = told("grid-price", question, PRICE, **params)
    assert (body["value"], body["unit"]) == (81.5, "GBP/MWh") and "settlement period 20" in body["answer"] and "09:30 to 10:00 London time" in body["answer"]


def test_a_settlement_period_on_the_day_the_clock_changes():
    assert hargagb.asked("GB", "", "GB system price on 29 March 2026 at 03:00?", dt.date(2026, 12, 30))[1] == 5


@pytest.mark.parametrize("zone", ["ERCOT north", "PJM Western Hub", "MISO Central", "ISO-NE north"])
def test_a_market_not_read_gets_no_price_of_another(zone):
    body = told("grid-price", f"What was the {zone} day-ahead price on 2026-02-03 at 08:00?", node_or_zone=zone, interval_start="2026-02-03T08:00:00")
    assert body["verdict"] == "insufficient_input" and "value" not in body and "NYISO zone" not in body["answer"]


# --- macro-print ---

COUNTRIES = [{"page": 1}, [{"id": "EMU", "iso2Code": "XC", "name": "Euro area"},
                            {"id": "AUT", "iso2Code": "AT", "name": "Austria"}, {"id": "JPN", "iso2Code": "JP", "name": "Japan"}]]
YEARLY = [{"lastupdated": "2026-12-16"}, [{"indicator": {"id": "FP.CPI.TOTL.ZG", "value": "Inflation, consumer prices (annual %)"}, "date": "2025", "value": 2.91}]]
MONTHLY = {"indicator/": YEARLY, "v2/country": COUNTRIES, "prc_hicp_minr": {"value": {"0": 3.4}}}


@pytest.mark.parametrize("question, country, rate", [
    ("HICP inflation of the euro area, October 2025", "Euro area", 3.4),
    ("What was inflation in Austria in 2025-10?", "Austria", 3.4),
    ("What was inflation in Austria in 2025?", "Austria", 2.91),
    ("What was inflation in Japan in October 2025?", "Japan", 2.91)])
def test_a_month_of_inflation_comes_from_eurostat(question, country, rate):
    body = told("macro-print", question, MONTHLY, country=country, indicator="inflation rate")
    assert body["rate_pct"] == rate and ("Eurostat" in body["answer"]) == (rate == 3.4)


@pytest.mark.parametrize("month, time", [("March", "2025-03"), ("October", "2025-10")])
def test_eurostat_is_asked_for_the_annual_rate_of_all_items(month, time):
    client = Holds(MONTHLY)
    params = {"question": f"What was inflation in Austria in {month} 2025?", "country": "Austria", "indicator": "inflation rate"}
    asyncio.run(run(LIVE["macro-print"], params, client))
    asked = [parse_qs(urlsplit(url).query) for _, url, *_ in client.sent if "prc_hicp_minr" in url]
    assert len(asked) == 1 and asked[0].items() >= {"geo": ["AT"], "coicop18": ["TOTAL"], "unit": ["RCH_A"], "time": [time]}.items(), asked


def test_when_eurostat_is_silent_the_year_is_named_as_the_year():
    held = {key: value for key, value in MONTHLY.items() if "hicp" not in key}
    body = told("macro-print", "What was inflation in Austria in October 2025?", held, country="Austria", indicator="inflation rate")
    assert "This is the yearly figure" in body["answer"]


def test_core_inflation_does_not_get_the_rate_of_all_items():
    body = told("macro-print", "What was core inflation in Austria in October 2025?", MONTHLY, country="Austria", indicator="core inflation rate")
    assert body["rate_pct"] is None and "3.4" not in body["answer"]


def test_another_monthly_figure_does_not_get_the_inflation_rate():
    jobs = [{"lastupdated": "2026-12-16"}, [{"indicator": {"id": "SL.UEM.TOTL.ZS", "value": "Unemployment"}, "date": "2025", "value": 5.5}]]
    body = told("macro-print", "What was unemployment in Austria in October 2025?", MONTHLY | {"indicator/": jobs}, country="Austria", indicator="unemployment rate")
    assert body["rate_pct"] == 5.5 and "HICP" not in body["answer"]


def test_the_key_of_the_bureau_goes_in_the_body_only(tmp_path, monkeypatch):
    path = tmp_path / "bls-key"
    monkeypatch.setitem(sources()["bls"], "key_file", str(path))
    rows = [{"year": "2026", "period": "M10", "value": "4.4"}]
    held = {"api.bls.gov": {"status": "REQUEST_SUCCEEDED", "Results": {"series": [{"data": rows}]}}}
    entry = {"id": "LNS14000000"}
    client = Holds(held)
    asyncio.run(statistikas.rows_of(client, entry, (2026, 10), dt.date(2026, 12, 30)))
    assert "/v1/" in client.sent[0][1] and client.sent[0][0] == "GET"
    path.write_text("k-e-y-1\n")
    client = Holds(held)
    found, reading = asyncio.run(statistikas.rows_of(client, entry, (2026, 10), dt.date(2026, 12, 30)))
    assert found == {(2026, 10): "4.4"} and "/v2/" in client.sent[0][1]
    assert b"k-e-y-1" in client.sent[0][3] and "k-e-y-1" not in json.dumps(reading.evidence()) + client.sent[0][1]


def test_a_source_is_not_asked_more_often_than_it_allows():
    client = Holds({"api.bls.gov": {"status": "REQUEST_SUCCEEDED"}})

    async def often():
        for _ in range(sources()["bls"]["per_day"]):
            await client.fetch("bls", fresh=True)
        with pytest.raises(SourceDown):
            await client.fetch("bls", fresh=True)
    asyncio.run(often())
    assert len(client.sent) == sources()["bls"]["per_day"]


# --- document-seal ---

PAPER = Paper("Tides of a small lake", "10.1126/x.1", "2019", "Science", "Berg", authors=[("Berg", "A.")])


def test_a_doi_with_its_journal_is_likely_authentic():
    doi = "10.1126/x.1"
    assert petikdoi.told(doi, None, "", PAPER, f"Is DOI {doi} (published Science paper) authentic?")[0] is True
    assert petikdoi.told(doi, None, "", PAPER, f"Is DOI {doi} (published Nature paper) authentic?")[0] is None
    assert petikdoi.told(doi, None, "", PAPER, f"Is DOI {doi}, a paper in materials science, authentic?")[0] is None


SIGNED = "LEASE L-77\nTenant: Oslo Kilns\nDeposit: EUR 900\nNotice: 30 days"


@pytest.mark.parametrize("joined", [False, True])
def test_the_change_between_two_copies_is_named(joined):
    sent, digest = SIGNED.replace("30", "90"), hashlib.sha256(SIGNED.encode()).hexdigest()
    question = f"They send this copy: <<< {sent} >>> SHA-256 at signing: {digest} The stored copy reads: <<< {SIGNED} >>> Was nothing changed?"
    body = told("document-seal", question.replace("\n", " ") if joined else question, document="LEASE L-77")
    assert body["authentic"] is False and "“30” became “90” after “900 Notice:”" in body["answer"], body["answer"]


def test_a_second_copy_without_the_hash_is_not_called_the_original():
    digest = hashlib.sha256(b"something else").hexdigest()
    body = told("document-seal", f"Copy: <<< {SIGNED} >>> SHA-256: {digest} Stored: <<< {SIGNED}! >>> Was it changed?", document="LEASE")
    assert body["authentic"] is False and "other copy" not in body["answer"]
