"""Shapes of question the node asks in its epochs, in words of our own: a period written twice, a stated reserve, a fare that comes back as credit, a hashprice from stated
figures, tokens sent to a dead address, an invoice as "qty 2 x $4,600.00", units in quarantine, several days at once, the parts of a CAISO price. No network."""
import datetime as dt
from decimal import Decimal

import pytest

from teras import bakaran, invoisbutir, julathari, kreditambang, kuarantin, llama, nisbah, tempohsetara
from ujian.pantas import filled, within
from ujian.test_soalan_nod_7 import said
from ujian.test_soalan_nod_8 import asked

TODAY = dt.date(2026, 12, 31)
DEAD = "0x000000000000000000000000000000000000dEaD"


# --- sla-math: the period a second time ---

@pytest.mark.parametrize("question, uptime, kept", [
    ("June, a 30-day month = 43,200 min, 99.95% promised. Log: 31.5 min unplanned P2 outage. Met?", 99.927083, False),
    ("Window: 10,080 min (one week). SLO 99.9%. 10 min of outage. Met?", 99.900794, True),
    ("Uptime target 99.9% for a 30-day month = 720 hours. Outages: 25 minutes and 14 minutes. Met?", 99.909722, True),
    ("January (44,640 minutes): 44 minutes down. Target 99.9%. Compliant?", 99.901434, True),
    ("In a 30-day month (43,200 min) the whole site was down for 43,200 minutes. SLA 99.9%. Met?", 0.0, False),
    ("In the last week (6 minutes of downtime) did we meet 99.95%?", 99.940476, False)])
def test_the_period_is_no_downtime(question, uptime, kept):
    body = said("sla-math", question)
    assert (body["uptime_pct"], body["compliant"]) == (uptime, kept)


@pytest.mark.parametrize("text", ["a 30-day month (43,100 min) with", "a loss = 43,200 min in", "outage (43,200 min) today", "30 days, 43,200 minutes lost"])
def test_other_figures_stay(text):
    assert tempohsetara.without(text, Decimal(43200)) == text


# --- reserve-ratio ---

@pytest.mark.parametrize("question, ratio, full", [
    ("Snapshot for BridgedETH-Q: 8,400.0 ETH locked on Ethereum vs 8,750.0 wrapped minted on Arbitrum. Backing percentage?", 96.0, False),
    ("LockedSOL-Z has 90,000 SOL locked and 90,000 minted on Base. Fully backed?", 100.0, True),
    ("Escrow check: 2.4 million USDC in escrow on Ethereum against 2.5 million bridged USDC.e minted on Avalanche.", 96.0, False)])
def test_what_is_locked_is_a_reserve(question, ratio, full):
    body = said("reserve-ratio", question)
    assert (body["value"], body["fully_backed"], body["confidence"]) == (ratio, full, 0.99)


@pytest.mark.parametrize("tail", [", of which 200 were burned", ". Since then 50 tokens have been redeemed", ". Another 30 ETH were withdrawn"])
def test_an_amount_that_changes_the_sum_stops_the_ratio(tail):
    assert nisbah.stated("1,200 ETH locked and 1,100 wrapped ETH minted. Ratio?")
    assert nisbah.stated(f"1,200 ETH locked and 1,100 wrapped ETH minted{tail}. Ratio?") is None


# --- fare-rules: a credit less a fee ---

