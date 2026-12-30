"""The six services of wave 2, part 2: rules that the golden cases do not show, and faults found while building them."""

import asyncio
import json

import pytest

from app import run
from teras import katalog, kodproduk, kolam, stok, tindih
from ukur.rakaman import Replay


def ask(name, question, drop=(), client=None, **params):
    params |= {"question": question} if question else {}
    return asyncio.run(run(katalog.live()[name], params, client or Replay(name, drop)))


class Source(Replay):
    """Replies written in the test: {part of the address: JSON or a status}."""

    def __init__(self, replies):
        super().__init__()
        self.replies, self.asked = replies, []

    async def _http(self, method, url, headers, body):
        self.asked.append(url)
        for part, reply in self.replies.items():
            if part in url:
                return (reply, b"{}") if isinstance(reply, int) else (200, json.dumps(reply).encode())
        raise OSError("no reply written")


# --- product-code ---------------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("read", "text", "ok"),
    [
        (kodproduk.gtin, "96385074", True),
        (kodproduk.gtin, "036000291452", True),
        (kodproduk.gtin, "00012345600012", True),
        (kodproduk.gtin, "036000291453", False),
        (kodproduk.gtin, "12345", False),
        (kodproduk.isbn, "0-8044-2957-X", True),
        (kodproduk.isbn, "9780306406157", True),
        (kodproduk.isbn, "4006381333931", False),
        (kodproduk.imei, "490154203237518", True),
        (kodproduk.imei, "490154203237581", False),
        (kodproduk.imei, "49015420323751", None),
        (kodproduk.vin, "1M8GDM9AXKP042788", True),
        (kodproduk.vin, "WVWZZZ1JZ3W386752", None),
        (kodproduk.vin, "1M8GDM9AXKP04278O", False),
    ],
)
def test_check_digits(read, text, ok):
    assert read(text).ok is ok


def test_every_single_wrong_digit_is_found():
    for place in range(13):
        for digit in "0123456789":
            text = "4006381333931"[:place] + digit + "4006381333931"[place + 1 :]
            assert kodproduk.gtin(text).ok is (text == "4006381333931")


@pytest.mark.parametrize(
    ("code", "office", "special"),
    [
        ("4006381333931", "Germany", None),
        ("300450449108", "United States and Canada (drugs)", None),
        ("8991234567890", "Indonesia", None),
        ("2012345678900", None, "a number for use inside one shop or region"),
        ("1401234567890", None, None),
    ],
)
def test_prefix(code, office, special):
    assert kodproduk.prefix(kodproduk.Code("GTIN", code, True, ""))[1:] == (office, special)


def test_a_valid_number_is_not_called_authentic():
    body = ask("product-code", "Is the product with EAN 4006381333931 authentic?")
    assert body["authentic"] is None and body["verdict"] == "Inconclusive" and body["confidence"] <= 0.5 and "copied" in body["answer"]


@pytest.mark.parametrize("question", ["Is this Nike Air Max a replica?", "Is my Nike Air Max fake or is it a replica?", "The Nike Air Max is not a replica. Is it genuine?"])
def test_a_question_is_no_warning_sign(question):
    assert ask("product-code", question)["authentic"] is None


def test_price_alone_is_a_sign_only_when_it_is_low():
    assert ask("product-code", "Is a Rolex Submariner selling for $400 real? The retail price is $9,100.")["authentic"] is False
    assert ask("product-code", "Is a Rolex Submariner selling for $8,000 real? The retail price is $9,100.")["authentic"] is None


def test_an_amount_or_a_date_is_no_product_number():
    assert kodproduk.codes("We paid $1,234,567.89 on 2026-12-25 for order 123456789012345678.")[0] == []


def test_a_register_that_is_down_is_named():
    body = ask("product-code", "Is the product with UPC 898940001016 recalled?", drop=("saferproducts",))
    assert "did not answer: CPSC" in body["answer"] and body["recalled"] is False


