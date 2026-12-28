"""Faults an independent reader found in the services that work from the words of the question: stock, SLA, shipments, parcels, fares, returns, orders,
invoices and product numbers. Each test holds a question of the same kind with other figures, its neighbours, and one that must stay as it was."""

import asyncio

import pytest

from app import run
from teras import gangguan, katalog, stok, tambang
from teras.tetapan import services
from ujian import pantas
from ukur.rakaman import Replay

BUILT = katalog.live() | katalog.spare()


class Holidays(Replay):
    """Public holidays written in the test; every other source is down."""

    async def _http(self, method, url, headers, body):
        if "nager" not in url:
            raise OSError("no reply written")
        year = url.rstrip("/").split("/")[-2]
        return 200, f'[{{"date": "{year}-01-01", "global": true}}, {{"date": "{year}-05-25", "global": true}}]'.encode()


def ask(name, question, client=None, **params):
    return asyncio.run(run(BUILT[name], params | {"question": question}, client or Replay(name)))


def said(name, question, client=None, **params):
    return ask(name, question, client, **params)["answer"]


# --- bin-stock ---
@pytest.mark.parametrize(("question", "quantity"), [
    ("The Oslo depot opened the week with 2,150 units of seal kit SK-90. We received 14 cases of 30 units, shipped 380 units and took back 25 customer returns. "
     "How many units are on hand now?", 2215),
    ("The shop opened on Tuesday with 90 units of SKU QQ-2 and we sold 25. How many are left?", 65),
    ("We started the month with 400 units of SKU QQ-2 and dispatched 150. How many remain?", 250),
    ("Started with 80 pallets, received 20, shipped 35. How many pallets remain?", 65)])   # the last one is as before
def test_the_opening_count_of_a_day_or_week_is_stock(question, quantity):
    assert ask("bin-stock", question)["quantity"] == quantity


RECORD = "Valve VX-310 in the Turin warehouse: 700 units on hand, 150 allocated, 500 on order. The reorder point is 900. "


@pytest.mark.parametrize(("question", "start"), [
    (f"{RECORD}Do we need to reorder now?", "No reorder needed: the stock position of 1,050 is above the reorder point 900."),
    (f"{RECORD}How many units are available?", "550 units of VX-310 are available in Turin warehouse, out of 700 on hand."),
    (f"{RECORD}How many units are on hand?", "700 units of VX-310 are on hand in Turin warehouse, 550 of them available."),
    ("SKU VX-1: 40 on hand, reorder point 90, maximum stock 300. How many should we order?", "Order 260 units to reach the target of 300"),
    ("We have 220 units of SKU RT-9 in stock and an order for 260. Can we fill the order?", "No, the 260 units needed cannot be supplied in full: 40 short."),
    ("We have 220 units of SKU RT-9 in stock and an order for 200. Can we fill the order?", "Yes, the 200 units needed can be supplied"),
    ("The system says 500 units of SKU AA-1 but we counted 470. What is the discrepancy?", "The count is 30 below the system figure of 500"),
    ("Do we have enough of SKU LL-4 (64 on hand, 10 reserved) to ship 60?", "No, the 60 units needed cannot be supplied in full: 6 short."),
    ("Warehouse A has 100 units and Warehouse B has 40 units of SKU X1. Can we fulfil an order of 120 units from a single warehouse?",
     "No, Warehouse A alone has 100, not enough.")])
def test_the_asked_fact_about_stock_comes_first(question, start):
    assert said("bin-stock", question).startswith(start)


# --- sla-math ---
@pytest.mark.parametrize(("question", "uptime", "met"), [
    ("Last month our search service handled 6.5 million requests, of which 4,160 failed. The availability target is 99.95%. Was the target met?", 99.936, False),
    ("Out of 2.5 million API calls in November, 2,000 returned errors. SLA 99.9%. Did we meet it?", 99.92, True)])
def test_rounded_request_counts_are_read_and_called_rounded(question, uptime, met):
    body = ask("sla-math", question)
    assert (body["uptime_pct"], body["compliant"], body["confidence"]) == (uptime, met, 0.5)
    assert any("rounded" in line for line in body["limits"])


