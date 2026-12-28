"""Faults a second blind check found: the past of a mail record, open approvals to a wallet, described scams, counted checks, two sides of a bridge in one second,
the end of a day, and quiet pools. No network."""
import time
from decimal import Decimal

import pytest
from test_buta_rangkaian import MAIL, zone  # noqa: F401  (a fixture)
from test_buta_rantai import DAY, EARLY, IN, OUT, Bridge, opens, risk
from test_rizab import APPROVAL, BAD, FOR_ALL, FROM, HASH, TO, WHO, chain, log
from test_rizab import ask as typed

from teras import cubaan, evm, jambatan, pertukaran, surel
from teras.klien import SourceDown

# --- mail-auth ---


@pytest.mark.parametrize(("question", "start"), [
    ("Which mail servers does shop.example list in its MX records?",
     "The mail servers of shop.example are in.shop.example (priority 5) and spare.shop.example (priority 20)."),
    ("Name the mail exchangers of shop.example with their priorities.", "The mail servers of shop.example are in.shop.example (priority 5) and"),
    ("How many MX records does shop.example have?", "shop.example has 2 MX records: in.shop.example (priority 5) and"),
    ("Does shop.example use Google for its email?", "No, the MX records of shop.example do not point to Google: in.shop.example, spare.shop.example."),
    ("What is the full DMARC record of shop.example?", 'The DMARC record of shop.example is "v=DMARC1; p=quarantine;'),
    ("What SPF record does shop.example publish?", 'The SPF record of shop.example is "v=spf1 a:h0.example'),
    ("Is DMARC set up for shop.example?", "Yes, shop.example publishes a DMARC record."),
    ("Can anybody spoof mail from shop.example?", "Not easily: the DMARC policy of shop.example is p=quarantine"),
    ("Which mail servers does shop.example use?", "The MX lookup for shop.example succeeded (NOERROR) with 2 records: mail goes to")])
def test_the_mail_fact_that_is_asked_comes_first(zone, question, start):  # noqa: F811
    assert opens(zone(question, MAIL), start)["confidence"] == 0.97


@pytest.mark.parametrize(("question", "start"), [
    ("What DMARC policy did shop.example publish on 4 May 2022?",
     "Cannot tell for 4 May 2022: only the records published today can be read. Today, the DMARC policy of shop.example is p=quarantine."),
    ("What was the SPF record of shop.example in January 2022?", "Cannot tell for January 2022: "),
    ("Has shop.example had p=quarantine since 2021?", 'Cannot tell for the past ("since 2021"): '),
    ("Which mail servers did shop.example list last year?",
     'Cannot tell for the past ("last year"): only the records published today can be read. Today, the mail servers of')])
def test_a_past_day_is_never_answered_with_the_record_of_today(zone, question, start):  # noqa: F811
    body = opens(zone(question, MAIL), start)
    assert body["confidence"] == 0.5 and "Yes" not in body["answer"] and body["lookup_ok"] is True


OTHER = MAIL | {("_dmarc.club.example", "TXT"): ["v=DMARC1; p=reject"], ("club.example", "TXT"): [], ("club.example", "MX"): ["0 ."],
                ("k1._domainkey.shop.example", "TXT"): ["v=DKIM1; p=MIGf"], ("shop.example", "MX"): ["1 aspmx.l.google.com"]}


@pytest.mark.parametrize(("question", "start"), [
    ("Is the DMARC policy of shop.example stricter than that of club.example?",
     "The DMARC policy of shop.example is p=quarantine. The DMARC policy of club.example is p=reject."),
    ("Who handles email for shop.example, Google or Microsoft?", "The MX records of shop.example point to Google: aspmx"),
    ("Can club.example receive email?", "No, club.example takes no mail"), ("Can shop.example receive email?", "Yes, shop.example can receive mail"),
    ("Is shop.example protected against spoofing?", "Yes, the DMARC policy of shop.example is p=quarantine"),
    ("Is mail from shop.example signed with DKIM?", "Yes, shop.example publishes a DKIM key at selector k1")])
def test_two_domains_providers_and_protection(zone, question, start):  # noqa: F811
    opens(zone(question, OTHER), start)


def test_a_name_that_takes_no_mail_lists_no_servers():
    assert surel.servers("Which mail servers does x.example list?", "x.example", ["0 ."]) == ""
    assert surel.servers("Which mail servers does x.example list?", "x.example", []).startswith("x.example lists no mail server")
    assert "all at priority 1" in surel.servers("Which hosts does x.example list?", "x.example", ["1 a.example", "1 b.example"])