def test_a_brand_and_model_apart_in_a_title_still_match():
    row = {"RecallNumber": "1", "Title": "Peloton Recalls Tread Treadmills", "RecallDate": "2021-05-05T00:00:00", "URL": "https://example.com"}
    other = row | {"RecallNumber": "2", "Title": "Peloton Recalls Bikes"}
    client = Source({"saferproducts": [row, other], "api.fda.gov": 404})
    body = ask("product-code", "Has the Peloton Tread been recalled?", client=client)
    assert [notice["title"] for notice in body["recall_notices"]] == [row["Title"]] and body["answer"].startswith("Recall notices")
    assert "did not answer" not in body["answer"]  # 404 is how openFDA says that nothing matches


@pytest.mark.parametrize(
    "question", ["Is this Gucci belt authentic? Seller asks $45, normal price $450.", "I paid $1,200 for a Hermes Birkin that normally retails for $12,000. Real?"]
)
def test_ways_to_write_a_low_price(question):
    assert ask("product-code", question)["authentic"] is False


@pytest.mark.parametrize("title", ["Samsung Recalls Galaxy Note7 Smartphones", "Samsung Recalls Galaxy Note 7 Smartphones"])
def test_a_model_number_with_or_without_a_space(title):
    row = {"RecallNumber": "1", "Title": title, "RecallDate": "2016-09-15T00:00:00", "URL": "https://example.com"}
    assert len(ask("product-code", "Was the Samsung Galaxy Note 7 recalled?", client=Source({"saferproducts": [row], "api.fda.gov": 404}))["recall_notices"]) == 1


def test_a_real_barcode_is_a_question_about_the_number():
    assert ask("product-code", "Is UPC 012345678905 a real barcode?")["answer"].startswith("Yes: the GTIN")


# --- defi-yield -----------------------------------------------------------------------------------------------------------------------------
def row(project, symbol, chain, tvl, base, reward=None, **more):
    return {
        "pool": f"{project}-{symbol}-{chain}-{tvl}",
        "project": project,
        "symbol": symbol,
        "chain": chain,
        "poolMeta": None,
        "tvlUsd": tvl,
        "apyBase": base,
        "apyReward": reward,
        "apy": (base or 0) + (reward or 0),
        "apyMean30d": None,
        "exposure": "single",
        "ilRisk": "no",
    } | more


POOLS = [
    row("aave-v3", "USDC", "Base", 5e7, 3.5),
    row("aave-v3", "USDC", "Ethereum", 4e8, 3.51),
    row("sparklend", "USDS", "Ethereum", 3e8, None, 5.0),
    row("sparklend", "USDS", "Ethereum", 1e8, 3.18),
    row("current", "SUI", "Sui", 1e7, 9.0),
    row("sky-lending", "SUSDS", "Ethereum", 3e9, 3.8),
    row("tiny", "USDC", "Base", 1e4, 900.0),
    row("mix", "USDC", "Base", 2e7, 4.0, 2.0),
    row("pair", "USDC", "Base", 2e7, 50.0, ilRisk="yes"),
]


def yields(question, **params):
    return ask("defi-yield", question, client=Source({"yields.llama.fi": {"data": POOLS}}), **params)


def test_rewards_are_kept_apart_from_the_base_yield():
    body = yields("What does the mix USDC pool on Base pay?", project="mix")
    assert (body["supply_apy"], body["reward_apy_pct"], body["total_apy_pct"]) == (400, 2.0, 6.0) and "reward tokens" in body["answer"]


def test_a_pool_with_a_base_yield_comes_before_a_larger_reward_pool():
    assert yields("How much does Spark pay on USDS?")["supply_apy"] == 318


def test_a_common_word_is_no_protocol():
    body = yields("Current Sky sUSDS savings rate?")
    assert body["project"] == "sky-lending" and body["supply_apy"] == 380


