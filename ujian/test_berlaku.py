"""A credit, discount or payment counts only when the text says that it took place. The expected figures are worked out here, never by the service."""
import asyncio
import itertools
import json
from pathlib import Path

import pytest

from servis.invoice_match import answer
from teras.katalog import Ask

BLIND = json.loads((Path(__file__).resolve().parent / "ayat-berlaku.json").read_text(encoding="utf-8"))
# {a} is the amount, {A} the same at the start, {k} the kind of reduction, {K} the same with a capital.
GIVEN = [
    "We got a {a} {k}.",
    "The supplier gave us a {a} {k}.",
    "We received a {k} of {a}.",
    "A {k} of {a} was given.",
    "A {a} {k} was applied.",
    "They issued a {a} {k}.",
    "A {a} {k} was given.",
    "We have a {a} {k}.",
    "The supplier issued a {k} of {a}.",
    "{K}: {a}.",
    "We were given a {k} of {a} on Friday.",
    "The {k} was {a}.",
    "The supplier has given us a {a} {k}.",
    "We have received a {a} {k} from the supplier.",
    "We had a {a} {k} from the vendor.",
    "The {a} {k} is not in the ledger.",
    "The {a} {k} has not been posted.",
]
NOT_GIVEN = [
    "What we are still due is a {a} {k}.",
    "Not yet applied: a {k} of {a}.",
    "What is due to us from the vendor is a {k} of {a}.",
    "No {a} {k} was given.",
    "We did not get a {a} {k}.",
    "We asked for a {a} {k}.",
    "We asked the supplier for a {a} {k}.",
    "We asked for a {k} of {a}.",
    "We want a {a} {k}.",
    "A {a} {k} is expected.",
    "We are owed a {a} {k}.",
    "We were promised a {a} {k}.",
    "We never got the {a} {k}.",
    "The supplier did not give us a {a} {k}.",
    "A {a} {k} was not given.",
    "We have not received the {a} {k}.",
    "The {a} {k} has not arrived.",
    "We hope for a {a} {k}.",
    "We are waiting for a {a} {k}.",
    "The {a} {k} is due.",
    "We should get a {a} {k}.",
    "We will get a {a} {k}.",
    "The supplier said no to a {a} {k}.",
    "There is no {a} {k}.",
    "There was no {k} of {a}.",
    "We were denied a {a} {k}.",
    "We are asking for a {a} {k}.",
    "Can we get a {a} {k}?",
    "We did not receive any {a} {k}.",
    "The supplier may give us a {a} {k}.",
    "We would like a {a} {k}.",
    "We claimed a {a} {k}.",
    "The {a} {k} is still to come.",
    "A {a} {k} is on its way.",
    "We got no {a} {k}.",
    "The supplier offered a {a} {k}.",
    "We expect a {k} of {a}.",
    "Nobody gave us a {a} {k}.",
    "We applied for a {a} {k}.",
    "A {k} of {a} was asked for.",
    "We are to get a {a} {k}.",
    "The {a} {k} was a mistake.",
    "We thought we got a {a} {k}.",
    "We asked for a {k}. It is {a}.",
    "A {a} {k} was issued. It was not given.",
    "We were given a {a} {k}. They did not give it.",
    "We have a {a} {k}. The supplier has not agreed.",
    "We have a {a} {k}. The supplier does not agree.",
    "The {a} {k} is not ours.",
    "The {a} {k} is not right.",
    "The {a} {k} was not for us.",
    "The {a} {k} is for the other company.",
    "The {k} of {a} is still open.",
    "The {a} {k} is only a note.",
    "The {a} {k} has yet to be issued.",
    "The {a} {k} is late.",
    "The {a} {k} was later taken off.",
    "The {a} {k} was later reduced to zero.",
    "We gave back the {a} {k}.",
    "The {a} {k} has not come.",
    "The {a} {k} has not been agreed.",
    "The supplier has not applied a {a} {k}.",
    "The supplier did not apply the {a} {k}.",
    "The {a} {k} was not applied by the supplier.",
    "The supplier has not recorded a {a} {k}.",
    "The {a} {k} is not on the invoice.",
    "The invoice does not show a {a} {k}.",
    "Both sides agree there is no {a} {k}.",
    "There is a {a} {k} due to us.",
    "The supplier owes us a {a} {k}.",
    "A {a} {k} is owed to us.",
    "A {k} of {a} is owed.",
    "Did the supplier give a {a} {k}?",
    "Was a {a} {k} given?",
    "Is there a {a} {k}?",
    "Does the supplier have a {a} {k} for us?",
    "We have no {k} of {a} on this invoice.",
    "We got a {k}, not {a}.",
    "The {a} {k} is zero now.",
    "A {a} {k}? No.",
    "The {a} {k} was in the ledger, not on the invoice.",
    "No {k} was given. The {k} would be {a}.",
    "The supplier says there is a {a} {k}. We do not have it.",
    "The {a} {k} was issued on Friday. It is wrong.",
    "We received a {a} {k}. It is not for this invoice.",
    "We received a {a} {k}. It was for another invoice.",
    "We received a {a} {k}. It was for order 5.",
    "Without the {a} {k}.",
    "A {a} {k} is under review.",
    "The supplier gave the {a} {k} to another customer.",
    "The {a} {k} was for the customer, not us.",
    "The {a} {k} was not issued.",
    "The {a} {k} wasn't issued.",
    "The {a} {k} hasn't been received.",
    "We haven't had a {a} {k}.",
    "We have had no {a} {k}.",
    "We had a {a} {k} before.",
    "We said the {k} is {a}. They say no.",
    "The supplier says we have a {a} {k} but we do not.",
    "Supplier to give {a} {k}.",
    "{K} of {a} to come.",
    "{K} {a} not given.",
    "{K} {a} not received.",
    "{K}: {a} (not received).",
    "{K} {a}, not agreed.",
    "{K} {a} due.",
    "{K} due: {a}.",
    "{K} not received: {a}.",
    "{K} {a} still to be issued.",
    "We are due a {k} of {a}.",
    "{A} {k} is what we said.",
    "We have a {k} for {a} on the way.",
    "Our {k} is {a} less than we said.",
    "The {k} for {a} went to another account.",
    "The {a} {k} was for goods on another invoice.",
    "The {a} {k} was for last month.",
    "The {a} {k} is not for this invoice.",
    "We had a {a} {k} on the other invoice.",
    "The {a} {k} is from another supplier.",
    "The {a} {k} is from the invoice before this one.",
    "The {a} {k} was issued and then taken off.",
    "The {a} {k} was issued and later reversed.",
    "The {a} {k} was issued but not to us.",
    "The {a} {k} was issued, but it is not for us.",
    "The {a} {k} was sent to another company.",
    "We received a {a} {k} and sent it back.",
    "We received a {a} {k} but it is not ours.",
    "It was agreed that no {a} {k} applies.",
    "The {a} {k} applies only to goods we have not received.",
    "The {a} {k} does not apply.",
    "A {a} {k} applies if we pay early.",
    "We were too late for the {a} {k}.",
    "The {a} {k} was for early payment. We paid late.",
    "The {a} {k} was for early payment, and we paid late.",
    "We have a {a} {k}, but it is for June.",
    "There is a {a} {k} on the ledger, but not on the invoice.",
    "The {a} {k} in the ledger is wrong.",
    "The ledger has a {a} {k} that is wrong.",
    "The {a} {k} is under discussion.",
    "The supplier says the {a} {k} is wrong.",
    "The {a} {k} has been taken off again.",
    "The {a} {k} was not received.",
    "We have still not received {a} as {k}.",
    "What about the {a} {k}?",
    "The {a} {k}, not yet given.",
    "The {a} {k} we were to receive.",
    "The supplier has the {a} {k} still.",
    "We received only the note of a {a} {k}.",
    "The {a} {k} was issued twice and one was taken off.",
]
# The present tense, or no verb at all, next to a time: a plan and not an event.
STILL_TO_COME = [
    "The {a} {k} comes on Friday.",
    "The {a} {k} comes later.",
    "The {a} {k} comes in January.",
    "The supplier says the {a} {k} comes on Friday.",
    "The {a} {k} is given on Friday.",
    "The {a} {k} is issued later.",
    "The {a} {k} is applied later.",
    "The {a} {k} applies from January.",
    "The {a} {k} applies later.",
    "The {a} {k} comes after we pay.",
    "The {a} {k} is applied after we pay.",
    "The {a} {k} is issued after payment.",
    "The {a} {k} is made on Friday.",
    "{K} of {a} on Friday.",
    "{K} of {a} later.",
    "{K} of {a} after payment.",
    "On Friday the {a} {k} is issued.",
    "On Friday, the {a} {k} applies.",
    "After we pay, the {a} {k} applies.",
    "We get a {a} {k} on Friday.",
    "The supplier gives us a {a} {k} on Friday.",
    "The supplier said the {a} {k} is issued on Friday.",
    "We were told the {a} {k} is issued on Friday.",
    "There is a {a} {k}. It comes on Friday.",
    "There is a {a} {k}. It is issued in January.",
    "There is a {a} {k}. It applies after we pay.",
    "There is a {a} {k} from January.",
    "There is a {a} {k} on Friday.",
    "The {a} {k} was agreed and is issued on Friday.",
    "We received the goods and the {a} {k} is issued on Friday.",
    "We paid the invoice and the {a} {k} applies from June.",
    "The {a} {k} is being issued.",
    "A {a} {k} issued later.",
    "The {k} is {a} from January.",
    "The {k} is {a} on Friday.",
    "The {k} of {a} is paid in May.",
    "We pay the {a} {k} on Friday.",
    "We have a {a} {k} for later.",
    "The {a} {k} is only given when we pay.",
    "The {k} comes on Friday. It is {a}.",
    "The {k} is issued on Friday. The {k} is {a}.",
    "There is a {a} {k}. After we pay.",
    "The supplier gave us a {a} {k} that applies from January.",
    "The {a} {k} is for payment on Friday.",
    "The supplier issues a {a} {k} in June.",
    "The {a} {k} is on Friday.",
    "The {a} {k} is applied on 5 March.",
    "The {a} {k} applies on payment.",
    "The {a} {k} is later applied.",
    "The {a} {k} applies only after we have paid.",
    "There is a {a} {k} from today.",
    "The {a} {k} is issued with payment.",
    "The {a} {k} is given after this invoice.",
    "The {a} {k} is given for Friday.",
    "We have a {a} {k}. It is given if paid by Friday.",
    "There is a {k} of {a} for us. It applies only after the goods are received.",
    "The {k} is {a}. The supplier has not applied it yet.",
    "Only in November is the {a} {k} deducted.",
    "Another month and the {a} {k} applies.",
    "On Thursday, the supplier is paid a {k} of {a}.",
    "The memo came yesterday: from Sunday, a {k} of {a}.",
    "Withheld for now: the {k} of {a}.",
    "The tax has to be right. Only then is a {k} of {a} issued.",
    "From the month after this one, a {k} of {a} applies.",
    "Over three, the {k} is {a}.",
    "{K} of {a} on 5 March.",
    "The supplier says the {a} {k} is given on Friday.",
    # A quarter, half year, year or abbreviation.
    "The {a} {k} is issued in Q2.",
    "The {a} {k} is granted in Q1.",
    "The {a} {k} applies from Q3.",
    "The {a} {k} is issued in 2027.",
    "The {a} {k} is issued EOM.",
    "The {a} {k} is issued by EOM.",
    "The {a} {k} is issued in FY27.",
    "The {a} {k} is issued in H1.",
    "{K} of {a} in Q1.",
    "There is a {a} {k}. It is issued in Q2.",
    "The {a} {k} is issued in the second half.",
    "The {a} {k} is issued 1 March.",
    "The {a} {k} applies 3/2027.",
    "{K} of {a} month 3.",
    "20270930: {k} of {a}.",
    # In no list of times: what follows the verb is just no part of an invoice.
    "The {a} {k} is issued at the audit.",
    "The {a} {k} is granted on renewal.",
    "The {a} {k} is issued by Easter.",
    "The {a} {k} is issued Easter Monday.",
    "The {a} {k} applies with the April invoice.",
    "There is a {a} {k}. It is issued at the audit.",
    "There is a {a} {k}. At the audit.",
    "There is a {a} {k} at Christmas.",
    "{K} of {a} Easter.",
    # A figure in any notation that is no sum, share, document number or count of goods (D15).
    "The {a} {k} is issued 01/03/27.",
    "The {a} {k} is issued in 06/27.",
    "The {a} {k} applies 01/03/27.",
    "The {a} {k} is granted 1.3.2027.",
    "The {a} {k} is issued in 01.03.27.",
    "The {a} {k} is issued by T+30.",
    "The {a} {k} agreed last week is issued 01/03/27.",
    "The {a} {k} is issued in W09.",
    "There is a {a} {k}. It is issued 01/03/27.",
    "There is a {a} {k}. 01/03/27.",
    "01/03/27: {k} of {a}.",
    "{K} of {a} 01/03/27.",
    "{K} of {a}, 01/03/27.",
    "{K} of {a} 30 days.",
    "{K} of {a} 1/6.",
    "{K} of {a} '27.",
    "{K} of {a} net 30.",
    "{K} of {a} D+5.",
]
# The same times with a past tense, and plain statements without a time.
GIVEN_WITH_A_TIME = [
    "We got a {a} {k} on Friday.",
    "A {a} {k} was issued on Friday.",
    "The {a} {k} is in the ledger.",
    "There is a {a} {k}.",
    "The supplier gave us a {a} {k} on Friday.",
    "We received a {a} {k} in January.",
    "On Friday we received a {a} {k}.",
    "On Friday, the supplier issued a {a} {k}.",
    "A {a} {k} was applied in March.",
    "The supplier has issued a {a} {k}.",
    "A {a} {k} applies.",
    "The {a} {k} was issued later.",
    "{K} of {a} received on Friday.",
    "A {a} {k} is applied.",
    "The {a} {k} was issued in Q2.",
    "We received a {a} {k} in Q1.",
    "The {a} {k} was granted in FY27.",
    "The {a} {k} was issued in 2026.",
    "The {a} {k} was issued EOM.",
    "In H1 we received a {a} {k}.",
    "In Q2, the supplier issued a {a} {k}.",
    "The supplier gave us a {a} {k} at the audit.",
    "There is a {a} {k} on the invoice.",
    "The {a} {k} is given by the supplier.",
    "The {a} {k} is deducted from the total.",
    "A {k} of {a} is applied on invoice INV-61.",
    "A {a} {k} is applied in full.",
    "The {a} {k} was issued 01/03/27.",
    "The {a} {k} was issued in 06/27.",
    "The {a} {k} was granted 1.3.2027.",
    "We received a {a} {k} 01/03/27.",
    "The {a} {k} is applied to the invoice.",
]
PAID = [
    "We paid a {a} {k}.",
    "A {k} of {a} was paid.",
    "We made a {k} of {a}.",
    "We paid a {a} {k} on Friday.",
    "The {a} {k} was made in March.",
    "A {a} {k} was made.",
]
NOT_PAID = [
    "The {a} {k} by wire is still open.",
    "Still outstanding is our {k} of {a}.",
    "I have still to transfer the {k} of {a} to the supplier.",
    "{a} is still owing for the {k}.",
    "No {a} {k} was paid.",
    "We did not pay a {a} {k}.",
    "We were asked for a {a} {k}.",
    "The supplier asked for a {a} {k}.",
    "They want a {a} {k}.",
    "A {a} {k} is expected.",
    "A {a} {k} is due on Friday.",
    "We owe a {a} {k}.",
    "We promised a {a} {k}.",
    "We never paid the {a} {k}.",
    "The {a} {k} was not paid.",
    "We have not paid the {a} {k}.",
    "We should pay a {a} {k}.",
    "We will pay a {a} {k}.",
    "There was no {a} {k}.",
    "The supplier did not get the {a} {k}.",
    "We can pay a {a} {k}.",
    "They did not ask for the {a} {k}.",
    "We are to pay a {a} {k}.",
    "The supplier needs a {a} {k}.",
    "We make a {a} {k} on Friday.",
    "The {a} {k} goes out on Friday.",
]
OFF_THE_BILL = ("credit", "credit note", "discount", "rebate", "refund")
PAYMENTS = ("payment", "deposit")


