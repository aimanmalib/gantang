"""Second look at the readers of what a question brings along: words that only begin like a cause, equal numbers of another type, one box kept back, and a change of ticket."""
import pytest

from teras import dnstampal, hakterbang, imbasport, kodkecil, stokpek, tariftampal
from ujian.pantas import filled, within
from ujian.test_soalan_nod_7 import said

# --- travel-disruption: the cause of a delay ---

@pytest.mark.parametrize("question, owed, words", [
    ("Under EU261: Warsaw to Porto landed 4 hours late, no reason given. Compensation?", True, "is owed, unless the airline proves an extraordinary circumstance"),
    ("EU261: Warsaw to Porto landed 5 hours late, an engine fault. Compensation?", True, "comes from a technical fault"),
    ("EU261: from Iceland to Porto, 4 hours late, a crew shortage. Compensation?", True, "comes from a lack of crew"),
    ("EU261: on a warm day we landed 4 hours late after a hydraulic leak. Compensation?", True, "comes from a technical fault"),
    ("EU261: from Storm Lake via Vienna, 6 hours late, a software fault. Compensation?", True, "comes from a technical fault"),
    ("EU261: 5 hours late due to Storm Agnes. Compensation?", False, "comes from severe weather"),
    ("EU261: 4 hours late in thunderstorms. Compensation?", False, "comes from severe weather"),
    ("EU261: 4 hours late, not due to weather but an engine problem. Compensation?", True, "comes from a technical fault"),
    ("EU261: the weather was fine, we were 4 hours late and nobody said why; the airline did not explain why. Compensation?", True, "no cause was given for the delay"),
    ("EU261: cancelled 3 days before departure without any explanation. Compensation?", True, "no cause was given for the cancellation"),
    ("EU261: cancelled because of an engine fault. Compensation?", True, "if the passengers were told less than 14 days before departure"),
    ("EU261: 5 hours late, the captain fell ill. Compensation?", True, "comes from a lack of crew"),
    ("EU261: 5 hours late after a bird hit the engine. Compensation?", False, "comes from a bird strike"),
    ("EU261: 5 hours late, airport security staff went on strike. Compensation?", False, "comes from a strike outside the airline"),
    ("EU261: 5 hours late and the airline refuses to say why. Compensation?", True, "no cause was given for the delay"),
    ("EU261: cancelled 9 days ahead for low demand. Compensation?", True, "the notice of 9 days is less than 14"),
    ("EU261: denied boarding, the flight was overbooked. Compensation?", True, "boarding was denied against the passenger's will")])
def test_a_cause_is_a_whole_word_that_the_question_states(question, owed, words):
    body = said("travel-disruption", question)
    assert body["compensation_owed"] is owed and words in body["answer"], body["answer"]


@pytest.mark.parametrize("told, hours", [
    ("landed 190 minutes late", 190 / 60), ("2 h 50 min late", 2 + 50 / 60), ("arrived four hours late", 4), ("a delay of 3 hours and 20 minutes", 3 + 20 / 60),
    ("left 5 hours late but arrived 2.5 hours late", 2.5), ("left 2 hours late but landed 3.5 hours late", 3.5), ("left 2 hours late, later 4 hours late", None)])
def test_the_delay_at_the_destination_counts(told, hours):
    assert hakterbang.hours_late(told) == (pytest.approx(hours) if hours else None)


@pytest.mark.parametrize("question", [
    "EU261: Iceland to Porto, 4 hours late. Compensation?", "EU261: the closest airport hotel was full, 4 hours late. Compensation?",
    "EU261: 4 hours late, the airline blames weather although the weather was fine. Compensation?", "EU261: denied boarding because my passport had expired. Compensation?"])
def test_a_claim_without_a_deciding_cause_asks_for_it(question):
    body = said("travel-disruption", question)
    assert body["verdict"] == "insufficient_input" and "one deciding fact of the claim" in body["answer"]


def test_minutes_are_told_as_minutes():
    assert "the delay is 2 hours 50 minutes" in said("travel-disruption", "EU261: 2 h 50 min late, a technical fault. Compensation?")["answer"]


# --- test-regression: equality as in Python ---

def versions(old, new, tests):
    return f"Which tests regress? OLD: {old} NEW: {new} Tests: {tests}"