def test_best_yield_ignores_tiny_pools_and_pairs():
    body = yields("What is the best USDC yield on Base?")
    assert body["project"] == "mix" and body["confidence"] <= 0.5


def test_small_letters_are_read_for_everyday_assets():
    body = yields("aave v3 usdc ethereum apy")
    assert (body["symbol"], body["chain"], body["supply_apy"]) == ("USDC", "Ethereum", 351)


def test_a_chain_called_after_a_coin():
    pools = [row("venus-core-pool", "USDT", "BSC", 1e8, 2.4), row("lista-lending", "BNB", "BSC", 2e8, 0.2)]
    body = ask("defi-yield", "Venus USDT rate on BNB Chain", client=Source({"yields.llama.fi": {"data": pools}}))
    assert (body["project"], body["symbol"], body["supply_apy"]) == ("venus-core-pool", "USDT", 240)
    body = ask("defi-yield", "What does Venus pay on BNB Chain?", client=Source({"yields.llama.fi": {"data": pools}}))
    assert body["project"] == "venus-core-pool" and "No asset was recognised" in body["answer"]


def test_markets_with_different_rates_are_less_certain():
    pools = [row("kamino-lend", "USDC", "Solana", 2e8, 8.0, poolMeta="Vault"), row("kamino-lend", "USDC", "Solana", 1e8, 3.0, poolMeta="Main")]
    body = ask("defi-yield", "Kamino USDC lending rate on Solana", client=Source({"yields.llama.fi": {"data": pools}}))
    assert body["confidence"] == 0.7 and "different rates" in body["answer"]


def test_an_asset_that_is_not_recognised_is_said():
    assert "No asset was recognised" in yields("What does Aave v3 pay on Zork on Base?")["answer"]


def test_a_bridged_dollar_is_found_under_its_new_name():
    pools = [row("aave-v3", "USDT", "Ethereum", 5e8, 3.0), row("aave-v3", "USDT0", "Polygon", 1e7, 2.0)]
    assert ask("defi-yield", "USDT rate on Aave v3 on Polygon?", client=Source({"yields.llama.fi": {"data": pools}}))["supply_apy"] == 200


def test_a_parameter_that_is_not_understood_is_not_dropped():
    body = yields("", project="aave-v3", symbol="USDC", chain="Atlantis")
    assert body["verdict"] == "not_found" and body["supply_apy"] is None


def test_chain_names_that_hold_another_name():
    pools = [kolam.Pool("", "p", "X", chain, "", 1, 1, None, 1, None, True, False) for chain in ("Robinhood Chain", "Base", "Base Two")]
    assert kolam.chains("the pool on Base Two", pools, {}) == {"Base Two"} and kolam.chains("on base", pools, {}) == {"Base"}


# --- text-overlap ---------------------------------------------------------------------------------------------------------------------------
def test_fingerprints_find_a_shared_piece_of_the_promised_length():
    gram, window = 12, 6
    shared = "abcdefghijklmnopqrstuvwxyz"[: gram + window - 1]  # winnowing promises a hit from this length on
    assert tindih.fingerprints("111122223333" + shared, gram, window) & tindih.fingerprints(shared + "999988887777", gram, window)


def test_overlap_counts_words_once():
    assert tindih.covered("a b c d e f".split(), "a b c d e x b c d e f".split(), 4) == 6
    assert tindih.shared_runs("x a b c d e".split(), "a b c d e".split(), 4) == [(1, 0, 5)]


def test_the_question_after_the_last_text_is_not_part_of_it():
    body = ask("text-overlap", "Text A: Rain fell on the old stone bridge all night. Text B: Rain fell on the old stone bridge all night. Is text B plagiarized?")
    assert body["overlap_pct"] == 100 and body["checked_words"] == 9


