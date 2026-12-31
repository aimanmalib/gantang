"""Shapes of question the node asks in its epochs, in words of our own: groups that share units, aircraft that turn round late, deadlines on two clocks, tags with a
shared key, two blocks at once, prices per thousand. Each shape stands beside questions that only look like it. No network."""
import datetime as dt
import hashlib
from decimal import Decimal

import pytest

from servis import document_seal, gas_fee, reserve_ratio
from teras import hadbatal, invoisringkas, jadualterbang, kodmac, petunjuk, rizab, stokkumpulan
from ujian.pantas import filled, within
from ujian.test_soalan_nod_7 import said
from ujian.test_soalan_nod_8 import asked

TODAY = dt.date(2026, 12, 30)


# --- bin-stock ---

@pytest.mark.parametrize("question, quantity, start", [
    ("400 units on hand, 50 on hold, 60 reserved, no overlap. Available?", 400, "400 units of the item are on hand, 290 of them available"),
    ("On hand 250. Hold 30, reserved 45, overlap 5. Available?", 180, "180 units are free"),
    ("We have 60 lamps on hand. 12 are damaged, 9 are recalled, and 4 of these are both damaged and recalled. How many can be sold?", 43, "43 units are free"),
    ("From 150 seats, 30 are reserved, 12 are damaged; 5 damaged seats are also reserved. How many are free?", 113, "113 seats are free"),
    ("Stock on hand is 300 boxes: 40 on quality hold, 25 reserved, 10 of them both on hold and reserved. Available to pick?", 245, "245 units"),
    ("Of 95 crates, 14 carry damaged labels and 20 await inspection; five crates carry both marks. A firm order has claimed ten unmarked crates. "
     "Count the crates kept back, and the free ones.", 56, "29 crates are blocked and 56 are free"),
    ("Opening stock 100 units. Customers returned 12: 7 resalable, 5 scrapped. We sold 30 and received 40. How many are sellable?", 117, "117 units are sellable"),
    ("The system says 500 and we counted 470. Twenty units were picked but not yet posted. What is left to explain?", 470, "The count is 30 units below"),
    ("ERP shows 640, physical count 655, a receipt of 15 units is not yet booked. Explain.", 655, "The count is 15 units above")])
def test_groups_that_cannot_simply_be_added_up(question, quantity, start):
    body = said("bin-stock", question)
    assert (body["quantity"], body["confidence"]) == (quantity, 0.99) and body["answer"].startswith(start), body["answer"]


@pytest.mark.parametrize("question", [
    "Stock is 90 fans on hand; 25 on hold, 30 reserved, 40 both on hold and reserved. Pickable?",   # more in both than in one
    "Both the hold list and the reservation list name 6 of our 70 fans. The hold list has 15 fans, the reservation list 20. How many fans are free?",
    "On hand 250 of 300. Hold 30, reserved 45, overlap 5. Available?",
    "Out of 80 drums, 10 leak labels and 20 await inspection; 4 drums have both flags, and 6 were sold last week. How many are free?",
    "The system says 500, the count is 470; 20 units are not yet posted. What is left to explain?"])   # in or out?
def test_shared_units_that_are_not_understood_give_no_quantity(question):
    body = said("bin-stock", question)
    assert body["confidence"] <= 0.4 and body["answer"].startswith("Cannot tell"), body["answer"]


def test_two_warehouses_are_no_two_groups():
    assert stokkumpulan.read("In both depots we hold 80 tyres; 12 are reserved and 5 are damaged. How many are free?") is None
    assert stokkumpulan.read("Opening stock 100 units. 20 returned to the supplier because damaged, 30 shipped. How many on hand?") is None


def test_a_reservation_told_twice_counts_once():
    body = said("bin-stock", "Item KR-7731: opening balance 512, then 61 shipped, 44 reserved for one order, 19 returned to stock. "
                "Allocated to orders: 44. What is on hand, and what is available?", sku="KR-7731")
    assert (body["quantity"], body["available"]) == (470, 426)
    two = said("bin-stock", "Item KR-7731: 512 on hand. Reserved for the shop: 44. Reserved for the fair: 40. What is available?", sku="KR-7731")
    assert two["available"] == 428   # another figure is another reservation


