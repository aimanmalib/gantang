"""The reserves: switched off they answer nobody; and the branches of each one on small readings typed in here. No network."""
import asyncio
import copy
import datetime as dt
import json

import pytest
from fastapi.testclient import TestClient
from test_jawapan_3c import CLEAN, NOW, STAMP
from test_jawapan_3c import Typed as Lists

from app import create_app, run
from teras import kapal, katalog, solidity, tetapan
from teras.klien import Reading, SourceDown
from teras.silang import checksum
from teras.tetapan import sources

SPARE = katalog.spare()
BUILT = katalog.live() | SPARE
TAKEN = {"malware-hash", "route-eta", "storm-alert", "onchain-metric", "tx-risk", "contract-audit", "vessel-position",
         "port-congestion"}   # three replace a refused service, the rest are extra


class Typed(Lists):
    """Sources typed into the test: {source: value or function of (params, path, payload)}. A source that is missing is down."""

    async def fetch(self, source, params=None, path="", payload=None, **more):
        self.asked.append(source)
        body = self.held.get(source)
        if callable(body):
            body = body(params, path, payload)
        if body is None:
            raise SourceDown(f"{sources()[source]['label']} did not answer")
        return Reading(source, sources()[source]["label"], sources()[source]["url"], (body if isinstance(body, str) else json.dumps(body)).encode(), STAMP)


def ask(name, params, held):
    params = {"question": params} if isinstance(params, str) else params
    client = held if isinstance(held, Typed) else Typed(held)
    return asyncio.run(run(BUILT[name], params, client))


# --- the switch ---

def test_eight_reserves_are_built_and_only_those_taken_are_served():
    held = tetapan._catalogue()["rizab"]
    assert len(held) == 8 and {entry["name"] for entry in held} == set(SPARE) | TAKEN and TAKEN <= set(katalog.live())
    assert not set(SPARE) & set(katalog.live()) and not set(SPARE) & {entry["name"] for entry in tetapan.services()}
    server = TestClient(create_app(Typed()))
    assert not set(SPARE) & set(server.get("/healthz").json()["live"])
    for name in SPARE:
        assert server.get(f"/m/{name}", params={"question": "x"}).status_code == 404


def test_a_reserve_that_is_switched_off_leaves_the_catalogue(monkeypatch):
    held = copy.deepcopy(tetapan._catalogue())
    next(entry for entry in held["rizab"] if entry["name"] == "port-congestion")["hidup"] = False
    monkeypatch.setattr(tetapan, "_catalogue", lambda: held)
    assert [entry["name"] for entry in tetapan.reserves.__wrapped__()] == ["port-congestion"]
    assert "port-congestion" not in {entry["name"] for entry in tetapan.services.__wrapped__()}


def test_a_reserve_that_is_switched_on_joins_the_catalogue(monkeypatch):
    held = copy.deepcopy(tetapan._catalogue())
    next(entry for entry in held["rizab"] if entry["name"] == "port-congestion")["hidup"] = True
    monkeypatch.setattr(tetapan, "_catalogue", lambda: held)
    assert [entry["name"] for entry in tetapan.services.__wrapped__()][48:] == ["coin-price", "air-temp", "us-share", "storm-alert",
                                                                                 "port-congestion", "onchain-metric", "malware-hash", "tx-risk", "route-eta",
                                                                                 "contract-audit", "vessel-position"]
    assert "port-congestion" not in {entry["name"] for entry in tetapan.reserves.__wrapped__()} and len(tetapan.reserves.__wrapped__()) == 0


def test_no_reserve_shares_an_intent_or_an_address_with_a_service():
    ours = {intent for service in katalog.live().values() for intent in service.intents()}
    slugs = {entry["slug"] for entry in tetapan.services()}
    for name, service in SPARE.items():
        assert not ours & set(service.intents()), name
        assert service.entry["slug"] not in slugs and service.entry["register"] in tetapan.intent_specs()


# --- storm-alert ---

