"""The branches a caller reaches less often in wave 3, part 3: pools, missing input, several places at once, sources that say something odd. No network."""
import asyncio
import datetime as dt
import json
from decimal import Decimal

import httpx
import pytest
from test_jawapan_3c import CLEAN, COIN, GIVER, HELD, IP, JETS, LLAMA, NIGHT, OLD, OTHER, SLOW, STAMP, STOP, TAKER, TX, WEB, Chain, Typed, ask, faa, good, names, row, tube

from servis import tvl
from teras import llama, perjalanan, rdap, senarai, tasik
from teras.klien import Reading, SourceDown

# --- endpoint-health ---


@pytest.mark.parametrize(("question", "asked"), [("Is api.firm.example/v1/ping?a=1 up?", "https://api.firm.example/v1/ping?a=1"), ("Is api.firm.example up?", "https://api.firm.example"),
                                                 ("Is 93.184.215.14 up?", "http://93.184.215.14"), ("Is http://a.example/x. up", "http://a.example/x"),
                                                 ("is github up", "https://github.com/"), ("Is Docker Hub down?", "https://hub.docker.com/")])
def test_the_address_asked(question, asked):
    client = Typed(tries=[good()])
    body = ask("endpoint-health", question, client)
    assert set(client.asked) == {asked} and body["url"] == asked


@pytest.mark.parametrize("question", ["Is my site up?", "Is http://[1::2 up?", "Is https:///x up?"])
def test_no_address_to_ask(question):
    client = Typed(tries=[good()])
    assert ask("endpoint-health", question, client)["verdict"] == "insufficient_input" and client.asked == []


def test_localhost_without_a_scheme_is_refused():
    for question in ("Is localhost up?", "Is localhost:8000 up?"):
        assert ask("endpoint-health", question, Typed(tries=[good()]))["verdict"] == "refused"


def test_health_details():
    edge = ask("endpoint-health", "Is https://a.example/ up?", Typed(tries=[good(400, body=WEB)]))
    assert (edge["healthy"], edge["verdict"], edge["json_valid"]) == (False, "up", False)
    plain = ask("endpoint-health", "Is https://a.example/ up?", Typed(tries=[good()]))
    assert plain["json_valid"] is True and len(plain["limits"]) == 1
    once = ask("endpoint-health", "Is https://a.example/ up?", Typed(tries=[good(redirects=1, url="https://b.example/")]))
    assert once["limits"][0] == "1 redirect led to b.example."
    assert "is not healthy" in ask("endpoint-health", "Does https://a.example/ return JSON?", Typed(tries=[good(500, body=WEB)]))["answer"]
    assert ask("endpoint-health", "Does https://a.example/ return JSON?", Typed(tries=[good()]))["answer"].startswith("Yes, https://a.example/ is up")


# --- threat-ip, url-lists and their lists ---

def test_what_is_not_an_indicator_is_named():
    assert "(999.1.1.1 is neither)" in ask("threat-ip", "Is 999.1.1.1 malicious?", Typed(CLEAN))["answer"]
    assert "(CVE-2021-44228 is neither)" in ask("threat-ip", "CVE-2021-44228?", Typed(CLEAN))["answer"]
    assert "neither" not in ask("threat-ip", "Is it malicious?", Typed(CLEAN))["answer"]
    assert not any("IPv4 addresses only" in line for line in ask("threat-ip", f"Is {IP} malicious?", Typed(CLEAN))["limits"])


def test_threat_ip_table_shows_details_of_hits_only():
    table = {entry["list"]: entry for entry in ask("threat-ip", f"Is {IP} bad?", Typed(CLEAN | {"ipsum": f"{IP}\t3\n", "feodo": f"{IP}\n", "tor-exits": IP}))["lists"]}
    assert table["IPsum"] == {"list": "IPsum", "listed": True, "detail": "on 3 of the public blocklists it merges"}
    assert table["Spamhaus DROP"] == {"list": "Spamhaus DROP", "listed": False}
    rows = [senarai.Row(name, name, listed, "", 0) for name, listed in (("A", True), ("B", False), ("C", True), ("D", True))]
    assert senarai.sentence(rows) == "A, C and D" and senarai.table(rows)[0] == {"list": "A", "listed": True}


