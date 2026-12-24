"""The source probe: which address it asks and what it counts as an answer. No network: httpx gets a pretend transport."""
import asyncio
import datetime as dt

import httpx
import pytest

from ukur import uji_sumber as probe

NOW = dt.datetime(2027, 1, 1, 9, tzinfo=dt.UTC)
CONF = {"timeout_s": 5, "max_bytes": 1000, "min_bytes": 20, "parallel": 2}


def ask(entry, reply):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            return await probe.ask(client, CONF, entry, NOW)
    return asyncio.run(run())


def test_dates_in_an_address_become_yesterday():
    assert probe.address({"url": "https://a.example/{day}.csv?d={date}"}, NOW) == "https://a.example/20261231.csv?d=2026-12-31"


@pytest.mark.parametrize(("entry", "status", "body", "ok"), [
    ({"expect": "USD"}, 200, "a USD rate", True),
    ({"expect": "USD"}, 200, "maintenance page", False),
    ({"expect": "USD"}, 503, "USD", False),
    ({}, 200, "x" * 21, True),
    ({}, 200, "x" * 20, False),
])
def test_what_counts_as_an_answer(entry, status, body, ok):
    result = ask(entry | {"url": "https://a.example/"}, lambda _: httpx.Response(status, text=body))
    assert result["ok"] is ok
    assert ok or result["reason"]


def test_a_source_that_cannot_be_reached_is_a_failure():
    def refuse(_):
        raise httpx.ConnectError("no")
    assert ask({"url": "https://a.example/"}, refuse)["reason"] == "ConnectError"


def test_an_address_is_looked_up_on_its_page():
    entry = {"page": "https://a.example/page", "link": r"https://b\.example/file[^\"]+", "expect": "row"}
    pages = {"https://a.example/page": '<a href="https://b.example/file?k=1">', "https://b.example/file?k=1": "row 1"}
    assert ask(entry, lambda request: httpx.Response(200, text=pages[str(request.url)]))["ok"]
    assert "no longer" in ask(entry, lambda _: httpx.Response(200, text="moved"))["reason"]


def test_every_probe_in_the_settings_has_an_address():
    probes = probe.settings()["probes"]
    for entry in probes.values():
        assert entry["page"].startswith("https://") if "page" in entry else "{" not in probe.address(entry, NOW)
    assert set(probe.sources()) <= {entry.get("source") for entry in probes.values()}  # every source in use is probed