def test_a_share_of_failed_requests_is_no_target():
    body = ask("sla-math", "Of 4 million requests, 0.02% failed. Did we meet 99.95%?")
    assert (body["uptime_pct"], body["sla_target_pct"], body["compliant"]) == (99.98, 99.95, True)


def test_requests_without_failures_are_not_turned_into_minutes():
    assert ask("sla-math", "We had 5 million requests last month. SLA 99.9%. Did we meet it?")["verdict"] == "insufficient_input"
    assert said("sla-math", "How many failed requests does a 99.9% SLA allow out of 5 million requests?").startswith("A 99.9% SLA allows 5,000 failed requests")


@pytest.mark.parametrize(("period", "days"), [
    ("the second quarter of 2026", 91), ("the third quarter of 2026", 92), ("the first quarter of 2024", 91), ("Q3", 92), ("the first half of 2026", 181), ("Q3 2026", 92)])
def test_a_part_of_the_year_is_not_the_whole_year(period, days):
    body = ask("sla-math", f"In {period} we had outages of 1 hour 20 minutes and 45 minutes. The contract guarantees 99.95%. Was it kept?")
    assert body["period_minutes"] == days * 1440 and body["downtime_minutes"] == 125 and body["confidence"] == 0.99


@pytest.mark.parametrize(("question", "down", "met"), [
    ("Our contract promises 99.5% monthly uptime and scheduled maintenance does not count as downtime. In April 2026 the service was down for 3 hours 10 minutes "
     "unplanned, and there were 5 hours of scheduled maintenance. Did it meet the SLA?", 190, True),
    ("Downtime was 45 minutes in May 2026, including 30 minutes of planned maintenance that is excluded by the contract. SLA 99.95%. Did we meet it?", 15, True),
    ("45 minutes of outage in May 2026, excluding scheduled maintenance of 2 hours. SLA 99.9%. Was it met?", 45, False)])
def test_maintenance_that_does_not_count_is_left_out(question, down, met):
    body = ask("sla-math", question)
    assert (body["downtime_minutes"], body["compliant"], body["confidence"]) == (down, met, 0.99) and "maintenance left out" in body["answer"]


@pytest.mark.parametrize("text", ["40 minutes of downtime and 60 minutes of planned maintenance",
                                  "Maintenance is excluded. Down for 2 hours and 30 minutes of planned maintenance"])
def test_maintenance_that_is_not_clear_stays_a_doubt(text):
    rule = next(entry["options"]["reading"] for entry in services() if entry["name"] == "sla-math")
    assert gangguan.without_upkeep(text, rule) == (text, 0, 0)
    assert ask("sla-math", f"{text} in May 2026. SLA 99.9%?")["confidence"] < 0.9


@pytest.mark.parametrize(("question", "start"), [
    ("Our SLA is 99.9% and we had 30 minutes of downtime in October 2026. How many minutes of error budget are left?", "14.64 minutes of the error budget are left"),
    ("Our SLA is 99.9% and we had 60 minutes of downtime in October 2026. By how much did we miss it?", "The allowance was exceeded by 15.36 minutes"),
    ("Our SLA is 99.9% and we had 60 minutes of downtime in October 2026. Did we meet it?", "Uptime was 99.8656% over October 2026")])
def test_the_minutes_asked_for_come_first(question, start):
    assert said("sla-math", question).startswith(start)


# --- shipment-delay ---
def test_a_day_due_and_a_day_it_must_be_there_are_told_apart():
    body = ask("shipment-delay", "A truckload from Ghent to Basel is due on 11 January 2027 and must be there by 14 January 2027. The haulier delivers 95% of loads on "
                                 "time. What is the delay risk?")
    assert (body["mode"], body["on_time_rate"], body["buffer_days"], body["risk_level"]) == ("road", 0.95, 3, "low")
    assert (body["eta"], body["deadline"]) == ("2027-01-11", "2027-01-14") and "no deadline" not in body["answer"] and body["evidence"] == []