@pytest.mark.parametrize("question, answer", [
    ("Tomas cancels a $610 non-refundable ticket. Terms: a travel credit less a $75 fee, no cash back. What does he get?",
     "USD 535.00 comes back as a travel credit, not as cash: the fare of USD 610.00 less the fee of USD 75.00."),
    ("Fare EUR 340, nonrefundable. Cancellation: voucher for what is left after a EUR 60 penalty. Lena cancels. How much?",
     "EUR 280.00 comes back as a travel credit, not as cash: the fare of EUR 340.00 less the fee of EUR 60.00."),
    ("Can I get cash back? $280 non-refundable fare; if I cancel I get a flight credit after a $40 fee.",
     "No cash refund: USD 240.00 comes back as a travel credit, not as cash: the fare of USD 280.00 less the fee of USD 40.00."),
    ("Non-refundable $500 fare. Change fee $75, cancellation fee $120, the rest as credit less that fee. I cancel. How much credit?",
     "USD 380.00 comes back as a travel credit, not as cash: the fare of USD 500.00 less the fee of USD 120.00."),
    ("A $95 non-refundable ticket gives travel credit minus a $120 cancellation fee. What is left if I cancel?",
     "Nothing is left: the fee of USD 120.00 is not below the fare of USD 95.00, so there is no travel credit.")])
def test_a_credit_less_a_fee(question, answer):
    body = said("fare-rules", question)
    assert (body["answer"], body["refundable"], body["confidence"]) == (answer, False, 0.99)


CREDIT = "I cancel a $300 non-refundable fare and get a travel credit less a $50 fee."


@pytest.mark.parametrize("question", [
    CREDIT + " There are two passengers.", CREDIT + " The fee is per person.", CREDIT + " The credit loses 10% a month.", CREDIT + " A bag was $40.",
    CREDIT.replace("a travel credit less", "no travel credit, less"), CREDIT.replace("travel credit", "credit card refund"), CREDIT.replace("$50", "EUR 50"),
    "The airline cancelled my $300 non-refundable flight and offers a travel credit less a $50 fee.", CREDIT + " I booked 5 hours ago.", CREDIT + " I booked it yesterday."])
def test_credits_that_are_not_worked_out(question):
    assert kreditambang.read(CREDIT).credit == 250 and kreditambang.read(question) is None


def test_a_right_to_the_money_comes_before_a_credit():
    late = said("fare-rules", "$350 nonrefundable fare booked 5 hours ago, departing in 40 days. If I cancel I get a credit minus a $60 fee. What do I get?")
    soon = said("fare-rules", "I booked a $300 non-refundable fare 20 minutes ago, leaving in 40 days. If I cancel I get a travel credit less a $50 fee.")
    gone = said("fare-rules", "Non-refundable $300 fare; the flight was cancelled by the airline, which offers a travel credit less a $50 fee. Must I take it?")
    assert late["refundable"] and soon["refundable"] and gone["refundable"]
    assert kreditambang.read("My $300 non-refundable flight was cancelled by the airline: a travel credit less a $50 fee?") is None


# --- hashprice: a scenario ---

SLIDE = "With BTC at $104,500, difficulty 121.5 T, a subsidy of 3.125 BTC and fees of 0.037 BTC per block, what is the hashprice at block 905,000 in dollars per PH a day?"


def test_a_scenario_is_worked_out_from_its_own_figures():
    body = said("hashprice", SLIDE, block_height="905000")
    assert body["answer"].startswith("The hashprice is $54.71 per PH/s per day (52,352.75 sats): 3.162 BTC per block")
    assert body["block_height"] == 905000 and body["confidence"] == 0.99
    body = said("hashprice", "Difficulty 142.3 T, subsidy 3.125 BTC, fees 0.02 BTC per block, bitcoin at $91,500. Hashprice?")
    assert "44,460.02 sats per PH/s per day ($40.68)" in body["answer"]


@pytest.mark.parametrize("question", [SLIDE.replace("difficulty 121.5 T, a", "that difficulty, fees 0.03 BTC, a"), SLIDE.replace("BTC at $104,500", "BTC as it was"),
                                      SLIDE.replace("a subsidy of 3.125 BTC and ", ""), SLIDE + " We say $52 per PH/s per day."])
def test_a_block_is_read_when_a_figure_is_missing_or_claimed(question):
    from servis import hashprice
    assert hashprice.scenario(SLIDE) and not hashprice.scenario(question)


