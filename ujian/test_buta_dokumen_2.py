"""Faults a second round of independent questions found in stock, SLA, shipment, test-run and fare answers. Each test holds questions of the same kind with
other figures and names, their neighbours, and one that must stay as it was."""
import asyncio

import pytest

from app import run
from teras import katalog
from ujian import pantas
from ukur.rakaman import Replay

BUILT = katalog.live() | katalog.spare()


def ask(name, question, **params):
    return asyncio.run(run(BUILT[name], params | {"question": question}, Replay(name)))


# --- bin-stock ---
@pytest.mark.parametrize(("question", "quantity"), [
    ("What was the closing stock of dish soap 500 ml in our Malaga warehouse on 31 August 2026? We opened the month with 3,100 bottles, received deliveries of 800 and "
     "650 bottles, shipped 2,240 and took back 35 customer returns.", 2345),
    ("At the start of May the Bristol depot held 2,000 tins of 250 g paint. During the month 700 and 450 tins came in, 1,330 went out, and 20 came back from customers. "
     "How many tins were there at the end?", 1840),
    ("Stock of 2 litre cans was 500 on Monday. We sold 60 on Monday, 45 on Tuesday and 30 on Friday, and got a delivery of 100 on Thursday. What is the stock now?", 465),
    ("Our Dublin shop had 180 coats at the start of the quarter. It sold 40 in October, 35 in November and 50 in December, and received two deliveries of 30 each. "
     "How many coats are left?", 115),
    ("There were 2,000 masks in stock. 15% of them were damaged and thrown away. How many are left?", 1700),
    ("We have 900 kg of flour in the silo, received 1,500 kg and used 1,150 kg this week. How many kg are left?", 1250),
    ("Opening stock 600, purchases 250, sales 420, returns from customers 12, breakages 7. What is the closing stock?", 435),
    ("The Ghent depot received 2 pallets on Monday and 4 pallets on Friday, each with 50 boxes. It started with 90 boxes and shipped 150. How many boxes now?", 240),
    ("On 3 November we had 10 dozen mugs and bought 2 more dozen. How many mugs do we have?", 144),
    ("The Oslo store had 80 skis, sent 15 to the Bergen store and got 5 back. How many skis are in Oslo?", 70)])
def test_lists_sizes_and_movements_in_plain_words(question, quantity):
    body = ask("bin-stock", question)
    assert (body["quantity"], body["confidence"]) == (quantity, 0.99), body["answer"]


@pytest.mark.parametrize(("question", "start"), [
    ("We store envelopes in two warehouses. Genoa has 11 full pallets and Lille has 6 full pallets plus 75 loose boxes; a full pallet holds 320 boxes. How many boxes "
     "do we have in total?", "5,515 boxes are on hand in 2 warehouses: Genoa 3,520; Lille 1,995"),
    ("There are 20 cases of lamps in the store room, 12 lamps per case, and 5 single lamps. We shipped 3 cases today. How many lamps remain?", "209 lamps are on hand"),
    ("A pallet carries 40 crates and a crate holds 6 bottles. We have 3 pallets and 4 loose crates. How many bottles is that?", "744 bottles are on hand"),
    ("We keep 30 pallets of paint, 40 cans per pallet. How many pallets remain after an order of 200 cans is shipped?", "25 pallets are on hand"),
    ("We received 4 boxes of 50 gloves and 3 boxes of 100 gloves, and had 60 gloves before. How many gloves do we have now?", "560 gloves are on hand"),
    ("Warehouse Porto had 700 chairs and Warehouse Faro 250. We moved 120 chairs from Porto to Faro. How many does each have now?",
     "950 units of the item are on hand in 2 warehouses: Warehouse Porto 580; Warehouse Faro 370"),
    ("Turin has 340 tyres and Milan 210. If we move 40 tyres from Turin to Milan, how many will Milan have?", "250 units of the item are on hand in Milan"),
    ("Our bin C-07 has 15 boxes of screws with 200 screws in each box. An order for 2,500 screws has come in. Do we have enough?", "Yes, the 2,500 units needed can"),
    ("We sell about 70 kettles a week and have 150 in stock. The supplier needs 2 weeks to deliver and we want to keep 30 as safety stock. Should we reorder now?",
     "Reorder now: the stock position of 150 is below"),
    ("The computer says 1,200 pairs of socks, but the stocktake found 1,179. How big is the difference and is it more than 1%?",
     "The count is 21 below the system figure of 1,200 (1.8 %, more than the 1 % allowed)")])