@pytest.mark.parametrize(("reply", "listed"), [('{"Status":3,"Comment":"EDE(16): Censored"}', True), ('{"Status":3,"Comment":"no such name"}', False), ('{"Status":3}', False),
                                               ('{"Status":0,"Answer":[{"data":"1.2.3.4"},{"data":"0.0.0.0"}]}', True),
                                               ('{"Status":3,"Comment":["EDE(22): No Reachable Authority"]}', False)])
def test_what_counts_as_blocked_by_the_filter(reply, listed):
    found = asyncio.run(senarai.cloudflare(Typed({"cloudflare-filter": reply}), "a.example"))
    assert found.listed is listed


def test_a_list_that_breaks_is_not_called_unread():
    async def broken():
        raise RuntimeError("a fault in our own code")
    with pytest.raises(RuntimeError):
        asyncio.run(senarai.gathered([broken()]))


@pytest.mark.parametrize("question", ["Is it safe?", "is the link safe to open", "Is http://[1::2 safe?"])
def test_no_link_to_judge(question):
    assert ask("url-lists", question, Typed(names()))["verdict"] == "insufficient_input"


def test_link_to_an_address_and_unread_registry():
    client = Typed(names(feodo=f"{IP}\n"))
    body = ask("url-lists", f"Is http://{IP}/x safe?", client)
    assert (body["verdict"], body["lists_read"], body["registered"]) == ("Suspicious", 3, None) and "phishing-domains-1" not in client.asked
    assert body["answer"] == f"No, http://{IP}/x is not safe. Verdict: Suspicious, 1 detection on 3 lists (Feodo Tracker (a botnet control server))."
    known = ask("url-lists", "Is https://firm.example/ safe?", Typed(names(), registry=OLD))
    assert (known["registered"], known["domain_age_days"]) == ("2015-03-04", 4315) and any("rdap.test" in str(item) for item in known["evidence"])
    assert ask("url-lists", "Is https://firm.example/ safe?", Typed({"rdap-bootstrap": "{}"}, filters=None))["verdict"] == "source_unavailable"
    assert ask("url-lists", "Is localhost safe?", Typed(names()))["verdict"] == "refused"


def test_only_the_worst_address_of_a_name_counts_once():
    two = json.dumps({"Status": 0, "Answer": [{"name": "x", "type": 1, "TTL": 60, "data": address} for address in ("93.184.215.14", "198.41.0.4")]})
    for bad in ("93.184.215.14", "198.41.0.4"):
        body = ask("url-lists", "Is https://firm.example/ safe?", Typed(names(**{"doh-cloudflare": two, "feodo": f"{bad}\n"}), registry=OLD))
        assert (body["detections"], body["lists_read"], body["verdict"]) == (1, 5, "Suspicious")


@pytest.mark.parametrize(("day", "age"), [("2024-12-26", "2 years ago"), ("2024-12-27", "729 days ago"), ("2026-10-26", "61 days ago")])
def test_age_in_words(day, age):
    from test_jawapan_3c import born
    assert ask("url-lists", "Is https://firm.example/ safe?", Typed(names(), registry=born(day)))["limits"][-1].endswith(f"{age}.")


