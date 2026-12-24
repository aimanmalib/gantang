"""invoice-match on ordinary wordings. The expected figures are worked out in the test or by hand, never by the service."""
import asyncio
import itertools
import json
import random
from decimal import Decimal
from pathlib import Path

import pytest

from servis.invoice_match import answer
from teras.kata import unknown
from teras.katalog import Ask

HERE = Path(__file__).resolve().parent
WORDINGS = json.loads((HERE / "ayat-invois.json").read_text(encoding="utf-8"))
STRUCTURE = json.loads((HERE / "ayat-struktur.json").read_text(encoding="utf-8"))
UNSURE = json.loads((HERE / "ayat-ragu.json").read_text(encoding="utf-8"))
PARTS = 4  # each file of sentences is checked in parts, so that the workers can share it


def wrong(text, reconciled, discrepancy):
    """None when the reply is right and sure, else what it said."""
    body = asyncio.run(answer(Ask(text), None))
    right = body.get("reconciled") is reconciled and round(float(body["discrepancy"]), 2) == round(float(discrepancy), 2)
    return None if right and body["confidence_rule"] == "computed" else f"{text} -> wanted {reconciled} {discrepancy}, got {body['answer']}"


def dollars(value):
    return f"${value:,.2f}"


@pytest.mark.parametrize("part", range(PARTS))
def test_wordings_with_a_known_answer(part):
    assert len(WORDINGS) > 200
    assert [said for said in (wrong(*row) for row in WORDINGS[part::PARTS]) if said] == []


@pytest.mark.parametrize("part", range(PARTS))
def test_a_wording_the_rules_do_not_cover_is_never_answered_with_full_confidence(part):
    """These may be read wrongly. What may not happen is a wrong figure with the confidence of a computed one."""
    assert len(UNSURE) > 100
    sure = []
    for text, reconciled, discrepancy in UNSURE[part::PARTS]:
        body = asyncio.run(answer(Ask(text), None))
        right = body.get("reconciled") is reconciled and round(float(body.get("discrepancy", -1)), 2) == round(float(discrepancy), 2)
        if not right and body["confidence_rule"] not in ("unplaced", "none"):
            sure.append(f"{text} -> {body['answer']}")
    assert sure == []


@pytest.mark.parametrize("part", range(PARTS))
def test_simple_words_in_an_unusual_order_are_never_wrong_with_full_confidence(part):
    """Written by somebody who had not seen the rules. Every word is an easy one; what varies is which amount belongs to what."""
    assert len(STRUCTURE) > 2000
    wrongly, rightly = [], 0
    for text, reconciled, discrepancy in STRUCTURE[part::PARTS]:
        body = asyncio.run(answer(Ask(text), None))
        if body["confidence_rule"] != "computed":
            continue
        right = body["reconciled"] is reconciled and abs(float(body["discrepancy"]) - float(discrepancy)) < 0.006
        rightly += right
        wrongly += [] if right else [f"{text} -> {body['answer']}"]
    assert wrongly == []
    assert rightly > len(STRUCTURE[part::PARTS]) / 4  # doubting everything would pass the first check


@pytest.mark.parametrize("text", [
    "Invoice INV-9 is $6,000. The ledger does not match by $1,000.",
    "Invoice INV-9 is $6,000. The ledger is less by $1,000.",
    "The ledger is $1,000 lower than the invoice. What is the discrepancy?",
])
def test_an_amount_after_by_is_a_difference_and_no_balance(text):
    assert wrong(text, False, 1000) is None


@pytest.mark.parametrize(("text", "named"), [
    ("Invoice INV-9 was $6,000 and was reduced by $500. The ledger shows $5,500.", "500.00"),
    ("Invoice INV-9 is $6,000. A credit of $500 was issued on INV-9 and INV-8. The ledger shows $5,500.", "500.00"),
    ("PO total $2,000. Received 9 desks. Invoice 10 desks at $210, total $2,100.", "2,000.00"),
    ("PO for 10 desks at $200, received 6 on Monday and 4 on Friday, invoice for 10 desks at $200.", "4"),
    ("PO 10 desks at $200, receipt 10, invoice 10 at $205.", '"invoice 10"'),
    ("Supplier A gave us a $200 credit. Supplier B's invoice is $3,200 and the ledger shows $3,000.", "200.00"),
    ("Invoice INV-9 is $6,000. The credit is $500, and the total is with the credit. The ledger shows $6,000.", "500.00"),
])
def test_an_amount_whose_part_is_open_is_named(text, named):
    body = asyncio.run(answer(Ask(text), None))
    assert body["confidence_rule"] == "unplaced" and named in body["answer"].split("not certain:")[1]


