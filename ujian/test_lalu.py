"""Questions about the past: which block or day a text names, and what gas-fee, wallet-balance, tvl and grid-price answer for it (decision D61)."""

import asyncio
import datetime as dt
import io
import json
import re
import zipfile

import pytest

from app import run
from servis import mail_auth, wallet_balance
from teras import angkagas, katalog, klien, lalu, llama, pasaran, resitteks, tanda
from teras.ambang import decided
from teras.klien import Client, Reading, SourceDown
from teras.nisbah import stated
from ujian import pantas
from ujian.test_emas import ask
from ukur.rakaman import FOLDER, Recorder

CASES = json.loads((FOLDER.parent / "emas" / "tx-receipt.json").read_text(encoding="utf-8"))

NOW = dt.datetime(2026, 12, 26, 20, tzinfo=dt.UTC)
HOLDER = "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"
BUILT = katalog.live() | katalog.spare()


def at(*parts):
    return dt.datetime(*parts, tzinfo=dt.UTC)


@pytest.mark.parametrize(
    ("text", "block"),
    [
        ("base fee in Ethereum block 21,000,000?", 21000000),
        ("at block number 0x1406f40", 21000000),
        ("block #19426587", 19426587),
        ("the fee at block 21000000. Answer in gwei", 21000000),
        ("block 21000000.5", None),
        ("block_number: 5", 5),
        ("after 20 blocks", None),
        ("block 20 gwei", None),
        ("in the last 5 minutes", None),
        (f"balance of {HOLDER}", None),
    ],
)
def test_a_block_number(text, block):
    past = lalu.asked(text, NOW)
    assert (past.block if past else None) == block


@pytest.mark.parametrize(
    ("text", "moment", "timed"),
    [
        ("2025-01-01T12:30:00Z", at(2025, 1, 1, 12, 30), True),
        ("on 1 March 2025 at 14:00 UTC", at(2025, 3, 1, 14), True),
        ("March 1, 2025", at(2025, 3, 1), False),
        ("at 14:00 UTC on 2025-03-01", at(2025, 3, 1, 14), True),
        ("timestamp 1735689600", at(2025, 1, 1), True),
        ("3 days ago", at(2026, 12, 23), False),
        ("yesterday", at(2026, 12, 25), False),
        ("on 06/15/2025", at(2025, 6, 15), False),
        ("on 15/06/2025 at 14:00 UTC", at(2025, 6, 15, 14), True),
        ("last Friday", at(2026, 12, 25), False),
        ("last Saturday", at(2026, 12, 19), False),
        ("at the end of 2024", at(2024, 12, 31, 23, 59, 59), True),
        ("2025-01-01 at 12:00+02:00", at(2025, 1, 1, 10), True),
        ("as of 2025/06/30 6 pm", at(2025, 6, 30, 18), True),
        ("in March 2025", at(2025, 3, 31), False),
        ("during 2023", at(2023, 12, 31), False),
    ],
)
def test_a_past_moment(text, moment, timed):
    past = lalu.asked(text, NOW)
    assert (past.moment, past.has_time) == (moment, timed)


@pytest.mark.parametrize("text", ["now", "today", "on 2026-12-26", "on 1 January 2027", "in December 2026", "in 2026", "what is it"])
def test_the_present_and_the_future_are_no_past(text):
    assert lalu.asked(text, NOW) is None


@pytest.mark.parametrize(
    ("given", "chain"),
    [
        ("eth", "ethereum"),
        ("ETH", "ethereum"),
        ("Ethereum (mainnet)", "ethereum"),
        ("eip155:1", "ethereum"),
        ("56", "bsc"),
        ("BNB Chain", "bsc"),
        ("arb", "arbitrum"),
        ("OP Mainnet", "optimism"),
        ("Base mainnet", "base"),
        ("dogechain", None),
        ("", None),
    ],
)
def test_a_chain_written_as_a_symbol_or_a_number(given, chain):
    """Regression: "eth" in the parameter was answered with "not a chain this service reads"."""
    assert lalu.chain_in("", given) == chain