def test_packs_and_places_are_brought_to_the_unit_that_is_asked(question, start):
    body = ask("bin-stock", question)
    assert body["answer"].startswith(start) and body["confidence"] == 0.99, body["answer"]


@pytest.mark.parametrize(("question", "named"), [
    ("We had 300 lamps, shipped 40 and 17 went to the showroom. How many are left?", "17"),
    ("Warehouse A holds 300 units and warehouse B 450. Half of the stock in B is reserved. What is free in total?", "50%"),
    ("We have 14 pallets and 130 boxes in the Ghent depot. How many boxes is that?", "how much a pallet holds"),
    ("A box has 12 mugs. We had 40 boxes, sold 100 mugs and broke 5. How many full boxes do we still have?", "whether 5 counts boxes or mugs"),
    ("SKU A-1: 200 units on hand, 1,000 shipped.", "more units are said to have left (1,000) than were there (200)")])
def test_what_was_not_understood_comes_first_and_without_a_figure(question, named):
    body = ask("bin-stock", question)
    assert body["answer"].startswith("Cannot tell for certain: ") and named in body["answer"] and "value" not in body and body["confidence"] < 0.5


def test_a_plain_stock_record_reads_as_before():
    assert ask("bin-stock", "SKU VX-310 in the Turin warehouse: 700 units on hand, 150 allocated. How many units are on hand?")["answer"].startswith(
        "700 units of VX-310 are on hand in Turin warehouse, 550 of them available.")


def test_figures_after_of_which_keep_their_own_label():
    body = ask("bin-stock", "In our Vienna warehouse there are 60 sofas, 12 of which are reserved and 3 damaged. How many can we sell?")
    assert body["available"] == 45 and body["read"]["Vienna warehouse"] == {"on_hand": 60, "allocated": 12, "damaged": 3}


# --- sla-math ---
@pytest.mark.parametrize(("question", "params", "uptime", "met", "minutes"), [
    ("Our contract guarantees 99.95% uptime per quarter. In the second quarter of 2026 (April to June) we recorded 38 minutes of downtime. How many minutes of the "
     "error budget were left?", {"period": "Q2 2026"}, 99.971001, True, 91 * 1440),
    ("Between April and June 2026 our gateway was unavailable for 80 minutes in total. The agreement promises 99.9% per quarter. Was it kept?", {}, 99.93895, True, 91 * 1440),
    ("Our CDN had 40 minutes of outage in July and 55 minutes in August 2026. The SLA is 99.95% per quarter. Was it met?", {}, 99.928291, False, 92 * 1440),
    ("Our service was unavailable for two hours on 3 June and 25 minutes on 19 June 2026. The monthly target is 99.9%. Did we meet it?", {}, 99.664352, False, 30 * 1440),
    ("Between 1 July and 30 September 2026 the site was unreachable for 2.5 hours. SLA 99.9%?", {}, 99.886775, False, 92 * 1440),
    ("A scanner network was out for 45 minutes on Monday and 25 minutes on Sunday. Did it reach 99.5% that week?", {}, 99.305556, False, 7 * 1440),
    ("Fourth quarter 2025, SLA 99.9%: 2 hours 45 minutes of outage. Inside the SLA?", {}, 99.875453, False, 92 * 1440)])
def test_the_period_is_the_one_that_is_named(question, params, uptime, met, minutes):
    body = ask("sla-math", question, **params)
    assert (body["uptime_pct"], body["compliant"], body["period_minutes"], body["confidence"]) == (uptime, met, minutes, 0.99), body["answer"]