PLACE = {"results": [{"name": "Miami", "latitude": 25.77, "longitude": -80.19, "country_code": "US", "country": "United States", "timezone": "UTC", "population": 400000,
                      "feature_code": "PPL"}]}


def hours(gust, wet=0.0, code=1, days=5):
    start = NOW.replace(hour=0)
    times = [(start + dt.timedelta(hours=at)).strftime("%Y-%m-%dT%H:%M") for at in range(24 * days)]
    return {"utc_offset_seconds": 0, "hourly": {"time": times, "wind_gusts_10m": [gust] * len(times), "precipitation": [wet] * len(times),
                                                 "weather_code": [code] * len(times)}}


def alert(event, severity, begins="2026-12-26T10:00:00+00:00", ends="2026-12-27T10:00:00+00:00"):
    return {"features": [{"properties": {"event": event, "severity": severity, "onset": begins, "ends": ends, "effective": begins, "expires": ends}}]}


@pytest.mark.parametrize(("gust", "wet", "code", "notice", "score", "level", "why"), [
    (39, 0, 1, None, 0.1, "LOW", "wind gusts"), (62, 0, 1, None, 0.35, "MODERATE", "wind gusts"), (89, 0, 1, None, 0.6, "HIGH", "wind gusts"),
    (118, 0, 1, None, 0.85, "SEVERE", "wind gusts"), (10, 2.5, 1, None, 0.6, "HIGH", "precipitation"), (10, 0, 95, None, 0.35, "MODERATE", "thunderstorms"),
    (10, 0, 1, alert("Hurricane Warning", "Extreme"), 0.85, "SEVERE", "the Hurricane Warning in force"),
    (10, 0, 1, alert("Hurricane Warning", "Extreme", "2026-12-29T10:00:00+00:00", "2026-12-30T10:00:00+00:00"), 0.03, "LOW", "wind gusts"),
    (10, 0, 1, alert("Dense Fog Advisory", "Severe"), 0.03, "LOW", "wind gusts")])
def test_storm_score_is_the_highest_of_its_parts(gust, wet, code, notice, score, level, why):
    body = ask("storm-alert", "What is the storm risk in Miami over the next 24 hours?",
               {"open-meteo-places": PLACE, "open-meteo": hours(gust, wet, code), "nws": notice or {"features": []}})
    assert (body["risk_score"], body["risk_level"], body["decided_by"]) == (score, level, why)
    assert body["confidence"] == (0.97 if "in force" in why else 0.85)


def test_a_storm_answer_says_when_the_warnings_were_not_read():
    body = ask("storm-alert", "Is there a storm risk in Miami over the next 24 hours?", {"open-meteo-places": PLACE, "open-meteo": hours(100)})
    assert body["answer"].startswith("Yes, the storm risk in Miami") and body["confidence"] == 0.5 and "official warning may be in force" in body["limits"][0]
    calm = ask("storm-alert", "Is it safe from storms in Miami over the next 24 hours?", {"open-meteo-places": PLACE, "open-meteo": hours(100), "nws": {"features": []}})
    assert not calm["answer"].startswith(("Yes", "No"))


# --- port-congestion ---

PORTS = {"features": [{"attributes": {"portid": "port1", "portname": "Kotka", "country": "Finland", "lat": 60.0, "lon": 25.0, "LOCODE": "FI KTK"}}]}


def daily(last, before=10, days=300):
    top = dt.date(2026, 12, 18)
    return {"features": [{"attributes": {"date": (top - dt.timedelta(days=at)).isoformat(), "portcalls": last if at < 7 else before}} for at in range(days)]}


def vessel(mmsi, lat, lon, state=0, speed=5.0, seen=NOW):
    return {"mmsi": mmsi, "geometry": {"coordinates": [lon, lat]},
            "properties": {"sog": speed, "cog": 90.0, "navStat": state, "timestampExternal": int(seen.timestamp() * 1000)}}