def test_a_symbol_in_a_question_is_a_coin_not_a_chain():
    assert lalu.chain_in("how much ETH and BNB is that?") is None


@pytest.mark.parametrize(
    ("text", "gwei"),
    [
        ("base fee 12.5 gwei and priority fee 1.5 gwei", "14"),
        ("a transfer uses 21,000 gas at 30 gwei", "30"),
        ("What is 20000000000 wei in gwei?", "20"),
        ("eth_gasPrice returned 0x4a817c800", "20"),
        ("Was gas above 20 gwei at block 21000000?", None),
        ("What is the gas price?", None),
        ("tip of 2 gwei?", None),
    ],
)
def test_figures_that_a_question_gives(text, gwei):
    found = angkagas.given(text, 21000)
    assert (str(found.gwei.normalize()) if found else None) == (gwei if gwei != "20" and gwei != "30" else {"20": "2E+1", "30": "3E+1"}[gwei])


def test_a_fee_from_the_figures_of_the_question():
    body = ask("gas-fee", {"question": "How much does a transaction using 65,000 gas cost at 30 gwei if ETH is $3,000?"})
    assert body["answer"] == "The fee is 0.00195 ETH, which is $5.85: 65,000 gas at 30 gwei." and body["confidence"] == 0.99 and body["evidence"] == []


def test_a_question_about_the_base_fee_gets_no_tip():
    both, base = (ask("gas-fee", {"question": f"What was the {what} on Ethereum at block 21,000,000?"}) for what in ("gas price", "base fee"))
    assert base["answer"] == "The base fee was 18.19 gwei."
    assert both["gas_price_gwei"] == pytest.approx(base["gas_price_gwei"] + both["priority_tip_gwei"])


@pytest.mark.parametrize(
    ("params", "answer"),
    [
        ({"question": "Did vitalik.eth hold more than 100 ETH on Ethereum?"}, "No, vitalik.eth (0xd8dA…6045) holds 5.992277 ETH on Ethereum at block 26,711,174."),
        ({"address": HOLDER, "chain": "eth", "question": "ETH balance at block 18000000?"}, f"{HOLDER} held 3,933.801547 ETH on Ethereum at block 18,000,000."),
        ({"address": f"{HOLDER} (Vitalik)", "chain": "ETH", "question": "ETH balance at block 18000000?"}, f"{HOLDER} held 3,933.801547 ETH on Ethereum at block 18,000,000."),
        ({"question": "balanceOf returned 2500000000 and decimals is 6. What is the USDC balance?"}, "The balance is 2,500 USDC."),
        ({"question": "A wallet holds 1500000000000000000 wei. What is its balance in ETH?"}, "The balance is 1.5 ETH."),
    ],
)
def test_wallet_answers(params, answer):
    assert ask("wallet-balance", params)["answer"] == answer


def test_a_raw_token_figure_without_its_decimals_is_not_converted():
    assert wallet_balance.raw_figure(katalog.Ask("The raw balance is 2500000000 PEPE", {}, {})) is None


@pytest.mark.parametrize("silent", [True, False])
def test_one_node_without_the_old_state_is_not_the_last_word(silent):
    """An archive node that has no state answers null or an error; the next node is asked."""

    class Nodes(Client):
        asked = ()

        async def rpc(self, source, method, params, mark=None):
            self.asked += (source,)
            if source == "archive-ethereum" and not silent:
                raise SourceDown("missing trie node")
            return None if source == "archive-ethereum" else "0x5", Reading(source, source, "https://a.example", b"", "2026-12-26T00:00:00Z")

    client = Nodes()
    result, reading = asyncio.run(lalu.read(client, "ethereum", "eth_getBalance", [HOLDER, "0x1"], past=True))
    assert (result, reading.source, client.asked) == ("0x5", "archive-ethereum-2", ("archive-ethereum", "archive-ethereum-2"))