# --- travel-disruption ---

@pytest.mark.parametrize("question, minutes, start", [
    ("Our inbound lands at 18:40, 25 minutes behind schedule. Ground time is 40 minutes. The onward flight leaves at 19:30. How late will it be?", 15,
     "The next departure is 15 minutes late"),
    ("The plane arrives 07:10 but 55 minutes late, turnaround is 35 minutes, departure 09:00. When is it ready?", 0, "The aircraft is ready at 08:40: it lands at 08:05"),
    ("LX 8 is due into Basel at 23:20 UTC and is running 35 minutes late. Turnaround takes at least 45 minutes; the next departure is planned for 00:15 UTC. "
     "How far does it slip?", 25, "The next departure is 25 minutes late: it can leave at 00:40 UTC")])
def test_an_aircraft_that_turns_round_late(question, minutes, start):
    told = jadualterbang.turnaround(question)
    assert told.minutes == minutes and told.disrupted is bool(minutes) and told.text.startswith(start), told.text


@pytest.mark.parametrize("question", [
    "Flight LX 8 arrives at 14:00 and is 2 hours late. Turnaround 50 minutes. Next departure 15:30. When is it ready?",
    "Flight LX 8 arrives at 14:00, 10 minutes late. Taxiing takes 6 minutes, the turnaround 50 minutes. Next departure 15:30. When is it ready?",
    "Flight LX 8 arrives at 14:00, 10 minutes early. The aircraft needs a turnaround of 50 minutes. Next departure 15:30. When is it ready?"])
def test_a_turnaround_with_a_part_left_over_is_not_worked_out(question):
    assert jadualterbang.turnaround(question) is None


SNOW = "Planned departure 14:00. Message received 12:10: new departure 14:45 because of snow, gate 12. Message received 13:05: {}. How long is the delay?"


def test_the_newest_update_decides():
    told = jadualterbang.updates(SNOW.format("new departure 15:20, crew rest, gate 14"))
    assert told.minutes == 80 and "crew rest" in told.text and "gate is now 14" in told.text
    earlier = jadualterbang.updates("Planned departure 10:00. Sent 09:15, new departure 10:20, slot improved, gate 7. Sent 08:00, new departure 10:40, fog, gate 4. Delay?")
    assert earlier.minutes == 20 and "gate is now 7" in earlier.text


LOG = "Notice log for Boston (BOS): '1200Z GROUND STOP: fog{}.' '1300Z GROUND STOP {}.' As of {}Z, is there a ground stop?"


@pytest.mark.parametrize("end, then, asked_at, stands", [
    ("", "CANCELLED", "1400", False), ("", "CANCELLED", "1230", True), ("", "NOT CANCELLED, review at 1330Z", "1400", True),
    ("", "CANCELLED", "1100", False), ("", "extended to 1500Z", "1400", True), (" until 1330Z", "CANCELLED", "1400", False)])
def test_a_log_of_notices_is_read_as_of_the_time_asked(end, then, asked_at, stands):
    body = said("travel-disruption", LOG.format(end, then, asked_at), route_or_flight="BOS")
    assert body["disrupted"] is stands and body["answer"].startswith("No,") is not stands, body["answer"]


def test_a_notice_with_a_time_that_is_not_understood_is_not_read():
    assert jadualterbang.notices("Log for Boston: '1200Z GROUND STOP: fog, next word 1330Z.' As of 1400Z, is there a ground stop?") is None


# --- fare-rules ---

