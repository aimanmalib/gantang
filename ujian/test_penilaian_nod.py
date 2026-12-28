"""Forms of question that services scored low on at the node: a filled-in metric, a register or a table of orders, papers that differ, an outage log with clock times,
a price beside a stock count, and the rate as the median of the sources."""
import asyncio
import datetime as dt
from decimal import Decimal

import pytest

from app import run
from servis import onchain_metric
from teras import gangguan, kadar, katalog, pesanan, stokpek, tempoh
from ukur.rakaman import Replay


def said(name, question, **params):
    return asyncio.run(run(katalog.live()[name], {"question": question, **params}, Replay("fx-midrate")))


# --- onchain-metric: the parameter `metric` ---

@pytest.mark.parametrize(("metric", "counts"), [
    ("account_balance", False), ("account balance", False), ("native_balance", False), ("balance_after_transactions", False), ("AccountBalance", False), ("", False),
    ("account_value", False), ("account", False),
    ("tx_count", True), ("transactionCount", True), ("nonce", True), ("transactions", True), ("count", True), ("account_nonce", True), ("account_tx_count", True)])
def test_an_account_is_no_count(metric, counts):
    assert onchain_metric.counted(metric, "What was it at block 21640000?") is counts
    assert not (metric.startswith("account") and not counts) or not onchain_metric.counted(metric, "What was the balance at block 21640000?")


# --- po-check ---

REGISTER = ("Purchase order register:\nPO-4410, Brightline Paper Co, 200 cartons at $21.50, total $4,300.00, approved\n"
            "PO-4412, Brightline Paper Co, 80 cartons at $38.00, total $3,040.00, cancelled\n\nIs {} from {} a valid purchase order?")


@pytest.mark.parametrize(("po", "vendor", "ok", "part"), [
    ("PO-4410", "Brightline Paper Co", True, "PO number, vendor agree; status approved"), ("PO-4412", "Brightline Paper Co", False, "status is cancelled"),
    ("PO-4499", "Brightline Paper Co", False, "not in the list")])
def test_the_row_of_the_order_asked_for_is_the_record(po, vendor, ok, part):
    body = said("po-check", REGISTER.format(po, vendor), po_number=po, vendor=vendor)
    assert body["verified"] is ok and part in body["answer"] and "4410" not in body["answer"].replace(po, "")


def test_a_table_reads_like_prose():
    table = ("| Field | Value |\n|---|---|\n| PO number | PO-88 |\n| Vendor | Halden Ltd |\n| Total | $14,820.00 |\n| Status | Open |\n\n"
             "An invoice cites PO-88 for $14,820.00. Verified?")
    body = said("po-check", table, po_number="PO-88", vendor="Halden")
    assert body["verified"] and body["compared"] == ["PO number", "vendor", "total"]
    assert pesanan.rows("| PO | Vendor |\n|---|---|\n| PO-1 | Acme |") == "PO: PO-1, Vendor: Acme."


@pytest.mark.parametrize(("total", "ok", "part"), [("9,910.00", True, "adds up"), ("9,410.00", False, "500.00 too low"), ("9,950.00", False, "40.00 too high")])
def test_the_lines_of_an_order_are_added_up(total, ok, part):
    body = said("po-check", f"PO-3390, Delta Hydraulics: 10 pumps at $450.00, 25 gaskets at $12.40 and 4 motors at $1,150.00, freight $500.00. "
                            f"Total: ${total}. Is it consistent?")
    assert body["verified"] is ok and part in body["answer"] and body["amount"] == float(total.replace(",", ""))


@pytest.mark.parametrize(("got", "billed", "price", "ok", "part"), [
    (40, 40, 75, True, "40 ordered at 75.00, 40 received, 40 billed"), (38, 40, 75, False, "2 billed but not received. Payable on what was ordered and received: 2,850.00."),
    (40, 45, 75, False, "5 more billed than ordered"), (40, 40, 78, False, "billed at 78.00 each against 75.00")])
def test_ordered_received_and_billed_are_compared(got, billed, price, ok, part):
    body = said("po-check", f"PO-5521 was raised on 3 March 2026 for 40 units at $75 each. "
                            f"The goods receipt shows {got} units and the invoice bills {billed} units at ${price} each. "
                            "Should it be paid in full?", po_number="PO-5521", vendor="Kestrel Labs")
    assert body["verified"] is ok and part in body["answer"]


def test_a_word_about_the_vendor_or_the_receiver_is_no_status():
    body = said("po-check", "Approved vendor list: Orion Steel, Mirage Plastics. PO-9102 was issued to Mirage Plastic for $6,700. Is the order verified?", po_number="PO-9102")
    assert body["verdict"] == "no_record" and not body["verified"]