def test_tvl_of_a_past_day_and_of_two_days():
    day = ask("tvl", {"question": "What was the TVL of Lido on 1 January 2025?"})
    assert day["answer"] == "Lido: $32.21 billion on 1 January 2025." and day["as_of"] == "2025-01-01T00:00:00Z"
    two = ask("tvl", {"question": "How did Lido's TVL change between 1 January 2025 and 2 January 2025?"})
    assert two["answer"].startswith("The total value locked in Lido was $32.21 billion on 1 January 2025 and $") and [row["as_of"][:10] for row in two["readings"]] == [
        "2025-01-01",
        "2025-01-02",
    ]
    chain = ask("tvl", {"question": "What was Aave's TVL on Base on 2025-06-01?"})
    assert "Aave on Base: $512.86 million on 1 June 2025" in chain["answer"] and chain["tvl_usd"] > chain["chain_tvl_usd"]


def test_a_history_with_a_hole_gives_no_old_figure():
    days = [[at(2025, 1, 1).timestamp(), 5.0], [at(2025, 1, 9).timestamp(), 7.0]]
    assert llama.on_day(days, at(2025, 1, 2))[0] == 5.0 and llama.on_day(days, at(2025, 1, 6)) is None and llama.on_day(days, at(2024, 1, 1)) is None


def test_a_long_history_is_kept_short():
    body = {
        "tvl": [{"date": 1, "totalLiquidityUSD": 2}],
        "tokens": ["x" * 1000],
        "chainTvls": {"Base": {"tvl": [{"date": 1, "totalLiquidityUSD": 1}], "tokens": []}, "Base-borrowed": {"tvl": []}, "staking": {"tvl": []}},
    }
    assert json.loads(llama.slim_history(json.dumps(body).encode())) == {"all": [[1, 2]], "on": {"Base": [[1, 1]]}}
    with pytest.raises(SourceDown):
        llama.slim_history(b"<html>")


@pytest.mark.parametrize(
    ("question", "start"),
    [
        ("Is it above $10 billion?", "Yes, the value"),
        ("Is it below $10 billion?", "No, the value"),
        ("Was it at least 12 billion?", "Yes, the value"),
        ("Is it at most 12 billion?", "Yes, the value"),
        ("Did it hold for more than 30 days?", "The value"),
        ("What is it, above all?", "The value"),
    ],
)
def test_a_limit_opens_with_yes_or_no(question, start):
    assert decided(question, {"answer": "The value is 12.", "value": 12e9})["answer"].startswith(start)


# --- grid-price ---


@pytest.mark.parametrize(
    ("params", "answer"),
    [
        (
            {"node_or_zone": "TH_NP15_GEN-APND", "interval_start": "2025-06-01T14:00:00Z", "question": "CAISO day-ahead LMP for this interval?"},
            "The day-ahead price for CAISO node TH_NP15_GEN-APND at 2025-06-01 07:00 Pacific time was $27.59 per MWh.",
        ),
        (
            {"question": "SP15 day-ahead price 1 June 2025, hour ending 19"},
            "The day-ahead LMP for CAISO node TH_SP15_GEN-APND in the hour ending 19:00 Pacific time on 2025-06-01 was $43.65 per MWh.",
        ),
        (
            {"question": "Was the SP15 day-ahead price above $50 on 2025-06-01 at 6 pm?"},
            "No, the day-ahead price for CAISO node TH_SP15_GEN-APND at 2025-06-01 18:00 Pacific time was $43.65 per MWh.",
        ),
        (
            {"node_or_zone": "N.Y.C.", "interval_start": "2025-06-01T14:00:00-04:00", "question": "NYISO day-ahead LBMP"},
            "The day-ahead price for NYISO zone N.Y.C. at 2025-06-01 14:00 New York time was $18.14 per MWh.",
        ),
        (
            {"question": "What was the day-ahead price in Estonia on 2025-11-01 at 12:00 UTC?"},
            "The day-ahead price for the Nord Pool area Estonia at 2025-11-01 14:00 Tallinn time was €58.86 per MWh.",
        ),
        ({"question": "Energy component is 32.10, congestion -1.5, losses 0.85. What is the LMP?"}, "The LMP is $31.45 per MWh."),
    ],
)
def test_grid_price_sentence(params, answer):
    assert ask("grid-price", params)["answer"] == answer


