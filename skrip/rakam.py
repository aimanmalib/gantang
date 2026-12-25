#!/usr/bin/env python3
"""Record the sources behind the golden cases of a service and write the expected answers from the second path.

    uv run python skrip/rakam.py fx-midrate dns-records

Reads the public sources once per case. The expected values never come from the service itself.
"""
import asyncio
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import run  # noqa: E402
from teras import katalog  # noqa: E402
from ukur import laluan_kedua  # noqa: E402
from ukur.rakaman import FOLDER, Recorder  # noqa: E402
from ukur.sijil_openssl import openssl  # noqa: E402


async def record(name):
    path = ROOT / "ujian" / "emas" / f"{name}.json"
    cases = json.loads(path.read_text(encoding="utf-8"))
    client, more, service = Recorder(), {}, katalog.live()[name]
    for case in cases:
        await run(service, case["params"], client)
    await client.close()
    digs = {tuple(case["dig"]) for case in cases if "dig" in case}
    if digs:
        more["dig"] = {f"{host} {kind}": subprocess.run(["dig", "+noall", "+comments", "+answer", "@8.8.8.8", host, kind], capture_output=True, text=True,
                                                        timeout=20, check=True).stdout for host, kind in sorted(digs)}
    hosts = sorted({case["openssl"] for case in cases if "openssl" in case})
    gone = [host for host in hosts if not client.tls_seen.get(f"{host} 443", {}).get("der")]
    if gone:  # a host that reset every handshake: record again rather than keep a case without its certificate
        raise SystemExit(f"{name}: no certificate recorded for {', '.join(gone)}; run again")
    if hosts:
        more["openssl"] = {host: openssl(host) for host in hosts}
    client.save(name, **more)
    recording = json.loads((FOLDER / f"{name}.json").read_text(encoding="utf-8"))
    for case in cases:
        figures = laluan_kedua.expected(name, recording, case)
        if figures:
            case["expected"] = figures
    path.write_text("[\n" + ",\n".join(" " + json.dumps(case, ensure_ascii=False) for case in cases) + "\n]\n", encoding="utf-8")
    print(f"{name}: {len(cases)} cases, {len(client.http)} http readings, {len(client.dns)} name server readings")


async def main(names):
    await asyncio.gather(*(record(name) for name in names))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