# --- sla-math ---

LOG = ("Incidents, November 2026:\n- 3 Nov 02:10-02:31 UTC outage\n- 14 Nov 23:50 to 00:02 outage\n- 21 Nov 08:00-08:45 planned maintenance{}\n"
       "The SLA is 99.95%. What was the uptime?")


def test_clock_times_of_an_outage_log_are_added_up():
    body = said("sla-math", LOG.format(" (excluded)"), service="Payments API", period="November 2026")
    assert body["downtime_minutes"] == 33 and body["compliant"] is False and body["uptime_pct"] == pytest.approx(100 - 33 / 432, abs=1e-6)


def test_maintenance_that_is_not_excluded_is_a_doubt():
    assert said("sla-math", LOG.format(""), service="Payments API", period="November 2026")["verdict"] == "unknown"


def test_a_text_without_clock_spans_stays_as_it_is():
    text = "Down for 12 minutes on 3 November at 02:10."
    assert gangguan.clocked(text) == text


# --- bin-stock ---

def test_a_price_is_no_count():
    body = said("bin-stock", "SKU TB-440, Reno. Opening balance: 1,240 units. Received 750, shipped 1,130. Unit cost: $6.40. What is the stock on hand worth?")
    assert body["quantity"] == 860 and "worth 5,504.00 at 6.40 a unit" in body["answer"]
    body = said("bin-stock", "SKU PX-100. System quantity: 580. Physical count: 571. Value per unit: EUR 12.50. What is the variance in units and in value?")
    assert body["answer"].startswith("The count is 9 below") and "The gap is worth 112.50" in body["answer"]


def test_two_prices_give_no_value():
    assert stokpek.cost("50 at $2.00 and 60 at $3.00")[1] is None and stokpek.cost("50 units at $2.00 each") == ("50 units  ", Decimal("2.00"))


# --- fx-midrate ---

def rate(value, kind, day):
    return kadar.Rate(Decimal(value), kind, "n", day, {})


def test_the_median_takes_one_feed_and_the_banks_of_the_newest_day():
    feed, second = rate("1.10", "feed", "2026-12-28T17:00:00Z"), rate("9", "feed", "2026-12-28T14:00:00Z")
    new, other, old = rate("1.06", "central-bank", "2026-12-28"), rate("1.05", "central-bank", "2026-12-28"), rate("5", "central-bank", "2026-12-24")
    assert kadar.middle([feed, second, new, other, old]) == (Decimal("1.06"), [feed, new, other])
    assert kadar.middle([feed, new, old])[0] == Decimal("1.08") and kadar.middle([old]) == (Decimal(5), [old]) and kadar.middle([feed])[0] == Decimal("1.10")


# --- a period that is given twice: in its parameter and in the question ---

@pytest.mark.parametrize("period", ["2025", "FY2025", "November 2026", "Q3 2025", "last 30 days", "since 2024", "2023 to 2025", "1 to 15 October 2026", "since 1 March 2026"])
def test_a_repeated_period_is_the_same_period(period):
    today = dt.date(2026, 12, 28)
    once, twice = tempoh.period(period, today), tempoh.period(f"{period} How many filings were made in {period}?", today)
    assert once and (once.start, once.end) == (twice.start, twice.end)


@pytest.mark.parametrize("text", ["1 to 15 October 2026", "between 1 and 15 October 2026", "October 1-15, 2026",
                                  "1st - 15th of October 2026", "1 October 2026 to 15 October 2026"])
def test_days_that_share_a_month_are_a_span(text):
    held = tempoh.period(text, dt.date(2026, 12, 28), one_day=True)
    assert (held.start, held.end) == (dt.date(2026, 10, 1), dt.date(2026, 10, 15))


# --- test-regression ---

@pytest.mark.parametrize(("before", "after", "failing", "fixed"), [
    ("340 passed, 2 failed (test_a, test_b)", "341 passed, 1 failed (test_c)", ["test_c"], []), ("342 passed", "341 passed, 1 failed (test_c)", ["test_c"], []),
    ("341 passed, 1 failed (test_a)", "340 passed, 2 failed - test_a and test_b", ["test_b"], []), ("341 passed, 1 failed (test_a)", "341 passed, 1 failed (test_a)", [], [])])
def test_names_in_brackets_are_the_tests_that_failed(before, after, failing, fixed):
    body = said("test-regression", f"Before the change: {before}.\nAfter the change: {after}.\n\nIs there a regression?")
    assert (body["failing_tests"], body["regression_found"], body["answer"][:3]) == (failing, bool(failing), "Yes" if failing else "No ")
