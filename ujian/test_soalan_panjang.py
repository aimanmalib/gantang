"""Long repetitive questions, asked of every built service: none may hold the server.

Kept apart from the reply contract (test_kontrak.py) because it is by far the slowest check; the full gate runs both.
"""
import time

import pytest
from fastapi.testclient import TestClient

from app import create_app
from teras import katalog
from teras.tetapan import limits
from ukur.rakaman import Replay

SERVED = katalog.live() | katalog.spare()
BUILT = sorted(SERVED)
REPEATED = ["1 units ", "invoice 5 units at $5 ledger ,", "1" + " " * 50, "a.", "1,", "$5 in of for ", "a-", "how many euro per ", "received the ",
            "$5 total ", "1 has been ", "A-1 $5 and ", "invoice 1001 $5 ", "$5 for ", "We paid $5. ", ". ", '"', "a:", "we paid $5 more ", "the payment of $5 cleared, ",
            "8% tax added in the ledger ", "word ", "the credit left $5 and ", "Acme ", "the ledger was $5 now ",
            "the $5 credit applies ", "the $5 credit is applied on the invoice ", "on Friday we got the $5 credit issued on the invoice ",
            "contract A { ", "function f() public { ", "x.call{value: 1}(\"\"); ", "Port of ", "from A to ", "0x", "/* ", "A B ", "25 ships ", "wire $5 to a new ",
            "for Lake; ", "in Lake County ", "for Foothills of Oregon; "]


@pytest.fixture(scope="module")
def http():
    return {name: TestClient(create_app(Replay(name), SERVED if name in katalog.spare() else None), raise_server_exceptions=False) for name in BUILT}


@pytest.mark.parametrize("name", BUILT)
def test_long_repetitive_questions_do_not_hold_the_server(http, name):
    """Processor time, not wall time, so a busy machine does not change the result."""
    size = limits()["max_question_chars"]
    for part in REPEATED:
        started = time.process_time()
        assert http[name].get(f"/m/{name}", params={"question": (part * size)[:size]}).status_code == 200
        assert time.process_time() - started < 1.5, part