def test_registry_faults():
    class Down(Typed):
        async def named(self, url):
            raise self.fault

    for fault, wanted in ((httpx.ConnectError("x"), SourceDown), (OSError("x"), SourceDown), (SourceDown("x"), SourceDown),
                          (json.JSONDecodeError("x", "", 0), json.JSONDecodeError)):
        client = Down(names())
        client.fault = fault
        with pytest.raises(wanted):
            asyncio.run(rdap.registered(client, "firm.example"))
    refused = Typed(names(), registry={"https://rdap.test/domain/firm.example": (500, {"events": [{"eventAction": "registration", "eventDate": "2001-01-01"}]})})
    with pytest.raises(SourceDown):
        asyncio.run(rdap.registered(refused, "firm.example"))
    plain = Typed({"rdap-bootstrap": '{"services":[[["test"],["http://only.test/"]]]}'})
    assert asyncio.run(rdap.server_for(plain, "a.test")) == ("http://only.test", "test")


# --- travel-disruption ---

def travel(question, held):
    return ask("travel-disruption", question, Typed(held))


GOOD = (10, "Good Service")
FIVE = {key: [GOOD] for key in ("victoria", "central", "circle", "district", "jubilee")}


def test_no_place_named():
    assert travel("Is it disrupted?", {"faa-status": faa()})["verdict"] == "insufficient_input"
    odd = travel("Any delays at XQZ?", {"faa-status": faa()})
    assert odd["verdict"] == "insufficient_input" and "XQZ" in odd["answer"]
    mixed = travel("Any delays at JFK or XQZ?", {"faa-status": faa()})
    assert (mixed["confidence"], mixed["limits"][0]) == (0.5, "XQZ is not an airport this service knows.")
    known = travel("Any delays at JFK or TEB?", {"faa-status": faa(STOP.replace("JFK", "TEB"))})
    assert known["confidence"] == 0.85 and not any("not an airport" in line for line in known["limits"])


def test_later_days():
    note = "This is the status now, not a forecast for a later day."
    later, now = (travel(f"Any delays at JFK {when}?", {"faa-status": faa()}) for when in ("tomorrow", "now"))
    assert (note in later["limits"], later["confidence"], note in now["limits"], now["confidence"]) == (True, 0.5, False, 0.85)
    assert not any("Flight" in line for line in now["limits"])


def test_several_places_at_once():
    three = travel("Delays at JFK, SEA and LAX?", {"faa-status": faa()})
    assert three["route_or_flight"] == "New York JFK, Seattle-Tacoma (SEA) and Los Angeles (LAX)"
    assert three["answer"].endswith("at New York JFK or Seattle-Tacoma (SEA) or Los Angeles (LAX).")
    both = travel("Is JFK or the Victoria line disrupted?", {"faa-status": faa(STOP), "tfl-status": tube(victoria=[SLOW])})
    assert both["answer"].startswith("Yes, New York JFK is disrupted") and "; the Victoria line is disrupted (minor delays)" in both["answer"]
    assert both["reason"] == "wind; Minor delays while we fix a signal at Brixton" and len(both["evidence"]) == 2
    assert "Powered by TfL Open Data." in both["limits"] and "Powered by TfL Open Data." not in three["limits"]


def test_counts_of_lines():
    four = travel("Is there disruption on the tube?", {"tfl-status": tube(**{key: [SLOW] for key in list(FIVE)[:4]})})
    assert four["answer"].count("is disrupted") == 4 and four["route_or_flight"] == "Victoria line, Central line, Circle line and District line"
    assert travel("Is there disruption on the tube?", {"tfl-status": tube(**dict(list(FIVE.items())[:4]))})["answer"].count("good service") == 4
    many = travel("Is there disruption on the tube?", {"tfl-status": tube(**FIVE)})
    assert many["route_or_flight"] == "tube"
    five_good = travel("Is there disruption on the tube?", {"tfl-status": tube(**FIVE, northern=[SLOW])})
    assert "No disruption is reported" not in five_good["answer"]
    four_good = travel("Is there disruption on the tube?", {"tfl-status": tube(**dict(list(FIVE.items())[:4]), northern=[SLOW])})
    assert "No disruption is reported for the Victoria line, the Central line, the Circle line and the District line." in four_good["answer"]
    assert travel("Is there disruption on the tube?", {"tfl-status": tube(victoria=[GOOD], dlr=[SLOW])})["disrupted"] is False


