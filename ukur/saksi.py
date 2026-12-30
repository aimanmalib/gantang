"""Outside witnesses for the golden cases: `grep`, `openssl`, `cast` and the CSV edition of DB-IP say what is true. No code of a service is used here.

`skrip/rakam.py` runs them once, when the cases are recorded, and keeps their output in the recording; `ukur/laluan_kedua.py` reads that output.
"""
import base64
import csv
import gzip
import io
import ipaddress
import os
import re
import subprocess
import tempfile
from pathlib import Path

import certifi

RPC = {"ethereum": "https://ethereum-rpc.publicnode.com", "polygon": "https://polygon-bor-rpc.publicnode.com", "base": "https://base-rpc.publicnode.com",
       "arbitrum": "https://arb1.arbitrum.io/rpc"}
ARCHIVE = {"ethereum": "https://rpc.mevblocker.io", "polygon": "https://polygon.gateway.tenderly.co", "arbitrum": "https://arb-pokt.nodies.app"}   # state of old blocks
LIST_FILES = ("sdn.csv", "sdn-alias.csv", "sdn-comments.csv", "consolidated.csv", "consolidated-alias.csv", "consolidated-comments.csv", "eu.csv", "uk.csv")


def output(*command, data=None):
    done = subprocess.run(command, input=data, capture_output=True, timeout=60)
    return (done.stdout + done.stderr).decode("utf-8", "replace").strip()


def grep(words):
    """{file: number of lines that hold every one of the words, as whole words} in the published sanctions files."""
    folder, found = Path(os.environ.get("GANTANG_SANCTIONS_FILES", "state/sanctions-files")), {}
    for name in LIST_FILES:
        lines = (folder / name).read_bytes()
        for word in words:
            lines = subprocess.run(["grep", "-a", "-i", "-w", "-F", word], input=lines, capture_output=True, env={**os.environ, "LC_ALL": "C.UTF-8"}).stdout
        found[name] = lines.count(b"\n")
    return found


def dbip(addresses):
    """{address: CSV row} from the CSV edition of the same month (GANTANG_GEO_CSV), read line by line."""
    wanted, found = {address: ipaddress.ip_address(address) for address in addresses}, {}
    with gzip.open(os.environ["GANTANG_GEO_CSV"], "rt", encoding="utf-8") as lines:
        for line in lines:
            first, last = line.split(",", 2)[:2]
            low = None
            for address, value in wanted.items():
                if (":" in first) != (value.version == 6):
                    continue
                low = low or ipaddress.ip_address(first)
                if low <= value <= ipaddress.ip_address(last):
                    found[address] = next(csv.reader(io.StringIO(line)))
    return found


def dig_txt(name):
    return output("dig", "+short", "TXT", name, "@8.8.8.8")


def cast(arguments, chain):
    """`cast` with its arguments, on one chain. The answer is kept word for word; an error is asked once more, at the node that keeps old data."""
    command, text = os.path.expanduser(os.environ.get("CAST", "~/.foundry/bin/cast")), ""
    for node in (ARCHIVE[chain],) * 2 if "--block" in arguments else (RPC[chain], ARCHIVE.get(chain, RPC[chain])):
        text = output(command, *arguments, "--rpc-url", node)
        if not text.startswith("Error") and '"success":false' not in text:
            break
    return text


def registry(digests):
    """{hash: what `dig` prints for it at the Team Cymru Malware Hash Registry}, asked at Google's resolver; the service asks Cloudflare's."""
    return {value: output("dig", "+short", "TXT", f"{value}.malware.hash.cymru.com", "@8.8.8.8") for value in digests}


def filtered(host):
    """What `dig` prints for the name at the two filtering resolvers and at one that filters nothing."""
    options = ("+time=4", "+tries=2", "+noall", "+comments", "+answer")
    return {f"{server} {host}": output("dig", *options, f"@{server}", host, "A") for server in ("1.1.1.2", "9.9.9.9", "8.8.8.8")}


def curl(url):
    """Status and number of redirects as `curl` ends with, following at most three. 000 = no answer."""
    return output("curl", "-s", "-o", "/dev/null", "-m", "8", "-L", "--max-redirs", "3", "-A", "gantang/0.1", "-w", "%{http_code} %{num_redirects}", url)


def seal(case):
    """What openssl says about a hash, a signature or a certificate chain described in the case."""
    kind = case["kind"]
    if kind in ("sha256", "sha1", "sha512", "md5"):
        return output("openssl", "dgst", f"-{kind}", "-r", data=case["text"].encode()).split()[0]
    with tempfile.TemporaryDirectory() as folder:
        def put(name, data):
            path = Path(folder) / name
            path.write_bytes(data)
            return str(path)
        if kind == "signature":
            message, signature, key = put("m", case["text"].encode()), put("s", base64.b64decode(case["signature"])), put("k", case["key"].encode())
            if case.get("ed25519"):
                return output("openssl", "pkeyutl", "-verify", "-pubin", "-inkey", key, "-rawin", "-in", message, "-sigfile", signature)
            return output("openssl", "dgst", "-sha256", "-verify", key, "-signature", signature, message)
        blocks = re.findall(r"-----BEGIN CERTIFICATE-----.+?-----END CERTIFICATE-----", case["chain"], re.S)
        leaf, rest = put("leaf", blocks[0].encode()), put("rest", "\n".join(blocks[1:]).encode())
        own = ["-CAfile", rest, "-no-CApath", "-partial_chain"] if case.get("own_root") else ["-CAfile", certifi.where(), "-untrusted", rest]
        return output("openssl", "verify", *own, leaf).replace(folder, "")
