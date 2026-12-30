"""The source client: cache, fallback, time limits, honest reading times."""
import asyncio
import datetime as dt

import httpx
import pytest

from app import run
from teras import katalog
from teras.klien import Client, SourceDown
from teras.tetapan import limits, sources

FEED = {"question": "What is the current USD/EUR rate?"}


class Scripted(Client):
    def __init__(self, reply):
        super().__init__()
        self.reply, self.calls, self.clock = reply, [], dt.datetime(2026, 1, 1, tzinfo=dt.UTC)

    def now(self):
        return self.clock

    async def _http(self, method, url, headers, body):
        self.calls.append(url)
        await asyncio.sleep(0)
        return self.reply(url)


def test_reading_is_reused_and_keeps_its_time():
    async def go():
        client = Scripted(lambda url: (200, b"{}"))
        first = await client.fetch("ecb")
        client.clock += dt.timedelta(minutes=5)
        second = await client.fetch("ecb")
        return client, first, second
    client, first, second = asyncio.run(go())
    assert len(client.calls) == 1 and first.retrieved_at == second.retrieved_at == "2026-01-01T00:00:00Z"


def test_reading_expires(monkeypatch):
    monkeypatch.setitem(sources()["ecb"], "cache_s", 0)

    async def go():
        client = Scripted(lambda url: (200, b"{}"))
        await client.fetch("ecb")
        await client.fetch("ecb")
        return len(client.calls)
    assert asyncio.run(go()) == 2


def test_requests_that_arrive_together_share_one_reading():
    async def go():
        client = Scripted(lambda url: (200, b"{}"))
        await asyncio.gather(*(client.fetch("ecb") for _ in range(20)))
        return len(client.calls)
    assert asyncio.run(go()) == 1


def test_cache_does_not_grow_without_limit(monkeypatch):
    monkeypatch.setitem(limits(), "cache_entries", 5)

    async def go():
        client = Scripted(lambda url: (200, b"{}"))
        for n in range(20):
            await client.fetch("doh-google", params={"name": f"n{n}.example"})
        return len(client._cache), len(client._locks)
    assert asyncio.run(go()) == (5, 0)


def test_second_address_is_used_when_the_first_fails():
    main, spare = sources()["ethereum"]["url"], sources()["ethereum"]["fallback"][0]

    def reply(url):
        if url == main:
            raise httpx.ConnectError("down")
        return 200, b'{"result": "0x01"}'
    client = Scripted(reply)
    words, reading = asyncio.run(client.eth_call("ethereum", "0x0", "0x0"))
    assert words == [1] and reading.url == spare


def test_rpc_error_body_is_not_a_reading():
    client = Scripted(lambda url: (200, b'{"error": {"code": -32000}}'))
    with pytest.raises(SourceDown):
        asyncio.run(client.eth_call("ethereum", "0x0", "0x0"))


def test_failures_are_not_cached():
    async def go():
        states = iter([(500, b""), (200, b"{}")])
        client = Scripted(lambda url: next(states))
        with pytest.raises(SourceDown):
            await client.fetch("ecb")
        return (await client.fetch("ecb")).body
    assert asyncio.run(go()) == b"{}"


def test_slow_sources_end_in_a_reply(monkeypatch):
    class Slow(Client):
        async def _http(self, *_):
            await asyncio.sleep(30)
    monkeypatch.setitem(limits(), "request_timeout_s", 0.05)
    body = asyncio.run(run(katalog.live()["fx-midrate"], FEED, Slow()))
    assert body["verdict"] == "source_unavailable" and "too long" in body["answer"]


def test_user_agent_names_the_project_only():
    assert limits()["user_agent"] == "gantang/0.1"
    assert limits()["upstream_timeout_s"] <= 8 and limits()["request_timeout_s"] <= 20


@pytest.mark.parametrize(("source", "said", "waits", "works"), [
    ("wikidata", ["2"], [2.5], True), ("wikidata", ["1", "2"], [1.5, 2.5], True), ("wikidata", ["1", "1", "2"], [1.5, 1.5], False), ("wikidata", ["0"] * 4, [0.5] * 3, False),
    ("wikidata", ["11"], [], False), ("wikidata", [None], [], False),
    ("wikidata", ["Wed, 21 Oct 2026 07:28:00 GMT"], [], False), ("crossref", ["3"], [], False)])   # only a source that is set to be waited for
def test_a_source_that_names_its_moment_is_asked_again_within_its_time(source, said, waits, works):
    client, seen, slept = Client(), [], []

    def reply(request):
        seen.append(request)
        if len(seen) > len(said):
            return httpx.Response(200, json={})
        return httpx.Response(429, headers={"Retry-After": told} if (told := said[len(seen) - 1]) else {})

    async def pause(seconds):
        if seconds > 0:   # a source with a gap asks for a pause before its first request too, and that one is none
            slept.append(seconds)

    async def go():
        client._pool, client._pause = httpx.AsyncClient(transport=httpx.MockTransport(reply)), pause
        try:
            return await client.fetch(source, params={"a": "b"})
        finally:
            await client.close()
    if works:
        assert asyncio.run(go()).json() == {}
    else:
        with pytest.raises(SourceDown):
            asyncio.run(go())
    assert slept == waits and len(seen) == 1 + len(waits)