def test_a_small_word_is_no_country():
    assert pasaran.node_of("the fee, lt. and fi", {"fi": ["Finland"], "ee": ["Estonia"], "lt": ["Lithuania"]}) is None
    assert pasaran.node_of("price in FI", {"FI": ["Finland"]}) == "FI"


def archive(name, data):
    held = io.BytesIO()
    with zipfile.ZipFile(held, "w") as made:
        made.writestr(name, data)
    return held.getvalue()


def test_an_archive_is_opened_and_a_huge_one_is_not(monkeypatch):
    assert pasaran.opened(b"plain") == b"plain" and pasaran.opened(archive("20250601x.csv", "a,b"), "20250601") == b"a,b"
    with pytest.raises(SourceDown):
        pasaran.opened(archive("20250601x.csv", "a,b"), "20250602")
    monkeypatch.setattr(pasaran, "UNZIPPED", 2)
    with pytest.raises(SourceDown):
        pasaran.opened(archive("a.csv", "a,b"))


def test_a_source_with_a_gap_is_asked_one_at_a_time(monkeypatch):
    """CAISO answers 429 to a second request within five seconds."""

    class Slow(Client):
        waits, sent = (), 0

        async def _pause(self, seconds):
            self.waits += (round(max(seconds, 0), 1),)

        async def _http(self, method, url, headers, body):
            self.sent += 1
            return 200, b"x"

    monkeypatch.setattr(klien.time, "monotonic", lambda: 100.0)
    client = Slow()

    async def two():
        await asyncio.gather(*(client.fetch("caiso", params={"node": str(i)}) for i in range(2)))

    asyncio.run(two())
    assert client.waits == (0, 5.5) and client.sent == 2


def test_what_is_kept_of_one_address_does_not_replace_another_part():
    class Page(Client):
        async def _http(self, method, url, headers, body):
            return 200, b"one two"

    client = Page()

    async def parts():
        return [(await client.fetch("ecb", shrink=lambda body, i=i: body.split()[i], part=str(i))).body for i in range(2)]

    assert asyncio.run(parts()) == [b"one", b"two"]


# --- url-lists ---

RULE = BUILT["url-lists"].entry["options"]


@pytest.mark.parametrize(
    ("link", "host", "literal", "count"),
    [
        ("http://paypal-login.example/x", "paypal-login.example", None, 1),
        ("http://paypa1.example.com/", "paypa1.example.com", None, 1),
        ("https://www.paypal.co.uk/a", "www.paypal.co.uk", None, 0),
        ("https://applebees.com", "applebees.com", None, 0),
        ("https://apple.github.io/", "apple.github.io", None, 0),
        ("https://a.github.io/spotify-clone", "a.github.io", None, 1),
        ("http://www.paypal.com@evil.example/", "evil.example", None, 1),
        ("http://93.184.215.14/a.exe", "93.184.215.14", True, 1),
        ("http://93.184.215.14/a", "93.184.215.14", True, 0),
    ],
)
def test_signs_in_a_link(link, host, literal, count):
    assert len(tanda.signs(link, host, literal, RULE)) == count


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("VirusTotal shows 12 of 92 security vendors flagged http://a.example/3/4 as malicious", (12, 92)),
        ("0/90 engines detect https://a.example", (0, 90)),
        ("It was flagged by 3 vendors", (3, None)),
        ("detections: 5", (5, None)),
        ("Is https://a.example/5/90 safe?", None),
        ("Is it on any of 5 lists?", None),
    ],
)
def test_a_scan_result_in_the_question(text, found):
    assert tanda.scanned(text) == found


