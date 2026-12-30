"""Shapes of question the node asks in its epochs, in words of our own: promises that are no uptime, return terms, attestations and raw figures stated in the question.
No network."""
import asyncio
import datetime as dt
import json

import pytest

from app import run
from servis import macro_print, wallet_balance
from teras import balasan, hasil, janji, katalog, mentah, polisi, rizab, tarikh
from teras.klien import SourceDown
from ujian import pantas
from ukur.rakaman import Replay

LIVE = katalog.live()
NOW = dt.datetime(2026, 12, 30, 12, tzinfo=dt.UTC)


class Silent(Replay):
    """No source answers: whatever is told comes from the question."""

    def now(self):
        return NOW

    async def _http(self, method, url, headers, body):
        raise SourceDown("not asked")


def said(service, question, **params):
    return asyncio.run(run(LIVE[service], {"question": question, **params}, Silent()))


# --- sla-math: promises that are no uptime ---

@pytest.mark.parametrize("question, start, value", [
    ("Of 500 parcels shipped in May, 14 were late. Was our 98% on-time SLA breached?",
     "Yes, the SLA was breached. The rate was 97.2% (486 of 500), below the 98% target.", 97.2),
    ("97% of pallets must arrive undamaged. 640 pallets arrived, 12 damaged. Did we miss the SLA?",
     "No, the SLA was not breached. The rate was 98.13% (628 of 640), at or above", 98.125),
    ("The contract allows no more than 2% of orders late. 1,250 orders shipped in July, 31 of them late. Did we comply?",
     "No, the SLA was not met. The failure rate was 2.48% (31 of 1,250), over the 2% limit.", 2.48),
    ("The desk promises that 92% of P2 tickets are fixed within 8 hours. There were 150 P2 tickets and 141 were fixed within 8 hours. Was the SLA met?",
     "Yes, the SLA was met. The rate was 94% (141 of 150)", 94),
    ("98% of calls must be answered within 30 seconds. In June 2,450 calls came in and 2,389 were answered within 30 seconds. Was the SLA met?",
     "No, the SLA was not met. The rate was 97.51% (2,389 of 2,450), below the 98% target.", 97.510204),
    ("SLA: 90% of cases closed within a day. 47 cases were opened, 3 are still open, 41 of the 44 closed cases were in time. Met?",
     "Yes, the SLA was met. The rate was 93.18% (41 of 44)",
     93.181818),
    ("The contract asks for 97% of parcels by noon. We handed over 1,320 parcels; 1,288 came by noon, 25 came later and 7 are lost. Was the SLA met?",
     "Yes, the SLA was met. The rate was 97.58% (1,288 of 1,320)", 97.575758),
    ("Fill rate SLA 99%: 5,000 lines ordered, 37 lines short, 8 lines wrong. Met?", "Yes, the SLA was met. The rate was 99.1% (4,955 of 5,000)", 99.1)])
def test_a_share_of_counted_things(question, start, value):
    body = said("sla-math", question)
    assert body["answer"].startswith(start) and body["value"] == value and body["uptime_pct"] is None


@pytest.mark.parametrize("question", [
    "SLA 98% on time. 1,000 deliveries, 985 on time, 10 late, 5 cancelled by customers. Met?",   # the five have no part
    "SLA: 99% of nightly jobs succeed. 30 nightly jobs, 1 failed. A rerun counts as success. Met?",
    "SLA 95% in time. January: 80 tickets, 77 on time. February: 90 tickets, 81 on time. Met?",
    "SLA 90% in time. 60 of 65 urgent and 110 of 135 other tickets were in time. Met?",
    "SLA 98% on time. 400 shipments in total, 380 on time, 15 late. Met?"])   # 380 and 15 are not 400
def test_counts_that_do_not_fit_together_are_not_judged(question):
    body = said("sla-math", question)
    assert janji.share(question) is None and body.get("compliant") is None and body["confidence"] < 0.9