# --- tx-risk ---

def coded(logs, spender_code, target="0x6000"):
    """A chain on which the called contract has code and the approved spender has `spender_code` (None = the node does not say)."""
    held = chain(logs, match="exact_match")

    def call(params, path, payload):
        if payload["method"] == "eth_getCode":
            code = target if payload["params"][0].lower() == TO else spender_code
            return {"id": payload["id"], "error": {"message": "busy"}} if code is None else {"id": payload["id"], "result": code}
        return held["ethereum"](params, path, payload)
    return held | {"ethereum": call}


OPEN, EVERY = log(APPROVAL, FROM, BAD, 2**256 - 1), log(FOR_ALL, FROM, BAD, 1)


@pytest.mark.parametrize(("event", "code", "weights", "level"), [
    (OPEN, "0x", {"unlimited_approval_to_wallet": 0.65}, "HIGH"), (OPEN, "0xef0100" + "5" * 40, {"unlimited_approval_to_wallet": 0.65}, "HIGH"),
    (EVERY, "0x", {"approval_for_all_to_wallet": 0.7}, "HIGH"),
    (OPEN, "0x6000", {"unlimited_approval": 0.35}, "MEDIUM"), (EVERY, "0x6000", {"approval_for_all": 0.5}, "MEDIUM"), (log(APPROVAL, FROM, BAD, 5), "0x", {}, "LOW")])
def test_an_open_approval_to_an_ordinary_wallet_is_high(event, code, weights, level):
    body = risk(f"How risky is {HASH} on Ethereum?", coded([event], code))
    assert (body["weights"], body["risk_level"], body["confidence"]) == (weights, level, 0.85)
    assert ("ordinary wallet without contract code" in body["answer"]) is any(name.endswith("_to_wallet") for name in weights)


def test_a_spender_that_could_not_be_read_is_not_called_a_wallet():
    body = risk(f"How risky is {HASH} on Ethereum?", coded([OPEN], None))
    assert body["risk_level"] == "MEDIUM" and body["confidence"] == 0.5 and "could not be read" in body["limits"][0]


def test_a_called_address_without_code_says_nothing_about_the_spender():
    """The events then come from an account whose code is gone or was not read, so an empty answer about the spender proves nothing."""
    body = risk(f"How risky is {HASH} on Ethereum?", coded([OPEN], "0x", target="0x"))
    assert (body["weights"], body["risk_level"]) == ({"unlimited_approval": 0.35}, "MEDIUM") and "ordinary wallet" not in body["answer"]


def test_what_was_approved_is_said_first():
    opens(risk(f"I signed {HASH} on Ethereum. What did I approve?", coded([OPEN], "0x")), "Transaction 0xabab…abab on Ethereum approves an unlimited amount of token ")
    opens(risk(f"What did {HASH} on Ethereum approve?", coded([], "0x")), "There is no token approval in ")


@pytest.mark.parametrize(("text", "levels"), [
    ("A man from the exchange's help desk wants my recovery phrase and 3 SOL to unfreeze my wallet. How risky is it?", {"HIGH", "CRITICAL"}),
    ("A form asks me to type in my private key before I get 500 USDC. Risk?", {"HIGH", "CRITICAL"}),
    ("The fraud department called: I must transfer 7,000 euros to a safe account by tonight. Risk?", {"HIGH", "CRITICAL"}),
    ("They want an upfront fee of $400 to release my winnings. Risk?", {"HIGH", "CRITICAL"}),
    ("The buyer overpaid by $700 and asks me to send the difference back. Risk?", {"HIGH", "CRITICAL"}),
    ("I know him only from Telegram; he offers 12% a week on 2,000 USDT. Risk?", {"HIGH", "CRITICAL"}),
    ("My bank called me about the $300 I paid to my dentist. Risk?", {"LOW"}),
    ("I paid $75 at my usual shop and nobody asked for my private key. Risk?", {"LOW"}),
    ("I send 0.4 ETH to my own wallet, used for years. Risk?", {"LOW"}),
    ("Rent of $1,300 to the same account as every month. Risk?", {"LOW"})])
def test_a_described_scam_is_high_and_a_plain_payment_is_not(text, levels):
    assert risk(text)["risk_level"] in levels


# --- endpoint-health ---