def test_which_text_is_checked():
    original, copy = "Rain fell on the old stone bridge all night", "He wrote that rain fell on the old stone bridge while everyone in town was asleep"
    for question in (
        f'Is "{copy}" copied from "{original}"?',
        f'The original is "{original}" and the essay says "{copy}". Plagiarism?',
        f'Compare "{copy}" with the original "{original}".',
    ):
        assert ask("text-overlap", question)["checked_words"] == len(copy.split()), question


def test_a_citation_is_mentioned():
    text = 'Text A: "Rain fell on the old stone bridge all night." Text B: "Rain fell on the old stone bridge all night." The passage is '
    assert "quotation, not plagiarism" in ask("text-overlap", text + "properly cited.")["answer"]
    assert "quotation, not plagiarism" not in ask("text-overlap", text + "not properly cited.")["answer"]


# --- fare-rules -----------------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(("hours", "days", "refund"), [(24, 7, True), (25, 7, False), (24, 6, False), (1, 300, True)])
def test_both_limits_of_the_24_hour_rule(hours, days, refund):
    body = ask("fare-rules", f"Non-refundable ticket on a US airline, booked {hours} hours ago, departing in {days} days. Can I cancel for a refund?")
    assert body["refundable"] is refund and bool(body["evidence"]) is refund


def test_a_flight_outside_the_united_states_is_a_condition():
    body = ask("fare-rules", "I bought a non-refundable ticket 2 hours ago for a flight in 3 weeks. Can I get my money back?")
    assert body["refundable"] is True and "provided that" in body["answer"] and body["confidence"] <= 0.5


@pytest.mark.parametrize(("kind", "moved", "refund"), [("domestic", 3, True), ("domestic", 2, False), ("international", 5, False), ("international", 6, True)])
def test_a_moved_flight(kind, moved, refund):
    assert ask("fare-rules", f"The airline moved my {kind} US flight by {moved} hours. My fare is non-refundable. Do I get a refund?")["refundable"] is refund


def test_a_delay_between_the_two_limits_depends_on_the_route():
    body = ask("fare-rules", "Flight delayed 5 hours, nonrefundable economy ticket, Chicago to London. Refund?")
    assert body["refundable"] is None and body["answer"].startswith("It depends") and body["confidence"] <= 0.5


def test_booked_yesterday_may_still_be_inside_the_window():
    body = ask("fare-rules", "Booked yesterday evening, flying next month, nonrefundable. Refund possible?")
    assert body["refundable"] is False and "fewer than 24 hours" in body["answer"] and body["confidence"] <= 0.5


@pytest.mark.parametrize("words", ["Non-ref fare", "Fare where cancellation is not permitted", "Fare, no refunds"])
def test_ways_to_write_non_refundable(words):
    assert ask("fare-rules", f"{words}, change fee USD 200. Can I change it?")["refundable"] is False


def test_the_cost_of_a_change_comes_first_when_asked():
    body = ask("fare-rules", "I want to change my flight. Original fare $300, new fare $380, change fee $50. Total cost?")
    assert body["change_cost"] == 130 and body["answer"].startswith("The change costs USD 130.00")


def test_a_penalty_in_percent():
    body = ask("fare-rules", "I need to cancel my $500 ticket, 40% cancellation penalty. What is refunded?")
    assert body["refund_amount"] == 300 and body["cancellation_fee"] == 200


def test_changes_for_an_amount_and_a_dearer_flight():
    body = ask("fare-rules", "My fare allows changes for $99. The new flight is $45 more. How much will I pay in total?")
    assert body["change_cost"] == 144 and body["answer"].startswith("The change costs USD 144.00")


def test_no_changes_comes_first_when_a_change_is_asked():
    assert ask("fare-rules", "Saver fare: no changes, no refunds. Can I change the date?")["answer"].startswith("No changes are permitted")


def test_my_own_cancellation_is_not_the_airlines():
    assert ask("fare-rules", "I cancelled my flight with United yesterday. The ticket is non-refundable. Is a refund due?")["refundable"] is False