@pytest.mark.parametrize(("text", "named"), [
    ("Invoice INV-5 for $5,000. Half was paid. The ledger balance is $2,500.", "Half"),
    ("Invoice INV-6 is $2,000 plus 10% commission. The ledger shows $2,000.", "10%"),
    ("Invoice INV-9 is $4,000, ledger $3,500. How do I clear the $500?", "500.00"),
])
def test_the_figure_in_doubt_is_named(text, named):
    body = asyncio.run(answer(Ask(text), None))
    assert body["confidence_rule"] == "unplaced" and f"{named}" in body["answer"].split("not certain:")[1]


PRICE = ["at {}", "at {} each", "@ {}", "x {}", "at {} per unit", "at a price of {}", "at a rate of {}"]
TOTAL = [" total {}", ", total {}", " for a total of {}", " totalling {}", " with a total of {}", " (total {})", ". The total is {}.", " = {}", " and comes to {}",
         ", which totals {}", " for {} in total", ""]
LEDGER = ["The ledger shows {}.", "Ledger: {}.", "It was posted to the ledger at {}.", "The ledger balance is {}.", "{} was posted to the ledger."]


def test_quantity_lines_with_every_way_to_write_the_total():
    draw, said = random.Random(8), []
    for price, total, ledger in itertools.product(PRICE, TOTAL, LEDGER):
        goods = draw.sample(["bolts", "chairs", "licences", "hours"], draw.choice([1, 2, 3]))
        lines = [(draw.randint(2, 400), Decimal(draw.randint(50, 90000)) / 100) for _ in goods]
        whole, off = sum(q * p for q, p in lines), draw.choice([0, 7, -12])
        listed = " and ".join(f"{q} {item} {price.format(dollars(p))}" for item, (q, p) in zip(goods, lines, strict=True))
        said.append(wrong(f"Invoice INV-8 bills {listed}{total.format(dollars(whole))}. {ledger.format(dollars(whole + off))}", off == 0, abs(off)))
    assert len(said) == 420 and [line for line in said if line] == []


PAID = ["Payments of {} were made.", "We paid {}.", "Payments: {}.", "The customer has paid {}.", "Payments received: {}."]
OPEN = ["The ledger balance is {}.", "The ledger shows {} outstanding.", "The ledger shows {} owed.", "The ledger has {} still due.",
        "The outstanding balance in the ledger is {}."]


def test_an_open_balance_is_lower_by_every_payment():
    draw, said = random.Random(9), []
    for paid, balance, count in itertools.product(PAID, OPEN, (2, 3)):
        invoice, payments = draw.randint(5000, 90000), draw.sample(range(100, 1600), count)
        listed = f"{', '.join(map(dollars, payments[:-1]))} and {dollars(payments[-1])}"
        # Posted correctly, posted with an error, and with no payment taken off at all.
        for left, off in ((invoice - sum(payments), 0), (invoice - sum(payments) + 40, 40), (invoice, sum(payments))):
            said.append(wrong(f"Invoice INV-9 is {dollars(invoice)}. {paid.format(listed)} {balance.format(dollars(left))}", off == 0, off))
    assert len(said) == 150 and [line for line in said if line] == []


@pytest.mark.parametrize(("one", "two"), [("INV-1", "INV-2"), ("A-1", "A-2"), ("A1", "A2"), ("1001", "1002"), ("2026-01", "2026-02"), ("S-9/1", "S-9/2")])
def test_two_invoices_are_matched_by_number(one, two):
    for bills in ("Invoice {0} is {1} and invoice {2} is {3}.", "Invoices {0} ({1}) and {2} ({3}).", "Invoices: {0} {1}, {2} {3}."):
        for ledger in ("The ledger shows {0} at {1} and {2} at {3}.", "Ledger: {0} {1}, {2} {3}.", "The ledger has {1} for {0} and {3} for {2}."):
            for off in (0, 500):
                text = f"{bills.format(one, '$1,000', two, '$2,000')} {ledger.format(one, '$1,000', two, dollars(2000 + off))}"
                assert wrong(text, off == 0, off) is None