@pytest.mark.parametrize("words", ["is due exactly on its deadline, 21 January 2027", "arrives 21 January 2027 and there is no buffer", "runs with zero slack"])
def test_no_buffer_is_a_buffer_of_nothing(words):
    body = ask("shipment-delay", f"A rail shipment from Lille to Turin {words}. The operator's on-time rate is 81%. What is the probability that it arrives late?")
    assert (body["buffer_days"], body["delay_probability"]) == (0, 0.19) and body["answer"].startswith("About 19% chance")


@pytest.mark.parametrize(("words", "rate"), [
    ("90% of flights arrive on time", 0.9), ("The carrier is late on 12% of loads", 0.88), ("6% of trucks arrive late", 0.94), ("Carrier on-time rate 60 %", 0.6)])
def test_ways_to_write_the_share_on_time(words, rate):
    assert ask("shipment-delay", f"Truck freight with 2 days of buffer. {words}. What is the risk?")["on_time_rate"] == pytest.approx(rate)


def test_a_deadline_written_behind_its_date():
    body = ask("shipment-delay", "Will my truck shipment arriving 10 January 2027 make the 9 January 2027 deadline?")
    assert (body["buffer_days"], body["risk_level"]) == (-1, "severe")


def test_a_past_shipment_is_not_known():
    body = ask("shipment-delay", "Was my container delayed last week on the way to Rotterdam?")
    assert body["answer"].startswith("Cannot tell") and body["risk_level"] is None and body["confidence"] < 0.5


def test_a_buffer_that_was_not_given_is_none():
    assert ask("shipment-delay", "Air freight arrives on 8 January 2027, no buffer is given. Risk?")["buffer_days"] is None


# --- delivery-window ---
def test_expedited_parcel_is_held():
    body = ask("delivery-window", "How many business days does the delivery standard allow at most for an Expedited Parcel from Calgary to Halifax?",
               carrier="Canada Post Expedited Parcel", route="Calgary to Halifax")
    assert (body["transit_days_max"], body["carrier"]) == (8, "Canada Post Expedited Parcel") and body["answer"].startswith("At most 8 business days")


@pytest.mark.parametrize(("question", "name"), [
    ("How long does FedEx SameDay take from Dallas to Denver?", "FedEx SameDay"), ("How long does Canada Post Flexipack take?", "Canada Post Flexipack"),
    ("How long does DHL Express take?", "DHL Express")])
def test_a_service_that_is_not_held_is_named(question, name):
    body = ask("delivery-window", question)
    assert body["answer"].startswith(f"No published delivery window of {name} is held here") and body["transit_days_max"] is None and body["confidence"] == 0


def test_a_carrier_alone_still_gets_its_range():
    assert said("delivery-window", "How long does FedEx take from Texas to Ohio?").startswith("FedEx takes 1 to 5 days")


@pytest.mark.parametrize(("question", "start"), [
    ("A FedEx Express Saver package left Atlanta for Denver on Thursday 21 May 2026. By what date should it have been delivered?", "It should arrive by 2026-05-27: "),
    ("What is the earliest a FedEx Ground parcel sent on 4 January 2027 from Ohio to Texas can arrive?", "The earliest day is 2027-01-05: "),
    ("A FedEx Ground parcel shipped 4 January 2027 from Ohio to Texas. Will it arrive by 12 January 2027?", "Yes, it should arrive by 2027-01-12"),
    ("Will it arrive by 8 January 2027 if shipped on 4 January 2027 with FedEx Ground from Ohio to Texas?", "Not certain: the published window runs from 2027-01-05"),
    ("A FedEx 2Day box left Boston on 6 January 2027 for Miami. Will it be there by 7 January 2027?", "No, the earliest day is 2027-01-08"),
    ("A FedEx Ground parcel sent 4 January 2027 from Ohio to Texas arrived on 14 January 2027. Was it on time?", "No, 2027-01-14 is later than"),
    ("How long does FedEx Ground take from Ohio to Texas if shipped on 4 January 2027?", "FedEx Ground takes 1 to 5 business days. Shipped on 2027-01-04, it arrives")])
def test_the_asked_day_comes_first(question, start):
    assert said("delivery-window", question, Holidays("delivery-window")).startswith(start)


