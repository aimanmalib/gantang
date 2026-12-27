"""What the second intents of tx-receipt and endpoint-health brought: an amount with a bound, and an API that is named without its address."""
import pytest
from test_gelombang_3c import GIVER, MOVE, TAKER, TX, Chain, ask

from servis.endpoint_health import subject
from teras import katalog

SERVICES = katalog.live()["endpoint-health"].entry["options"]["services"]


@pytest.mark.parametrize(("words", "matches"), [
    ("at least {less}", True), ("at least {same}", True), ("at least {more}", False), ("more than {less}", True), ("more than {same}", False), ("no less than {more}", False),
    ("at most {same}", True), ("no more than {less}", False), ("less than {more}", True), ("under {same}", False), ("about {near}", True), ("about {more}", False),
    ("{same}", True), ("{near}", False)])
def test_an_amount_with_a_bound(words, matches):
    amount = MOVE[0][2] / 100   # COIN has two decimals
    figures = {"less": f"{amount - 1:g}", "same": f"{amount:g}", "more": f"{amount + 1:g}", "near": f"{amount * 1.005:g}"}
    said = words.format(**figures)
    assert ask("tx-receipt", f"Did {TAKER} receive {said} COIN from {GIVER} in {TX}?", Chain(transfers=MOVE))["matches_claim"] is matches


def test_a_named_api_is_asked_at_its_own_address():
    assert subject("Is the GitHub API healthy?", SERVICES) == SERVICES["GitHub API"] != subject("Is GitHub down?", SERVICES)
    assert subject("Is the Binance API endpoint responding?", SERVICES) == SERVICES["Binance"]
    assert all(address.startswith("https://") for address in SERVICES.values())


@pytest.mark.parametrize(("name", "count"), [("tx-receipt", 2), ("endpoint-health", 2)])
def test_both_intents_are_asked_for(name, count):
    entry = katalog.live()[name].entry
    assert len([entry["register"], *entry["also"]]) == count and entry["later"] == []
