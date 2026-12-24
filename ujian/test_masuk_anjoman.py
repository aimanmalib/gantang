"""The wallet in the browser signs the known sign-in text and nothing else."""
import datetime as dt

import pytest

from skrip.masuk_anjoman import WALLET, account_address, config, sign_in_text
from teras.rantai import Refused

ADDRESS = "0x63796f0Ff4EDdCa1A0C477782EfbaDC94Bd5F79a"
NOW = dt.datetime(2026, 12, 24, 23, 5, 44, tzinfo=dt.UTC)
CFG = config()


def message(address=ADDRESS, nonce="2PzrY3p4WkxOAgCr", issued="2026-12-24T23:05:44.162Z", **replaced):
    text = "\n".join(CFG["message"]).format(address=address, nonce=nonce, issued=issued)
    for old, new in replaced.items():
        text = text.replace(old, new)
    return "0x" + text.encode().hex()


def test_the_known_message_is_signed():
    assert sign_in_text(message(), ADDRESS, CFG, NOW).endswith("Issued At: 2026-12-24T23:05:44.162Z")


@pytest.mark.parametrize("raw", [
    message(address="0x" + "11" * 20), message(nonce="a\nResources: x"), message(issued="2026-12-24T22:05:44.162Z"), message(issued="2026-99-24T23:05:44.162Z"),
    message(Telegraph="Elsewhere"), message(**{"11155111": "1"}), message() + b"\nmore".hex(), "0x" + "ab" * 32, "0xzz", None,
])
def test_anything_else_is_refused(raw):
    with pytest.raises(Refused):
        sign_in_text(raw, ADDRESS, CFG, NOW)


def test_the_browser_wallet_knows_no_way_to_send():
    assert "eth_sendTransaction" not in WALLET and "eth_signTypedData" not in WALLET and "only signs in" in WALLET


@pytest.mark.parametrize("body", [None, [], {}, {"walletAddress": None}, {"walletAddress": 5}])
def test_an_answer_without_an_address_is_not_a_sign_in(body):
    assert account_address(body) is None