@pytest.mark.parametrize("question, kept, value", [
    ("p95 response below 300 ms. Samples in ms: 100, 110, 120, 300. Met?", False, 300), ("p95 response of at most 300 ms. Samples in ms: 100, 110, 120, 300. Met?", True, 300),
    ("75th percentile under 200 ms. Samples in ms: 100, 110, 120, 300. Met?", True, 120)])
def test_a_percentile_of_listed_samples(question, kept, value):
    told = janji.percentile(question)
    assert told.kept is kept and told.value == value


def test_a_percentile_needs_every_sample():
    assert janji.percentile("p95 below 300 ms. 6 samples in ms: 100, 110, 120, 300. Met?") is None
    assert janji.percentile("p95 below 300 ms by interpolation. Samples in ms: 100, 110, 120, 300. Met?") is None


def test_every_quantity_needs_its_limit_and_its_value():
    told = janji.limits("Jitter below 5 ms and packet loss of at most 0.1% are promised. Measured: jitter 3.2 ms, packet loss 0.1%. Kept?")
    assert told.kept is True and [row["met"] for row in told.parts["limits"]] == [True, True]
    assert janji.limits("Packet loss below 0.1% is promised. Measured: packet loss 0.1%. Kept?").kept is False
    assert janji.limits("Packet loss below 0.5%, latency below 30 ms. Measured latency 28 ms. Kept?") is None
    assert janji.limits("Latency below 1 second is promised. Measured latency 800 ms. Kept?") is None   # two units


@pytest.mark.parametrize("question, kept, minutes", [
    ("Response SLA is 30 minutes. The alarm was raised at 23:50 and the engineer responded at 00:10. Met?", True, 20),
    ("Restore SLA is 4 hours. The outage began 2026-10-12 21:40 and service was restored 2026-10-13 02:05. Met?", False, 265),
    ("First response within 15 minutes and resolution within 4 hours. Opened 08:00, first reply 08:12, resolved 12:30. Met?", False, 270)])
def test_the_time_between_two_stamps(question, kept, minutes):
    told = janji.lasted(question)
    assert told.kept is kept and told.value == minutes


def test_an_automatic_message_is_no_response_and_office_hours_are_not_counted():
    told = janji.lasted("First response within 30 minutes. Opened 09:00, automatic receipt sent 09:00, engineer replied 09:45. Met?")
    assert told.kept is False and told.value == 45 and "automatic message does not count" in told.text
    assert janji.lasted("Response within 4 business hours. Opened 16:30, answered 18:00. Met?") is None


@pytest.mark.parametrize("question", ["99.9% uptime over 30 days, planned maintenance excluded. Down 70 minutes, 40 of them planned maintenance. Was it kept?",
                                      "99.9% a month (30-day month = 43,200 minutes, max 43.2 min unscheduled downtime). 30 min unscheduled outage and 40 min "
                                       "announced maintenance "
                                      "inside the agreed maintenance window. Met?"])
def test_maintenance_that_does_not_count_is_left_out(question):
    body = said("sla-math", question)
    assert body["compliant"] is True and body["downtime_minutes"] == 30 and body["confidence"] > 0.9


def test_an_uptime_and_a_share_of_tickets_are_two_promises():
    body = said("sla-math", "Uptime was 99.9%. The SLA asks that 95% of tickets are answered in 1 hour. Met?")
    assert body["compliant"] is None and "two promises" in body["answer"]


# --- return-window: the terms stand in the question ---