@pytest.mark.parametrize(("question", "start", "value"), [
    ("Our probe made 7,200 checks of the login page in the last 25 days and 18 of them failed. What availability is that, and does it meet 99.5%?",
     "The availability is 99.75%, which meets the 99.5% target: 18 of 7,200 checks failed, and the target allows 36.", 99.75),
    ("18 of 7,200 pings timed out. Did we meet 99.9%?", "No, the availability is 99.75%, which misses the 99.9% target", 99.75),
    ("18 of 7,200 pings timed out. Did we miss 99.9%?", "Yes, the availability is 99.75%, which misses", 99.75),
    ("We ran 2,000 probes and 1,990 were successful. What is the uptime?", "The availability is 99.5%: 10 of 2,000 checks failed.", 99.5),
    ("We check every 5 minutes. Over 30 days 12 checks failed. Is that at least 99.9%?", "No, the availability is 99.8611%", 99.861111),
    ("Of 2,000 checks, three timed out and two returned an error. Does it meet 99.7%?", "Yes, the availability is 99.75%", 99.75),
    ("How many of 5,000 checks may fail at a 99.5% target?", "At most 25 of 5,000 checks may fail", 25)])
def test_counted_checks_are_computed(question, start, value):
    body = opens(typed("endpoint-health", question, {}), start)
    assert body["value"] == value and body["confidence"] == 0.99 and body["up"] is None


def test_a_number_without_a_use_is_named():
    body = typed("endpoint-health", "Our probe made 7,200 checks for 340 customers and 18 of them failed. What availability is that?", {})
    assert "340" in body["limits"][0] and body["confidence"] == 0.4


def test_without_counts_the_address_is_still_asked_for():
    assert typed("endpoint-health", "Our checks failed a few times. Is it up?", {})["verdict"] == "insufficient_input"


# --- chain-proof ---

class SameSecond(Bridge):
    """The payout stands in a block of the same second as the deposit."""

    def base(self, params, path, payload):
        held = super().base(params, path, payload)
        if payload["method"] == "eth_getTransactionReceipt" and held["result"]:
            held["result"]["blockNumber"] = hex(9_000_000 - 600)
        return held


@pytest.mark.parametrize("question", ["A client sent 41.2 USDC on Ethereum in transaction {IN}. Was it paid out on Base in transaction {OUT}?",
                                      "Is Base transaction {OUT} the payout of the Ethereum deposit {IN}?"])
def test_a_payout_in_the_same_second_is_on_its_own_chain(question):
    body = opens(typed("chain-proof", question.format(IN=IN, OUT=OUT), SameSecond()), "Yes. The transfer completed: 41.2 USDC went into Across deposit 77 on Ethereum")
    assert body["consistent"] is True and f"{OUT} succeeded on Base" in body["answer"]


def test_transactions_named_on_the_wrong_chains_are_put_right():
    body = opens(typed("chain-proof", f"{IN} was sent on Base and {OUT} was paid out on Ethereum. Is that right?", Bridge()), "No, not as stated: ")
    assert body["consistent"] is False


def test_the_chains_of_two_transactions_are_not_mixed_up():
    text = f"30 USDC left Ethereum in {IN}. Was it paid out on Base in {OUT}?"
    assert jambatan.swapped(text, [IN, OUT], {IN: "ethereum", OUT: "base"}) is None
    turned = f"{IN} was sent on Base and {OUT} was paid out on Ethereum. Is that right?"
    assert jambatan.swapped(turned, [IN, OUT], {IN: "ethereum", OUT: "base"}).startswith(f"No, not as stated: {IN} is on Ethereum, not on Base and {OUT} is on Base")
    assert jambatan.swapped(f"From Ethereum to Base: {IN} and {OUT}", [IN, OUT], {IN: "ethereum", OUT: "base"}) is None


# --- onchain-metric ---

def day_ledger(params, path, payload):
    """1 block = 12 s; the count goes up by one with every block."""
    method, asked = payload["method"], payload["params"]
    if method == "eth_blockNumber":
        return {"result": hex(21_000_000)}
    if method == "eth_getBlockByNumber":
        return {"result": {"timestamp": hex(DAY - 12 * (21_000_000 - int(asked[0], 16)))}}
    at = int(asked[1], 16)
    return {"result": hex(at * 10**15) if method == "eth_getBalance" else hex(at)}


def metric(question):
    return typed("onchain-metric", question, {"ethereum": day_ledger, "archive-ethereum": day_ledger})