@pytest.mark.parametrize("question, before, kept", [
    ("I cancelled on the 10th at 18:00. The train left on the 12th at 12:00. The rule asks for at least 48 hours. Refund?", "42", False),
    ("Cancellation at 22:00 on 3 March, departure at 21:00 on 5 March, both local. Refund if cancelled at least 48 hours before departure. Due?", "47", False),
    ("Refundable if you cancel 24 hours or more before departure. Departure: 12 May 18:00. Cancelled: 11 May 19:00. Refund?", "23", False),
    ("Refunds need more than 72 hours. I cancelled at noon on the 3rd and the flight left at 14:00 on the 6th. Due?", "74", True),
    ("I cancelled at 9:00 on the 4th. The train left at 9:00 on the 6th. Refunds need at least 48 hours' notice. Due?", "48", True),
    ("I cancelled at 9:00 on the 4th. The train left at 9:00 on the 6th. Refunds need more than 48 hours' notice. Due?", "48", False),
    ("I cancelled at 6:00 pm on the 10th. The train left at 6:00 am on the 12th. Refunds need at least 48 hours' notice. Due?", "36", False),
    ("I cancelled at 6:00 am on the 10th. The plane left at 9:00 am on the 12th, local time, 5 hours behind home. Refunds need more than 48 hours. Due?", "56", True)])
def test_a_deadline_in_hours(question, before, kept):
    held = hadbatal.read(question, TODAY)
    assert (held.before, held.kept) == (Decimal(before), kept)
    assert ("exactly" in hadbatal.written(held)) is (held.before == held.asked)


@pytest.mark.parametrize("question", [
    "I cancelled at 23:30 on the 30th. The train left at 8:00 on the 2nd. The rule asks for at least 24 hours. Is it due?",
    "I cancelled at 8:00 on 30 November and the train left at 9:00 on 2 December. Refunds need more than 48 hours. Due?",
    "I cancelled 11 May 19:00. My flight was 12 May 18:00. A 50 EUR fee applies within 24 hours of departure. What do I pay?",
    "I cancelled at 8:00 on 3 March and the train left at 9:00 on 5 April. Refunds need more than 48 hours. Due?",
    "I cancelled at 6:00 on the 10th. The plane left at 9:00 on the 12th, 5 hours ahead of London. Refunds need more than 48 hours. Due?",   # where am I?
    "I cancelled at 9:00 pm on the 4th. The flight left at 8:00 am on the 6th, local time. Refunds need more than 24 hours. Due?"])   # which clock?
def test_a_deadline_with_something_open_is_not_worked_out(question):
    assert hadbatal.read(question, TODAY) is None


def test_a_total_is_given_when_it_is_asked():
    rule = "Change fee USD 100, my old fare was USD 300 and the new fare is USD 380. "
    assert said("fare-rules", rule + "Total cost to change?", fare="USD 300")["answer"].startswith("The change costs USD 180.00 in total")
    assert "in total" not in said("fare-rules", rule + "What does the change cost?", fare="USD 300")["answer"]


def test_a_flight_the_airline_cancelled_needs_no_deadline():
    body = said("fare-rules", "The airline cancelled my non-refundable ticket at 6:00 on the 10th; the flight was to leave at 9:00 on the 12th. "
                "The rule asks for 48 hours. Refund?", fare="Economy")
    assert body["answer"].startswith("Yes, the airline must refund")


# --- reserve-ratio ---

def test_a_deposit_in_two_reports_counts_once():
    sheet = rizab.read("Bank X says it holds 80 million USD and bank Y 45 million USD for ZEDUSD; 10 million USD of that is reported by both. "
                       "112 million tokens are in circulation. Fully backed?")
    assert (sheet.reserve, sheet.shared) == (Decimal(115 * 10**6), Decimal(10**7))
    assert rizab.read("Custodian A holds 310 million USD and custodian B 188.5 million USD of reserves; 470.2 million tokens are in supply. Some deposits "
                      "are counted twice. Fully backed?") is None   # how much is counted twice?
    assert rizab.read("ZEDUSD reserves: 100 million USD at bank A and 100 million USD at bank B, reported in both reports. 150 million tokens are out. Backed?") is None
    audited = rizab.read("Custodian A holds 300 million USD for ZEDUSD and custodian B 200 million USD. Both reports are audited. 480 million tokens are out. "
                         "Do reserves cover it?")
    assert audited.reserve == Decimal(500 * 10**6)