@pytest.mark.parametrize("question, start, days", [
    ("Fenmark: sale items 14 days, everything else 45 days. My sale boots came on 2 October 2026 and I ask on 20 October 2026. Can they go back?",
     "No, the return is not allowed: 18 days is past the 14-day", 14),
    ("Fenmark: sale items 14 days, everything else 45 days. My full-price boots came on 2 October 2026 and I ask on 20 October 2026. Can they go back?",
     "Yes, the return is allowed: 18 days is within the 45-day", 45),
    ("Fenmark gives members 60 days and everybody else 30 days. I am not a member and it is day 41. Can I return the boots?",
     "No, the return is not allowed: 41 days is past the 30-day", 30),
    ("Fenmark gives members 60 days and everybody else 30 days. I am a member and it is day 41. Can I return the boots?",
     "Yes, the return is allowed: 41 days is within the 60-day", 60),
    ("Fenmark takes unopened food back within 60 days and opened food within 14 days. I opened the bag and it is day 20. Is a return allowed?",
     "No, the return is not allowed: 20 days is past the 14-day", 14),
    ("Fenmark: 14 days for a refund, 60 days for store credit. It is day 25. What can I still get?", "Store credit only", 60),
    ("Fenmark: refunds within 14 days with receipt, store credit within 60 days without receipt. I have no receipt and it is day 10. Can I get my money back?",
     "Store credit only: a refund needs the receipt.", 60),
    ("Fenmark: 30 days, items must be in original packaging. I threw the box away on day 3. It is day 8. Return OK?",
     "No, the return is not allowed: the goods must be in the original packaging, and they are not. 8 days", 30),
    ("Bought 1 March 2026, delivered 10 March 2026. Fenmark takes returns for 30 days from purchase. Can I return it on 5 April 2026?",
     "No, the return is not allowed: 35 days is past the 30-day window, which ended on 2026-03-31.", 30),
    ("Fenmark accepts returns within 30 days except swimwear. I bought a swimsuit 3 days ago. Can I return it?",
     "No, the return is not allowed: the terms leave out swimwear.", 30),
    ("Members get 60 days for returns, non-members 30 days. I am not a member and it's been 35 days. Can I return it?",
     "No, the return is not allowed: 35 days is past the 30-day window for non-members", 30),
    ("Fenmark: bikes can be returned for 60 days if unridden. I rode the bike once and it's day 5. Can I return it?",
     "No, the return is not allowed: the goods must be unused", 60),
    ("Fenmark: returns within 20 days. I opened the parcel on day 3 and tried it on day 5. It is day 24. Return OK?", "No, the return is not allowed: 24 days", 20),
    ("Fenmark allows 14 days for returns and 30 days for exchanges. I bought the lamp 3 weeks ago. What is still available?", "An exchange only", 30),
    ("Fenmark: 30-day returns, items must be unused. I washed the jacket and it is day 9. Allowed?",
     "No, the return is not allowed: the goods must be unused, and they are not. 9 days is within the 30-day window.",
     30),
    ("Fenmark accepts returns for 45 days, opened earbuds are final sale. I opened the earbuds, day 10. Return allowed?", "No: by the terms given, no return is taken", 45),
    ("Fenmark accepts returns for 45 days, opened earbuds are final sale. My lamp is here, day 10. Return allowed?", "Yes, the return is allowed: 10 days", 45),
    ("Fenmark sends a free replacement when transit damage is reported within 5 days. Standard returns are taken for 30 days, buyer pays postage. "
     "The bowl delivered on 4 November 2026 was cracked and I report it on 14 November 2026. What applies?", "Only an ordinary return: the fault was reported on day 10", 30),
    ("Fenmark sends a free replacement when transit damage is reported within 5 days. Standard returns are taken for 30 days. The bowl delivered on 4 November 2026 "
     "was cracked and I report it on 7 November 2026. What applies?", "Yes: the fault was reported on day 3", 5),
    ("The parcel came two days late. Fenmark takes returns within 30 days. It has been 12 days. Can I return it?",
     "Yes, the return is allowed: 12 days is within the 30-day", 30),
    ("Is day 30 still inside the 30-day return window of Fenmark?", "Yes, the return is allowed: 30 days is within the 30-day window, on its last day", 30)])
def test_the_terms_of_the_question_are_applied_to_its_case(question, start, days):
    body = said("return-window", question, retailer="Fenmark")
    assert body["answer"].startswith(start) and body["return_window_days"] == days