@pytest.mark.parametrize("tail, reward, fees", [
    ("fees of 0.037 BTC per block", None, "0.037"), ("ignoring fees, reward 3.125 BTC", "3.125", None), ("without fees, a 3.125 BTC subsidy", "3.125", None),
    ("the subsidy plus fees of 0.05 BTC", None, "0.05"),
    ("fees 0.02 BTC per block, reward 3.125 BTC", "3.125", "0.02"), ("3.125 BTC per block plus 0.05 BTC in fees", "3.125", "0.05")])
def test_a_reward_and_its_fees_are_told_apart(tail, reward, fees):
    from servis import hashprice
    question = f"Difficulty 121.5 T, {tail}. Hashprice?"
    paid, extra = hashprice.paid_in(question), hashprice.fees_in(question)
    assert (paid and str(hashprice.number(paid)), extra and str(hashprice.number(extra))) == (reward, fees)


# --- token-supply: sent to a dead address ---

@pytest.mark.parametrize("question, dead, tail", [
    (f"They sent 300M of 1B tokens to {DEAD} and call it a 30% burn, but totalSupply() is 1,000,000,000 as before.", 300_000_000, "700,000,000 that can move."),
    ("25% was burned: 100M tokens went to the dead wallet and totalSupply() still shows 1,000,000,000. True?", 100_000_000, "The claimed 25% does not fit these figures."),
    ("totalSupply() is 21,000,000 and 1,000,000 tokens sit at the zero address. Was the supply reduced?", 1_000_000, "20,000,000 that can move.")])
def test_tokens_at_a_dead_address_still_count(question, dead, tail):
    body = said("token-supply", question)
    assert body["at_burn_addresses"] == dead and body["answer"].endswith(tail) and body["answer"].startswith("The total supply is still ")


@pytest.mark.parametrize("question", [
    f"They sent 300M tokens to {DEAD}. totalSupply() fell to 700,000,000.", f"They sent 300M tokens to {DEAD}.", f"They sent 300M of 1B tokens to {DEAD}.",
    f"They sent 300M of 1B tokens to {DEAD}; totalSupply() is 1,000,000,000 and the team holds 50,000,000.",
    f"0x95aD61b0a150d79219dCF64E1E6Cc01f0B64C4cE sent 300M tokens to {DEAD}; totalSupply() is 1,000,000,000.",
    f"They sent 3B tokens to {DEAD}; totalSupply() is 1,000,000,000.", "They sent 300M tokens to the treasury; totalSupply() is 1,000,000,000."])
def test_burns_that_are_not_worked_out(question):
    assert bakaran.read(question) is None


def test_a_dead_address_is_never_the_token():
    assert DEAD not in bakaran.without_dead(f"SHIB at {DEAD}") and "0x95aD" in bakaran.without_dead("0x95aD61b0a150d79219dCF64E1E6Cc01f0B64C4cE")
    assert said("token-supply", f"How many tokens sit at {DEAD}?")["verdict"] == "insufficient_input"


# --- invoice-match: quantity x price, tax ---

INVOICE = "Reconcile INV-88 (hosting: qty 3 x $250.00, tax 10%) against a ledger entry of ${ledger}."


@pytest.mark.parametrize("ledger, start, gap", [("825.00", "Yes, the invoice reconciles with the ledger.", "USD 0.00."),
                                                ("800.00", "No, the invoice does not reconcile: the ledger is USD 25.00 lower than the invoice.", "-USD 25.00."),
                                                ("830.50", "No, the invoice does not reconcile: the ledger is USD 5.50 higher than the invoice.", "USD 5.50.")])
def test_an_invoice_line_with_its_tax(ledger, start, gap):
    body = said("invoice-match", INVOICE.format(ledger=ledger))
    assert body["answer"] == f"{start} Subtotal USD 750.00, tax USD 75.00 (10%), invoice total USD 825.00, ledger USD {ledger}, discrepancy (ledger minus invoice) {gap}"
    assert body["confidence"] == 0.99 and body["reconciled"] is start.startswith("Yes")


