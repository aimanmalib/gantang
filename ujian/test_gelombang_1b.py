"""wash-trading, tls-cert, company-register and token-supply: the rules behind them, without the network."""
import asyncio
import base64
import json
import ssl
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app import run
from skrip import ch_sqlite
from teras import evm, katalog, pertukaran, pindahan, sijil, syarikat
from teras.klien import Client, SourceDown
from teras.tetapan import limits, services
from ukur.rakaman import Replay


def ask(name, params, client=None):
    return asyncio.run(run(katalog.live()[name], params, client or Replay(name)))


# --- reading trades ----------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("text", "edge"), [
    ("A sold 500 XYZ to B.", ("A", "B", Decimal(500))),
    ("Wallet X bought 2,000 from wallet Y.", ("Y", "X", Decimal(2000))),
    ("W1 -> W2: 1000", ("W1", "W2", Decimal(1000))),
    ("1.5k from M to N", ("M", "N", Decimal(1500))),
    ("0xAB12cd34 sends 7 tokens to 0x99887766", ("0xab12cd34", "0x99887766", Decimal(7))),
])
def test_each_trade_form_is_read(text, edge):
    assert pindahan.parse(text) == ([edge], [])


def test_amount_before_from_is_not_taken_by_the_arrow_form():
    """Regression: '1.5k from M to N, 1.5k from N to O' was read as 'M to N: 1.5' (the second path caught it)."""
    edges, _ = pindahan.parse("Transfers: 1.5k from M to N, 1.5k from N to O, 1,500 from O to M.")
    assert edges == [("M", "N", Decimal(1500)), ("N", "O", Decimal(1500)), ("O", "M", Decimal(1500))]


def test_a_sentence_with_a_figure_and_no_trade_form_is_named_not_guessed():
    edges, unread = pindahan.parse("A sold 5 to B. The desk moved about 40 lots overnight. C sold 5 to D.")
    assert len(edges) == 2 and unread == ["The desk moved about 40 lots overnight."]
    body = ask("wash-trading", {"question": "A sold 5 to B. The desk moved about 40 lots overnight. C sold 5 to D."})
    assert body["confidence_rule"] == "partial" and "40 lots" in body["answer"]


@pytest.mark.parametrize(("written", "amount"), [("1.2 million", 1_200_000), ("3m", 3_000_000), ("40k", 40_000), ("5 thousand", 5_000), ("7", 7)])
def test_amounts_in_words_are_scaled(written, amount):
    assert pindahan.parse(f"A sold {written} to B.") == ([("A", "B", Decimal(amount))], [])


NOT_PARTIES = next(e for e in services() if e["name"] == "wash-trading")["options"]["not_parties"]


@pytest.mark.parametrize(("text", "edges"), [
    ("Dealer One sold 5 to Dealer Two.", [("Dealer One", "Dealer Two", Decimal(5))]),
    ("Bank of America sold 5 to Wallet X.", [("Bank of America", "X", Decimal(5))]),
    ("In January A sold 5 to B.", [("A", "B", Decimal(5))]),
    ("Big Red Dog Capital Partners sold 5 to X.", []),  # longer than a name may be: named back, not cut to its last words
    ("X sold 5 to Alice O'Neil.", []),
    ("X sold 5 to Bank of the West.", []),
])
def test_a_party_is_read_whole_or_not_at_all(text, edges):
    assert pindahan.parse(text, NOT_PARTIES) == (edges, [] if edges else [text])


def test_two_spellings_of_what_may_be_one_party_are_named():
    for text in ("ACME Capital sold 5 to B. B sold 5 to Acme Capital.", "Acme Capital sold 5 to B. B sold 5 to Acme."):
        body = ask("wash-trading", {"question": text})
        assert body["confidence_rule"] == "partial" and "Counted as different parties" in body["answer"]


def test_circular_volume_follows_the_fixed_order():
    found = pindahan.analyse([("A", "A", Decimal(10)), ("A", "B", Decimal(100)), ("B", "A", Decimal(60)), ("B", "C", Decimal(40)), ("C", "A", Decimal(40))])
    # self 10, round trip A<->B 2 x 60, then the cycle A -> B -> C -> A at its smallest remaining leg 40: 3 x 40
    assert found["parts"]["self"] == 10 and found["parts"]["round_trip"] == 120 and found["parts"]["cycle"] == 120
    assert found["share"] == Decimal(250) * 100 / Decimal(250)