def test_delivery_counts_when_the_order_is_dated_too():
    body = said("return-window", "Fenmark: returns within 30 days of delivery. Ordered on 1 May 2026, delivered on 9 May 2026, sent back on 5 June 2026. Allowed?",
     retailer="Fenmark")
    assert body["days_used"] == 27 and body["window"]["last_day"] == "2026-06-08" and body["answer"].startswith("Yes")


def test_a_window_for_other_goods_is_not_used():
    body = said("return-window", "Fenmark's policy: electronics 15 days, clothing 60 days. It is day 30. Can I return it?", retailer="Fenmark")
    assert body["verdict"] == "unknown" and body["confidence"] < 0.9 and "15 days for electronic goods; 60 days for clothing" in body["answer"]


def test_who_pays_and_what_is_paid_back():
    body = said("return-window", "Fenmark: returns within 30 days, "
                "15% restocking fee. My $400 monitor arrived on 2026-11-20 and I return it on 2026-12-10. What refund do I get?")
    assert "The refund is $340.00 of $400.00." in body["answer"] and body["fee"] == "a fee of 15 % is kept"
    flat = said("return-window", "Fenmark gives a 60-day guarantee; a $75 pickup fee is charged. I have had it for 45 days. What do I get back for a $900 mattress?")
    assert "The refund is $825.00 of $900.00." in flat["answer"]


def test_the_name_of_a_shop_is_no_kind_of_goods():
    assert polisi.read("Alder Shoes: sale items 14 days, everything else 45 days. A lamp, day 20. Return?", NOW.date(), "Alder Shoes").chosen.days == 45


def test_goods_that_are_still_to_come_get_their_last_day():
    body = said("return-window", "The policy gives 28 days. What is the last day to return a coat delivered on 3 February 2027 to Fenmark?", retailer="Fenmark")
    assert body["answer"].startswith("The last day is 2027-03-03") and body["confidence"] > 0.9


# --- reserve-ratio: an attestation in the question ---

@pytest.mark.parametrize("question, ratio, kept", [
    ("Reserves of $1.05 billion back 1.0 billion tokens. The issuer promises at least 106% coverage. Is that kept?", 1.05, False),
    ("Reserves are 88.0 million EUR in cash and 14.0 million EUR in bills. The supply is 60.0 million on Ethereum and 45.0 million on Polygon. Backed?", 0.97142857, False),
    ("Gold reserves of 1,250 kg and 750 kg. 1,980,000 tokens are outstanding, each 1 gram. Fully backed?", 1.01010101, True)])
def test_a_sheet_is_added_up(question, ratio, kept):
    body = said("reserve-ratio", question, asset="ZUSD")
    assert body["reserve_ratio"] == ratio and body["promise_kept"] is kept and body["answer"].startswith("Yes" if kept else "No")


@pytest.mark.parametrize("question", [
    "Reserves rose from $400 million to $450 million while 430 million tokens circulate. Backed?",
     "Reserves are $500 million, of which $480 million in bills. 495 million tokens. Backed?",
    "Reserves: 100 million USD. Tokens: 80 million on Ethereum, 25 million on Base; 5 million were burned. Backed?",
    "Reserves of 240 million USD. 236 million tokens, 36.0 million of them locked in a bridge. Backed?",   # nothing says whether the copies are counted
    "Gold reserves of 1,250 kg. 1,250,000 tokens are outstanding. Backed?"])   # what one token stands for is not said
def test_a_sheet_with_an_open_figure_is_not_added_up(question):
    assert rizab.read(question) is None


# --- raw figures ---

def test_a_raw_supply_is_scaled_and_no_chain_is_read():
    body = said("token-supply", "decimals() is 8, not 18, and totalSupply() returned 0x2386f26fc10000. How many whole tokens are there?", token="ABC")
    assert body["total_supply"] == 100_000_000 and body["evidence"] == []
    assert mentah.supply("Raw totalSupply is 80277818764390000 with 6 decimals; what if decimals were 8?") is None
    assert mentah.supply("What is totalSupply() of DAI at block 20000000 and how many decimals does it have?") is None