def test_a_line_without_a_status():
    gone = travel("Is the Victoria line disrupted?", {"tfl-status": tube(central=[GOOD])})
    assert (gone["verdict"], gone["confidence"], gone["disrupted"]) == ("unknown", 0, None)
    part = travel("Are the Victoria line and the Central line disrupted?", {"tfl-status": tube(victoria=[], central=[NIGHT])})
    assert (part["confidence"], part["answer"]) == (0.5, "No, the Central line is closed outside its operating hours.")


@pytest.mark.parametrize(("event", "sentence"), [
    ("<Program><ARPT>JFK</ARPT></Program>", "a ground stop"), ("<Program><ARPT>JFK</ARPT><Reason>fog</Reason></Program>", "a ground stop (fog)"),
    ("<Ground_Delay><ARPT>JFK</ARPT><Avg>20 minutes</Avg></Ground_Delay>", "a ground delay program averaging 20 minutes"),
    ("<Delay><ARPT>JFK</ARPT><Arrival_Departure><Min>16 minutes</Min><Max>30 minutes</Max></Arrival_Departure></Delay>", "general delays of 16 minutes to 30 minutes"),
    ("<Airport><ARPT>JFK</ARPT><Reason>snow</Reason></Airport>", "closed")])
def test_events_with_parts_missing(event, sentence):
    body = travel("Is JFK disrupted?", {"faa-status": faa("<Program><Reason>x</Reason></Program>", event)})
    assert body["answer"] == f"Yes, New York JFK is disrupted: {sentence}."


def test_only_a_closure_can_be_restricted():
    assert travel("Is SAN disrupted?", {"faa-status": faa(STOP.replace("JFK", "SAN").replace("wind", "RWY CLSD TO ALL"))})["disrupted"] is True
    assert travel("Is JFK disrupted?", {"faa-status": faa(HELD, STOP, JETS)})["delay_minutes"] == 93
    three = travel("Is JFK disrupted?", {"faa-status": faa(HELD, STOP, "<Airport><ARPT>JFK</ARPT><Reason>snow</Reason></Airport>")})
    assert "(wind), a ground delay program" in three["answer"] and three["answer"].endswith("and closed.") and three["reason"] == "wind"


def test_reasons_in_words():
    assert [perjalanan.why(text) for text in ("low ceilings", "TM Initiatives:SWAP:WX", "WX:odd", "", None)] == [
        "low ceilings", "rerouting around severe weather, weather", "weather, odd", "", ""]


# --- tvl ---

POOLS = {"p1": {"liquidity_usd": Decimal(1500000), "tokens": [("UNI", 1, 1), ("WETH", 1, 1)]},
         "p2": {"liquidity_usd": Decimal(500000), "tokens": [("UNI", 1, 1), ("USDC", 1, 1)]},
         "p3": {"liquidity_usd": None, "tokens": []}, "p4": None, COIN: {"liquidity_usd": Decimal(7000), "tokens": [("AAA", 1, 1), ("BBB", 1, 1)]}}
HEAD_READING = Reading("ethereum", "Ethereum", "https://ethereum.test", b"", STAMP)


@pytest.fixture
def pools(monkeypatch):
    held, wanted = {}, []

    async def head(client, chain):
        return 1000, HEAD_READING

    async def candidates(client, chain, text, block, rule):
        wanted.append(text)
        return next((found for key, found in held.items() if key in text), [])

    async def read_pool(client, chain, pool, block, rule):
        return POOLS.get(pool)
    monkeypatch.setattr(tvl.evm, "head", head)
    monkeypatch.setattr(tasik, "candidates", candidates)
    monkeypatch.setattr(tasik, "read_pool", read_pool)
    return held, wanted