def test_uncounted_parties_are_reported_but_not_counted():
    found = pindahan.analyse([("bot", "pool", Decimal(10)), ("pool", "bot", Decimal(10)), ("me", "pool", Decimal(5)), ("pool", "me", Decimal(5))],
                             counted=lambda n: n != "bot", max_cycle=2)
    assert found["parts"]["round_trip"] == 10 and found["parts"]["uncounted"] == 20 and found["share"] == Decimal(10) * 100 / 30


def test_many_parties_skip_three_party_cycles_and_stay_fast():
    text = " ".join(f"P{i} sold 1 to P{i + 1}." for i in range(300))
    body = ask("wash-trading", {"question": text})
    assert body["verdict"] == "organic" and body["wash_volume_pct"] == 0


# --- tokens ------------------------------------------------------------------------------------------------------------------------------

def test_a_chain_that_is_not_read_is_named_and_no_other_chain_answers():
    for name, text in (("token-supply", "What is the total supply of USDC on Solana?"), ("wash-trading", "Is PEPE on BNB Chain wash traded?")):
        body = ask(name, {"question": text})
        assert body["verdict"] == "insufficient_input" and ("Solana" in body["answer"] or "BNB Chain" in body["answer"])
    assert evm.target("USDC supply on Friday").symbol == "USDC" and evm.target("PEPE on Uniswap").symbol == "PEPE"


def test_symbols_are_read_only_from_the_list_of_the_named_chain():
    assert evm.target("USDC on Base").address == evm.settings()["tokens"]["base"]["USDC"]
    assert evm.target("ARB").address is None and evm.target("ARB").symbol == "ARB"  # ARB is listed on Arbitrum only; Ethereum is read by default
    assert evm.target("what is the total supply?").symbol is None


def test_a_reverted_call_is_an_empty_result_and_a_refused_one_is_a_source_down():
    class Chain(Client):
        def __init__(self, reply):
            super().__init__()
            self.reply = reply

        async def _http(self, method, url, headers, body):
            return 200, json.dumps(self.reply).encode()

    reverted = {"jsonrpc": "2.0", "id": 1, "error": {"code": 3, "message": "execution reverted"}}
    assert asyncio.run(Chain(reverted).rpc("ethereum", "eth_call", [{}, "latest"]))[0] is None
    limited = {"jsonrpc": "2.0", "id": 1, "error": {"code": -32005, "message": "rate limit"}}
    with pytest.raises(SourceDown):
        asyncio.run(Chain(limited).rpc("ethereum", "eth_call", [{}, "latest"]))


def test_failed_contract_check_gives_no_verdict(monkeypatch):
    async def broken(*_):
        return None
    monkeypatch.setattr(pertukaran, "contracts", broken)
    body = ask("wash-trading", {"subject": "0x88e6A0c2dDD26FEEb64F039a2c41296FcB3f5640"})
    assert body["verdict"] == "inconclusive" and body["confidence_rule"] == "partial" and "check for contracts failed" in body["answer"]


# --- TLS ---------------------------------------------------------------------------------------------------------------------------------

def test_certificate_fields_are_read_from_the_recorded_bytes():
    der = base64.b64decode(Replay("tls-cert").data["tls"]["expired.badssl.com 443"]["der"])  # skrip/rakam.py keeps only readings with the certificate
    cert = sijil.read(der)
    assert cert["not_after"].year == 2015 and "badssl.com" in cert["names"] and cert["subject"] == "*.badssl.com"
    assert sijil.read(b"\x30\x03\x02\x01") == {}


def test_a_reset_handshake_is_tried_again(monkeypatch):
    client, calls = Client(), []

    def flaky(addresses, port, seconds):
        calls.append(1)
        if len(calls) < 3:
            raise ConnectionResetError(104, "reset")
        error = ssl.SSLCertVerificationError("certificate verify failed")
        error.verify_code, error.verify_message = 10, "certificate has expired"
        raise error

    monkeypatch.setattr(Client, "_connect", staticmethod(flaky))
    monkeypatch.setattr("time.sleep", lambda _: None)
    outcome = client._handshake_now(["93.184.215.14"], "x.example", 443)
    assert len(calls) >= 3 and outcome["verified"] is False