def test_an_address_record_and_a_call_argument():
    assert mentah.coins('"funded_txo_sum": 900, "spent_txo_sum": 400')[0] == 500
    assert mentah.coins('chain_stats: funded_txo_sum: 900, spent_txo_sum: 400, mempool_stats: funded_txo_sum: 5, spent_txo_sum: 0') is None
    address = "0x28C6c06298d514Db089934071355E5743bf21d60"
    body = said("wallet-balance", f"How is the address {address} encoded as an argument of balanceOf(address)?", address=address)
    assert body["encoded"] == "0x" + "0" * 24 + address[2:].lower() and body["call_data"] == "0x70a08231" + body["encoded"][2:]
    assert mentah.encoded(f"How is the balance of {address} encoded in the result?", address) is None


@pytest.mark.parametrize("question, rate", [("The APY is 4.0% and rises 10%. New APY?", "4.4"), ("The APY is 5% and falls by 50 bps. New APY?", "4.5"),
                                            ("The APY is 5% and drops by 2 percentage points. New APY?", "3"), ("The APY is 10% and rises 10%. New APY?", "11"),
                                            ("The APY went from 3.50% to 4.20%. How large is the change?", "4.2")])
def test_a_stated_rate_that_moves(question, rate):
    assert float(hasil.stated(question)[0]) == float(rate)


def test_a_moving_rate_with_a_rate_left_over_is_not_worked_out():
    assert hasil.stated("Base rate 5% falls 20% and rewards are 2%. New total?") is None
    assert hasil.stated("Has the APY risen by 10% since 1 December?") is None


# --- names and dates ---

def test_a_name_of_the_world_bank_with_a_space_at_its_end_is_found():
    class Lists(Silent):
        async def _http(self, method, url, headers, body):
            rows = [{"id": "SSA", "iso2Code": "ZF", "name": "Sub-Saharan Africa (excluding high income)"}, {"id": "SSF", "iso2Code": "ZG", "name": "Sub-Saharan Africa "}]
            row = {"indicator": {"value": "Unemployment, total (% of total labor force)"}, "date": "2024", "value": 5.67}
            return 200, json.dumps([{"lastupdated": "2026-12-16"}, [row] if "/SSF/" in url else rows if "indicator" not in url else None]).encode()
    ask = {"question": "Which unemployment rate had Sub-Saharan Africa in 2024?", "country": "Sub-Saharan Africa", "indicator": "unemployment rate", "year": "2024"}
    assert macro_print.VERSION and asyncio.run(run(LIVE["macro-print"], ask, Lists()))["value"] == 5.67


@pytest.mark.parametrize("text, found", [("with 6 decimals", 0), ("8 marks", 0), ("on 6 December", 1), ("6 Dec 2026", 1), ("Sept 3", 1), ("3 May", 1), ("12 Augustus", 0)])
def test_a_word_that_begins_like_a_month_is_no_date(text, found):
    assert len(tarikh.dates(text, NOW.date())) == found


READERS = {"promise": janji.read, "share": janji.share, "tidied": janji.tidied, "terms": lambda text: polisi.read(text, NOW.date()),
           "refund": lambda text: polisi.fee_of(text, text),
           "sheet": rizab.read, "supply": mentah.supply, "coins": mentah.coins, "encoded": lambda text: mentah.encoded(text, "0x" + "a" * 40), "moved": hasil.moved}
PARTS = ["12 of 40 late, ", "95% of ", "under 5 ms ", "1,", "day 3 ", "30 days for returns ", "5 minutes, 4 of them planned ", "1 million tokens reserves ",
         "except swimwear and ", "if unused ", "uptime 99% ", "tokens at $1 ",
         "handed over 5 ", "address encoded ", "decimals() = ", "from 3% to 4% ", "09:10 opened ", "return ", "10 tokens each ", "a ", "returned within ", "$5 return fee "]