def test_a_day_it_must_arrive_is_not_the_day_it_left():
    body = ask("delivery-window", "Will FedEx Ground from Ohio to Texas arrive by 12 January 2027?")
    assert body["delivery_window"] is None and "no ship date" in body["limits"][0]


# --- fare-rules ---
@pytest.mark.parametrize(("question", "refund"), [
    ("I booked a non-refundable $388 ticket directly with a US airline on 6 April 2026 at 09:00 for a flight on 30 May 2026. If I cancel at 21:00 on the same day, "
     "do I get my money back?", True),
    ("A US ticket bought on 6 October 2026 for a flight on 14 October 2026, non-refundable, cancelled five hours after booking. Is a refund due?", True),
    ("I booked a nonrefundable US ticket on 4 May 2026 at 8:00 for a flight on 30 June 2026 and cancelled the next day at 10:00. Refund?", False),
    ("Booked on 1 March 2026 with Delta, flying 2 April 2026. I cancelled on 3 March 2026. The fare is non-refundable. Will I be refunded?", False),
    ("Non-refundable ticket on JetBlue, bought 24 hours ago, departing in 7 days. Can I cancel without penalty?", True)])
def test_the_24_hour_rule_counts_from_the_booking(question, refund):
    body = ask("fare-rules", question)
    assert body["refundable"] is refund and "-" not in str(body["days_to_departure"])


def test_hours_after_the_booking_do_not_move_the_flight():
    body = ask("fare-rules", "A non-refundable domestic US ticket was bought on 9 November 2026 for a flight departing on 12 November 2026. The passenger changed their "
                             "mind four hours after booking. Does the US 24-hour rule entitle them to a refund?")
    assert body["refundable"] is False and "3 days after the booking" in body["answer"] and "moved" not in body["answer"]


@pytest.mark.parametrize(("words", "refund"), [("I changed my flight by 4 hours.", False), ("The airline changed my flight by 4 hours.", True)])
def test_who_moved_the_flight_matters(words, refund):
    assert ask("fare-rules", f"{words} The ticket is non-refundable and domestic US. Do I get a refund?")["refundable"] is refund


@pytest.mark.parametrize(("question", "start"), [
    ("My ticket cost EUR 710. The fare conditions say it is refundable with a cancellation fee of EUR 90. How much do I get back if I cancel?", "EUR 620.00 comes back."),
    ("How much is the cancellation fee if the fare is $300 with a 25% cancellation penalty?", "The cancellation fee is USD 75.00."),
    ("My ticket cost EUR 710. It is refundable with a cancellation fee of EUR 90. Is it refundable?", "Yes, the fare is refundable")])
def test_the_asked_amount_comes_first(question, start):
    assert said("fare-rules", question).startswith(start)


# --- return-window ---
@pytest.mark.parametrize(("question", "shop"), [
    ("I bought a rug from The Rug Company in the US on 12 October 2026. What is the last day I can return it?", "The Rug Company"),
    ("I bought a keyboard at Micro Center in the US on 3 December 2026. What is the last day to return it?", "Micro Center"),
    ("What is Dillard's return policy?", "Dillard's"), ("Does Menards take returns after 20 days?", "Menards")])
def test_a_shop_that_is_not_held_is_named_not_missing(question, shop):
    body = ask("return-window", question)
    assert body["verdict"] == "not_listed" and body["answer"].startswith(f"No return policy of {shop} is held here") and body["return_window_days"] is None


@pytest.mark.parametrize("question", ["What is the return policy?", "Can I return a coat I bought in Paris in May?", "I bought a sweater from a friend. Can I return it?"])
def test_no_shop_is_still_missing(question):
    assert ask("return-window", question)["verdict"] == "insufficient_input"


@pytest.mark.parametrize(("item", "days"), [("television", 90), ("refrigerator", 90), ("sweater", None)])
def test_goods_of_a_category_take_its_window(item, days):
    assert ask("return-window", f"A Costco member received a {item} on 10 November 2026. Until what date can it be returned?")["return_window_days"] == days