@pytest.mark.parametrize(("last", "question", "level", "wait"), [
    (7, "How congested is the port of Kotka?", "low", None), (8, "How congested is the port of Kotka?", "moderate", None),
    (10, "How congested is the port of Kotka?", "high", None), (12, "How congested is the port of Kotka?", "severe", None),
    (7, "There are 7 ships waiting off the port of Kotka. How long is the wait?", "high", 24.0),
    (7, "There are 30 vessels waiting at the port of Kotka. How long is the wait?", "severe", 102.9)])
def test_port_level(last, question, level, wait):
    body = ask("port-congestion", question, {"portwatch-ports": PORTS, "portwatch-daily": daily(last)})
    assert (body["congestion_level"], body["wait_hours"], body["as_of"]) == (level, wait, "2026-12-18T00:00:00Z")
    assert body["confidence"] == (0.5 if wait is None else 0.85)


def test_ships_at_anchor_count_only_where_enough_ships_are_heard():
    held = {"portwatch-ports": PORTS, "portwatch-daily": daily(7)}
    near = [vessel(at, 60.0, 25.0 + at / 100, state=1 if at < 3 else 0) for at in range(6)] + [vessel(9, 60.26, 25.0, state=1)]
    body = ask("port-congestion", "How congested is the port of Kotka?", held | {"ais-locations": {"features": near}})
    assert body["vessels_waiting"] == 3 and body["wait_hours"] is None      # the seventh lies 29 km away; a ship at anchor may wait for orders
    empty = [vessel(at, 60.0, 25.0) for at in range(5)]
    assert ask("port-congestion", "How congested is the port of Kotka?", held | {"ais-locations": {"features": empty}})["wait_hours"] == 0
    assert ask("port-congestion", "How congested is the port of Kotka?", held | {"ais-locations": {"features": near[:4]}})["vessels_waiting"] is None


def test_a_port_with_a_short_history_gets_no_level():
    body = ask("port-congestion", "How congested is the port of Kotka?", {"portwatch-ports": PORTS, "portwatch-daily": daily(7, days=30)})
    assert body["verdict"] == "source_unavailable" and "congestion_level" not in body


@pytest.mark.parametrize(("question", "name"), [
    ("There are 25 ships off the port of Santos. What is the wait?", "Santos"), ("Is Port of Spain congested?", "Spain"),
    ("Is the port of St. Petersburg busy?", "St. Petersburg"),
    ("What is the congestion level at Los Angeles port?", "Los Angeles"), ("How long do ships wait?", "")])
def test_port_named_in_a_question(question, name):
    assert BUILT["port-congestion"].module.port_in(question) == name


# --- onchain-metric ---

WHO = "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"


def node(balance, count=7):
    def call(params, path, payload):
        held = {"eth_blockNumber": "0x1406f40", "eth_getBalance": balance, "eth_getTransactionCount": hex(count)}[payload["method"]]
        return {"id": payload["id"], "result": held} if held else {"id": payload["id"], "error": {"code": -32000, "message": "missing trie node"}}
    return call


def test_an_archive_node_that_refuses_is_followed_by_the_second():
    client = Typed({"ethereum": node(None), "archive-ethereum": node(None), "archive-ethereum-2": node(hex(15 * 10**17))})
    body = ask("onchain-metric", f"Did {WHO} hold 1.5 ETH on Ethereum at block 18000000?", client)
    assert body["answer"] == "Yes, the balance at block 18000000 was 1.5 ETH (1,500,000,000 Gwei)."
    assert body["balance_gwei"] == 1.5e9 and body["matches_claim"] is True and "archive-ethereum-2" in client.asked
    client = Typed({"ethereum": node(None), "archive-ethereum": node(None), "archive-ethereum-2": node(None)})
    body = ask("onchain-metric", f"Balance of {WHO} on Ethereum at block 18000000", client)
    assert body["verdict"] == "source_unavailable" and "balance_gwei" not in body