@pytest.mark.parametrize("part", PARTS)
def test_the_new_readers_stay_fast_on_a_repeated_text(part):
    for read in READERS.values():
        pantas.within(0.6, read, pantas.filled(part))


def test_a_fee_for_other_goods_is_not_kept():
    asked = ("Fenmark: a 90-day window for returns, 10% restocking fee on opened electronics. My $250 tablet is {} "
             "and it is day {}. What refund will I get?")
    kept, sealed = (said("return-window", asked.format(state, 40)) for state in ("opened", "unopened"))
    assert "The refund is $225.00 of $250.00." in kept["answer"] and kept["fee"] == "a fee of 10 % is kept"
    assert "The refund is $250.00 of $250.00." in sealed["answer"] and "10 %" not in sealed["answer"]
    late = said("return-window", asked.format("opened", 95))
    assert late["verdict"] == "not_allowed" and "refund is" not in late["answer"]


def test_a_step_without_a_figure_is_not_added_up():
    assert hasil.stated("The pool shows 5% base APY and 2% rewards. What is the total?")[0] == 7
    for step in ("rewards fall by half", "rewards double", "the base rate is halved", "the base rate rises by 10%"):
        assert hasil.stated(f"The pool shows 5% base APY and 2% rewards, and {step}. The total?") is None


def test_a_price_a_token_behind_the_supply():
    sheet = rizab.read("Sample: 500 million tokens at 1 USD. Reserves: 320 million USD in bills, 150 million USD in cash and 40 million USD in repos. "
                       "Is it fully backed?")
    assert sheet.ratio == 102 and sheet.supply == 500_000_000
    assert rizab.read("Reserves are 98 million EUR in deposits for 200 million tokens at 0.50 EUR. Minimum coverage is 97%. Is it met?").ratio == 98


def test_what_the_terms_leave_open_lowers_the_confidence():
    plain = said("return-window", "Fenmark accepts returns within 30 days. I bought a jacket 3 days ago. Can I return it?")
    assert plain["confidence"] > 0.9
    for terms in ("within 30 days except swimwear and gift cards", "within 30 days if unlaundered"):
        open_ = said("return-window", f"Fenmark accepts returns {terms}. I bought a jacket 3 days ago. Can I return it?")
        assert open_["verdict"] == "allowed" and open_["confidence"] < 0.9 and terms.split()[-1] in " ".join(open_["limits"])


def test_reruns_and_a_promised_uptime():
    assert janji.share("98 of 100 backups succeeded; the two failed ones were rerun and succeeded. SLA 99%. Met?") is None
    first = janji.share("98 of 100 backups succeeded; the failed ones are being looked at. SLA 99%. Met?")
    assert first.value == 98 and first.kept is False
    body = said("sla-math", "Uptime 99.95% promised. In April 2026 the service was down for 12 minutes and 14 minutes. Was the SLA met?")
    assert body["uptime_pct"] == 99.939815 and body["compliant"] is False


@pytest.mark.parametrize("question", [
    "Tokens: 80 million. Reserves: 81 million USD on 30 June and 78 million USD on 31 July. Fully backed on 31 July?",
    "250 million tokens at $1. Reserves of $200 million in bills, $30 million in cash and $25 million in bitcoin, which does not count. Fully backed?"])
def test_reserves_that_are_no_plain_sum_are_not_added_up(question):
    assert rizab.read(question) is None


def test_a_dollar_a_token():
    assert rizab.read("250 million tokens at $1. Reserves of $200 million in bills and $30 million in cash. Fully backed?").ratio == 92


