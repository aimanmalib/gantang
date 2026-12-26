"""The reply contract over HTTP, for every service that is built: the ones switched on and the reserves."""
import json
import logging
import time

import pytest
from fastapi.testclient import TestClient
from ujian_emas import cases as golden

from app import create_app
from teras import balasan, katalog
from teras.tetapan import intent_specs, limits, services
from ukur.rakaman import Replay

LIVE = sorted(katalog.live())
SERVED = katalog.live() | katalog.spare()
BUILT = sorted(SERVED)
SPEC_FIELDS = {"invoice-match": {"reconciled", "discrepancy", "explanation"}, "fx-midrate": {"rate", "converted_amount"}, "dns-records": {"has_record"},
               "po-check": {"po_number", "verified", "status", "amount", "vendor"}, "patch-check": {"conclusion", "passed", "commit", "pipeline"},
               "test-regression": {"regression_found", "verdict", "failing_tests", "summary"},
               "datacenter-pue": {"facility", "power_kw", "temperature_c", "pue", "observed_at"},
               "shipment-delay": {"risk_level", "delay_probability", "factors", "summary"},
               "wash-trading": {"subject", "verdict", "wash_volume_pct", "signals", "summary"}, "tls-cert": {"certificate_valid"},
               "company-register": {"legal_name", "registration_id", "active", "jurisdiction", "registered_address", "incorporated"}, "token-supply": {"total_supply"},
               "sanctions-screen": {"name", "matched", "matches", "lists", "match_score"},
               "weather": {"location", "when", "temp_max_c", "temp_min_c", "precipitation_probability_pct", "condition"},
               "validator-duty": {"effective_balance"}, "ip-location": {"ip", "country", "city", "latitude", "longitude", "isp"},
               "document-seal": {"document", "authentic", "verdict", "evidence"}, "chain-proof": {"address", "status", "chains", "consistent", "summary"},
               "product-code": {"product", "verdict", "authentic", "evidence"}, "defi-yield": {"supply_apy"}, "text-overlap": set(),
               "fare-rules": {"fare", "refundable", "change_fee", "rules"}, "bin-stock": {"sku", "warehouse", "quantity", "as_of"}, "vuln-triage": {"cvss_base_score"},
               "cve-score": {"cvss_score"}, "dependency-cve": {"verdict", "vulnerability_count", "issues", "summary"},
               "vendor-check": {"vendor", "vat_number", "valid", "registered_name", "registered_address"},
               "company-enrich": {"company", "domain", "employee_count", "industry", "headquarters"},
               "paper-search": {"answer", "paper_titles", "dois", "total_matches", "brief"}, "macro-print": {"rate_pct"},
               "gas-fee": {"chain", "gas_price_gwei", "transfer_fee_usd", "as_of"}, "reserve-ratio": {"attested_reserve", "asset", "block", "source"},
               "delivery-window": {"carrier", "transit_days_max", "transit_days_min", "route", "is_estimate"},
               "grid-price": {"lmp_usd_per_mwh", "node_or_zone", "market", "interval_start", "currency"}, "filing-watch": {"entity", "filing_count", "filings", "urls"},
               "depth-slippage": {"liquidity_usd"}, "mail-auth": {"lookup_ok"},
               "hashprice": {"hashprice_sats_per_ph_day", "block_height", "hashrate_eh_s", "hashprice_usd_per_ph_day"},
               "wallet-balance": {"address", "chain", "balance", "token_symbol", "as_of"},
               "payment-id": {"network", "issuing_bank", "issuing_country", "valid", "card_type"},
               "sla-math": {"service", "uptime_pct", "sla_target_pct", "compliant", "period"},
               "return-window": {"retailer", "return_window_days", "conditions", "verified", "sources"},
               "tvl": {"protocol_or_chain", "tvl_usd", "chain_tvl_usd", "as_of"},
               "travel-disruption": {"route_or_flight", "disrupted", "status", "delay_minutes", "reason"},
               "url-lists": {"url", "verdict", "detections", "summary", "safe"}, "threat-ip": {"malicious"}, "endpoint-health": set(),
               "tx-receipt": {"tx_hash", "status", "from", "to", "block_number", "value_eth"},
               "storm-alert": {"location", "risk_score", "risk_level", "peak_gust_kmh", "precipitation_mm", "window"},
               "port-congestion": {"port", "vessels_waiting", "wait_hours", "congestion_level", "as_of"},
               "onchain-metric": {"balance_gwei", "address", "block", "chain", "tx_count"}, "malware-hash": {"malicious"},
               "tx-risk": {"risk_level", "risk_score", "signals", "summary"}, "route-eta": {"duration"}, "contract-audit": set(),
               "vessel-position": {"vessel", "speed_knots", "latitude", "longitude", "course_deg", "observed_at"}}


@pytest.fixture(scope="module")
def http():
    return {name: TestClient(create_app(Replay(name), SERVED if name in katalog.spare() else None), raise_server_exceptions=False) for name in BUILT}


def test_healthz_names_the_running_commit(http, monkeypatch):
    monkeypatch.setenv("GANTANG_COMMIT", "0123456789ab")
    assert '"commit":"0123456789ab"' in http[LIVE[0]].get("/healthz").text  # the exact form deploy.sh looks for


def test_healthz_lists_the_live_services(http):
    body = http[LIVE[0]].get("/healthz").json()
    assert body["ok"] and body["live"] == LIVE and len(LIVE) + body["pending"] == sum(entry["hidup"] for entry in services())


