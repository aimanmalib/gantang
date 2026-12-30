"""More shapes of question the node asks in its epochs, in words of our own: invoices line by line, fee schedules, stated shares of a volume, alerts. No network."""
import asyncio
import datetime as dt
import json
from decimal import Decimal

import pytest

from app import run
from teras import amaranpakej, invoisbaris, invoiskata, invoispesanan, jadualfi, katalog, pakej, patahbaris, pindahan, tandacuci
from teras.klien import SourceDown
from ukur.rakaman import Replay

LIVE = katalog.live()
FACTS = LIVE["dependency-cve"].entry["options"]["evidence"]
TODAY = dt.date(2026, 12, 30)


class Silent(Replay):
    """No source answers: a reply that needs none is the same without them."""

    async def _http(self, method, url, headers, body):
        raise SourceDown("not asked")


class Osv(Replay):
    """OSV with the replies given: {part of the request: body}."""

    def __init__(self, replies):
        super().__init__("dependency-cve")
        self.replies = replies

    async def _http(self, method, url, headers, body):
        sent = f"{url} {(body or b'').decode()}"
        held = next((reply for part, reply in self.replies.items() if part in sent), None)
        return (200, json.dumps(held).encode()) if held is not None else (404, b"{}")


def said(service, question, client=None, **params):
    return asyncio.run(run(LIVE[service], {"question": question, **params}, client or Silent(service)))


# --- invoices line by line ---

LINES = "Invoice KL-20 has lines 10 x lamps at 20.00; 4 x desks 2 m at 150.00, plus 10% VAT. There is no purchase order. "


@pytest.mark.parametrize(("ledger", "good", "gap", "words"), [
    ("880.00", True, 0, "ledger shows 880.00"), ("880.01", True, 0, "one cent"), ("880.02", False, .02, "0.02 too much"),
    ("800.00", False, 80, "VAT, which is missing from the ledger"), ("960.00", False, 80, "VAT, which is counted twice"),
    ("220.00", False, 660, "line for desks 2 m, which is missing"), ("1,100.00", False, 220, "line for lamps, which is counted twice"),
    ("836.00", False, 44, "2 units of lamps at 20.00 with VAT"), ("808.00", False, 72, "two digits changed places"), ("870.00", False, 10, "10.00 too little.")])
def test_the_lines_are_worked_out_and_the_difference_is_named(ledger, good, gap, words):
    body = said("invoice-match", f"{LINES}Ledger entry for the invoice: {ledger}. Does it tie out?", invoice="KL-20", ledger=ledger)
    assert (body["reconciled"], body["discrepancy"]) == (good, gap) and words in body["answer"], body["answer"]


@pytest.mark.parametrize(("paid", "words"), [
    ("880.00 on 3 May 2026", "payment of 880.00 settles it"), ("400.00 on 3 May 2026 and 480.00 on 9 May 2026", "payments of 880.00 settle it"),
    ("880.00 on 3 May 2026. The bank confirms the payment of 880.00", "payments of 880.00 settle it"), ("700.00", "leaves 180.00 open"), ("900.00", "is 20.00 too much")])
def test_the_payments_are_added_up(paid, words):
    assert words in said("invoice-match", f"{LINES}Ledger entry: 880.00. Payments posted: {paid}. Does it tie out?", invoice="KL-20")["answer"]


def test_a_payment_that_fits_the_invoice_shows_which_side_is_wrong():
    body = said("invoice-match", f"{LINES}Ledger entry: 808.00. Payments posted: 880.00 on 2 May 2026. Does it tie out?", invoice="KL-20")
    assert not body["reconciled"] and "ledger entry is the one to correct" in body["answer"]


@pytest.mark.parametrize("more", ["Freight 25.00. ", "A deposit of 80.00 was paid. ", "The prices include VAT. ",
                                  "Purchase order 7 agrees. ", "It weighs 12 tonnes. ", "Plus 5% tax. ", "The goods receipt says that one lamp was missing. "])
def test_a_figure_without_a_part_leaves_the_question_to_the_general_reading(more):
    question = f"{LINES.replace('There is no purchase order. ', '')}{more}Ledger entry: 880.00. Does it tie out?"
    assert invoisbaris.read(question, {"invoice": "KL-20", "ledger": ""}) is None