def test_a_pair_reads_its_largest_pool(pools):
    pools[0]["UNI WETH"] = ["p4", "p3", "p2", "p1"]
    body = ask("tvl", "TVL of the UNI/ETH pool?", Typed(LLAMA))
    assert (body["answer"], body["value"]) == ("The UNI/WETH pool on Ethereum holds $1.50 million at block 1,000.", 1500000)
    assert len(body["pools"]) == 1 and len(body["limits"]) == 1 and body["as_of"] == "block 1000"


def test_a_token_adds_its_pools(pools):
    pools[0].update({"UNI WETH": ["p1", "p3"], "UNI USDC": ["p2", "p1", "p4"]})
    body = ask("tvl", "liquidity of token UNI", Typed(LLAMA))
    assert (body["answer"], body["value"]) == ("The UNI pools on Ethereum (2 on Uniswap) hold $2.00 million at block 1,000.", 2000000)
    assert len(body["limits"]) == 2 and sorted(pools[1]) == ["UNI USDC", "UNI WETH"]


def test_a_pool_by_its_address(pools):
    body = ask("tvl", f"TVL of pool {COIN}", Typed(LLAMA))
    assert body["answer"] == "The AAA/BBB pool on Ethereum holds $7,000 at block 1,000."
    assert ask("tvl", f"TVL of pool {OTHER}", Typed(LLAMA))["verdict"] == "insufficient_input"


def test_pairs_that_are_none():
    assert tvl.pair_in("UNI/ETH", "ethereum") == ["UNI", "WETH"] and tvl.pair_in("ETH-WETH", "ethereum") is None
    assert tvl.pair_in("24/7 and/or UNI/NOTLISTED", "ethereum") is None


def test_a_protocol_named_beside_a_token_word_wins_over_pools(pools):
    assert ask("tvl", "TVL of Aave, tokens and liquidity", Typed(LLAMA))["value"] == 1e10 and pools[1] == []
    assert ask("tvl", "x", Typed(LLAMA))["verdict"] == "insufficient_input"


def test_families_and_names():
    rows = [row("Big V1", 5, "big"), row("Big V2", 4, "big"), row("Big V3", 3, "big"), row("Big V4", 2, "big"), row("Dead", 0, "big"), row("Twin", 7), row("Twin", 9),
            row("Twin", 8),
            row("Solo", 1, "solo-one"), {"name": "Bare", "slug": "bare", "tvl": None, "chainTvls": None}, row("mixDAO", 50, "mixDAO-x"),
            row("Clash", 900), row("Clash V1", 10, "clash")]
    held = llama._table(Reading("a", "a", "a", json.dumps(rows).encode(), STAMP))
    assert held["big"].members == (("Big V1", 5), ("Big V2", 4), ("Big V3", 3), ("Big V4", 2)) and held["twin"].tvl == 9 and "" not in held
    assert held["mixdao x"].name == "mixDAO X" and held["clash"].tvl == 900 and (held["bare"].tvl, held["bare"].chains, held["bare"].category) == (0, {}, "")
    assert tvl.made_of(held["big"]) == "Big is the sum of Big V1 $5, Big V2 $4, Big V3 $3, Big V4 $2."
    assert tvl.made_of(held["solo one"]) == ""
    five = llama.Item("F", "f", "family", 5, {}, tuple((f"m{i}", 1) for i in range(5)))
    assert tvl.made_of(five).endswith("m3 $1 and others.")


def test_names_in_a_question():
    table = {name: llama.Item(name.title(), name, "protocol", 1e9) for name in ("aave", "aave v2", "v2 pool", "usual", "4ever")}

    def said(text, given=False, skip=()):
        return [item.name for item in llama.said(text, [table], {}, given, set(skip), 1e6)]
    assert said("Aave V2 Pool") == ["Aave V2"] and said("Aave Usual") == ["Aave", "Usual"] and said("the usual") == [] and said("the usual", given=True) == ["Usual"]
    assert said("Usual thing", skip=["usual"]) == [] and said("usual", given=True, skip=["usual"]) == ["Usual"] and said("4ever") == ["4Ever"] and said("–") == []