@pytest.mark.parametrize(("question", "start"), [
    ("A Costco member received a television on 10 November 2026. Until what date can it be returned?", "The last day is 2027-02-08, "),
    ("I bought a sweater at Target on 1 September 2026. Can I return it on 20 October 2026?", "Yes, Target allows 90 days"),
    ("I bought a sweater at Target on 1 July 2026. Can I return it on 20 October 2026?", "No, Target allows 90 days"),
    ("I bought a TV at Walmart on 2026-11-28. Can I still return it?", "Yes, Walmart allows 30 days")])
def test_the_last_day_or_the_verdict_comes_first(question, start):
    assert said("return-window", question).startswith(start)


# --- po-check, invoice-match, product-code ---
@pytest.mark.parametrize("question", ["Is purchase order PO-60233 from Marlow Castings genuine and approved?", "Has PO-7710 from Quill Stationers been approved?",
                                      "Is PO 88120 open or cancelled?", "Has PO-1200 been approved in our ERP?", "Does our ERP show PO-1200 as approved?"])
def test_a_status_that_is_asked_is_no_record(question):
    body = ask("po-check", question)
    assert (body["verdict"], body["verified"]) == ("no_record", False)


def test_a_status_that_is_stated_is_a_record():
    assert ask("po-check", "Does PO-88 for $700 match our system, which has PO-88, $700, approved?")["verified"] is True
    assert ask("po-check", "PO-3341 from Beck Ltd for $900 has status approved. Is it valid?")["verified"] is True


@pytest.mark.parametrize(("question", "start"), [
    ("We ordered 300 hinges at $2.10 each and received 280. Invoice HB-7 bills 300 hinges at $2.20, a total of $660.00. By how much does the invoice exceed what we "
     "should pay?", "USD 72.00: "),
    ("Invoice MB-12 totals GBP 936.40 but the ledger entry reads GBP 396.40. By how much do they differ?", "GBP 540.00: "),
    ("Invoice MB-12 totals GBP 936.40 but the ledger entry reads GBP 396.40. Do they agree?", "No. The invoice does not reconcile: ")])
def test_by_how_much_starts_with_the_amount(question, start):
    body = ask("invoice-match", question)
    assert body["answer"].startswith(start) and body["explanation"] == body["answer"]


@pytest.mark.parametrize(("question", "start"), [
    ("Which country's GS1 organisation issued the barcode number 8712345678906?", "GS1 Netherlands issued it: "),
    ("What country is the barcode 4006381333931 from?", "GS1 Germany issued it: "),
    ("Is the barcode 4006381333931 made in Germany?", "The number does not tell where a product was made: "),
    ("Which GS1 office issued the barcode 4006381333932?", "No GS1 office issued it as written, because its check digit is wrong; prefix 400 belongs to GS1 Germany"),
    ("What is the correct check digit for 4006381333932?", "The check digit is 1: "),
    ("Is the product with EAN 4006381333931 authentic?", "Inconclusive: ")])
def test_a_question_about_the_number_is_answered_from_the_number(question, start):
    body = ask("product-code", question)
    assert body["answer"].startswith(start) and (body["recall_notices"] == [])


# --- speed ---
@pytest.mark.parametrize("part", ["opened the week with 5 ", "2 hours 5 minutes of planned maintenance ", "bought on 3 May 2026 for a flight on 4 June 2026 ", "5% of loads ",
                                  "5 million requests, 3 failed ", "from The Big Shop ", "how many ", "is due on ", "third quarter of ", "FedEx Air Box "])
@pytest.mark.parametrize("name", ["bin-stock", "sla-math", "shipment-delay", "delivery-window", "fare-rules", "return-window", "po-check", "invoice-match", "product-code"])
def test_the_new_patterns_stay_quick(name, part):
    pantas.within(1.5, lambda text: ask(name, text, Replay()), pantas.filled(part))


def test_the_readers_keep_what_they_read_before():
    assert [stock.figures for stock in stok.read("SKU A-1: 300 units on hand, 40 returned.").places.values()] == [{"on_hand": 300, "returned": 40}]
    assert tambang.MOVED.search("The flight was moved by 4 hours") and not tambang.MOVED.search("They changed their mind 4 hours after booking")