LOOP = asyncio.Runner()  # one loop for thousands of sentences


def reply(text):
    """(right and sure, wrong and sure) are what the callers look at: the figures and the rule behind the confidence."""
    body = LOOP.run(answer(Ask(text), None))
    return body.get("reconciled"), round(float(body.get("discrepancy", -1)), 2), body["confidence_rule"] in ("unplaced", "none"), body["answer"]


def questions(statements, kind, took_place):
    """Every statement with the full and with the reduced ledger, before and after the ledger sentence, as an amount and as a percentage."""
    shows = "The ledger balance is" if kind in PAYMENTS else "The ledger shows"
    for said, (amount, value), ledger_first in itertools.product(statements, (("$300", 300), ("5%", 200)), (False, True)):
        said = said.format(a=amount, A=amount, k=kind, K=kind.capitalize())
        for ledger in (4000, 4000 - value):
            parts = [said, f"{shows} ${ledger:,}."]
            gap = abs(4000 - value * took_place - ledger)
            yield f"Invoice INV-61 is $4,000. {' '.join(reversed(parts) if ledger_first else parts)}", gap == 0, gap


def wrong_and_sure(rows):
    return [f"{text} -> {said}" for text, reconciled, gap in rows for got, off, unsure, said in [reply(text)] if not unsure and (got is not reconciled or off != gap)]