def test_two_currencies_are_not_added_up():
    held = {"invoice": "KL-20", "ledger": ""}
    question = f"{LINES}Ledger entry: 880.00 EUR. Does it tie out?"
    assert invoisbaris.read(question, held).code == "EUR" and invoisbaris.read(question.replace("150.00", "150.00 USD"), held) is None


@pytest.mark.parametrize("told", ["We paid $300. The ledger balance is $500", "We paid 3 months. The ledger shows $800", "Payment of $300 made, ledger: $500 outstanding"])
def test_a_part_payment_is_left_to_the_general_reading(told):
    question = "The invoice is for 20 hours at $40 per hour. "
    assert invoisbaris.read(f"{question}{told}.", {}) is None and invoisbaris.read(f"{question}The ledger shows $800.", {}) is not None


def test_a_table_and_a_discount():
    held = invoisbaris.read("Invoice T-9: | item | qty | unit price | | cable | 40 | 3.25 | | plug | 25 | 1.80 | less 10% discount, plus 20% VAT; ledger shows 189.00.", {})
    assert [(row.item, row.count) for row in held.rows] == [("cable", 40), ("plug", 25)] and invoisbaris.worked(held)[2] == 189
    assert invoiskata.told(held)[0]
    later = invoiskata.told(held._replace(ledger=held.ledger / Decimal("0.9")))
    assert not later[0] and "the discount, which the ledger leaves out" in later[2]


def test_the_ledger_amount_may_come_as_a_parameter():
    assert invoisbaris.read(f"{LINES}Does it tie out?", {"invoice": "KL-20", "ledger": "880.00"}).ledger == 880
    assert invoisbaris.read(f"{LINES}Does it tie out?", {"invoice": "KL-20", "ledger": "GL-4"}) is None


@pytest.mark.parametrize(("table", "size"), [("| a | b | | 1 | 2 | | 3 | 4 |", 3), ("| a | b |\n|---|---|\n| 1 | 2 |", 2), ("| a | b | | 1 |", 0), ("no table", 0)])
def test_the_rows_of_a_table_that_was_run_together(table, size):
    assert len(patahbaris.rows(table)) == size


AGREED = ("PO Z-9 prices $17 per scanned box and $12 per courier run. "
          "Receipt R12 verifies five boxes scanned. Four courier runs completed, plus one failed run, free under the PO.")


@pytest.mark.parametrize(("asked", "good", "gap"), [("133", True, 0), ("145", False, 12), ("130.50", False, 2.5)])
def test_prices_of_an_agreement_times_the_counts_of_a_receipt(asked, good, gap):
    body = said("invoice-match", f"Reconcile invoice KT-20 with ledger AP-7. Invoice: KT-20 for USD {asked}. {AGREED}", invoice="KT-20", ledger="AP-7")
    assert (body["reconciled"], body["discrepancy"]) == (good, gap) and "one failed run" in body["answer"]


def test_two_counts_for_one_price_are_not_guessed():
    assert invoisbaris.read(f"Invoice KT-20 for USD 133. {AGREED} Six boxes were delivered.", {"invoice": "KT-20"}) is None


ORDERS = ("Invoice KV-7 covers PO-81 and PO-82. PO-81: 40 boxes of gloves at $12.50. PO-82: 27 boxes of masks at $9.20. GR-19 shows {} and {} boxes. "
          "KV-7 lists {} boxes at ${} and {} boxes at $9.20, total ${}.")


@pytest.mark.parametrize(("figures", "over", "words"), [
    ((40, 27, 40, "12.50", 27, "748.40"), 0, "Yes, every line matches"), ((40, 27, 40, "12.50", 72, "1,162.40"), 414, "PO-82 (boxes of masks) does not match"),
    ((40, 25, 40, "12.50", 27, "748.40"), 18.4, "25 received"), ((40, 27, 40, "13.00", 27, "768.40"), 20, "order price 12.50"),
    ((40, 27, 40, "12.50", 27, "750.40"), 2, "the total is wrong")])