# --- a transaction that one node does not know (LS10, LS11) ---

TX = "0x5c504ed432cb51138bcf09aa5e8a410dd4a1e204ef84bfed1be16dfba1b22060"


class Pool(Client):
    """Nodes behind one address. `knows(source, call number, mark)` says whether the node that answers has the transaction."""

    def __init__(self, knows):
        super().__init__()
        self.knows, self.seen = knows, []

    async def fetch(self, source, *args, **more):
        return Reading(source, source, "https://a.example", b"", "2026-12-26T00:00:00Z")

    async def rpc(self, source, method, params, mark=None):
        reading = Reading(source, source, f"https://{source}.example", b"", "2026-12-26T00:00:00Z")
        if method == "eth_getTransactionByHash":
            self.seen.append((source, mark))
            known = self.knows(source, len(self.seen), mark)
            return {"from": HOLDER, "to": HOLDER, "value": "0x1", "gasPrice": "0x1", "blockNumber": "0x5"} if known else None, reading
        return {
            "eth_getTransactionReceipt": {"status": "0x1", "gasUsed": "0x5208", "effectiveGasPrice": "0x1", "logs": []},
            "eth_getBlockByNumber": {"timestamp": "0x55c42659"},
            "eth_blockNumber": "0x9",
        }.get(method, "0x"), reading


@pytest.mark.parametrize("service", ["tx-receipt", "tx-risk"])
def test_one_null_is_asked_again(service):
    """LS10, LS11: a node of the pool that is behind answered null for a transaction from 2015, and the reply said it does not exist."""
    question = {"question": f"What is the risk and status of transaction {TX} on Ethereum?"}
    client = Pool(lambda source, number, mark: number > 1)
    body = asyncio.run(run(BUILT[service], question, client))
    assert body["verdict"] == {"tx-receipt": "confirmed", "tx-risk": "LOW"}[service] and client.seen == [("ethereum", None), ("ethereum", 2)]
    client = Pool(lambda source, number, mark: source == "archive-ethereum-2")
    assert asyncio.run(run(BUILT[service], question, client))["verdict"] != "not_found"
    client = Pool(lambda *_: False)
    assert asyncio.run(run(BUILT[service], question, client))["verdict"] == "not_found"
    assert [source for source, _ in client.seen] == ["ethereum", "ethereum", "archive-ethereum", "archive-ethereum-2"]


@pytest.mark.parametrize(
    "part",
    ["block ", "2025-01-01 ", "12:00 ", "end of ", "5 gwei ", "1,000 ", "base fee ", "energy ", "SP15 ", "flagged by ", "5 of 5 ", "http://a", "0x", "wei 5 ", "result "],
)
def test_long_repeated_text_stays_quick(part):
    def work(text):
        lalu.asked(text, NOW)
        lalu.chain_in(text)
        angkagas.given(text, 21000)
        tanda.scanned(text)
        decided(text, {"answer": "The value is 1.", "value": 1})
        for name in ("wallet-balance", "grid-price"):
            asyncio.run(run(BUILT[name], {"question": text}, Pool(lambda *_: False)))
    pantas.within(2, work, pantas.filled(part))


LEDGER = "Invoice INV-31 is $12,500.00, credit memo CM-4 is $500.00. The ledger still shows {}. "