@pytest.mark.parametrize("name", BUILT)
def test_a_question_alone_is_enough(http, name):
    case = next(c for c in golden(name) if "question" in c["params"] and "expected" in c)
    reply = http[name].get(f"/m/{name}", params=case["params"])
    body = reply.json()
    assert reply.status_code == 200 and balasan.problems(body) == []
    assert body["service"] == name and body["version"]


@pytest.mark.parametrize("name", [name for name in BUILT if SERVED[name].params()])  # one intent names no parameters
def test_parameters_alone_are_enough(http, name):
    case = next(c for c in golden(name) if "question" not in c["params"] and "expected" in c)
    reply = http[name].get(f"/m/{name}", params=case["params"])
    assert reply.status_code == 200 and balasan.problems(reply.json()) == [] and reply.json()["confidence"] > 0


@pytest.mark.parametrize("name", BUILT)
def test_missing_input_is_a_200_that_names_the_field(http, name):
    for params in ({}, {"question": ""}, {"question": "???"}, {"unknown": "x"}):
        reply = http[name].get(f"/m/{name}", params=params)
        body = reply.json()
        assert reply.status_code == 200 and balasan.problems(body) == []
        assert body["verdict"] == "insufficient_input" and body["missing"] and body["missing"][0] in body["answer"]


@pytest.mark.parametrize("name", BUILT)
def test_odd_input_never_breaks_the_reply(http, name):
    odd = ["\x00\ud7ff", "9" * 400, "$" * 50, "1/0 -- 2/2/2 %%%", "a." * 300, "::::", "(((" * 40, "x" * (limits()["max_question_chars"] + 1), "€1e999 USD EUR"]
    for text in odd:
        reply = http[name].get(f"/m/{name}", params={"question": text})
        assert reply.status_code == 200 and balasan.problems(reply.json()) == [], text[:20]
        assert reply.json().get("verdict") != "error", text[:20]


REPEATED = ["1 units ", "invoice 5 units at $5 ledger ,", "1" + " " * 50, "a.", "1,", "$5 in of for ", "a-", "how many euro per ", "received the ",
            "$5 total ", "1 has been ", "A-1 $5 and ", "invoice 1001 $5 ", "$5 for ", "We paid $5. ", ". ", '"', "a:", "we paid $5 more ", "the payment of $5 cleared, ",
            "8% tax added in the ledger ", "word ", "the credit left $5 and ", "Acme ", "the ledger was $5 now ",
            "the $5 credit applies ", "the $5 credit is applied on the invoice ", "on Friday we got the $5 credit issued on the invoice ",
            "contract A { ", "function f() public { ", "x.call{value: 1}(\"\"); ", "Port of ", "from A to ", "0x", "/* ", "A B ", "25 ships ", "wire $5 to a new "]


@pytest.mark.parametrize("name", BUILT)
def test_long_repetitive_questions_do_not_hold_the_server(http, name):
    """Processor time, not wall time, so a busy machine does not change the result."""
    size = limits()["max_question_chars"]
    for part in REPEATED:
        started = time.process_time()
        assert http[name].get(f"/m/{name}", params={"question": (part * size)[:size]}).status_code == 200
        assert time.process_time() - started < 1.5, part


@pytest.mark.parametrize("name", BUILT)
def test_parameters_and_fields_match_the_specification(http, name):
    described = {p["name"]: p for p in http[name].get("/openapi.json").json()["paths"][f"/m/{name}"]["get"]["parameters"]}
    service = SERVED[name]
    specs = [intent_specs()[intent] for intent in service.intents()]
    for spec in specs:
        for param in spec["param"]:
            assert described[param["name"]]["description"], param["name"]
    assert described["question"]["description"]
    assert {field["name"] for spec in specs for field in spec["medan"] or []} == SPEC_FIELDS[name]
    case = next(c for c in golden(name) if "expected" in c)
    assert set(http[name].get(f"/m/{name}", params=case["params"]).json()) >= SPEC_FIELDS[name]


def test_yaml_route_serves_versioned_files_only(http, tmp_path, monkeypatch):
    client = http[LIVE[0]]
    monkeypatch.setitem(limits(), "yaml_dir", str(tmp_path))
    (tmp_path / "fx-midrate-v1.yaml").write_bytes(b"name: x\r\n")
    (tmp_path / "secret.yaml").write_bytes(b"no")
    good = client.get("/yaml/fx-midrate-v1.yaml")
    assert good.status_code == 200 and good.content == b"name: x\r\n" and "immutable" in good.headers["cache-control"]
    for bad in ("secret.yaml", "..%2Fhad.yaml", "fx-midrate-v2.yaml", "fx-midrate-v1.yaml%0a"):
        assert client.get(f"/yaml/{bad}").status_code == 404, bad


def test_questions_are_not_logged(http, caplog):
    caplog.set_level(logging.DEBUG)
    http["invoice-match"].get("/m/invoice-match", params={"question": "Invoice zebra-442 is $10.00 and the ledger shows $11.00"})
    ours = [record.getMessage() for record in caplog.records if record.name.startswith(("gantang", "uvicorn"))]
    assert any("service=invoice-match" in line for line in ours) and "zebra" not in json.dumps(ours)
    assert logging.getLogger("uvicorn.access").disabled


def test_a_crash_becomes_a_reply_without_the_input(http, monkeypatch, caplog):
    async def broken(ask, client):
        raise KeyError(ask.question)
    monkeypatch.setattr(katalog.live()["invoice-match"].module, "answer", broken)
    reply = http["invoice-match"].get("/m/invoice-match", params={"question": "zebra"})
    assert reply.status_code == 200 and reply.json()["verdict"] == "error" and balasan.problems(reply.json()) == []
    assert "zebra" not in caplog.text and "KeyError" in caplog.text