@pytest.mark.parametrize(("claim", "agrees"), [("1.5 ETH", True), ("1.501 ETH", True), ("1.6 ETH", False), ("1,500,000,000 Gwei", True), ("1.5 Gwei", False)])
def test_a_claimed_balance(claim, agrees):
    body = ask("onchain-metric", f"Did {WHO} hold {claim} on Ethereum at block 18000000?", {"ethereum": node("0x0"), "archive-ethereum": node(hex(15 * 10**17))})
    assert body["matches_claim"] is agrees and body["answer"].startswith("Yes, " if agrees else f"No, not {claim}: ")


# --- malware-hash ---

MD5 = "84c82835a5d21bbcf75a61706d8ab549"
SHA = "ed01ebfbc9eb5bbea545af4d01bf5f1071661840480439c6e5babe8e080e41aa"


def dns_txt(text):
    return {"Status": 0, "Answer": [{"type": 16, "data": f'"{text}"'}]} if text else {"Status": 3}


@pytest.mark.parametrize(("record", "registry", "verdict", "malicious", "confidence"), [
    ({"KnownMalicious": "malshare.com", "MD5": MD5}, "1700000000 90", "malicious", True, 0.97),
    ({"KnownMalicious": "malshare.com", "MD5": MD5}, None, "malicious", True, 0.85),
    ({"message": "Non existing MD5"}, "1700000000 90", "malicious", True, 0.85),
    ({"MD5": MD5, "hashlookup:trust": 100}, "1700000000 90", "known_software", False, 0.85),     # a false alarm on a released file
    ({"MD5": MD5, "hashlookup:trust": 10}, None, "unknown", False, 0.5),
    ({"message": "Non existing MD5"}, None, "unknown", False, 0.5)])
def test_what_two_registries_say_about_a_hash(record, registry, verdict, malicious, confidence):
    body = ask("malware-hash", f"Is the file with MD5 {MD5} malicious?", {"hashlookup": record, "doh-cloudflare": dns_txt(registry)})
    assert (body["verdict"], body["malicious"], body["confidence"]) == (verdict, malicious, confidence)
    assert body["answer"].startswith({"malicious": "Yes, ", "known_software": "No, ", "unknown": "It cannot be told whether "}[verdict])   # unknown is no all-clear
    turned = ask("malware-hash", f"Is the file with MD5 {MD5} safe?", {"hashlookup": record, "doh-cloudflare": dns_txt(registry)})
    assert not turned["answer"].startswith(("Yes", "No")) and turned["malicious"] is malicious


def test_a_hash_when_a_registry_is_down():
    half = ask("malware-hash", f"Is {MD5} malicious?", {"doh-cloudflare": dns_txt(None)})
    assert half["confidence"] == 0.5 and any(line.startswith("Not read: CIRCL hashlookup") for line in half["limits"])
    none = ask("malware-hash", f"Is {SHA} malicious?", {"doh-cloudflare": dns_txt(None)})
    assert none["verdict"] == "source_unavailable" and "malicious" not in none


def test_an_address_goes_to_the_threat_lists():
    body = ask("malware-hash", "Is 198.41.0.4 malicious?", Typed(CLEAN | {"feodo": "198.41.0.4\n"}))
    assert body["malicious"] is True and "Feodo Tracker" in body["answer"]


# --- tx-risk ---

HASH = "0x" + "ab" * 32
FROM, TO, TOKEN, BAD = ("0x" + digit * 40 for digit in "1234")
TRANSFER, APPROVAL, FOR_ALL = (getattr(BUILT["tx-risk"].module, name) for name in ("TRANSFER", "APPROVAL", "FOR_ALL"))


def log(kind, first, second, value):
    return {"address": TOKEN, "topics": [kind, "0x" + first[2:].rjust(64, "0"), "0x" + second[2:].rjust(64, "0")], "data": f"0x{value:064x}"}


