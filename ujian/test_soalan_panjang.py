"""Long repetitive questions, asked of every built service: none may hold the server.

Kept apart from the reply contract (test_kontrak.py) because it is by far the slowest check; the full gate runs both.
"""
import asyncio
import datetime as dt

import pytest

from app import outline, run
from teras import anakpanah, balasan, julathari, katalog, pembawa, telemetri
from teras.tetapan import limits
from ujian import pantas
from ukur.rakaman import Replay

SERVED = katalog.live() | katalog.spare()
BUILT = sorted(SERVED)
REPEATED = ["1 units ", "1, ", "invoice 5 units at $5 ledger ,", "1" + " " * 50, "a.", "1,", "$5 in of for ", "a-", "how many euro per ", "received the ",
            "$5 total ", "1 has been ", "A-1 $5 and ", "invoice 1001 $5 ", "$5 for ", "We paid $5. ", ". ", '"', "a:", "we paid $5 more ", "the payment of $5 cleared, ",
            "8% tax added in the ledger ", "word ", "the credit left $5 and ", "Acme ", "the ledger was $5 now ",
            "the $5 credit applies ", "the $5 credit is applied on the invoice ", "on Friday we got the $5 credit issued on the invoice ",
            "contract A { ", "function f() public { ", "x.call{value: 1}(\"\"); ", "Port of ", "from A to ", "0x", "/* ", "A B ", "25 ships ", "wire $5 to a new ",
            "for Lake; ", "in Lake County ", "for Foothills of Oregon; ", "login: P>F, ",
            "A", "0", "A" * limits()["max_unbroken_chars"] + " ", "0" * limits()["max_digits_alone"] + " "]


@pytest.mark.parametrize("name", BUILT)
def test_long_repetitive_questions_do_not_hold_the_server(name):
    """Processor time, not wall time, so a busy machine does not change the result. The service is asked the way the server asks it; going
    over HTTP would add the test client's own work of writing 8,000 characters into an address."""
    service, client = SERVED[name], Replay(name)

    def work(text):
        assert balasan.problems(asyncio.run(run(service, {"question": text}, client))) == []
    for part in REPEATED:
        pantas.within(1.5, work, pantas.filled(part, limits()["max_question_chars"]))


def test_letters_or_digits_without_a_break_are_refused_from_the_limit_on():
    service, most = SERVED["sla-math"], limits()["max_unbroken_chars"]

    def verdict(**params):
        return asyncio.run(run(service, params, Replay("sla-math")))["verdict"]
    alone = limits()["max_digits_alone"]
    for before, sign, held in (("", "A", most), ("0x", "0", most), ("", "7", alone)):
        assert verdict(question=f"Is {before}{sign * held} fine?") != "input_too_long"
        assert verdict(question=f"Is {before}{sign * (held + 1)} fine?") == "input_too_long"
    assert verdict(question="Is it fine?", sla="7" * (most + 1)) == "input_too_long"
    assert verdict(question="Is " + "a1" * most + " fine?") != "input_too_long"   # call data and addresses mix the two


def test_a_carrier_whose_name_starts_with_a_small_letter_or_a_figure_is_read():
    assert pembawa.of_carrier("On-time reliability: eBay: 71 %, DHL Express: 58.5 %. Will DHL Express be late?") == 0.585
    assert pembawa.of_carrier("On-time reliability: 3PL: 71 %, DHL: 58.5 %. Will 3PL be late?") == 0.71


@pytest.mark.parametrize("read, part, most", [(anakpanah.read, "a.", 0.4), (lambda text: list(telemetri.LISTED.finditer(text)), "A" * 200 + " ", 1.2),
                                              (pembawa.of_carrier, "A" * 1000 + " ", 0.3),
                                              (lambda text: julathari.read(text, dt.date(2026, 12, 31)), "1, ", 0.5)])
def test_names_are_not_searched_again_for_every_letter(read, part, most):
    """Straight at the reader and with a lower limit: through the service a fast machine hid what a slow one refused."""
    pantas.within(most, read, pantas.filled(part))


@pytest.mark.parametrize("last, count", [(30, 30), (31, 31), (32, None), (60, None)])
def test_a_row_of_days_is_read_up_to_a_whole_month_and_refused_beyond(last, count):
    """A row with too many days is refused whole; its last days alone are not an answer."""
    row = ", ".join(str(day) for day in [1] * (last - 31) + list(range(1, min(last, 31) + 1)))
    days = julathari.read(f"Rain in Oslo on {row} January 2026?", dt.date(2026, 12, 31))
    assert (len(days) if days else None) == count
    if count is None:
        for row in ("1, " * 5 + ", ".join(str(day) for day in range(4, 36)), ", ".join(str(day) for day in range(1, 32)) + ", 31",
                    "1, " * 9 + "1-1, " + ", ".join(str(day) for day in range(4, 32))):   # numbers that are no days hide nothing
            assert julathari.read(f"Rain in Oslo on {row} January and 3 February 2026?", dt.date(2026, 12, 31)) is None
            assert julathari.read(f"Rain in Oslo on {row} January 2026?", dt.date(2026, 12, 31)) is None


def test_the_outline_for_the_log_is_quick_too():
    """The other half of the server's work reads the question the same way for every service."""
    for part in REPEATED:
        pantas.within(0.5, lambda text: outline(SERVED[BUILT[0]], {"question": text}), pantas.filled(part, limits()["max_question_chars"]))