def test_several_lines_and_another_currency():
    told = invoisbutir.read("INV-12 (licences: qty 12 x EUR 49.50, support: qty 1 x EUR 80.00, VAT 19%) against the general ledger posting of EUR 806.00.")
    assert (told.subtotal, told.tax, told.total, told.gap, told.code) == (Decimal("674.00"), Decimal("128.06"), Decimal("802.06"), Decimal("3.94"), "EUR")


@pytest.mark.parametrize("change", [("tax 10%", "tax 10% on half of it"), ("tax 10%", "tax 10% on the second line"),
                                    ("tax 10%", "tax 10%, a deposit applies"),
                                    ("tax 10%", "tax 10%, discount 5%"), ("tax 10%", "tax 10%, freight $20.00"), ("tax 10%", "no tax"),
                                    (" against", ", $100.00 already settled, against"), ("$250.00", "€250.00"), ("tax 10%", "tax 10%, VAT 5%")])
def test_invoices_left_to_the_older_reader(change):
    question = INVOICE.format(ledger="825.00")
    assert invoisbutir.read(question) and invoisbutir.read(question.replace(*change)) is None


# --- bin-stock: units in quarantine ---

FLOOR = "The WMS shows 64 released units. Seven more were unloaded into quarantine, not part of the 64. Physical stock includes quarantine. "


@pytest.mark.parametrize("question, quantity, start", [
    (FLOOR + "Another return of 5 is only announced. What should the building hold?", 71,
     "The building holds 71 units: 64 released and 7 in quarantine. The 5 announced units are not counted."),
    (FLOOR + "How many can I pick?", 64, "64 units can be picked: the 7 in quarantine are on site but blocked. The building holds 71 in all."),
    ("El WMS muestra 30 unidades liberadas. Cuatro más llegaron y esperan en cuarentena, aparte de las 30. El conteo físico incluye cuarentena. "
     "¿Cuántas hay en el edificio?", 34,
     "The building holds 34 units: 30 released and 4 in quarantine."),
    ("Hay 40 unidades disponibles. Llegaron 6 en cuarentena, no incluidas en las 40. El recuento físico cuenta la cuarentena. ¿Cuántas hay?", 46,
     "The building holds 46 units: 40 released and 6 in quarantine.")])
def test_quarantine_is_in_the_building(question, quantity, start):
    body = said("bin-stock", question)
    assert (body["quantity"], body["answer"]) == (quantity, start)


@pytest.mark.parametrize("question", [
    FLOOR.replace("not part of the 64", "part of the 64"),
    FLOOR.replace("not part of the 64", "not counted separately but part of the 64"),
    FLOOR.replace(", not part of the 64", ""), FLOOR.replace("Seven more", "Seven, or perhaps 9,"), FLOOR + "Three units were scrapped.",
    FLOOR.replace("includes quarantine", "is counted weekly"), FLOOR.replace("64 released units", "a stock")])
def test_floors_that_are_not_read(question):
    assert kuarantin.read(FLOOR) and kuarantin.read(question) is None


# --- product-code: another number of parts than the maker's ---

@pytest.mark.parametrize("question, authentic", [
    ("A 'numark' controller: the serial passes luhn, but the jog wheel has only 3 screws instead of the standard 5. Judge.", False),
    ("The serial scans fine and the box matches, but the speaker has two ports rather than the usual one. Genuine?", False),
    ("This Omega has a blue strap instead of the standard black one, papers match and the serial number is registered. Genuine?", None),
    ("The box has 4 seals, the usual 4, and the code matches. Genuine?", True)])
def test_a_count_that_differs_from_the_standard(question, authentic):
    assert said("product-code", question, product="numark controller")["authentic"] is authentic


# --- several days in one question ---