def test_each_order_against_its_own_billed_line(figures, over, words):
    body = said("invoice-match", ORDERS.format(*figures) + " Which PO line fails to match?", invoice="KV-7")
    assert body["discrepancy"] == over and body["reconciled"] is (over == 0) and words in body["answer"], body["answer"]


def test_orders_and_billed_lines_that_do_not_pair_are_left_alone():
    assert invoispesanan.read(ORDERS.format(40, 27, 40, "12.50", 27, "748.40").replace(" and 27 boxes at $9.20", ""))[0] == []
    assert invoispesanan.read(ORDERS.format(40, 27, 40, "12.50", 27, "748.40").replace("shows 40 and 27 boxes", "shows 67 boxes"))[0] == []
    assert invoispesanan.read(ORDERS.format(40, 27, 40, "12.50", 27, "748.40").replace(", total", ", 3 boxes at $4.00, total"))[0] == []


def test_a_price_below_the_order_is_named_too():
    body = said("invoice-match", ORDERS.format(40, 27, 40, "12.00", 27, "728.40") + " Which PO line fails to match?", invoice="KV-7")
    assert not body["reconciled"] and "the invoice price is 12.00 and the order price 12.50" in body["answer"]


def test_naming_the_difference_puts_the_amount_first():
    body = said("invoice-match", "Invoice A-12 is USD 2,500.00; the ledger shows USD 2,300.00. Identify the discrepancy.")
    assert body["answer"].startswith("The discrepancy is USD 200.00: ") and "could not be placed" not in body["answer"]


# --- fares ---

RULE = "Change rule: EUR 45 if made 10 or more days before departure, otherwise EUR 110, plus any fare difference. "


@pytest.mark.parametrize(("day", "fare", "cost", "fee"), [(4, 90, 45, 45), (5, 90, 110, 110), (4, 95, 50, 45), (4, 80, 45, 45), (13, 100, 120, 110)])
def test_the_day_decides_the_change_fee(day, fare, cost, fee):
    body = said("fare-rules", f"{RULE}Porto to Prague leaves 14 June 2026, fare EUR 90. I change on {day} June 2026 to a flight costing EUR {fare}. What do I pay?")
    assert (body["change_cost"], body["change_fee"]) == (cost, fee) and body["answer"].startswith(f"You pay EUR {cost:.2f}"), body["answer"]
    assert f"({day} June to 14 June 2026)" in body["rules"][0] and "14 June" not in body["answer"]


def test_the_dearer_flight_may_be_told_as_so_much_more():
    body = said("fare-rules", f"{RULE}Porto to Prague leaves 14 June 2026. I change on 4 June 2026 and the new flight costs EUR 30 more. What do I pay?")
    assert body["change_cost"] == 75


def test_a_change_after_departure_or_without_a_day_is_not_priced():
    for text in ("leaves 14 June 2026. I change on 16 June 2026", "leaves in summer. I change soon"):
        assert "change_cost" not in said("fare-rules", f"{RULE}Porto to Prague {text}. What do I "
                                                       f"pay?") or "You pay" not in said("fare-rules", f"{RULE}It {text}. What do I pay?")["answer"]


BANDS = "Cancellation fee: more than 60 days before departure USD 50; 30 to 60 days USD 100; less than 30 days USD 200. "


@pytest.mark.parametrize(("days", "back"), [(61, 590), (60, 540), (30, 540), (29, 440)])
def test_the_edges_of_a_cancellation_schedule(days, back):
    assert said("fare-rules", f"{BANDS}My fare is USD 640 and I cancel {days} days before departure. What refund is due?")["refund_amount"] == back


@pytest.mark.parametrize(("text", "share"), [("up to 30 days before departure", 100), ("from 29 to 7 days", 50), ("within 7 days", 0)])
def test_a_schedule_of_refunds_in_percent(text, share):
    kind, tiers = jadualfi.schedule("Cancellation: 100% refund up to 30 days before departure, 50% from 29 to 7 days, nothing within 7 days.")
    assert kind == "cancel" and next(tier for tier in tiers if tier.said == text).share == share and not any(tier.fee for tier in tiers)