@pytest.mark.parametrize("old, new, tests, broke", [
    ("def f(x): return sum(x) // len(x)", "def f(x): return sum(x) / len(x)", "T1: f([2, 4]) == 3 T2: f([1, 2, 3]) == 2", []),
    ("def f(x): return sum(x) // len(x)", "def f(x): return sum(x) / len(x)", "T1: f([2, 4]) == 3 T2: f([1, 2]) == 1", ["T2"]),
    ("def f(x): return x > 2", "def f(x): return int(x > 2)", "T1: f(3) == True T2: f(1) == False", []),
    ("def f(x): return [x, x]", "def f(x): return (x, x)", "T1: f(1) == [1, 1] T2: f(2) == [2, 2]", ["T1", "T2"]),
    ("def f(x): return len([i for i in x if i])", "def f(x): return len(i for i in x if i)", "T1: f([1, 0]) == 1", ["T1"]),
    ("def f(x): return sum([i for i in x])", "def f(x): return sum(i for i in x)", "T1: f([1, 2]) == 3", [])])
def test_results_are_compared_as_python_compares_them(old, new, tests, broke):
    assert said("test-regression", versions(old, new, tests))["failing_tests"] == broke


def test_a_generator_that_is_returned_is_not_followed():
    assert kodkecil.read(versions("def f(x): return x[::-1]", "def f(x): return reversed(x)", "f([1, 2]) == [2, 1]")) is None


# --- bin-stock: goods kept back, however they are counted ---

HELD = "There are 2 full pallets, 5 boxes per pallet and 20 hooks per box. {} How many hooks are free?"


@pytest.mark.parametrize("told, free", [
    ("One closed box is reserved.", 180), ("A box is reserved for a client.", 180), ("A box reserved for a client stands apart.", 180),
    ("One of the boxes is damaged.", 180), ("Reserved: one box.", 180),
    ("One damaged box was found.", 180), ("Two damaged boxes were found.", 160), ("2 damaged boxes were found.", 160), ("One hook is reserved.", 199),
    ("Two hooks are reserved.", 198), ("Another box is on hold.", 180), ("Two boxes are reserved and one box is damaged.", 140), ("One customer has reserved 5 boxes.", 100),
    ("One box has been sold.", 180), ("Two hooks were thrown away.", 198), ("Two clients reserved 40 hooks.", 160), ("Three boxes were shipped.", 140),
    ("One hook is bent.", 199), ("Three blue boxes are reserved.", 140), ("One dusty old box is damaged.", 180), ("A hook is broken.", 199),
    ("A shelf is broken.", 200), ("We sold two.", 198), ("Six hooks chipped in handling.", 194),
    ("Yesterday we received two and sold three.", 199),
    ("One hook is not reserved.", 200), ("No box is reserved.", 200), ("One box is not reserved.", 200), ("A client has promised to pay.", 200),
    ("Some boxes are reserved.", None), ("Several boxes were sold.", None), ("One hook is purple.", None), ("Six hooks went blue in the sun.", None),
    ("There is also half a box.", None), ("One box is half used.", None), ("One open box is damaged.", None),
    ("A few hooks are reserved.", None), ("Three boxes are reserved, one is damaged.", None)])
def test_what_is_kept_back_is_taken_off_or_named_as_unclear(told, free):
    body = said("bin-stock", HELD.format(told), sku="H5")
    assert body.get("available") == free, body["answer"]
    assert free is not None or body["answer"].startswith("Cannot tell for certain: it is not clear how m") or "the figure " in body["answer"]


def test_a_shelf_count_and_bare_words_are_counts():
    body = said("bin-stock", "System says 900 pens, the shelf count is 872, and 100 are allocated. What is the variance?", sku="P1")
    assert "28 below the system figure of 900" in body["answer"] and body["read"]["not named"]["allocated"] == 100, body["read"]
    assert said("bin-stock", "On hand 60 chairs, one broken chair, five on order, four allocated. How many can we promise?", sku="P1")["available"] == 55
    assert stokpek.kept_back("3 used tyres are in stock.") == "3 used tyres are in stock."   # "used" says what they are, not that they left
    assert said("bin-stock", "We had 60 vases, sold seven, broke two and got back one. How many now?", sku="P1")["value"] == 52
    assert stokpek.kept_back("There are 4 boxes. Can one box be sent?") == "There are 4 boxes. Can one box be sent?"
    assert said("bin-stock", "The bin holds 90 units. Two valves are reserved. How many are free?", sku="P1")["available"] == 88


