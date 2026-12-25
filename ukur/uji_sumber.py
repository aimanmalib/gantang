"""Ask every source once and record whether it still answers with the content the services rely on.

    uv run python -m ukur.uji_sumber            # all sources, writes rekod/sumber/<date>.json
    uv run python -m ukur.uji_sumber ecb gleif  # only these, writes nothing

Sources and limits are in config/ukur-sumber.yaml. Exit status 1 = at least one source failed.
"""
import asyncio
import datetime as dt
import json
import re
import sys
import time

import httpx
import yaml

from teras.tetapan import ROOT, limits, sources


def settings():
    return yaml.safe_load((ROOT / "config" / "ukur-sumber.yaml").read_text(encoding="utf-8"))


def address(probe, now):
    """The address to read, without the ones that have to be looked up on a page."""
    yesterday = now - dt.timedelta(days=1)
    url = sources()[probe["source"]]["url"] if "source" in probe else probe["url"]
    url += probe.get("path", "")
    if "query" in probe:
        url += "?" + probe["query"]
    return url.replace("{day}", yesterday.strftime("%Y%m%d")).replace("{date}", yesterday.strftime("%Y-%m-%d"))


async def read(client, conf, url, probe):
    """Status and at most max_bytes of the body, within timeout_s for the whole reading."""
    body, headers = None, dict(probe.get("headers", {}))
    if "body" in probe:
        body = json.dumps(probe["body"]).encode()
        headers["Content-Type"] = "application/json"
    held = bytearray()
    async with asyncio.timeout(conf["timeout_s"]), client.stream("POST" if body else "GET", url, content=body, headers=headers) as reply:
        async for part in reply.aiter_bytes():
            held += part
            if len(held) >= conf["max_bytes"]:
                break
    return reply.status_code, bytes(held[:conf["max_bytes"]])


async def ask(client, conf, probe, now):
    started = time.monotonic()
    result = {"ok": False}
    try:
        if "page" in probe:
            _, page = await read(client, conf, probe["page"], {})
            found = re.search(probe["link"], page.decode("utf-8", "replace"))
            if not found:
                return result | {"reason": "the page no longer names the address"}
            url = found[0]
        else:
            url = address(probe, now)
        status, body = await read(client, conf, url, probe)
        result |= {"status": status, "bytes": len(body)}
        if status != 200:
            result["reason"] = f"HTTP {status}"
        elif "expect" in probe and probe["expect"].encode() not in body:
            result["reason"] = f"no \"{probe['expect']}\" in the reply"
        elif "expect" not in probe and len(body) <= conf["min_bytes"]:
            result["reason"] = "the reply is too short"
        else:
            result["ok"] = True
    except (httpx.HTTPError, OSError, TimeoutError) as error:
        result["reason"] = type(error).__name__
    return result | {"seconds": round(time.monotonic() - started, 1)}


async def measure(names, conf, client, now):
    slots = asyncio.Semaphore(conf["parallel"])

    async def one(name):
        async with slots:
            return name, await ask(client, conf, conf["probes"][name], now)

    return dict(await asyncio.gather(*map(one, names)))


async def main(names):
    conf, now = settings(), dt.datetime.now(dt.UTC)
    unknown = set(names) - set(conf["probes"])
    if unknown:
        sys.exit(f"not in config/ukur-sumber.yaml: {', '.join(sorted(unknown))}")
    async with httpx.AsyncClient(trust_env=False, follow_redirects=True, headers={"User-Agent": limits()["user_agent"], "Accept": "*/*"}) as client:
        results = await measure(names or list(conf["probes"]), conf, client, now)
    good = sum(result["ok"] for result in results.values())
    if not names:
        target = ROOT / conf["output"] / f"{now:%Y-%m-%d}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        record = {"read_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "answered": good, "asked": len(results), "results": results}
        target.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    print(f"{good} of {len(results)} sources answered with the expected content")
    for name, result in results.items():
        if not result["ok"]:
            print(f"  failed: {name}: {result['reason']}")
    return 0 if good == len(results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