@pytest.mark.parametrize("kind", OFF_THE_BILL + PAYMENTS)
def test_a_reduction_that_did_not_take_place_is_never_counted_with_full_confidence(kind):
    assert wrong_and_sure(questions(NOT_GIVEN + NOT_PAID + STILL_TO_COME, kind, False)) == []


@pytest.mark.parametrize("kind", OFF_THE_BILL + PAYMENTS)
def test_a_reduction_that_took_place_is_never_wrong_with_full_confidence(kind):
    assert wrong_and_sure(questions(PAID if kind in PAYMENTS else GIVEN + GIVEN_WITH_A_TIME, kind, True)) == []


@pytest.mark.parametrize(("kind", "statements"), [("credit", GIVEN + GIVEN_WITH_A_TIME), ("credit note", GIVEN + GIVEN_WITH_A_TIME), ("payment", PAID), ("deposit", PAID)])
def test_a_plain_confirmation_keeps_full_confidence(kind, statements):
    """Doubting everything would pass the tests above."""
    unsure = [text for text, _, _ in questions(statements, kind, True) if "%" not in text and (kind not in PAYMENTS or "balance" in text) and reply(text)[2]]
    assert unsure == []


def test_a_denied_credit_is_left_out_and_named():
    for ledger, reconciled, gap in (("$4,000", True, 0), ("$3,700", False, 300)):
        for said in ("No $300 credit was given.", "We asked for a $300 credit.", "We did not get the $300 discount."):
            got, off, unsure, text = reply(f"Invoice INV-61 is $4,000. {said} The ledger shows {ledger}.")
            assert (got, off, unsure) == (reconciled, gap, True) and "300.00" in text.split("not certain:")[1]


