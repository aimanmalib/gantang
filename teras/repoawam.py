"""Is the source repository public? The page links to it only then, so that it never shows a dead link.

The public address is asked without an account, and only when GANTANG_REPO_CHECK is set (deploy/compose.yml): a copy of this project that
runs elsewhere, and the tests, ask nobody.
"""
import asyncio
import logging
import os
import time

import httpx

from teras.tetapan import limits, page

log = logging.getLogger("gantang")


async def status(url, timeout):
    """The HTTP code of the address itself; a redirect is not followed."""
    async with httpx.AsyncClient(timeout=timeout, headers={"User-Agent": limits()["user_agent"]}) as client:
        return (await client.head(url)).status_code


class Repository:
    """Remembers the last reading. One visitor at a time waits for a new one; the others get what is known."""
    def __init__(self, ask=status, clock=time.monotonic):
        self.cfg, self.ask, self.clock = page()["repository"], ask, clock
        self.public, self.due, self.lock = False, 0.0, asyncio.Lock()

    async def link(self):
        """The address when it is public, else an empty text."""
        if os.environ.get("GANTANG_REPO_CHECK") and self.clock() >= self.due and not self.lock.locked():
            async with self.lock:
                try:
                    async with asyncio.timeout(self.cfg["timeout_s"]):
                        code = await self.ask(self.cfg["url"], self.cfg["timeout_s"])
                    if code == 200 or 300 <= code < 500 and code != 429:  # anything else says nothing about the repository
                        self.public = code == 200
                except (httpx.HTTPError, TimeoutError) as error:
                    log.info("repository check: %s", type(error).__name__)
                self.due = self.clock() + self.cfg["recheck_s"]
        return self.cfg["url"] if self.public else ""