# --- mail-auth, tx-risk, fare-rules, threat-ip ---

@pytest.mark.parametrize("passed, judged", [
    ("passed SPF and DKIM for reef-alerts.example", True), ("passes DKIM, SPF and DMARC", True), ("where SPF and DKIM pass", True),
    ("did not pass SPF and DKIM", False), ("failed to pass SPF", False), ("passed SPF and DKIM for other.example", False)])
def test_a_pass_is_read_in_both_orders(passed, judged):
    assert bool(dnstampal.weighed(f'Mail from "Reef Bank" <desk@reef-alerts.example> {passed}. Is it real?')) is judged


def test_a_bank_account_that_changed_is_a_warning():
    assert said("tx-risk", "The supplier writes that its bank account changed and wants $61,000 wired today. Risk?")["verdict"] == "HIGH"
    assert said("tx-risk", "I pay $200 into my bank account each month. Risk?")["verdict"] == "LOW"


RULE = "Rule: 'CHANGES: {}. CANCELLATIONS: non-refundable.' {}"


@pytest.mark.parametrize("changes, asked, start", [
    ("USD 150 plus fare difference", "I paid USD 480 and the new fare is USD 530. What does the change cost?",
     "The change costs USD 200.00: the fee of USD 150.00 plus the fare difference of USD 50.00. The fare is non-refundable."),
    ("USD 150 plus fare difference", "I paid USD 480 and the new fare is USD 430. What does the change cost?", "The change costs USD 150.00: the fee"),
    ("USD 150 plus fare difference", "I paid USD 480 and the new fare is EUR 530. What does the change cost?", "A change costs USD 150.00, plus the fare difference."),
    ("USD 150", "What does a change cost?", "A change costs USD 150.00. The fare"), ("free of charge", "What does a change cost?", "A change is free of charge. The fare"),
    ("not permitted", "Can I change the flight?", "The fare cannot be changed. The fare is non-refundable."),
    ("USD 150", "I paid USD 480 and the new fare is USD 530. What does the change cost?", "A change costs USD 150.00. The fare"),
    ("USD 150", "Is a refund possible after a change?", "The fare is non-refundable."),
    ("USD 150", "Do I get a refund?", "The fare is non-refundable.")])
def test_a_question_about_a_change_is_answered_first(changes, asked, start):
    assert said("fare-rules", RULE.format(changes, asked))["answer"].startswith(start)


def test_a_banner_ends_before_the_next_row():
    assert imbasport.read("2121/tcp open ftpd vsftpd 2.3.4 and 2222/tcp open sshd OpenSSH 9.8")[0][1] == "vsftpd 2.3.4"


# --- time on long rows ---

LONG = {
    hakterbang.read: ("EU261 owed not due to ", "EU261 owed no reason ", "EU261 owed 3 hours 4 minutes a b ", "EU261 owed weather was good ", "EU261 owed did not tell us "),
    hakterbang.hours_late: ("one 1 ", "delay a 1 hour and ", "late 1 minutes "),
    stokpek.kept_back: ("one box ", "one a b ", "two damaged ", "one of the ", ": one ", "one has already ", "one box has been ", "two clients reserved ", "a b c is ",
                          "sold two and ", "1 blue ", "got back one ", "1 a b c "),
    stokpek.uncounted: ("some ", "another box ", "one a ", "a box reserve "),
    lambda q: tariftampal.for_change(q, "difference", 1.0, "USD"): ("paid USD 1 ", "change ", "new fare is $1 ", "a? "),
    lambda q: dnstampal.PASSED.search(q): ("SPF, ", "pass both ", "passed SPF for a.", "DKIM and SPF ")}


@pytest.mark.parametrize("work, part", [pytest.param(work, part, id=f"{at}-{part[:18]!r}") for at, (work, parts) in enumerate(LONG.items()) for part in parts])
def test_long_rows_stay_quick(work, part):
    within(1.0, work, filled(part))