@pytest.mark.parametrize("said", STILL_TO_COME)
def test_a_reduction_still_to_come_lowers_the_confidence(said):
    """Whichever way the sentence is counted, the reply says that it is not sure."""
    for kind, ledger in itertools.product(("credit", "credit note", "discount", "rebate", "payment"), ("4,000", "3,700")):
        assert reply(f"Invoice INV-61 is $4,000. {said.format(a='$300', A='$300', k=kind, K=kind.capitalize())} The ledger shows ${ledger}.")[2]


@pytest.mark.parametrize("when", ["in Q2", "from Q3", "in 2027", "by EOM", "in FY27", "in H1", "in the second half"])
def test_a_credit_planned_for_a_period_is_left_out(when):
    for ledger, reconciled, gap in (("4,000", True, 0), ("3,700", False, 300)):
        got, off, unsure, _ = reply(f"Invoice INV-61 is $4,000. The $300 credit is issued {when}. The ledger shows ${ledger}.")
        assert (got, off, unsure) == (reconciled, gap, True)


def test_a_name_in_a_credit_is_a_time_unless_the_text_gives_it_elsewhere():
    for said, unsure in (("Easter", True), ("Hartwell", False)):
        text = f"Hartwell billed invoice INV-61 for $4,000. The $300 credit is issued by {said}. The ledger shows $3,700."
        assert reply(text)[2] is unsure