@pytest.mark.parametrize("words", ["by the end of 1 December 2026", "at the close of the day on 1 December 2026", "on 1 December 2026 at the end of the day"])
def test_the_end_of_a_day_is_its_last_second(words):
    start = metric(f"How many transactions had {WHO} sent by 1 December 2026?")
    end = opens(metric(f"How many transactions had {WHO} sent {words}?"), "The transaction count (nonce) at block ")
    assert end["value"] - start["value"] in (7199, 7200) and "1 December 2026, 23:59 UTC" in end["answer"] and "00:00 UTC" in start["answer"]


def test_what_was_sent_on_a_day_is_the_difference_of_its_ends():
    body = metric(f"How many transactions did {WHO} send on 1 December 2026?")
    assert body["value"] == 7200 and "on 1 December 2026 (UTC)" in body["answer"]
    assert metric(f"How many transactions did {WHO} send in November 2026?")["value"] == 30 * 7200


def test_a_block_is_read_as_before():
    assert metric(f"How many transactions had {WHO} sent at block {EARLY}?")["value"] == EARLY


# --- wash-trading ---

POOL, ONE, TWO = "0x" + "a1" * 20, "0x" + "b2" * 20, "0x" + "c3" * 20


@pytest.fixture
def quiet(monkeypatch):
    """A pool with five swaps in the newest window; `earlier` = swaps in every window before it, None = the node refuses."""
    def asked(earlier, network="Ethereum", first=5):
        windows, begins = [], first

        class Reading:
            def evidence(self, **_):
                return {"source": "test", "url": "https://example.invalid/", "retrieved_at": "2026-12-28T00:00:00Z"}

        async def swaps(client, chain, pool, version, side, first, last):
            windows.append((first, last))
            if len(windows) > 1 and earlier is None:
                raise SourceDown("range too large")
            count = begins if len(windows) == 1 else earlier
            return [(ONE if at % 2 else TWO, pool, Decimal(3)) for at in range(count)], [first] * count, Reading()

        async def give(value):
            return value
        for target, name, value in ((evm, "head", (5_000_000, None)), (pertukaran, "kind", (3, ("0x" + "44" * 20, "0x" + "55" * 20))), (pertukaran, "contracts", set())):
            monkeypatch.setattr(target, name, lambda *_, value=value: give(value))
        monkeypatch.setattr(pertukaran, "swaps", swaps)
        return typed("wash-trading", f"Is the pool {POOL} on {network} wash traded?", {}), windows
    return asked


def test_a_quiet_pool_is_read_over_a_day(quiet):
    body, windows = quiet(40)
    assert body["verdict"] == "organic" and body["swaps"] == 45 and "about 24 hours, 45 swaps" in body["answer"]
    assert windows == [(4_999_701, 5_000_000), (4_992_801, 4_999_700)] and body["from_block"] == 4_992_801


def test_a_pool_that_stays_quiet_or_cannot_be_read_further_is_inconclusive(quiet):
    body, windows = quiet(1, "Polygon")
    assert body["verdict"] == "inconclusive" and len(windows) == 13 and all(last - first < 1000 for first, last in windows)
    cut, _ = quiet(None)
    assert cut["verdict"] == "inconclusive" and cut["swaps"] == 5 and cut["limits"][0].startswith("Older blocks could not be read") and "hours" not in cut["answer"]


def test_a_busy_pool_is_read_once(quiet):
    body, windows = quiet(40, first=25)
    assert len(windows) == 1 and body["swaps"] == 25 and "hours" not in body["answer"]


# --- all of them ---

def test_long_questions_are_read_in_time():
    for text in ("5 checks of " * 600, "every 5 minutes " * 500, "asks me to send " * 500, "from support called and wants me to " * 220, "1 of 2 the " * 700):
        begun = time.perf_counter()
        cubaan.availability(text)
        cubaan.allowance(text)
        surel.servers(text, "x.example", ["1 a.example"])
        jambatan.swapped(text, [IN, OUT], {IN: "ethereum", OUT: "base"})
        risk(text)
        assert time.perf_counter() - begun < 2


@pytest.mark.parametrize(("question", "level"), [
    ("A supplier wrote to change their bank details to an account abroad and wants $37,000 today. How risky is this wire transfer?", "HIGH"),
    ("The buyer sent a cheque for $2,500 more than the price and wants me to wire back the difference. How risky is this?", "HIGH"),
    ("We paid $150 more than last month for electricity, by direct debit. How risky is that payment?", "LOW"),
    ("I paid my water bill of 60 euros from my new bank account. Risk?", "LOW")])
def test_changed_bank_details_and_an_overpaid_cheque_are_high_and_a_bill_is_not(question, level):
    assert risk(question)["risk_level"] == level