def test_otherwise_may_stand_for_the_early_days_and_a_refund_for_what_comes_back():
    kind, tiers = jadualfi.schedule("Change fee: EUR 90 if less than 14 days before departure, otherwise EUR 30.")
    assert kind == "change" and [jadualfi.applies(tiers, days * 24).money for days in (13, 14, 200)] == [90, 30, 30]
    body = said("fare-rules", "Cancellation: 100% refund up to 30 days before departure, 30% from 29 to 7 days, nothing within 7 days. "
                              "My fare is USD 400 and I cancel 10 days before departure. What refund is due?")
    assert body["refund_amount"] == 120


def test_two_rules_for_one_day_are_not_chosen_between():
    tiers = jadualfi.schedule("Change fee: EUR 45 at least 10 days before departure, EUR 60 at least 20 days before departure.")[1]
    assert jadualfi.applies(tiers, 15 * 24).money == 45 and jadualfi.applies(tiers, 25 * 24) is None


def test_a_price_without_its_condition_is_not_a_schedule():
    assert jadualfi.schedule("Changes cost EUR 45, EUR 60 if made 10 or more days before departure, otherwise EUR 110.") == (None, [])


@pytest.mark.parametrize(("text", "verdict"), [
    ("Advance purchase 14 days. Ticket issued 1 March 2026 for departure 15 March 2026.", "fare_rule_met"), ("Advance purchase 14 days. Ticket issued 2 March 2026 "
        "for departure 15 March 2026.", "fare_rule_broken"),
    ("Minimum stay Saturday night. Outbound Friday 9 October 2026, return Sunday 11 October 2026.", "fare_rule_met"),
    ("Minimum stay Saturday night. Outbound Monday 5 October 2026, return Saturday 10 October 2026.", "fare_rule_broken"),
    ("Maximum stay 30 days. Outbound 1 October 2026, return 1 November 2026.", "fare_rule_broken"),
    ("Maximum stay 30 days. Outbound 1 October 2026, return 31 October 2026.", "fare_rule_met"), ("Minimum stay 3 days. Outbound 1 October 2026, return 4 "
        "October 2026.", "fare_rule_met")])
def test_advance_purchase_and_length_of_stay(text, verdict):
    assert said("fare-rules", f"Fare rule: {text} Does the ticket comply?")["verdict"] == verdict


def test_an_airline_cancellation_names_both_rules_and_a_short_delay_none():
    body = said("fare-rules", "A non-refundable ticket is cancelled by the airline; the passenger declines rebooking. Must the airline refund?")
    assert body["refundable"] and "14 CFR part 260" in body["answer"] and "261/2004" in body["answer"]
    body = said("fare-rules", "Non-refundable ticket, international route: the airline moved the flight by 5 hours. Must it refund?")
    assert body["refundable"] is False and "from 6 hours" in body["answer"]


def test_a_bare_fare_code_is_answered_for_what_was_asked():
    body = said("fare-rules", "Under booking 'QRT456' with fare basis 'M14', what are the rules for checked baggage and changes?", fare="M14")
    assert body["verdict"] == "unknown" and body["answer"].startswith("The baggage allowance and the change fee of fare basis M14 cannot be told")


# --- volume that went round ---

@pytest.mark.parametrize(("text", "share"), [
    ("24h volume $2,000,000 across 900 trades, of which $1,300,000 moved in circular loops among 9 affiliated wallets, median trade $210.", 65),
    ("Liquidity $90,000. Volume was $400,000. Of that $20,000 came from round trips.", 5),
    ("The exchange reports $40 million of volume. $26 million comes from accounts that match their own orders.", 65),
    ("Sales were worth 1,300 ETH; 260 sales worth 1,105 ETH are between wallets funded from the same "
     "address.", 85), ("12% of the $3,000,000 volume is round trips between two desks.", 12)])
def test_a_share_that_the_question_states(text, share):
    assert float(tandacuci.looped(text)[0]) == share


@pytest.mark.parametrize("text", [
    "The top 2 wallets account for 92% of the volume and trade back and forth.", "Volume $400,000, of which $20,000 was not "
        "circular.", "Volume $400,000, fees $900, and $20,000 in circular trades, $7,000 in others.",
    "Is $20,000 of the $400,000 volume circular?", "Volume $400,000 and liquidity $90,000 with circular trades.",
    "Volume $400,000, of which $20,000 comes from accounts controlled by one person."])
