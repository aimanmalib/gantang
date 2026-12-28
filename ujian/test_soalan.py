"""Reading figures and documents out of plain text."""
import asyncio
from decimal import Decimal

import pytest

from servis.invoice_match import answer
from teras import llama, soalan
from teras.dokumen import read
from teras.katalog import Ask
from teras.soalan import tokens


def kinds(text):
    return [(t.kind, t.value, t.extra) for t in tokens(text) if t.kind in ("money", "quantity", "percent")]


@pytest.mark.parametrize(("text", "wanted"), [
    ("USD 1,234.50", [("money", Decimal("1234.50"), "USD")]),
    ("1.234,56 EUR", [("money", Decimal("1234.56"), "EUR")]),
    ("$2.5 million", [("money", Decimal("2500000.0"), "USD")]),
    ("RM 40 and £3", [("money", 40, "MYR"), ("money", 3, "GBP")]),
    ("due 2026-03-05, net 30, 2/10 net 30, March 5, 2026", []),
    ("10 pens, try 3 items", [("quantity", 10, "pens"), ("quantity", 3, "items")]),
    ("PEN 10 and 5 usd", [("money", 10, "PEN"), ("money", 5, "USD")]),
    ("12 boxes at 7.5%", [("quantity", 12, "boxes"), ("percent", Decimal("7.5"), "")]),
])
def test_figures(text, wanted):
    assert kinds(text) == wanted


def test_identifiers_are_not_amounts():
    facts, lines = read("Invoice 4471 and PO 9912 refer to account 2100, dated 2026-01-02.")
    assert facts == [] and lines == []


def test_figures_go_to_the_document_they_belong_to():
    facts, lines = read("Invoice INV-1 for $500 was recorded in the ledger as $450. The PO was for 10 pens at $5.00; we received 9 pens.")
    assert [(f.doc, f.value) for f in facts] == [("invoice", 500), ("ledger", 450)]
    assert [(line.doc, line.item, line.quantity, line.price) for line in lines] == [("po", "pen", 10, 5), ("receipt", "pen", 9, None)]


@pytest.mark.parametrize(("text", "verdict", "discrepancy"), [
    ("Vendor billed 100 hours at $150 per hour but only 92 hours were approved. Ledger has 13,800.", "not_reconciled", 1200),
    ("Ledger shows two postings, $3,000 and $2,000, against invoice INV-8 for $5,000. Reconciled?", "reconciled", 0),
    ("Our books show £600 debited to office expense and £600 credited to accounts payable. The invoice is £600.", "reconciled", 0),
    ("Invoice $10,000, tolerance of 1%, ledger $9,950. OK?", "reconciled", 50),
    ("Invoice $10,000, tolerance of 1%, ledger $9,850. OK?", "not_reconciled", 150),
    ("Purchase order PO-55 total $8,000. Invoice INV-55 total $8,400. Ledger accrual $8,000. Can we pay?", "not_reconciled", 400),
    ("Invoice INV-9: $1,000 plus $80 tax plus $45 freight. AP ledger entry: $1,080. What is the discrepancy?", "not_reconciled", 45),
])
def test_invoice_wordings(text, verdict, discrepancy):
    body = asyncio.run(answer(Ask(text), None))
    assert (body["verdict"], body["discrepancy"]) == (verdict, discrepancy), body["answer"]


def test_two_currencies_without_a_rate_asks_for_the_rate():
    body = asyncio.run(answer(Ask("The invoice is €1,000 and the ledger shows $1,080."), None))
    assert body["verdict"] == "insufficient_input" and "exchange rate" in body["missing"][0]


@pytest.mark.parametrize(("text", "parts"), [
    ("Paid. Posted?\nYes!", ["Paid.", "Posted?", "Yes!"]), ("Rate 1.5 is fine. Ok", ["Rate 1.5 is fine.", "Ok"]),
    *((f"See {short}. 5 here. End", [f"See {short}. 5 here.", "End"]) for short in ("no", "No", "vs", "acct", "i.e", "e.g", "incl", "EXCL")),
    ("A piano. Next", ["A piano.", "Next"]), ("", [])])
def test_a_sentence_does_not_end_at_an_abbreviation(text, parts):
    assert [text[start:end].strip() for start, end in soalan.sentences(text)] == parts


def test_every_run_of_words_is_a_phrase_and_says_whether_it_is_written_as_a_name():
    assert list(llama.phrases("sky Aave's v3", longest=2)) == [
        ("sky aave", 0, 10, True), ("aave v3", 4, 13, True), ("sky", 0, 3, False), ("aave", 4, 10, True), ("v3", 11, 13, True)]
