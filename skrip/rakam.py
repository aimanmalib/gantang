#!/usr/bin/env python3
"""Record the sources behind the golden cases of a service and write the expected answers from the second path.

    uv run python skrip/rakam.py fx-midrate dns-records

Reads the public sources once per case. The expected values never come from the service itself.
"""
import asyncio
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import run  # noqa: E402
from teras import katalog  # noqa: E402
from ukur import laluan_kedua  # noqa: E402
from ukur.rakaman import FOLDER, Recorder  # noqa: E402


def openssl(host, tries=12):
    """`openssl s_client` verdict on the host, against the same Mozilla roots, then `openssl crl` on the list the certificate names.
    Some test hosts reset half their handshakes, so it is tried again."""
    import certifi
    for _ in range(tries):
        done = subprocess.run(["openssl", "s_client", "-showcerts", "-connect", f"{host}:443", "-servername", host, "-verify_hostname", host, "-CAfile",
                               certifi.where()], input="", capture_output=True, text=True, timeout=20)
        lines = [line.strip() for line in done.stdout.splitlines() if line.strip().startswith(("Verify return code", "subject=", "issuer=", "verify error"))]
        # A reset handshake still prints "Verify return code: 0" but no certificate: only a reply with a subject counts.
        if any(line.startswith("Verify return code") for line in lines) and any(line.startswith("subject=") for line in lines):
            return "\n".join(lines + [revocation(done.stdout)])
    raise SystemExit(f"openssl gave no verdict for {host}")


def revocation(output):
    """"crl: revoked" / "crl: not revoked" / "crl: none", from openssl and curl alone."""
    pem = re.search(r"-----BEGIN CERTIFICATE-----.+?-----END CERTIFICATE-----", output, re.S)
    facts = subprocess.run(["openssl", "x509", "-noout", "-serial", "-ext", "crlDistributionPoints"], input=pem.group(), capture_output=True, text=True).stdout
    serial, uri = re.search(r"serial=([0-9A-F]+)", facts), re.search(r"URI:(https?://\S+)", facts)
    if not uri:
        return "crl: none"
    body = subprocess.run(["curl", "-sS", "-m", "20", "-A", "gantang/0.1", uri.group(1)], capture_output=True, check=True).stdout
    listed = subprocess.run(["openssl", "crl", "-inform", "DER", "-noout", "-text"], input=body, capture_output=True, check=True).stdout.decode()
    return f"crl: {'revoked' if f'Serial Number: {serial.group(1)}' in listed else 'not revoked'} ({uri.group(1)}, serial {serial.group(1)})"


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