def test_resets_on_every_try_are_no_answer(monkeypatch):
    def always(addresses, port, seconds):
        raise ConnectionResetError(104, "reset")
    monkeypatch.setattr(Client, "_connect", staticmethod(always))
    monkeypatch.setattr("time.sleep", lambda _: None)
    with pytest.raises(SourceDown):
        Client()._handshake_now(["93.184.215.14"], "x.example", 443)


# --- companies ---------------------------------------------------------------------------------------------------------------------------

def test_lei_check_digits_and_names():
    assert syarikat.lei_ok("HWUPKR0MPOU8FGXBT394") and not syarikat.lei_ok("HWUPKR0MPOU8FGXBT395")
    assert syarikat.key("Apple, Inc.") == syarikat.key("APPLE INC") == "apple"
    assert syarikat.key("Marks & Spencer Group p.l.c.") == syarikat.key("Marks and Spencer Group PLC")
    assert syarikat.key("Nestlé S.A.") == syarikat.key("NESTLE SA") == "nestle"
    assert syarikat.key("Toyota Motor Kabushiki Kaisha") == syarikat.key("Toyota Motor Corporation") == "toyota motor"


def test_short_country_codes_count_only_in_capitals():
    assert syarikat.place("can you tell us if it is active")[0] is None
    assert syarikat.place("registered in the US")[0] == "US"
    assert syarikat.place("a Delaware corporation")[1] == "US-DE"
    assert syarikat.place("England and Wales")[0] == "GB"


def test_a_handshake_left_hanging_is_tried_again_and_a_dead_host_ends_in_time(monkeypatch):
    """Regression: one connection that badssl.com left hanging for 8 s gave no answer at all."""
    clock, waits = [0.0], []

    def hang(addresses, port, seconds):
        waits.append(seconds)
        clock[0] += seconds
        raise TimeoutError

    monkeypatch.setattr("teras.klien.time", SimpleNamespace(monotonic=lambda: clock[0], sleep=lambda s: clock.__setitem__(0, clock[0] + s)))
    monkeypatch.setattr(Client, "_connect", staticmethod(hang))
    with pytest.raises(SourceDown):
        Client()._handshake_now(["93.184.215.14"], "x.example", 443)
    guard = limits()["guard"]
    assert len(waits) > 2 and max(waits) <= guard["tls_try_s"] and sum(waits) <= guard["tls_total_s"] < limits()["request_timeout_s"]


def test_a_known_verdict_does_not_wait_long_for_the_details(monkeypatch):
    clock, waits = [0.0], []

    def connect(addresses, port, seconds):
        waits.append(seconds)
        if len(waits) == 1:
            error = ssl.SSLCertVerificationError("certificate verify failed")
            error.verify_code, error.verify_message = 18, "self-signed certificate"
            raise error
        clock[0] += seconds
        raise TimeoutError

    monkeypatch.setattr("teras.klien.time", SimpleNamespace(monotonic=lambda: clock[0], sleep=lambda s: None))
    monkeypatch.setattr(Client, "_connect", staticmethod(connect))
    outcome = Client()._handshake_now(["93.184.215.14"], "x.example", 443)
    assert (outcome["verified"], outcome["code"], outcome["der"]) == (False, 18, "")
    assert clock[0] <= limits()["guard"]["tls_details_s"]


def test_a_late_connection_is_told_from_a_refused_one(monkeypatch):
    def connect(address, timeout):
        raise {"192.0.2.1": TimeoutError(), "192.0.2.2": ConnectionRefusedError()}[address[0]]

    monkeypatch.setattr("socket.create_connection", connect)
    with pytest.raises(TimeoutError):
        Client._connect(["192.0.2.1", "192.0.2.2"], 443, 1)
    with pytest.raises(OSError, match="no address accepted"):
        Client._connect(["192.0.2.2"], 443, 1)