@pytest.mark.parametrize(
    ("ledger", "asked", "opens"),
    [
        ("$12,500.00", "Does the invoice reconcile?", "No"),
        ("$12,000.00", "Does the invoice reconcile?", "Yes"),
        ("$12,500.00", "Is there a mismatch?", None),
        ("$12,000.00", "Is there a discrepancy?", None),
        ("$12,500.00", "Were we overcharged?", None),
    ],
)
def test_an_invoice_question_that_asks_for_a_fault_gets_no_opposite_yes_or_no(ledger, asked, opens):
    answer = ask("invoice-match", {"question": LEDGER.format(ledger) + asked})["answer"]
    assert (answer.split(".")[0].split(",")[0] if re.match(r"(?:Yes|No)\b", answer) else None) == opens, answer


@pytest.mark.parametrize(
    ("text", "reserve", "supply"),
    [
        ("Issuer reports reserves of $110 billion and 105 billion tokens in circulation. What is the reserve ratio?", 110e9, 105e9),
        ("The attestation shows 2,050,000,000 in assets and 2,000,000,000 tokens outstanding.", 2.05e9, 2e9),
        ("Custodian balance 4,950 BTC; wrapped supply 5,000. Is it fully reserved?", 4950, 5000),
        ("Circulating supply is 5,000, reserves are 4,950.", 4950, 5000),
        ("Is WBTC backed 1:1?", None, None),
        ("What was the attested reserve of WBTC at block 21000000?", None, None),
        ("Does USDC hold at least 100% reserves?", None, None),
        ("Was TUSD fully backed on 2024-03-31 with 2,000 tokens issued?", None, None),
        ("Reserves of 105 million and supply of 100 million: what is the reserve ratio?", 105e6, 100e6),
        ("An issuer holds 1.2bn in treasuries and 300m in cash against 1.45bn tokens outstanding.", 1.5e9, 1.45e9),
        ("An issuer has 1.2bn in treasuries and 300m in cash against 1.45bn tokens outstanding.", 1.5e9, 1.45e9),
        ("Reserves of 1.5bn, of which 300m in cash, back 1.45bn tokens.", 1.5e9, 1.45e9),
        ("Reserves of 1.5bn and 1.45bn tokens. Last year it earned 40 million.", None, None),
        ("The reserve is 5 billion; 4 billion% is not a supply", None, None),
    ],
)
def test_a_reserve_and_a_supply_stated_in_the_question(text, reserve, supply):
    found = stated(text)
    assert (found and (float(found.reserve), float(found.supply))) == (reserve and (reserve, supply))


@pytest.mark.parametrize(
    ("question", "start"),
    [
        ("Acme has a 30-day return policy. I bought it 45 days ago. Can I still return it?", "No, 45 days is past the 30-day return window."),
        ("Zed's return window is 60 days. An item was returned 58 days after purchase. Is it eligible?", "Yes, 58 days is within the 60-day return window."),
        ("Zed takes returns within 2 weeks. How long do I have?", "The return window is 14 days."),
        ("Zed: I bought it 45 days ago. Can I still return it?", "No return policy of Zed is held here"),
    ],
)
def test_a_return_policy_stated_in_the_question(question, start):
    assert ask("return-window", {"retailer": "Zed", "question": question})["answer"].startswith(start)


def test_a_policy_stated_for_a_listed_shop_is_marked_as_stated():
    body = ask("return-window", {"retailer": "Target", "question": "Target's return window is 30 days for this item. I bought it 45 days ago. Is it too late?"})
    assert body["return_window_days"] == 30 and body["verified"] is False


@pytest.mark.parametrize(
    ("given", "kind", "use"),
    [("TXT", "TXT", None), ("mx record", "MX", None), ("DMARC", "TXT", "dmarc"), ("TXT (SPF)", "TXT", "spf"), ("dkim", "TXT", "dkim"), ("MTA-STS", "TXT", "mta-sts"),
     ("AAAA", "AAAA", None), ("TXT _dmarc", "TXT", "dmarc"), ("dmarc_policy", "TXT", "dmarc"), ("BOGUS", "", None), ("", "", None)],
)
def test_a_mail_record_named_by_its_use(given, kind, use):
    assert mail_auth.type_of(given) == (kind, use)