def test_exchanges_only_are_said_to_be_exchanges():
    assert not any("customers' coins" in line for line in ask("tvl", "TVL of Aave?", Typed(LLAMA))["limits"])


# --- tx-receipt ---

MOVE = [(GIVER, TAKER, 500)]


@pytest.mark.parametrize(("question", "matches"), [
    (f"Did 5 COIN go from address {GIVER} to wallet {TAKER} in {TX}?", True), (f"Did {GIVER} pay {TAKER} in {TX}?", True), (f"Did {TAKER} pay in {TX}?", False),
    (f"Is {TAKER} part of {TX}?", True), (f"Did {TX} come from {TAKER}?", False),
    (f"Did it go from {GIVER}, from {OTHER} in {TX}?", False), (f"Did it go to {TAKER}, to {OTHER} in {TX}?", False),
    (f"Is it 12 confirmations and 5 COIN in {TX}?", True), (f"Is {TX} in a block with 12 confirmations?", None)])
def test_claims(question, matches):
    assert ask("tx-receipt", question, Chain(transfers=MOVE))["matches_claim"] is matches


def test_a_claim_on_a_failed_or_empty_transaction():
    failed = ask("tx-receipt", f"Verify 5 COIN from {GIVER} in {TX}", Chain("0x0", transfers=MOVE))
    assert failed["answer"].startswith("No, it reverted") and failed["matches_claim"] is None
    empty = ask("tx-receipt", f"Did {GIVER} send 5 ETH in {TX}?", Chain())
    assert empty["answer"].startswith("No, transaction 0xa1a1…a1a1 moved no coin or token, in Ethereum block 991") and empty["matches_claim"] is False


@pytest.mark.parametrize(("cents", "shown"), [(100, "1 COIN"), (99, "0.99 COIN"), (123456789, "1,234,567.89 COIN")])
def test_amounts(cents, shown):
    assert f"it moved {shown} from" in ask("tx-receipt", f"Status of {TX}", Chain(transfers=[(GIVER, TAKER, cents)]))["answer"]


def test_a_contract_paid_at_its_creation():
    body = ask("tx-receipt", f"Did 1 ETH move in {TX}?", Chain(created=OTHER, value=10**18))
    assert "1 ETH from 0x1111…1111 to a new contract" in body["answer"] and body["to"] is None and body["transfers"][0]["to"] is None
    normal = ask("tx-receipt", f"Status of {TX}", Chain(transfers=MOVE * 2))
    assert normal["to"] == TAKER and normal["transfers"][0]["to"] == TAKER and "more" not in normal["answer"].split("moved")[1]


def test_transaction_in_a_block_beats_a_pending_one():
    class Both(Chain):
        async def rpc(self, chain, method, params, mark=None):
            result, reading = await super().rpc(chain, method, params, mark)
            return ({**result, "blockNumber": None} if chain == "ethereum" and method == "eth_getTransactionByHash" else result), reading
    body = ask("tx-receipt", f"Status of {TX}", Both(chains=("ethereum", "base")))
    assert (body["chain"], body["status"]) == ("base", "confirmed")


class Odd(Chain):
    """A node that leaves something out: `gone` = the methods that answer null."""
    gone = ()

    async def rpc(self, chain, method, params, mark=None):
        result, reading = await super().rpc(chain, method, params, mark)
        return (None if method in self.gone else result), reading


def test_a_receipt_that_comes_late_is_asked_for_once_more():
    class Late(Chain):
        marks = ()

        async def rpc(self, chain, method, params, mark=None):
            result, reading = await super().rpc(chain, method, params, mark)
            if method == "eth_getTransactionReceipt":
                self.marks += (mark,)
                return (result if len(self.marks) > 1 else None), reading
            return result, reading
    client = Late()
    assert ask("tx-receipt", f"Status of {TX} on Ethereum", client)["verdict"] == "confirmed"
    assert client.marks[0] is None and client.marks[1] is not None and len(client.marks) == 2   # a marked call is never read from the cache