CSV = ("CompanyName, CompanyNumber,RegAddress.CareOf,RegAddress.POBox,RegAddress.AddressLine1, RegAddress.AddressLine2,RegAddress.PostTown,RegAddress.County,"
       "RegAddress.Country,RegAddress.PostCode,CompanyCategory,CompanyStatus,CountryOfOrigin,DissolutionDate,IncorporationDate\n"
       "BP P.L.C.,00102498,,,1 St James's Square,,London,,United Kingdom,SW1Y 4PD,Public Limited Company,Liquidation,United Kingdom,,14/04/1909\n"
       "\"Cities Worldwide Limited\",05457830,,,1 Road,,Leeds,,United Kingdom,LS1 1AA,Private Limited Company,Active,United Kingdom,,20/05/2005\n")


def test_companies_house_summary_is_built_and_read_only(tmp_path, monkeypatch):
    source = tmp_path / "BasicCompanyDataAsOneFile-2026-12-24.csv"
    source.write_text(CSV, encoding="utf-8")
    target = tmp_path / "ch.sqlite"
    assert ch_sqlite.build(source, target) == 2
    monkeypatch.setenv(syarikat.settings()["companies_house_db_env"], str(target))
    row = syarikat.companies_house(number="102498")[0]
    assert row["name"] == "BP P.L.C." and row["incorporated"] == "1909-04-14" and row["snapshot"] == "2026-12-24"
    assert syarikat.companies_house(name="cities worldwide ltd")[0]["number"] == "05457830"
    many = tmp_path / "BasicCompanyDataAsOneFile-2026-12-25.csv"
    head, line = CSV.splitlines()[0], "{},{},,,1 Road,,Leeds,,,LS1 1AA,Private Limited Company,{},United Kingdom,,20/05/2005"
    many.write_text("\n".join([head, line.format("ZED HOLDINGS LIMITED", "00000001", "Liquidation"), line.format("ZED LTD.", "00000002", "Active"),
                               line.format("ZED PLC", "00000003", "Active")]) + "\n", encoding="utf-8")
    ch_sqlite.build(many, target)
    assert [row["number"] for row in syarikat.companies_house(name="Zed Limited")] == ["00000002"]  # "Zed Holdings Limited" is another company
    assert len(syarikat.companies_house(name="Zed")) == 3
    wrong = tmp_path / "missing.sqlite"
    monkeypatch.setenv(syarikat.settings()["companies_house_db_env"], str(wrong))
    assert syarikat.companies_house(number="1") is None and not wrong.exists()


def test_companies_house_decides_when_it_disagrees_with_gleif(tmp_path, monkeypatch):
    source = tmp_path / "BasicCompanyData-2026-12-24.csv"
    source.write_text(CSV, encoding="utf-8")
    ch_sqlite.build(source, tmp_path / "ch.sqlite")
    monkeypatch.setenv(syarikat.settings()["companies_house_db_env"], str(tmp_path / "ch.sqlite"))
    body = ask("company-register", {"company": "BP p.l.c.", "jurisdiction": "United Kingdom"})
    assert body["active"] is False and body["confidence_rule"] == "differs" and "Liquidation" in body["answer"]
    agreed = ask("company-register", {"company": "Cities Worldwide Limited", "jurisdiction": "UK"})
    assert agreed["confidence_rule"] == "differs" and agreed["active"] is True  # GLEIF says inactive (retired LEI); the register says Active


def register(records):
    """A client that answers a GLEIF search with the records whose legal name holds every word of the search, as the live index does for a phrase."""
    class Reading:
        def __init__(self, rows):
            self.rows = rows

        def json(self):
            return {"data": self.rows}

        def evidence(self, **_):
            return {"source": "test", "url": "https://example.invalid/", "retrieved_at": "2026-12-25T00:00:00Z"}

    class Client:
        async def fetch(self, _, params):
            return Reading([r for r in records if params.get("filter[entity.names]", "").lower() in r["attributes"]["entity"]["legalName"]["name"].lower()])

    return Client()


def record(name, number, country, status="ACTIVE"):
    return {"id": "LEI" + number, "attributes": {"registration": {"status": "ISSUED"}, "entity": {
        "legalName": {"name": name}, "registeredAs": number, "status": status, "jurisdiction": country, "legalAddress": {"country": country}}}}