@pytest.mark.parametrize(("question", "uptime", "target"), [
    ("A booking system had three outages in one week, lasting 14, 21 and 8 minutes. What was its uptime for the 7 days, and was the 99.5% target met?", 99.573413, 99.5),
    ("A server must be up 99.95% of a 31-day month. It was down twice, for 8 minutes and for 19 minutes. Did it comply?", 99.939516, 99.95),
    ("Our ERP was down for 45 minutes in April, 20 minutes in May and 70 minutes in June 2026. The contract allows 0.1% downtime per quarter. Was it kept?", 99.896978, 99.9),
    ("Our API answered 1,998,000 of 2,000,000 requests successfully in November. The SLO is 99.95%. Did we make it?", 99.9, 99.95),
    ("Our service was up 719 hours out of 720 in November 2026. Does that meet 99.9%?", 99.861111, 99.9),
    ("The SLA for December 2025 was 99.9% and the system was out from 10:00 to 11:15 on 8 December 2025. Was it met?", 99.831989, 99.9),
    ("What was the availability in a 30-day month with one outage of an hour and a half? The target is 99.9%.", 99.791667, 99.9)])
def test_a_target_is_not_taken_for_the_measured_uptime(question, uptime, target):
    body = ask("sla-math", question)
    assert (body["uptime_pct"], body["sla_target_pct"], body["compliant"]) == (uptime, target, uptime >= target), body["answer"]


@pytest.mark.parametrize(("question", "start"), [
    ("Uptime in Q2 2026 was 99.97%. How much downtime was that in minutes?", "That was 39.31 minutes of downtime over Q2 2026"),
    ("We promise 99.5% uptime each week. Last week the site went down for 35 minutes and on Friday for 28 minutes. How much of the weekly allowance is left?",
     "No error budget is left: the allowance was exceeded by 12.6 minutes."),
    ("How many hours of downtime per year are allowed with 99.5% availability?", "A 99.5% SLA allows 43.8 hours (2,628 minutes)"),
    ("Our SLA is 99.9% and we had 60 minutes of downtime in October 2026. Did we meet it?", "Uptime was 99.8656% over October 2026")])   # the last one is as before
def test_the_asked_amount_of_time_comes_first(question, start):
    assert ask("sla-math", question)["answer"].startswith(start)


@pytest.mark.parametrize("question", ["We had 50 minutes of downtime in May 2026, 20 of them planned. SLA 99.9%?", "In May 2026 we were down 5 minutes a day. SLA 99.9%?",
                                      "We were down for 1 hour in the first half of 2026 and 3 hours in the second quarter. What is the yearly uptime?",
                                      "Outages of 20 minutes in April and 30 minutes in May 2026. The monthly SLA is 99.9%. Was it met?"])
def test_downtime_that_is_not_clear_gives_no_uptime(question):
    body = ask("sla-math", question)
    assert body["answer"].startswith("Cannot tell: ") and body["uptime_pct"] is None and body["compliant"] is None and body["confidence"] < 0.5


# --- shipment-delay ---
@pytest.mark.parametrize(("words", "buffer"), [
    ("there is just one day between the planned arrival and our deadline", 1), ("it arrives two days before the deadline", 2), ("this leaves us 3 days to spare", 3),
    ("it is planned to arrive a week before our cut-off", 7), ("the deadline is only 4 days after the arrival", 4), ("it is expected 2 days after the deadline", -2),
    ("we have 2 days of buffer", 2)])   # the last one is as before
def test_days_before_a_deadline_in_other_words(words, buffer):
    body = ask("shipment-delay", f"A truck shipment to Basel is on time 80% of the time and {words}. How high is the delay risk?")
    assert (body["buffer_days"], body["confidence"]) == (buffer, 0.99) and "missing the deadline" in body["answer"] and "no deadline" not in body["answer"]


def test_days_beside_a_deadline_that_were_not_read_are_named_first():
    body = ask("shipment-delay", "A truck shipment is on time 80% of the time and the deadline is 5 days off. How high is the delay risk?")
    assert body["answer"].startswith("Cannot tell the chance of missing the deadline: “5 days”") and body["confidence"] <= 0.5