def test_a_node_that_leaves_something_out():
    client = Odd()
    client.gone = ("eth_getTransactionReceipt",)
    assert ask("tx-receipt", f"Status of {TX} on Ethereum", client)["verdict"] == "source_unavailable"
    client = Odd()
    client.gone = ("eth_getBlockByNumber",)
    body = ask("tx-receipt", f"Status of {TX} on Ethereum", client)
    assert body["answer"].startswith("Confirmed: transaction 0xa1a1…a1a1 is in Ethereum block 991, with 10 confirmations;") and body["time"] is None
    old = Chain(value=1)
    old.receipt.pop("effectiveGasPrice")
    assert ask("tx-receipt", f"Fee of {TX}", old)["fee_native"] == 21000 / 10**18


def test_contracts_that_are_no_tokens():
    class Mute(Chain):
        async def rpc(self, chain, method, params, mark=None):
            if method == "eth_call":
                return "0x", (await super().rpc(chain, "eth_blockNumber", []))[1]
            return await super().rpc(chain, method, params, mark)
    body = ask("tx-receipt", f"Status of {TX}", Mute(transfers=MOVE))
    assert body["limits"][0] == "Contracts in this transaction not read as tokens: 1." and body["transfers"] == []
    assert not any("not read as tokens" in line for line in ask("tx-receipt", f"Status of {TX}", Chain(transfers=MOVE))["limits"])


def test_missing_hash_and_chain_not_read():
    assert ask("tx-receipt", "Did my payment arrive?", Chain())["verdict"] == "insufficient_input"
    named = ask("tx-receipt", {"tx_hash": TX, "chain": "Dogechain"}, Chain())
    assert named["verdict"] == "insufficient_input" and "not Dogechain)" in named["answer"]
    assert "not Solana)" in ask("tx-receipt", f"Status of {TX} on Solana", Chain())["answer"]


def test_unread_chains_when_a_chain_is_named():
    body = ask("tx-receipt", f"Is {TX} on Base or Ethereum?", Chain(down=("base",)))
    assert (body["chain"], body["limits"][0]) == ("ethereum", "Not read: Base.")
    gone = ask("tx-receipt", f"Status of {TX}", Chain(chains=(), down=("base",)))
    assert gone["chains_searched"] == ["ethereum", "polygon", "arbitrum"]
    assert dt.datetime.fromisoformat(ask("tx-receipt", f"Status of {TX}", Chain())["time"].replace("Z", "+00:00")).year == 2026


# --- found by breaking the code one condition at a time ---

def test_a_name_is_not_safe_when_no_list_was_read():
    assert ask("url-lists", "Is https://firm.example/ safe?", Typed({"doh-cloudflare": names()["doh-cloudflare"]}, filters=None))["verdict"] == "source_unavailable"


def test_two_hits_on_a_young_domain_are_sure():
    from test_jawapan_3c import BLOCK, born
    body = ask("url-lists", "Is https://firm.example/ safe?", Typed(names(**BLOCK), (17,), born("2026-12-20")))
    assert (body["verdict"], body["confidence"]) == ("Malicious", 0.97)


def test_quad9_blocks_with_no_such_name():
    class Answered(Typed):
        async def ask_resolver(self, source, name, record_type):
            message, evidence = await super().ask_resolver(source, name, record_type)
            message.set_rcode(0)
            return message, evidence
    assert asyncio.run(senarai.quad9(Typed(filters=(17,)), "a.example")).listed is True and asyncio.run(senarai.quad9(Answered(filters=(17,)), "a.example")).listed is False