def test_no_share_is_made_up(text):
    assert tandacuci.looped(text) is None


def test_the_buyer_and_the_seller_of_a_table_keep_their_sides():
    assert pindahan.parse("| buyer | seller | volume | | Q | P | 100 | | R | Q | 80 |")[0] == [("P", "Q", 100), ("Q", "R", 80)]


def test_arrows_without_spaces_are_read():
    assert pindahan.parse("P->Q 100, Q\u2192P 80.")[0] == [("P", "Q", 100), ("Q", "P", 80)]


def test_a_party_that_is_said_to_be_unrelated_stays_out():
    text = "A = 0xaa11 (relay, affiliated), B = 0xbb22 (affiliated), C = 0xcc33 (not affiliated). A -> B 100, B -> C 50."
    assert tandacuci.cluster(text, ["A", "B", "C"]) == ["A", "B"]


def test_what_affiliated_wallets_trade_among_themselves_is_counted():
    body = said("wash-trading", "Trades: P -> Q 100, Q -> R 80, X -> P 120. Wallets P, Q and R belong to one affiliated cluster. Is it wash trading?")
    assert body["wash_volume_pct"] == 60 and body["verdict"] == "wash_trading" and "No closed loop" in body["answer"]
    body = said("wash-trading", "Trades: P -> Q 100, Q -> R 80, X -> P 120. Wallets P, Q and R are not related. Is it wash trading?")
    assert body["wash_volume_pct"] == 0


# --- alerts ---

@pytest.mark.parametrize(("count", "verdict"), [(0, "Secure"), (1, "Needs changes"), (4, "Needs changes"), (5, "Insecure"), (40, "Insecure")])
def test_the_rule_in_the_question_gives_the_verdict(count, verdict):
    assert amaranpakej.by_rule("Verdict rule: 0 advisory = Secure; 1 to 4 = Needs changes; 5 or more = Insecure. List them.", count)[0] == verdict
    assert amaranpakej.by_rule("Rule: none = Secure; up to 4 = Needs changes; more than 4 = Insecure.", max(count, 1))[0] == (verdict if count else "Needs changes")


def test_half_a_rule_is_no_rule():
    assert amaranpakej.by_rule("5 or more = Insecure.", 7) is None and amaranpakej.by_rule("0 = Secure; 5 or more = Insecure.", 3) is None


HIT = {"id": "GHSA-2222-3333-4444", "aliases": ["CVE-2020-1111"], "affected": [{"package": {"name": "foo", "ecosystem": "npm"},
       "ranges": [{"events": [{"introduced": "0"}, {"fixed": "1.4.0"}]}]}]}


@pytest.mark.parametrize(("question", "listed", "start"), [
    ("Is foo@1.2.0 affected by CVE-2020-1111?", True, "Yes: foo 1.2.0 is affected"), ("Is foo@1.4.0 affected by CVE-2020-1111?", False, "No: foo 1.4.0 is not affected"),
    ("A scan flags GHSA-2222-3333-4444 on foo@1.4.0. Is this a false positive?", False, "Yes, it is a false positive"),
    ("A scan flags GHSA-2222-3333-4444 on foo@1.2.0. Is this a false positive?", True, "No, it is not a false positive"),
    ("Alert GHSA-9999-8888-7777 on foo@1.2.0, affected versions: before 1.3. Is the alert valid?", False, "Yes, the alert is valid: foo 1.2.0 is affected by "
        "GHSA-9999-8888-7777, because 1.2.0 is before 1.3, by"),
    ("Alert GHSA-9999-8888-7777 on foo@1.2.0, vulnerable up to and including 1.2.0. Is the alert valid?", False, "Yes, the alert is valid"),
    ("Alert GHSA-9999-8888-7777 on foo@1.3.1, vulnerable up to 1.3.0. Is the alert valid?", False, "No, the alert is not valid"),
    ("foo@1.2.0 only runs in tests and is never loaded in production. Is CVE-2020-1111 reachable?", True, "No, not by the facts given, although the version is affected")])