# --- test-regression ---
@pytest.mark.parametrize(("question", "verdict", "failing", "still"), [
    ("test_csv_export was already failing before the rewrite and it still fails afterwards. The other tests, test_import and test_preview, passed before and pass now. "
     "Has the rewrite introduced a regression?", "pass", [], ["test_csv_export"]),
    ("test_cart and test_pay passed before the upgrade and both fail now. Did the upgrade break something?", "fail", ["test_cart", "test_pay"], []),
    ("test_a was failing before the change and passes now. test_b passed before and still passes. Any regression?", "pass", [], []),
    ("Before the change test_login passed; after it, test_login fails. Is this a regression?", "fail", ["test_login"], [])])   # the last one is as before
def test_a_second_result_belongs_to_the_tests_named_first(question, verdict, failing, still):
    body = ask("test-regression", question)
    assert (body["verdict"], body["failing_tests"], body["still_failing"], body["confidence"]) == (verdict, failing, still, 0.99), body["answer"]


# --- fare-rules ---
def test_weekdays_show_that_the_24_hour_rule_does_not_help():
    body = ask("fare-rules", "I booked a non-refundable domestic US fare on Tuesday for a flight this Saturday and want to cancel two hours after booking. Does the US "
                             "24-hour rule entitle me to a refund?")
    assert body["refundable"] is False and body["days_to_departure"] == 4 and "departure was 4 days after the booking and it needs at least 7" in body["answer"]


def test_a_flight_next_friday_is_not_dated():
    body = ask("fare-rules", "I booked a non-refundable US fare on Tuesday for a flight next Friday and want to cancel two hours after booking. Refund?")
    assert body["days_to_departure"] is None and body["confidence"] <= 0.5 and "14 CFR 259.5" in body["answer"]


def test_an_amount_given_twice_is_not_called_unused():
    body = ask("fare-rules", "My ticket cost 540 dollars. It is refundable, with a cancellation fee of 120 dollars. How much do I get back if I cancel?",
               fare="Refundable economy ticket, USD 540, cancellation fee USD 120")
    assert body["refund_amount"] == 420 and "not used" not in body["answer"] and body["confidence"] == 0.99
    assert "not used: USD 33.00" in ask("fare-rules", "My ticket cost 540 dollars, refundable, cancellation fee of 120 dollars. Then 33 dollars. Refund?")["answer"]


# --- speed ---
@pytest.mark.parametrize("part", ["5 pallets of 20 boxes ", "a pallet holds 40 boxes, ", "Oslo has 5 and Bergen 7 ", "moved 5 from Oslo to Bergen ", "5 ml ", "half of the ",
                                  "In May 5, ",
                                  "July to September ", "5 May and 6 June ", "an hour and a half ", "5% downtime ", "1 day between arrival and ",
                                  "test_a passed and still fails, ",
                                  "booked on Monday flight this ", "5 orders 4 were processed ", "twelve dozen ", "each with 5 ", "from 10:00 to 11:15 ", "up 5 hours of 6 "])
@pytest.mark.parametrize("name", ["bin-stock", "sla-math", "shipment-delay", "test-regression", "fare-rules"])
def test_the_new_patterns_stay_quick(name, part):
    pantas.within(1.5, lambda text: ask(name, text), pantas.filled(part))


@pytest.mark.parametrize(("question", "minutes", "met"), [
    ("Our portal was down for an hour and 25 minutes in November 2026. Did we meet a 99.9% monthly SLA?", 85, False),
    ("We had one outage of fourteen minutes in October 2026. Was the 99.9% SLA met for the month?", 14, True),
    ("The site was down forty-seven minutes in June 2026. SLA is 99.9%. Compliant?", 47, False),
    ("Two outages in May 2026: 1 hour 5 minutes and 30 minutes. SLA 99.5%. Was it met?", 95, True)])
def test_minutes_in_words_and_after_an_hour_are_downtime(question, minutes, met):
    body = ask("sla-math", question)
    assert (body["downtime_minutes"], body["compliant"], body["confidence"]) == (minutes, met, 0.99)


def test_the_question_about_the_budget_is_no_outage_and_a_word_on_upkeep_stays_a_doubt():
    outages = "In September 2026 we had outages of 13, 8 and 24 minutes. "
    body = ask("sla-math", outages + "How much of a 99.9% monthly error budget did we use?")
    assert (body["downtime_minutes"], body["confidence"]) == (45, 0.99) and body["answer"].startswith("104.2% of the error budget was used, 45 of 43.2 minutes.")
    assert ask("sla-math", outages + "How much of a 99.9% monthly error budget did we use, excluding maintenance?")["confidence"] < 0.9