@pytest.mark.parametrize("written, symbol", [("a" * 40, "WBTC"), ("A" * 40, "WBTC"), ("1" * 40, "WBTC"), ("b" * 40, "0x" + "b" * 40)])
def test_the_address_of_a_feed_names_its_asset(written, symbol):
    rule = {"assets": {"WBTC": {"contract": "0x" + "1" * 40, "feed": "0x" + "a" * 40}}}
    assert reserve_ratio.asset_of(f"Feed 0x{written} at block 21,000,000?", rule)[0] == symbol


# --- gas-fee ---

@pytest.mark.parametrize("question, blocks", [
    ("Base fee on Ethereum: block 21000000 versus block 21,007,519?", [21000000, 21007519]),
    ("Base fee at blocks 21000000, 21000001 and 21000002?", [21000000, 21000001, 21000002]),
    ("Base fee at block 21000000, 2 gwei tip aside?", [21000000])])
def test_the_blocks_a_question_names(question, blocks):
    assert gas_fee.blocks_in(question) == blocks


@pytest.mark.parametrize("question, cost", [("An essay about costs: which median tip did block 65,150,143 show?", False),
                                            ("What does a transfer cost at block 21000000?", True),
                                            ("What does it cost to send ETH, with the base fee of block 21000000?", True), ("Transaction cost now?", True)])
def test_the_word_costs_alone_does_not_ask_for_a_transfer(question, cost):
    assert gas_fee.priced(question) is cost


def test_two_blocks_are_answered_in_the_order_asked():
    body = asked("gas-fee", "Which Ethereum block had the higher base fee, block 21000000 or block 21007519?", chain="ethereum")
    assert "18.19 gwei at block 21000000 and 14.69 gwei at block 21007519. The first is higher" in body["answer"]
    assert [row["block"] for row in body["blocks"]] == [21000000, 21007519] and body["blocks"][1]["gwei"] < body["blocks"][0]["gwei"]
    plain = asked("gas-fee", "Compare the Ethereum base fee of block 21000000 with that of block 21007519.", chain="ethereum")
    assert plain["answer"].endswith("at block 21007519.")   # the two figures are the answer


def test_two_blocks_are_no_average():
    body = asked("gas-fee", "Average Ethereum base fee from block 21000000 and block 21007519?", chain="ethereum")
    assert body["confidence"] == 0.5 and any("no average" in note for note in body["limits"])


def test_one_of_two_blocks_does_not_exist_yet():
    body = asked("gas-fee", "Compare the Ethereum base fee of block 21000000 with that of block 99999999.", chain="ethereum")
    assert "99,999,999 is not there yet" in body["answer"] and "blocks" not in body


# --- document-seal ---

NOTE, SECRET = "Berth 4 is free.", "00112233445566778899aabbccddeeff"
MARK = kodmac.worked("sha256", bytes.fromhex(SECRET), NOTE.encode())


@pytest.mark.parametrize("question", [
    f'HMAC-SHA-256 with key {SECRET} (hex) over "{NOTE}" should give {{}}. Does it?', f'Key (hex): {SECRET}. Algorithm: HMAC-SHA-256. Message: "{NOTE}" MAC: {{}}. Valid?',
    f'Our shared HMAC-SHA-256 key is {SECRET} (hex). The message reads "{NOTE}" and its tag is {{}}. Genuine?'])
def test_a_tag_under_a_shared_key(question):
    assert said("document-seal", question.format(MARK))["authentic"] is True
    other = said("document-seal", question.format(MARK[:-1] + ("0" if MARK[-1] != "0" else "1")))
    assert other["authentic"] is False and "shared key" in other["answer"]


def test_a_value_under_the_name_of_another_hash():
    digest = hashlib.md5(NOTE.encode(), usedforsecurity=False).hexdigest()
    body = said("document-seal", f'The archive gives SHA-256 = {digest} for "{NOTE}". Is the text unchanged?')
    assert body["authentic"] is True and "its MD5 hash, not SHA-256" in body["answer"] and "broken" in body["answer"]
    assert said("document-seal", f'The MD5 of "Berth 5 is free." is said to be {digest}. Genuine?')["authentic"] is False