@pytest.mark.parametrize("text", [
    "Invoice INV-1 is $900.00, Friday $35.00. The ledger shows $900.00.",
    "Invoice INV-1 is $5,000. A payment of $2,000 was made. The ledger shows $5,000.",
    "Invoice INV-1 is $1,000, tax $80. The ledger shows $1,080.",
])
def test_an_amount_without_a_place_lowers_the_confidence_and_is_named(text):
    body = asyncio.run(answer(Ask(text), None))
    assert body["confidence_rule"] == "unplaced" and body["confidence"] < 0.5
    assert "could not be placed" in body["answer"] and any("Not used in the calculation" in line for line in body["limits"])


def test_a_payment_the_balance_ignores_is_given_as_the_reason():
    body = asyncio.run(answer(Ask("Invoice totals $5,000. Partial payment of $2,000 made. Ledger shows $5,000 owed."), None))
    assert body["discrepancy"] == 2000
    assert "it equals the payment (USD 2,000.00), which the ledger balance does not reflect" in body["answer"]


@pytest.mark.parametrize(("text", "named"), [
    ("Invoice INV-22 is $6,000. We paid $2,000. Later we handed over $1,500 more. The ledger balance is $2,500.", "1,500.00"),
    ("Invoice INV-7 is $4,000. We paid $1,000 on 3 May. A payment of $1,000 cleared on 5 May. The ledger balance is $3,000.", "1,000.00"),
    ("Invoice INV-9 is $6,000. We paid $1,000 less than the invoice. The ledger balance is $1,000.", "1,000.00"),
    ("Invoice INV-9 is $6,000. The ledger shows $6,480 because 8% tax was added there.", "8%"),
    ("Invoice INV-9 is $6,000. The ledger shows $6,480. Someone added 8% tax.", "8%"),
    ("Invoice INV-3 is $9,000. A payment of $3,000 was approved. The ledger balance is $9,000.", '"approved"'),
    ("Invoice INV-3 is $9,000. We paid $3,000 and the rest in June. The ledger balance is $0.", "the rest"),
    ("Invoice INV-3 is $9,000. We paid $3,000. We paid the same amount in June. The ledger balance is $3,000.", "same amount"),
    ("Invoice INV-3 bills 100 units at $12. We paid for 40 of them. The ledger balance is $720.", "40"),
    ("Invoice INV-3 is $9,000. The credit left $8,000 on it. The ledger shows $8,000.", "8,000.00"),
    ("Invoice INV-3 is $9,000. The ledger shows $9,400. A $400 bill is in there.", "400.00"),
    ("Invoice INV-3 is $9,000. The payment of $3,000 was unsigned. The ledger balance is $9,000.", '"unsigned"'),
])
def test_the_reason_for_doubt_is_named(text, named):
    body = asyncio.run(answer(Ask(text), None))
    assert body["confidence_rule"] == "unplaced" and named in body["answer"].split("not certain:")[1]


@pytest.mark.parametrize(("text", "words"), [
    ("Invoice INV-1 is $900. The ledger shows $900.", []),
    ("Acme billed us $900 for cleaning. The plumber's ledger entry shows $900. Would you kindly double check?", []),
    ("Invoice INV-1 bills 4 frobnicators at $80. The ledger shows $320.", []),
    ("Invoice INV-1 is $900. It evaporated. The ledger shows $900.", ["evaporated"]),
    ("INVOICE INV-1 IS $900. IT EVAPORATED. THE LEDGER SHOWS $900.", ["evaporated"]),
])
def test_words_the_rules_do_not_know(text, words):
    assert unknown(text, set()) == words


def test_a_payment_sentence_has_a_shorter_list_of_words():
    said = "The payment of $900 was approved."
    assert unknown(said, set()) == [] and unknown(said, {said}) == ["approved"]