@pytest.mark.parametrize(("question", "on_hand", "opening"), [
    ("We have 35 cases of 12 jars and 7 loose jars in stock. We shipped 5 cases. How many jars remain?", 367, "367 jars are on hand."),
    ("SKU RK-4 opened January at 900 units, 150 arrived and 640 were dispatched. What is on hand?", 410, "410 units of RK-4 are on hand."),
    ("Our store in Leeds opened March with 1,150 mugs, sold 470 and received 200. What is the closing stock?", 880, "880 units of the item are on hand."),
    ("Do we have enough stock for an order of 400 stools if 330 are on the shelf and 50 are arriving tomorrow?", 330,
     "No, the 400 units needed cannot be supplied in full: 70 short.")])
def test_loose_units_a_named_month_and_the_shelf_are_read(question, on_hand, opening):
    body = ask("bin-stock", question)
    assert (body["quantity"], body["confidence"]) == (on_hand, 0.99) and body["answer"].startswith(opening)


@pytest.mark.parametrize(("question", "on_hand"), [
    ("On 1 October 2026 we had 2,300 candles. By 31 October we had sold 1,850 and received 900. What was the stock at the end of October 2026?", 1350),
    ("On March 3 we had 85 desks and on March 9 we sold 13. How many desks are left?", 72)])
def test_a_day_without_its_year_is_no_count(question, on_hand):
    body = ask("bin-stock", question)
    assert (body["quantity"], body["confidence"]) == (on_hand, 0.99)


STOCK = "Stock of the desk lamp was 1,400 units at the start of 1 May 2026. We shipped 300 on 6 May, received 250 on 11 May and shipped 90 on 20 May. "


@pytest.mark.parametrize(("question", "on_hand", "late"), [
    (STOCK + "How many units were on hand at the end of 12 May 2026?", 1350, "shipped 90 on 20 May"),
    (STOCK + "How many units were on hand at the close of business on May 7?", 1100, "received 250 on 11 May"),
    (STOCK + "How many units were on hand at the end of 20 May 2026?", 1260, None),
    (STOCK + "How many units are on hand now?", 1260, None)])
def test_a_movement_after_the_day_that_is_asked_about_is_left_out(question, on_hand, late):
    body = ask("bin-stock", question)
    left_out = [line for line in body["limits"] if line.startswith("Left out, because it came after")]
    assert body["quantity"] == on_hand and bool(left_out) == bool(late) and (not late or late in left_out[0])


def test_boxes_that_are_the_goods_are_counted_themselves_and_our_place_is_a_place():
    moved = "Our Utrecht warehouse had 900 storage boxes and our Malmo warehouse had 640. We then transferred 200 boxes from Utrecht to Malmo, and Malmo shipped 75 boxes. "
    body = ask("bin-stock", moved + "How many storage boxes are on hand in Malmo now?")
    assert body["quantity"] == 765 and body["answer"].startswith("765 storage boxes are on hand in Malmo")


@pytest.mark.parametrize(("question", "opening"), [
    ("We have 40 boxes of 12 mugs and shipped 5 boxes. How many mugs are left?", "420 mugs are on hand"),
    ("We have 40 storage boxes of 12 mugs each and shipped 5 storage boxes. How many mugs are left?", "420 mugs are on hand"),
    ("We have 40 storage boxes of 12 mugs each and shipped 5 storage boxes. How many storage boxes are left?", "35 boxes are on hand"),
    ("We have 30 plastic crates. Each crate holds 24 bottles. We shipped 4 plastic crates. How many plastic crates are left?", "26 crates are on hand")])
def test_a_box_that_holds_something_stays_a_box_whatever_it_is_called(question, opening):
    body = ask("bin-stock", question)
    assert body["answer"].startswith(opening) and body["confidence"] == 0.99