@pytest.mark.parametrize("text, label, count", [
    ("2026-11-08 and 2026-11-09", "on 8 and 9 November 2026", 2), ("from 9 to 12 October 2025", "from 9 to 12 October 2025", 4),
    ("October 9-12, 2025", "from 9 to 12 October 2025", 4), ("from 2025-08-04 to 2025-08-07 (UTC)", "from 4 to 7 August 2025", 4),
    ("20, 21 and 22 December 2026", "from 20 to 22 December 2026", 3), ("28 December to 2 January 2027", "from 28 December 2026 to 2 January 2027", 6),
    ("between 24 and 27 December 2026", "from 24 to 27 December 2026", 4), ("28 December to 2 January 2025", "from 28 December 2024 to 2 January 2025", 6),
    ("the 1st and 2nd of January 2027", "on 1 and 2 January 2027", 2),
    ("on 2026-12-01 and on 2026-12-20", "on 1 and 20 December 2026", 2), ("30 November, 1 December and 5 December 2026", "on 30 November, 1 and 5 December 2026", 3),
    ("1 to 3 January", "from 1 to 3 January 2027", 3)])
def test_days_beside_each_other(text, label, count):
    days = julathari.read(text, TODAY)
    assert (julathari.label(days), len(days)) == (label, count)


@pytest.mark.parametrize("text", ["on 3 December 2026", "I leave on 5 January 2027 and return on 9 January 2027", "12 October 2025 to 9 October 2025",
                                  "December 5 and 6 people", "1.5 and 2 January 2027", "Jan 2 and 3:30 pm", "from 1 January 2025 to 1 June 2025"])
def test_days_that_are_no_row(text):
    assert julathari.read(text, TODAY) is None


def test_past_days_one_by_one():
    body = asked("weather", "How cold and wet was Vienna on 2026-12-10 and 2026-12-11? Give the highs and lows in °C.", location="Vienna")
    assert [row["date"] for row in body["days"]] == ["2026-12-10", "2026-12-11"] and max(row["temp_max_c"] for row in body["days"]) == body["temp_max_c"]
    assert body["answer"].startswith("Yes, it rained in Vienna, Austria on 10 and 11 December 2026: ")
    assert body["answer"].count(": high ") == 3 and body["answer"].count(" mm") == 3
    assert round(sum(row["precipitation_mm"] for row in body["days"]), 1) == body["precipitation_mm"]
    assert min(row["temp_min_c"] for row in body["days"]) == body["temp_min_c"]


def test_past_days_apart_leave_the_days_between_out():
    body = asked("weather", "How cold was Vienna on 2026-12-10 and on 2026-12-14?", location="Vienna")
    assert [row["date"] for row in body["days"]] == ["2026-12-10", "2026-12-14"] and "on 10 and 14 December 2026" in body["answer"]
    storm = asked("storm-alert", "Cyclone risk for Jamaica on 2025-10-28 and on 2025-10-31 (UTC)?", location="Jamaica")
    assert "The question names days apart from each other; only the first is judged here." in storm["answer"] and " 28 October 2025" in storm["answer"]


def test_a_stretch_that_crosses_today_is_a_forecast():
    from teras import cuaca, cuacalalu
    now = dt.datetime(2026, 12, 31, 9, 40, tzinfo=dt.UTC)
    text = "from 30 December 2026 to 2 January 2027"
    assert cuacalalu.days_in(text, now) is None
    window = cuaca.window(text, 24, now)
    assert (window.start, window.end, window.label) == (dt.datetime(2026, 12, 31, 9), dt.datetime(2027, 1, 3), "from 31 December 2026 to 2 January 2027")
    assert cuaca.window("on 5 and 6 January 2027", None, now).start == dt.datetime(2027, 1, 5)


def test_days_apart_are_for_the_weather_only():
    from teras import cuacalalu
    now = dt.datetime(2026, 12, 31, 9, tzinfo=dt.UTC)
    assert cuacalalu.days_in("on 2026-12-01 and on 2026-12-20", now, apart=True)[:2] == (dt.date(2026, 12, 1), dt.date(2026, 12, 20))
    assert cuacalalu.days_in("on 2026-12-01 and on 2026-12-20", now)[:2] == (dt.date(2026, 12, 1), dt.date(2026, 12, 1))