def test_airports_beside_a_city_name():
    assert perjalanan.airports_in("from JFK to Miami") == ["JFK", "MIA"] and perjalanan.airports_in("New York (JFK) to Miami") == ["JFK", "MIA"]
    assert travel("Is JFK disrupted?", {"faa-status": faa("<Airport><ARPT>JFK</ARPT></Airport>")})["answer"] == "Yes, New York JFK is disrupted: closed."
    everywhere = travel("Are any US airports delayed at the Victoria line?", {"faa-status": faa(STOP), "tfl-status": tube(victoria=[GOOD])})
    assert everywhere["disrupted"] is False
    assert any("15 minutes or more" in line for line in travel("Are any US airports delayed?", {"faa-status": faa()})["limits"])


def test_a_limit_without_a_value_is_no_fault():
    assert ask("tvl", {"protocol": "Nothing Here", "question": "Is it above $5 billion?"}, Typed(LLAMA))["verdict"] == "not_found"


def test_which_question_reads_pools(pools):
    pools[0].update({"UNI WETH": ["p1"], "UNI USDC": ["p2"], "WETH USDC": ["p2"], "WBTC WETH": ["p4"]})
    table = LLAMA | {"defillama-protocols": json.dumps([*json.loads(LLAMA["defillama-protocols"]), row("Uniswap", 6e9)])}
    assert ask("tvl", "TVL of the Uniswap UNI/WETH pool?", Typed(table))["value"] == 1500000
    assert ask("tvl", "TVL of UNI/WETH?", Typed(table))["value"] == 1500000
    assert ask("tvl", "liquidity of token UNI on Ethereum", Typed(table))["value"] == 2000000
    assert ask("tvl", "liquidity of Aave and of token UNI", Typed(table))["value"] == 1e10
    assert ask("tvl", "TVL of the WBTC/WETH pool?", Typed(table))["verdict"] == "insufficient_input"
    pools[1].clear()
    assert ask("tvl", "liquidity of token WETH", Typed(table))["value"] == 500000 and pools[1] == ["WETH USDC"]


@pytest.mark.parametrize(("question", "matches"), [(f"Did 7 FOO move in {TX}?", False), (f"Was {TX} mined at 12 UTC?", None), (f"Did {TX} take 21 gwei?", None),
                                                   (f"Did 5 coin move in {TX}?", True)])
def test_a_token_that_did_not_move(question, matches):
    assert ask("tx-receipt", question, Chain(transfers=MOVE))["matches_claim"] is matches


def test_an_amount_in_wei_is_a_claim():
    for wei, matches in (("31,337", True), ("31338", False)):
        assert ask("tx-receipt", f"Did {GIVER} send {wei} wei in {TX}?", Chain(value=31337))["matches_claim"] is matches


def test_reverted_value_and_named_chains():
    assert ask("tx-receipt", f"Status of {TX}", Chain("0x0", value=10**18))["transfers"] == []
    assert ask("tx-receipt", f"Is {TX} on Base or Ethereum?", Chain(down=("base",)))["confidence"] == 0.85


@pytest.mark.parametrize("question", ["Should I be worried about clicking https://firm.example/tracking?", "Is it a risk to open https://firm.example/a?",
                                      "Should I avoid https://firm.example/?", "Is firm.example hacked?"])
def test_a_worried_question_gets_no_yes(question):
    said = ask("url-lists", question, Typed(names(), registry=OLD))["answer"]
    assert "firm.example" in said.split(" looks safe. Verdict: Safe, 0 detections")[0] and not said.startswith(("Yes", "No"))


@pytest.mark.parametrize(("question", "status", "start"), [
    ("Does https://api.firm.example/ return an error?", 503, "https://api.firm.example/ is not healthy"),
    ("Did https://api.firm.example/ fail?", 200, "https://api.firm.example/ is up"),
    ("Is https://api.firm.example/x a working page?", 404, "https://api.firm.example/x returned HTTP 404"),
    ("Is https://api.firm.example/ up?", 503, "No, https://api.firm.example/ is not")])
def test_a_question_about_errors_gets_no_yes_or_no(question, status, start):
    assert ask("endpoint-health", question, Typed(tries=[good(status)]))["answer"].startswith(start)