def test_one_named_advisory(question, listed, start):
    body = said("dependency-cve", question, Osv({'"version": ': {"vulns": [HIT] if listed else []},
                                                 "/vulns/CVE-2020-1111": {"id": "CVE-2020-1111", "aliases": ["GHSA-2222-3333-4444"]},
                                                 "/vulns/GHSA-2222-3333-4444": HIT}))
    assert body["answer"].startswith(start), body["answer"]
    assert (body["verdict"] == "Not affected") is start.startswith(("No:", "Yes, it is", "No, the"))


def test_the_fix_is_the_next_one_up_and_signs_wait_for_the_question():
    events = [{"introduced": "0"}, {"fixed": "1.0.5"}, {"introduced": "1.1.0"}, {"fixed": "1.4.0"}]
    hit = HIT | {"affected": [HIT["affected"][0] | {"ranges": [{"events": events}]}]}
    body = said("dependency-cve", "foo@1.2.0 is never loaded in production. Is foo@1.2.0 affected by GHSA-2222-3333-4444?",
                Osv({'"version": ': {"vulns": [hit]}, "/vulns/GHSA-2222-3333-4444": hit}))
    assert body["answer"].startswith("Yes: foo 1.2.0 is affected") and "Upgrade to 1.4.0" in body["answer"]


def test_a_sign_for_the_attack_leaves_the_package_affected():
    body = said("dependency-cve", "foo@1.2.0 is never loaded in production, but a test request bypassed the login. Is CVE-2020-1111 reachable?",
                Osv({'"version": ': {"vulns": [HIT]}}))
    assert "not by the facts given" not in body["answer"]


def test_an_unknown_advisory_leaves_the_list_of_the_version():
    body = said("dependency-cve", "Is foo@1.2.0 affected by CVE-2020-9999?", Osv({'"version": ': {"vulns": [HIT]}}))
    assert body["answer"].startswith("1 known vulnerability in foo 1.2.0 (CVE-2020-1111)")


def test_osv_is_asked_twice():
    class Slow(Osv):
        asked = 0

        async def _http(self, *args):
            self.asked += 1
            if self.asked == 1:
                raise OSError("no reply")
            return await super()._http(*args)
    assert said("dependency-cve", "Review foo@1.2.0", Slow({'"version": ': {"vulns": [HIT]}}))["vulnerability_count"] == 1


def test_one_package_written_twice_is_one():
    rule = LIVE["dependency-cve"].entry["options"]
    assert len(pakej.packages("django==4.2.0 Is Django 4.2.0 safe?", rule)[0]) == 1


@pytest.mark.parametrize(("question", "shown"), [
    ("A scan reports a traversal, but the path is normalized and GET /../x returned 403. Was the traversal demonstrated?", False),
    ("A scan reports an open store; a tester logged in without a password. Is the finding confirmed?", True),
    ("A scan reports an injection and the injected command succeeded. Was it demonstrated?", True),
    ("A scan reports a bypass; the request returned 49 but the route is disabled. Was the bypass demonstrated?", False),
    ("A scan reports a bypass on Tuesday. Was the bypass demonstrated?", None), ("What does a scan of an injection with input validated cost?", None)])
def test_a_finding_told_in_words(question, shown):
    held = amaranpakej.described(question, FACTS)
    assert (held and held[0]) is shown


@pytest.mark.parametrize(("code", "cwe"), [
    ("res.setHeader('Access-Control-Allow-Origin', req.headers.origin); res.setHeader('Access-Control-Allow-Credentials', 'true')", "CWE-942"),
    ("return open('/srv/' + request.args['name']).read()", "CWE-22"), ("requests.get(request.args.get('url'))", "CWE-918"),
    ("jwt.decode(token, options={'verify_signature': False})", "CWE-347"),
    ("res.setHeader('Access-Control-Allow-Origin', 'https://app.example.com'); res.setHeader('Access-Control-Allow-Credentials', 'true')", None),
    ("res.setHeader('Access-Control-Allow-Origin', req.headers.origin)", None), ("open('config.json')", None), ("requests.get('https://example.com')", None)])
def test_weaknesses_in_code_with_their_reason(code, cwe):
    body = said("dependency-cve", f"Review: {code}")
    assert (cwe in body["answer"] and "high severity" in body["answer"]) if cwe else body["verdict"] == "insufficient_input"