def test_words_stamped_on_a_letter_are_not_its_text():
    assert said("document-seal", f'The letter is stamped "for official use only" and the SHA-256 is {MARK}. Authentic?')["authentic"] is None


def test_a_certificate_signed_before_the_goods_were_made():
    early = "Certificate of analysis: signature date 2026-10-02, manufacturing date 2026-10-15. Valid?"
    assert "signed on 2026-10-02" in document_seal.too_early(early, TODAY)
    assert document_seal.too_early("Certificate signed on 2026-10-20, goods manufactured on 2026-10-02. Valid?", TODAY) is None


def test_one_closing_word_asks_and_reports_nothing():
    assert petunjuk.clauses("The jar has no lot code. Consistent?") == ["The jar has no lot code"]
    assert petunjuk.clauses("It came on Monday. The maker's name is misspelled on the jar?")[-1] == "The maker's name is misspelled on the jar"
    assert petunjuk.clauses("The jar has no lot code. The barcode is consistent.")[-1] == "The barcode is consistent"


# --- invoice-match ---

@pytest.mark.parametrize("question, gap", [
    ("USD 512 was billed for banners. The order pays $4 per 1,000 valid views; the report counted 130,000 views, of which 5,500 were invalid.", "14"),
    ("USD 60 was billed for clicks at $5 per 1,000 clicks, full thousands only. Report: 12,900 clicks including 400 invalid clicks. Correct?", "0"),
    ("The bill says EUR 1,320.00 but we booked EUR 1,230.00. Does it match?", "90"),
    ("The invoice is USD 500.00. In the ledger it was keyed as USD 500.00. Match?", "0")])
def test_a_price_per_thousand_and_a_keying_slip(question, gap):
    assert invoisringkas.read(question, {}).gap == Decimal(gap)


@pytest.mark.parametrize("question", [
    "The invoice is USD 500.00 and it was posted $20 too high. Match?", "The invoice is USD 500.00 and USD 500.00 was posted twice. Match?",
    "Invoice of USD 500.00; USD 450.00 was entered after a USD 50.00 discount. Match?",
    "The ledger was posted at USD 890.00; the invoice, entered manually, says USD 980.00. Match?",
    "USD 60 was billed at $5 per 1,000 clicks. Report: 12,900 clicks of which 400 bot and 300 duplicate. Correct?"])
def test_an_invoice_with_an_amount_left_over_is_not_read_here(question):
    assert invoisringkas.read(question, {}) is None


# --- contract-audit ---

@pytest.mark.parametrize("body, severity", [("require(t.approve(r, a));", "medium"), ("bool ok = t.approve(r, a); require(ok);", "medium"), ("t.approve(r, a);", "low"),
                                             ("SafeERC20.forceApprove(t, r, a);", None)])
def test_an_approval_that_needs_true_or_ignores_the_result(body, severity):
    answer = said("contract-audit", f"Audit: function lend(IERC20 t, address r, uint256 a) external onlyOwner {{ {body} }}")["answer"]
    assert (f"unsafe token approval ({severity} severity)" in answer) if severity else "approval" not in answer


# --- speed ---

@pytest.mark.parametrize("part", ["10 units both ", "at 6:00 on the 1st cancelled ", "1200Z GROUND STOP ", "5 minutes late 10:00 arrives ", "block 21000000 and ",
                                  "$5 per 1,000 a ", "hmac key " + "ab" * 16 + " ", "million USD in both reports ", "sent 10:00 new departure 11:00, ", "on 3 March at 9:00 "])
def test_long_questions_are_read_quickly(part):
    def work(text):
        stokkumpulan.read(text)
        hadbatal.read(text, TODAY)
        jadualterbang.read(text)
        gas_fee.blocks_in(text)
        invoisringkas.read("USD " + text, {})
        kodmac.read(text)
        rizab.read(text)
        document_seal.too_early(text, TODAY)
    within(1.5, work, filled(part))

