"""The page links to the source repository only while it is public, and asks about it rarely."""
import asyncio

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient

from app import create_app
from teras import laman, repoawam, tetapan

CFG = tetapan.page()["repository"]


class Asked:
    """Stands in for GitHub: gives the codes in turn, the last one for good; an exception is raised."""
    def __init__(self, *codes):
        self.codes, self.calls, self.now = list(codes), 0, 0.0

    async def __call__(self, url, timeout):
        assert (url, timeout) == (CFG["url"], CFG["timeout_s"])
        self.calls += 1
        code = self.codes.pop(0) if len(self.codes) > 1 else self.codes[0]
        if isinstance(code, Exception):
            raise code
        return code


@pytest.fixture
def watched(monkeypatch):
    monkeypatch.setenv("GANTANG_REPO_CHECK", "1")

    def make(*codes):
        asked = Asked(*codes)
        return asked, repoawam.Repository(asked, lambda: asked.now)
    return make


@pytest.mark.parametrize("code, link", [(200, CFG["url"]), (404, ""), (301, ""), (500, ""), (429, ""), (httpx.ConnectError("x"), ""), (TimeoutError(), "")])
def test_only_a_200_makes_a_link(watched, code, link):
    _, repository = watched(code)
    assert asyncio.run(repository.link()) == link


def test_it_is_asked_once_in_the_time_set(watched):
    asked, repository = watched(404, 200)
    assert [asyncio.run(repository.link()) for _ in range(3)] == [""] * 3 and asked.calls == 1
    asked.now = CFG["recheck_s"] - 1
    assert asyncio.run(repository.link()) == "" and asked.calls == 1
    asked.now = CFG["recheck_s"]
    assert asyncio.run(repository.link()) == CFG["url"] and asked.calls == 2


@pytest.mark.parametrize("code, link", [(httpx.ReadTimeout("x"), CFG["url"]), (503, CFG["url"]), (429, CFG["url"]), (404, "")])
def test_a_failed_reading_keeps_what_was_known(watched, code, link):
    asked, repository = watched(200, code)
    asyncio.run(repository.link())
    asked.now = CFG["recheck_s"]
    assert asyncio.run(repository.link()) == link and asked.calls == 2


def test_a_slow_reply_does_not_hold_the_page(monkeypatch):
    async def never(url, timeout):
        await asyncio.sleep(60)
    monkeypatch.setenv("GANTANG_REPO_CHECK", "1")
    repository = repoawam.Repository(never)
    repository.cfg = CFG | {"timeout_s": 0.05}

    async def both():
        first = asyncio.create_task(repository.link())
        await asyncio.sleep(0)
        second = await asyncio.wait_for(repository.link(), 0.04)  # the first visitor is still waiting
        return second, first.done(), await asyncio.wait_for(first, 5)
    assert asyncio.run(both()) == ("", False, "")


def test_without_the_setting_nobody_is_asked(monkeypatch):
    monkeypatch.delenv("GANTANG_REPO_CHECK", raising=False)
    asked = Asked(200)
    assert asyncio.run(repoawam.Repository(asked).link()) == "" and asked.calls == 0


def test_the_server_sets_it():
    held = yaml.safe_load((tetapan.ROOT / "deploy" / "compose.yml").read_text(encoding="utf-8"))["services"]["gantang-api"]
    assert held["environment"]["GANTANG_REPO_CHECK"]


def test_the_page_gains_the_link_when_the_repository_opens(watched, monkeypatch):
    asked, repository = watched(404, 200)
    monkeypatch.setattr(repoawam, "Repository", lambda: repository)
    with TestClient(create_app()) as client:
        for language, path in tetapan.page()["languages"].items():
            ui = laman.words(language)["ui"]
            asked.now, asked.codes, repository.public, repository.due = 0.0, [404, 200], False, 0.0
            before = client.get(path).text
            assert CFG["url"] not in before and ui["source_text"] not in before
            asked.now = CFG["recheck_s"]
            after = client.get(path).text
            assert f'href="{CFG["url"]}"' in after and ui["source_text"] in after and ui["source_link"] in after