@pytest.mark.parametrize(("question", "uptime"), [
    ("Our search API took 8 million requests in the second quarter of 2026 and 2,000 of them failed. The SLA is a 99.9% success rate. Were we compliant?", 99.975),
    ("In Q1 2026 the login service handled 500,000 requests and 1,000 of them failed. The SLA is 99.9%. Was it met?", 99.8)])
def test_failed_requests_of_a_quarter_are_the_measure_not_its_days(question, uptime):
    body = ask("sla-math", question)
    assert body["uptime_pct"] == uptime and body["compliant"] is (uptime >= 99.9)


def test_service_hours_a_day_over_working_days_are_the_whole_time():
    body = ask("sla-math", "Our support desk SLA covers 8 hours a day over 20 working days. It was down for 48 minutes in those hours. Uptime, and is the 99.6% target met?")
    assert body["uptime_pct"] == 99.5 and body["compliant"] is False


@pytest.mark.parametrize(("question", "available", "opening"), [
    ("We hold 60 crates with 20 bottles in each crate. 4 of the crates are damaged and 150 bottles are reserved. How many bottles can we still sell?", 970, "970 bottles"),
    ("We hold 15 pallets of 40 boxes and three of the pallets are on hold. How many boxes are available?", 480, "480 boxes"),
    ("We hold 60 crates of juice with 20 bottles in each crate. 5 of our crates are damaged. How many bottles are available?", 1100, "1,100 bottles")])
def test_some_of_the_boxes_are_boxes_not_units(question, available, opening):
    body = ask("bin-stock", question)
    assert body["available"] == available and body["answer"].startswith(opening) and body["confidence"] == 0.99


def test_goods_of_two_words_keep_both():
    body = ask("bin-stock", "We had 300 angle grinders, received 40 and shipped 90. How many angle grinders are left?")
    assert body["answer"].startswith("250 angle grinders are on hand.")
    assert ask("bin-stock", "We had 300 grinders, received 40 and shipped 90. How many grinders can we ship?")["answer"].startswith("250 grinders are on hand.")


@pytest.mark.parametrize("words", ["another 3 hours during announced scheduled maintenance", "3 hours in planned maintenance",
                                   "3 hours because of the agreed maintenance"])
def test_maintenance_that_does_not_count_is_left_out_however_it_is_told(words):
    text = "The SLA is 99.9% per month, not counting scheduled maintenance. In June 2026 we were down for 45 minutes by a fault, and for "
    body = ask("sla-math", f"{text}{words}. Was the SLA met?")
    assert (body["downtime_minutes"], body["compliant"], body["confidence"]) == (45, False, 0.99) and "180 minutes of maintenance left out" in body["answer"]


@pytest.mark.parametrize(("question", "cannot"), [
    ("Did our intranet meet its 99.5% uptime SLA last month? The outage times are not in yet.", True),
    ("Was the 99.9% SLA kept in June 2026?", True),
    ("How much downtime does a 99.9% SLA allow in June 2026 to be met?", False),
    ("How many minutes of downtime are allowed under a 99.9% SLA in a 30-day month?", False)])
def test_whether_a_target_was_met_is_not_told_without_downtime(question, cannot):
    body = ask("sla-math", question)
    assert body["answer"].startswith("Cannot tell whether the SLA was met: no downtime is given. A 99.") is cannot
    assert (body["confidence"] <= 0.5) is cannot and body["value"] > 0


@pytest.mark.parametrize(("failed", "opening"), [
    (700, "300 more failures fit the 99.9% SLA: it allows 1,000 failed of 1,000,000 requests, and 700 failed."),
    (1300, "No more failures fit: the 99.9% SLA was exceeded by 300 failures")])
@pytest.mark.parametrize("asked", ["How many more failures could we have had?", "How many failed requests did we have left in the error budget?"])
def test_the_error_budget_of_requests_is_told_in_requests(failed, opening, asked):
    body = ask("sla-math", f"Our API took 1,000,000 requests in June 2026 and {failed} of them failed. The objective is 99.9%. {asked}")
    assert body["answer"].startswith(opening) and body["compliant"] is (failed <= 1000)
    plain = ask("sla-math", f"Our API took 1,000,000 requests in June 2026 and {failed} of them failed. The objective is 99.9%. Was it met?")
    assert plain["answer"].startswith("Uptime was")