def chain(logs=(), status="0x1", value=0, code="0x", listed="", match=None):
    def call(params, path, payload):
        held = {"eth_getTransactionByHash": {"from": FROM, "to": TO, "value": hex(value), "blockNumber": "0x1"},
                "eth_getTransactionReceipt": {"status": status, "logs": list(logs)}, "eth_getCode": code}[payload["method"]]
        return {"id": payload["id"], "result": held}
    return {"ethereum": call, "ofac-addresses": f"{listed}\n", "sourcify": {"match": match}}


@pytest.mark.parametrize(("held", "weights", "level"), [
    (chain(), {}, "LOW"), (chain(status="0x0"), {"failed": 0.1}, "LOW"), (chain(value=10**20), {"large_value": 0.2}, "LOW"),
    (chain(code="0x6000"), {"unpublished_code": 0.25}, "LOW"), (chain(code="0x6000", match="exact_match"), {}, "LOW"), (chain(code="0xef0100" + "5" * 40), {}, "LOW"),
    (chain([log(APPROVAL, FROM, BAD, 2**256 - 1)]), {"unlimited_approval": 0.35}, "MEDIUM"), (chain([log(APPROVAL, FROM, BAD, 10**6)]), {}, "LOW"),
    (chain([log(FOR_ALL, FROM, BAD, 1)]), {"approval_for_all": 0.5}, "MEDIUM"), (chain([log(FOR_ALL, FROM, BAD, 0)]), {}, "LOW"),
    (chain([log(TRANSFER, BAD, TO, 0)] * 3), {"poisoning": 0.6}, "HIGH"), (chain([log(TRANSFER, FROM, TO, 0)]), {}, "LOW"),
    (chain(listed=TO), {"sanctioned_address": 0.95}, "CRITICAL"), (chain([log(TRANSFER, FROM, BAD, 5)], listed=BAD), {"sanctioned_address": 0.95}, "CRITICAL")])
def test_signals_of_a_transaction(held, weights, level):
    body = ask("tx-risk", f"What is the risk of transaction {HASH} on Ethereum?", held)
    assert (body["weights"], body["risk_level"]) == (weights, level) and len(body["signals"]) == len(weights)
    left = 1.0
    for weight in weights.values():
        left *= 1 - weight
    assert body["risk_score"] == round(1 - left, 2) and body["confidence"] == 0.85


def test_a_transaction_without_the_sanctions_list_is_only_partly_judged():
    body = ask("tx-risk", f"What is the risk of transaction {HASH} on Ethereum?", chain() | {"ofac-addresses": None})
    assert body["confidence"] == 0.5 and body["limits"][0].startswith("The sanctions list was not read")


def test_a_transaction_nobody_holds_gets_no_grade():
    gone = {"ethereum": lambda params, path, payload: {"id": payload["id"], "result": None}}
    body = ask("tx-risk", f"What is the risk of transaction {HASH} on Ethereum?", gone)
    assert body["verdict"] == "not_found" and body["risk_level"] is None and body["confidence"] == 0


@pytest.mark.parametrize(("text", "signals"), [
    ("Payment of $9,500 to a known shop. Risk?", {"just_under_limit"}), ("Payment of $10,000 to a known shop. Risk?", set()),
    ("Payment of $60k to a known shop. Risk?", {"large_value"}),
    ("$50 to a new recipient, urgent. Risk?", {"new_receiver", "urgency"}), ("$50, not urgent, no mismatch. Risk?", set())])
def test_red_flags_in_words(text, signals):
    assert set(ask("tx-risk", text, {})["weights"]) == signals


# --- route-eta ---

def osrm(code="Ok", snap=(10, 20)):
    return {"code": code, "routes": [{"duration": 3600.4, "distance": 88000}], "waypoints": [{"distance": far} for far in snap]}


ENDS = "from 60.0,25.0 to 60.5,25.5"


@pytest.mark.parametrize(("question", "start", "confidence"), [
    (f"How long is the drive {ENDS}?", "The driving time from ", 0.85), (f"Can I drive {ENDS} in 2 hours?", "Yes, the driving time", 0.85),
    (f"Can I drive {ENDS} in 30 minutes?", "No, the driving time", 0.85), (f"How long by train {ENDS}?", "The driving time from ", 0.5)])