def test_a_fare_name_is_called_usual_not_checked():
    body = ask("fare-rules", "Is a basic economy ticket refundable?")
    assert body["refundable"] is False and "Usually" in body["answer"] and body["confidence"] <= 0.5


def test_a_question_is_no_condition():
    assert ask("fare-rules", "Is my ticket refundable? The change fee is $50.")["refundable"] is None
    assert ask("fare-rules", "Is it refundable or non-refundable? The change fee is $50.")["refundable"] is None


def test_an_amount_without_a_label_is_named():
    body = ask("fare-rules", "Non-refundable ticket, change fee $50, and then there is $33 of something.")
    assert "33.00" in body["answer"] and body["confidence"] <= 0.5


# --- bin-stock ------------------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(("position", "now"), [(49, True), (50, True), (51, False)])
def test_reorder_at_the_point(position, now):
    assert ask("bin-stock", f"SKU A-1: {position} units on hand, reorder point 50. Reorder?")["reorder_now"] is now


def test_a_number_without_a_label_is_named_and_costs_confidence():
    body = ask("bin-stock", "SKU A-1: 300 units on hand, 17 blue.")
    assert body["quantity"] == 300 and body["limits"][0].startswith("Not used") and "17" in body["limits"][0] and body["confidence"] <= 0.5


def test_two_figures_for_the_same_stock_are_not_silently_chosen():
    assert ask("bin-stock", "SKU A-1: 300 units on hand, on hand 280.")["confidence"] <= 0.5


def test_codes_dates_and_times_are_no_stock():
    read = stok.read("On 2026-12-20 at 14:30 bin 7 held 55 units on hand of SKU 90210.")
    assert [stock.figures for stock in read.places.values()] == [{"on_hand": 55}] and read.sku == "90210" and read.unread == []


def test_a_warehouse_without_figures_is_named():
    body = ask("bin-stock", "Warehouse A has 120 units and Warehouse B has 80 units.", warehouse="Warehouse C", sku="X1")
    assert "no figure for Warehouse C" in body["answer"] and body["confidence"] <= 0.5


@pytest.mark.parametrize(
    ("demand", "lead", "point"),
    [("10 units per day", "3 weeks", 210), ("70 units per week", "5 days", 50), ("300 units per month", "1 month", 300), ("10 units per day", "3-week", 210)],
)
def test_units_of_time(demand, lead, point):
    assert ask("bin-stock", f"We sell {demand}, lead time {lead}, and have 40 units on hand. Reorder?")["reorder_point"] == point


def test_more_shipped_than_there_was_is_not_certain():
    body = ask("bin-stock", "SKU A-1: 200 units on hand, 1,000 shipped.")
    assert body["quantity"] == -800 and body["confidence"] <= 0.5 and "misread" in body["answer"]


def test_a_figure_right_after_the_warehouse():
    assert ask("bin-stock", "Warehouse A: 100, Warehouse B: 250, Warehouse C: 75. Total inventory of SKU Z-1?")["quantity"] == 425


def test_a_reorder_point_without_a_stock_figure():
    assert ask("bin-stock", "Reorder point for demand of 12 per day, lead time 10 days and safety stock of 30?")["value"] == 150


def test_days_of_cover():
    assert ask("bin-stock", "Average inventory 200, sold 1000 per year. How many days of stock?")["answer"].startswith("The stock lasts 73 days")


def test_an_order_that_cannot_be_met():
    assert "30 short" in ask("bin-stock", "We have 90 widgets in stock; a customer needs 120. Can we fulfil it?")["answer"]