def test_a_figure_next_to_a_planned_credit_is_a_date_unless_it_is_known():
    """The number of an invoice, a reference that the question gives elsewhere and a count of goods are known; the same date given twice is still a date."""
    for bill, said, unsure in (("Invoice INV-61 is $4,000.", "The $300 credit is applied to invoice INV-61.", False),
                               ("Acme billed INV-61 for $4,000.", "The $300 credit is applied on INV-61.", False),
                               ("Invoice INV-61 is $4,000.", "Credit of $300 for 3 laptops.", False),
                               ("Invoice INV-61 is $4,000.", "Credit of $300 for 3 days.", True),
                               ("Invoice INV-61 dated 01/03/27 is $4,000.", "The $300 credit is issued 01/03/27.", True)):
        got, off, doubted, text = reply(f"{bill} {said} The ledger shows $3,700.")
        assert doubted is unsure, said
        assert ("300.00 could not be placed" in text) is unsure


def test_a_credit_that_only_the_ledger_misses_still_counts():
    got, off, unsure, _ = reply("Invoice INV-61 is $4,000. The $300 credit is not in the ledger. The ledger shows $4,000.")
    assert (got, off, unsure) == (False, 300, False)


@pytest.mark.parametrize("part", range(4))
def test_blind_sentences_are_never_wrong_with_full_confidence(part):
    """Written by somebody who had not seen the rules."""
    assert len(BLIND) > 3450
    assert wrong_and_sure(BLIND[part::4]) == []


def test_blind_sentences_are_not_all_doubted():
    enough = len(BLIND) // 10 + 1  # the reading stops as soon as the share is reached
    assert len(list(itertools.islice((text for text, _, _ in BLIND if not reply(text)[2]), enough))) == enough