def test_route_sentence(question, start, confidence):
    body = ask("route-eta", question, {"osrm": osrm()})
    assert body["answer"].startswith(start) and "1 hour (3,600 seconds) over 88 km" in body["answer"] and (body["duration"], body["confidence"]) == (3600, confidence)


@pytest.mark.parametrize("reply", [osrm("NoRoute"), osrm(snap=(10, 9000))])
def test_no_road_no_figure(reply):
    body = ask("route-eta", f"How long is the drive {ENDS}?", {"osrm": reply})
    assert body["verdict"] == "no_route" and body["duration"] is None


def test_a_broken_routing_reply_is_no_route():
    assert ask("route-eta", f"How long is the drive {ENDS}?", {"osrm": osrm("InvalidQuery")})["verdict"] == "source_unavailable"


# --- contract-audit ---

HEAD = "contract A { address owner; mapping(address => uint) b; "


@pytest.mark.parametrize(("body", "rules"), [
    ('function w() public { msg.sender.call{value: b[msg.sender]}(""); b[msg.sender] = 0; }', {"reentrancy", "unchecked_call"}),
    ('function w() public nonReentrant { (bool ok,) = msg.sender.call{value: 1}(""); require(ok); b[msg.sender] = 0; }', set()),
    ("function kill() public { selfdestruct(payable(msg.sender)); }", {"open_selfdestruct", "access_control"}),
    ("function kill() public onlyOwner { selfdestruct(payable(owner)); }", {"selfdestruct"}),
    ("function mint(uint n) external { b[owner] += n; }", {"access_control"}), ("function mint(uint n) external onlyRole(MINTER) { b[owner] += n; }", set()),
    ("function mint(uint n) external { require(msg.sender == owner); b[owner] += n; }", set()), ("function mint(uint n) internal { b[owner] += n; }", set()),
    ("function initialize(address o) public { owner = o; }", {"open_initializer"}), ("function initialize(address o) public initializer { owner = o; }", set()),
    ("function p() public { require(tx.origin == owner); }", {"tx_origin"}), ("function p() public { require(tx.origin == msg.sender); }", set()),
    ("function r(bytes32 h, uint8 v, bytes32 x, bytes32 s) public view returns (address) { return ecrecover(h, v, x, s); }", {"ecrecover_zero"}),
    ("function p(address[] memory l) public { for (uint i; i < l.length; i++) { payable(l[i]).transfer(1); } }", {"loop_payments"})])
def test_rules_on_source(body, rules):
    assert {hit.rule for hit in solidity.findings(HEAD + body + " }")} == rules


def test_a_comment_or_a_string_inside_a_function_is_no_finding():
    quiet = 'function pay() public { // selfdestruct(owner); tx.origin == owner\n /* ecrecover(h, v, r, s) */ emit Said("selfdestruct(owner)"); }'
    assert solidity.findings(HEAD + quiet + " }") == []


@pytest.mark.parametrize(("pragma", "rules"), [("0.7.6", {"overflow"}), ("0.8.20", set()), ("^0.8.0", {"floating_pragma"}), (">=0.7.0", {"overflow", "floating_pragma"})])
def test_rules_on_the_compiler(pragma, rules):
    assert {hit.rule for hit in solidity.findings(f"pragma solidity {pragma}; {HEAD} function a(uint n) public {{ uint c = n + 1; }} }}")} == rules