def test_a_storm_over_several_days():
    body = asked("storm-alert", "Cyclone risk for Jamaica from 2025-10-27 to 2025-10-29 (UTC)?", location="Jamaica", window_hours="24")
    assert "from 27 to 29 October 2025 was SEVERE" in body["answer"] and body["precipitation_mm"] == 344.6


def test_tomorrow_stays_tomorrow_in_a_storm_reply():
    body = asked("storm-alert", "Is there a storm risk in Tokyo tomorrow?")
    assert " tomorrow is " in body["answer"] and "2026" not in body["answer"] and "2026" in body["window"]


# --- grid-price, mail-auth, tvl ---

def test_an_hour_ending_wins_over_the_time_in_the_parameter():
    question = "CAISO day-ahead LMP for SP15 on 2025-06-01, hour-ending 18:00 PPT{}?"
    params = {"node_or_zone": "SP15", "interval_start": "2025-06-01T18:00:00Z"}
    body = asked("grid-price", question.format(": price with its energy, congestion (MCC) and loss (MLC) parts"), **params)
    assert " LMP for CAISO node " in body["answer"]
    assert body["answer"].endswith("in the hour ending 18:00 Pacific time on 2025-06-01 was $37.43 per MWh: energy $42.23, congestion -$2.97, loss -$1.82.")
    assert "components" not in asked("grid-price", question.format(""), **params)
    both = asked("grid-price", question.format(" against real-time"), **params)
    assert both["market"] == "CAISO day-ahead" and "The real-time price of that hour is not in this reply" in both["answer"]


def test_a_reserved_name_does_not_exist():
    body = asked("mail-auth", "The MX request for no-such-host-771.invalid gave HTTP 200 and DNS status 3, NXDOMAIN. Which value does lookup_ok get?",
                 domain="no-such-host-771.invalid", record_type="MX")
    assert body["answer"] == "lookup_ok is false. The MX lookup for no-such-host-771.invalid failed (NXDOMAIN)." and body["lookup_ok"] is False
    assert said("mail-auth", "MX of printer.local?", domain="printer.local")["verdict"] == "refused"


def test_a_second_name_in_brackets():
    tables = [{"arbitrum": llama_item("Arbitrum", "chain")}, {llama.plain("Compound V3"): llama_item("Compound V3"), "comet": llama_item("Comet"), "aave": llama_item("Aave"),
               "v3": llama_item("V3")}]
    assert llama.second_name("What is the TVL of Compound V3 (Comet)?", tables, {}) == " (Comet)"
    for text in ("Compound V3 (Arbitrum)", "Aave (V3)", "Unknown Thing (Comet)", "Compound V3 (something)", "Compound V3"):
        assert llama.second_name(text, tables, {}) == ""


def test_one_total_for_a_name_given_twice():
    body = asked("tvl", "What is the Total Value Locked of Aave V3 (Aave)?", protocol="Aave V3 (Aave)")
    assert body["answer"] == "The current total value locked in Aave V3 is $12.93 billion."


def llama_item(name, kind="protocol"):
    import types
    return types.SimpleNamespace(name=name, kind=kind, tvl=10**9)


# --- a long question must not hold the service ---

READERS = {"period": lambda text: tempohsetara.without(text, Decimal(43200)), "credit": kreditambang.read, "burn": bakaran.read, "invoice": invoisbutir.read,
           "quarantine": kuarantin.read, "days": lambda text: julathari.read(text, TODAY), "reserve": nisbah.stated}
PARTS = ["30-day month = 43,200 min ", "a credit less a $50 fee if I cancel ", f"300M of 1B went to {DEAD} totalSupply() is 1,000,000 ", "qty 3 x $250.00, tax 10% ledger $8 ",
         "7 unloaded in quarantine, not part of the 64 released. ", "1, 2, 3 and 4 December ", "December 1, 2, 3 - ", "8,400 ETH locked vs 8,750 burned ", "9" * 70 + " ",
         "( "]


@pytest.mark.parametrize("name", READERS)
@pytest.mark.parametrize("part", PARTS)
def test_long_questions_are_read_quickly(name, part):
    within(1.0, READERS[name], filled(part))