def test_a_legal_suffix_written_the_other_way_is_searched_too():
    client = register([record("Siemens Aktiengesellschaft", "HRB 6684", "DE"), record("Siemens Energy AG", "HRB 1", "DE")])
    body = ask("company-register", {"company": "Siemens AG", "jurisdiction": "Germany"}, client)
    assert body["active"] is True and body["registration_id"] == "HRB 6684"


def test_companies_house_names_what_it_does_not_hold_and_what_it_cannot_tell_apart(tmp_path, monkeypatch):
    source = tmp_path / "BasicCompanyData-2026-12-24.csv"
    line = "{},{},,,1 Road,,Leeds,,,LS1 1AA,Private Limited Company,Active,United Kingdom,,20/05/2005"
    source.write_text("\n".join([CSV.splitlines()[0], line.format("ZED LIMITED", "00000001"), line.format("ZED PLC", "00000002")]) + "\n", encoding="utf-8")
    ch_sqlite.build(source, tmp_path / "ch.sqlite")
    monkeypatch.setenv(syarikat.settings()["companies_house_db_env"], str(tmp_path / "ch.sqlite"))
    held = ask("company-register", {"company": "Zed", "jurisdiction": "UK"}, register([]))
    assert held["confidence_rule"] == "partial" and "00000002" in held["answer"]
    exact = ask("company-register", {"company": "Zed Ltd", "jurisdiction": "UK"}, register([]))
    assert exact["registration_id"] == "00000001" and exact["confidence_rule"] == "single"
    gone = ask("company-register", {"company": "Old Mill Ltd", "jurisdiction": "UK"}, register([record("OLD MILL LTD", "00000009", "GB")]))
    assert gone["confidence_rule"] == "partial" and "not in the Companies House snapshot" in gone["answer"]
    other = ask("company-register", {"company": "Zed Ltd", "jurisdiction": "UK"}, register([record("ZED LTD", "730427", "GB")]))
    assert other["registration_id"] == "00000001" and "730427, which is not a Companies House number" in other["answer"]  # as for Monzo Bank, whose LEI has the FCA's number
    reused = ask("company-register", {"company": "Zed Ltd", "jurisdiction": "UK"}, register([record("ZED LTD", "00000009", "GB", "INACTIVE")]))
    assert reused["registration_id"] == "00000009" and reused["active"] is False  # an earlier company of the same name is not mixed with the new one
    none = ask("company-register", {"company": "Nowhere Ltd", "jurisdiction": "UK"}, register([]))
    assert none["verdict"] == "not_found" and "Companies House snapshot of live UK companies has no match" in none["answer"]


def test_a_swap_log_alone_never_says_more_than_likely(monkeypatch):
    """One wallet buying and selling back 90 % of a pool's volume may be an arbitrage bot: on chain the verdict stops at likely, at half confidence."""
    pool, wallet, other = "0x" + "11" * 20, "0x" + "22" * 20, "0x" + "33" * 20

    async def head(*_):
        return 100, None

    async def kind(*_):
        return 3, ("0x" + "44" * 20, "0x" + "55" * 20)

    class Reading:
        def evidence(self, **_):
            return {"source": "test", "url": "https://example.invalid/", "retrieved_at": "2026-12-25T00:00:00Z"}

    async def swaps(*_):
        edges = [(wallet, pool, Decimal(45)), (pool, wallet, Decimal(45))] * 20 + [(other, pool, Decimal(10))]
        return edges, [1] * len(edges), Reading()

    async def contracts(*_):
        return set()

    for target, name, value in ((evm, "head", head), (pertukaran, "kind", kind), (pertukaran, "swaps", swaps), (pertukaran, "contracts", contracts)):
        monkeypatch.setattr(target, name, value)
    body = ask("wash-trading", {"subject": pool})
    assert body["wash_volume_pct"] == pytest.approx(1800 / 1810 * 100, abs=1e-5)
    assert body["verdict"] == "likely_wash_trading" and body["confidence_rule"] == "partial" and "not a finding" in body["answer"]


def test_a_chain_without_a_block_window_is_not_read():
    body = ask("wash-trading", {"subject": "ARB on Arbitrum"}, Replay())
    assert body["verdict"] == "inconclusive" and body["confidence"] == 0 and "wash_volume_pct" not in body