@pytest.mark.parametrize("question, start", [
    ("We promise 99.95% availability. In November we had outages of 12 minutes and 1 hour 5 minutes. Did we breach?", "Yes, the SLA was breached. Uptime was 99.8218%"),
    ("We promise 99.5% availability. In November we had outages of 12 minutes and 1 hour 5 minutes. Was it breached?", "No, the SLA was not breached. Uptime was 99.8218%"),
    ("We promise 99.95% availability. In November we had outages of 12 minutes and 1 hour 5 minutes. Was it kept?", "Uptime was 99.8218%")])
def test_a_question_about_a_breach_gets_its_yes_or_no_first(question, start):
    body = said("sla-math", question)
    assert body["answer"].startswith(start) and body["uptime_pct"] == 99.821759 and "%" in body["answer"].split("target")[0].rsplit(" the ", 1)[1]


@pytest.mark.parametrize("question", [
    "We received 60 tickets, 3 are still open. 41 of the 44 closed cases were answered in time. The SLA is 90%. Met?",
    "We had 50 tickets, 4 were late and 5 are still open. The SLA is 90% in time. Met?",
    "The SLA is 95% of 200 gold tickets and 95% of 190 silver tickets answered in time. Met?"])
def test_counts_that_leave_something_open_are_not_judged(question):
    assert janji.share(question) is None


def test_office_hours_stop_the_clock_reader():
    told = "First response within 30 minutes{}. The ticket was opened 2026-11-05 17:45 and answered 2026-11-05 18:20. Met?"
    assert janji.read(told.format(" in business hours")) is None and janji.read(told.format("")).value == 35


@pytest.mark.parametrize("question", [
    "Fees were 3 million USD. Reserves of 100 million USD stand behind 90 million tokens. Backed?",
    "Reserves of 100 million USD in 3 accounts for 90 million tokens. Backed?",
    "Reserves of 100 million USD. 90 million tokens. A bridge has 30 million locked, 25 million are copies elsewhere, counted once. Backed?"])
def test_an_amount_without_a_part_stops_the_sheet(question):
    assert rizab.read(question) is None


def test_figures_of_the_mempool_and_of_a_result_are_left_alone():
    assert mentah.coins("mempool_stats: funded_txo_sum: 5, spent_txo_sum: 0") is None and mentah.coins("funded_txo_sum: 5, spent_txo_sum: 0")[0] == 5
    address = "0x" + "a" * 40
    assert mentah.encoded(f"The address {address} gave the result encoded as 0x01: how much is that?", address) is None
    assert mentah.encoded(f"How is the address {address} encoded for a call?", address)[0].endswith("a" * 40)


def test_two_coins_on_one_chain_are_both_read(monkeypatch):
    async def each(ask, client, symbols):
        return balasan.reply(" and ".join(symbols), method="m", confidence="computed")
    monkeypatch.setattr(wallet_balance, "each", each)
    body = said("wallet-balance", "How much USDC and how much SOL does it hold?", address="9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVL9zYtAWWM", chain="solana")
    assert body["answer"] == "SOL and USDC"


@pytest.mark.parametrize("question, verdict, used", [
    ("Fenmark takes returns: rugs 60 days, electronics 15 days. I bought a kettle 30 days ago. Can I return it?", "unknown", 30),
    ("Fenmark takes opened goods back for returns within 14 days, others 30 days. The lamp arrived yesterday. Can I return it?", "allowed", 1),
    ("Fenmark: returns within 20 days. I opened the parcel on day 3 and sent it back on day 24. Was the return accepted?", "not_allowed", 24),
    ("Fenmark: returns within 30 days, items must be unused. I never washed the shirt, it has been 9 days. Return allowed?", "allowed", 9)])
def test_the_goods_and_the_day_of_the_case(question, verdict, used):
    body = said("return-window", question)
    assert (body["verdict"], body["days_used"]) == (verdict, used), body["answer"]


def test_the_name_of_the_shop_is_no_kind_of_goods():
    body = said("return-window",
                "Scarf Corner: returns for clothing 10 days, for furniture 40 days. I got a gift from Scarf Corner 20 days ago. Can I return it?",
                retailer="Scarf Corner")
    assert body["verdict"] == "unknown"