# --- vuln-triage ----------------------------------------------------------------------------------------------------------------------------
def advisory(score=None, chance=None, exploited=False, rows=None):
    metrics = (
        {"cvssMetricV31": rows or [{"source": "nvd@nist.gov", "type": "Primary", "cvssData": {"baseScore": score, "vectorString": "CVSS:3.1/x"}}]} if score or rows else {}
    )
    listed = [{"cveID": "CVE-2026-11111", "dateAdded": "2026-01-01", "dueDate": "2026-01-22", "requiredAction": "Patch."}] if exploited else []
    return Source(
        {
            "nvd.nist.gov": {"vulnerabilities": [{"cve": {"metrics": metrics, "descriptions": [{"lang": "en", "value": "A flaw."}]}}]},
            "known_exploited": {"vulnerabilities": listed},
            "epss": {"data": [{"cve": "CVE-2026-11111", "epss": str(chance), "percentile": "0.5", "date": "2026-12-24"}] if chance is not None else []},
            "cveawg": {"containers": {"cna": {"metrics": []}}},
        }
    )


@pytest.mark.parametrize(
    ("score", "chance", "exploited", "asset", "priority"),
    [
        (5.0, 0.01, True, "", "P1"),
        (7.0, 0.5, False, "", "P1"),
        (6.9, 0.5, False, "", "P3"),
        (9.0, 0.01, False, "", "P2"),
        (7.0, 0.1, False, "", "P2"),
        (7.0, 0.09, False, "", "P3"),
        (6.9, 0.09, False, "", "P4"),
        (5.0, 0.01, True, "on an isolated test server", "P2"),
        (9.0, 0.01, False, "on a production server", "P1"),
        (6.9, 0.01, False, "in a sandbox", "P4"),
        (9.0, 0.01, False, "on a server that is not internet-facing", "P3"),
        (9.0, 0.01, False, "on a non-production server", "P2"),
    ],
)
def test_priority_table(score, chance, exploited, asset, priority):
    assert ask("vuln-triage", f"How urgent is CVE-2026-11111 {asset}?", client=advisory(score, chance, exploited))["priority"] == priority


def test_the_score_of_the_nvd_wins_over_the_vendors():
    rows = [
        {"source": "vendor", "type": "Secondary", "cvssData": {"baseScore": 4.0, "vectorString": "v"}},
        {"source": "nvd@nist.gov", "type": "Primary", "cvssData": {"baseScore": 8.0, "vectorString": "n"}},
    ]
    assert ask("vuln-triage", "CVE-2026-11111", client=advisory(chance=0.01, rows=rows))["cvss_base_score"] == 8


def test_a_question_for_the_score_gets_the_score_first():
    assert ask("vuln-triage", "What is the CVSS base score of CVE-2026-11111?", client=advisory(8.0, 0.01))["answer"].startswith(
        "The CVSS v3.1 base score of CVE-2026-11111 is 8"
    )


def test_no_score_yet_is_said_and_not_ranked():
    body = ask("vuln-triage", "CVE-2026-11111", client=advisory())
    assert body["priority"] is None and body["cvss_base_score"] is None and "cannot be ranked" in body["answer"]


def test_a_silent_nvd_falls_back_to_the_cve_record():
    client = advisory(7.5, 0.01)
    client.replies |= {
        "nvd.nist.gov": 503,
        "cveawg": {"containers": {"cna": {"providerMetadata": {"shortName": "vendor"}, "metrics": [{"cvssV3_1": {"baseScore": 7.5, "vectorString": "x"}}]}}},
    }
    body = ask("vuln-triage", "CVE-2026-11111", client=client)
    assert body["cvss_base_score"] == 7.5 and "Not read, because it did not answer: NVD" in body["answer"] and body["confidence"] <= 0.5


def test_a_silent_exploited_list_is_not_read_as_not_exploited():
    body = ask("vuln-triage", "CVE-2021-44228", drop=("known_exploited",))
    assert body["ranking"][0]["known_exploited"] is None and "not on the CISA" not in body["answer"] and body["confidence"] <= 0.5


def test_more_cves_than_the_limit_are_named():
    body = ask("vuln-triage", " ".join(f"CVE-2026-1111{n}" for n in range(1, 8)), client=advisory(7.5, 0.01))
    assert "Not looked up: CVE-2026-11116, CVE-2026-11117" in body["answer"]