def test_a_record_name_written_in_full_is_the_name_looked_up():
    for asked, name in (("_dmarc.google.com", "_dmarc.google.com"), ("20230601._domainkey.google.com", "20230601._domainkey.google.com")):
        body = ask("mail-auth", {"domain": asked, "record_type": "TXT"})
        assert (body["lookup"]["name"], body["lookup_ok"], body["domain"]) == (name, True, "google.com")


def test_new_readings_never_replace_the_older_ones():
    held = Recorder()
    held.http = {"GET a": {"body": "new"}, "GET b": {"body": "new"}}
    held.keep({"recorded_at": "2026-12-26T10:00:00Z", "http": {"GET a": {"body": "old"}}})
    assert (held.http, held.started) == ({"GET a": {"body": "old"}, "GET b": {"body": "new"}}, dt.datetime(2026, 12, 26, 10, tzinfo=dt.UTC))


@pytest.mark.parametrize(
    ("carrier", "question", "start"),
    [
        ("UPS Ground", "UPS Ground quotes 1-5 business days. Shipped 2025-03-03, delivered 2025-03-10. In time?", "Yes, it took 5 business days, within the window of 1 to 5"),
        ("UPS Ground", "UPS Ground takes 1 to 5 business days. If shipped on 2025-03-03, when is it due?", "Shipped on 2025-03-03, a parcel"),
        ("UPS Ground", "The delivery window is 3 days. Shipped 2025-03-07, delivered 2025-03-11.", "No, it took 4 days, longer than the window of 3 days"),
        ("USPS Priority Mail", "Is USPS Priority Mail delivered in 2 days?", "USPS Priority Mail takes 2 to 3 days"),
        ("UPS Ground", "How long does UPS Ground take?", "No published delivery window of UPS Ground"),
    ],
)
def test_a_delivery_window_stated_in_the_question(carrier, question, start):
    assert ask("delivery-window", {"carrier": carrier, "question": question})["answer"].startswith(start)


@pytest.mark.parametrize(
    ("text", "block", "status"),
    [
        ('{"blockNumber": "0x10", "status": "0x1"}', 16, "confirmed"),
        ("block number: 19,426,587, status: failed", 19426587, "reverted"),
        ("| Block height | 5 |", 5, None),
        ("blockNumber 5 and blockNumber 6", None, None),
        ("What is the status of my transaction in block 5?", None, None),
        ("the status is unknown", None, None),
        ("Transaction 0x5c50 was successful in block 19,000,000.", 19000000, "confirmed"),
        ("Transaction 0x5c50 reverted in block 19000000.", 19000000, "reverted"),
        ("Was transaction 0x5c50 in block 19000000 successful?", None, None),
        ("It was confirmed or reverted in block 19000000.", None, None),
    ],
)
def test_a_receipt_quoted_in_the_question(text, block, status):
    held = resitteks.quoted(text)
    assert (held and (held["block"], held["status"])) == (block and (block, status))


@pytest.mark.parametrize(("chain", "said"), [("avalanche", "Confirmed: transaction"), ("solana", "Not enough input: a chain"), ("near", "Not enough input: a chain")])
def test_a_receipt_on_a_further_chain(chain, said):
    tx_hash = next(case["tx_hash_read"] for case in CASES if "tx_hash_read" in case)
    assert ask("tx-receipt", {"tx_hash": tx_hash, "chain": chain})["answer"].startswith(said)


def test_a_quoted_receipt_on_a_chain_that_is_not_read():
    question = f"Transaction 0x{'5c' * 32} was successful in block 7,000,000."
    body = ask("tx-receipt", {"question": question, "chain": "holesky"})
    assert (body["block_number"], body["status"], body["confidence"]) == (7000000, "confirmed", 0.5)