def deployed(match, owner=0, owner_code="0x", abi=(), proxy=False, content="contract T { }"):
    def call(params, path, payload):
        if payload["method"] == "eth_call":
            return {"id": payload["id"], "result": f"0x{owner:064x}"}
        return {"id": payload["id"], "result": "0x6000" if payload["params"][0].lower() == TOKEN else owner_code}
    record = {"match": match, "abi": [{"type": "function", "name": name, "stateMutability": "nonpayable"} for name in abi], "sources": {"T.sol": {"content": content}},
              "compilation": {"name": "T", "compilerVersion": "0.8.20+commit.a"}, "proxyResolution": {"isProxy": proxy, "implementations": []}}
    return {"ethereum": call, "sourcify": record if match else {"match": None}}


@pytest.mark.parametrize(("held", "level", "says"), [
    (deployed(None), "HIGH", "its source is not published"), (deployed("match"), "LOW", "its source is published (T, compiler 0.8.20)"),
    (deployed("match", abi=["pause"]), "MEDIUM", "privileged functions: pause"), (deployed("match", proxy=True), "MEDIUM", "it is a proxy"),
    (deployed("match", owner=int(BAD, 16)), "LOW", "a single private key"),
    (deployed("match", owner=int(BAD, 16), owner_code="0x60"), "LOW", f"{checksum(BAD[2:])}, a contract"),
    (deployed("match", content=HEAD + "function mint(uint n) external { b[owner] += n; } }"), "HIGH", "mint() has no access control")])
def test_a_deployed_contract(held, level, says):
    body = ask("contract-audit", f"Is {TOKEN} on Ethereum a safe contract?", held)
    assert body["verdict"] == level and says in body["answer"]


# --- vessel-position ---

SHIPS = [{"mmsi": 230000001, "imo": 9214379, "name": "MARIA", "destination": "A"}, {"mmsi": 230000002, "imo": 1, "name": "MARIA II", "destination": "B"},
         {"mmsi": 230000003, "imo": 2, "name": "TWIN", "destination": ""}, {"mmsi": 230000004, "imo": 3, "name": "TWIN", "destination": ""}]


def heard(**more):
    return {"ais-vessels": SHIPS, "ais-locations": lambda params, path, payload: {"features": [vessel(params["mmsi"], 60.0, -25.0, **more)]}}


@pytest.mark.parametrize(("question", "mmsi"), [("How fast is the ship MARIA II?", 230000002), ("How fast is the ship MARIA?", 230000001),
                                                ("Position of the Maria II", 230000002),
                                                ("Where is IMO 9214379?", 230000001), ("Speed of MMSI 230000003", 230000003)])
def test_which_ship(question, mmsi):
    body = ask("vessel-position", question, heard())
    assert body["mmsi"] == mmsi and body["answer"].endswith("was moving at 5 knots on course 90° at 60.0000° N, 25.0000° W at 12:00 UTC on 26 December 2026.")


def test_two_ships_of_one_name_are_not_guessed_at():
    body = ask("vessel-position", "How fast is the vessel TWIN?", heard())
    assert body["verdict"] == "insufficient_input" and "230000003, 230000004" in body["answer"]


def test_ship_reports_that_are_old_or_carry_no_speed():
    old = ask("vessel-position", "How fast is the vessel MARIA?", heard(seen=NOW - dt.timedelta(hours=2)))
    assert old["confidence"] == 0.5 and old["limits"][0] == "The report is 120 minutes old; the ship may have moved since."
    mute = ask("vessel-position", "Is the vessel MARIA moving at 9 knots?", heard(speed=102.3))
    assert mute["speed_knots"] is None and mute["matches_claim"] is None and "sent no speed" in mute["answer"] and mute["confidence"] == 0.5


@pytest.mark.parametrize(("speed", "agrees", "start"), [(9, True, "Yes, "), (10.0, True, "Yes, "), (10.1, False, "No, not 9 knots: ")])
def test_a_claimed_speed(speed, agrees, start):
    body = ask("vessel-position", "Is the vessel MARIA moving at 9 knots?", heard(speed=speed))
    assert body["matches_claim"] is agrees and body["answer"].startswith(start + "MARIA (MMSI 230000001)")


def test_imo_check_digit():
    assert kapal.imo_holds("9214379") and not kapal.imo_holds("9214378")
