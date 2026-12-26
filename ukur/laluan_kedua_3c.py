"""Second path of the services of wave 3, part 3. Same rule as ukur/laluan_kedua.py: nothing is imported from the services or their helpers.

`cast`, `dig` and `curl` ran when the cases were recorded; their output is read here. List files are read line by line.
"""
import ipaddress
import json
import re
from fractions import Fraction

TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
BESIDE = ("borrowed", "staking", "pool2", "vesting", "offers", "treasury", "OwnTokens")


def body_of(recording, part):
    return next(held["body"] for key, held in recording["http"].items() if part in key)


def value_locked(recording, case):
    """The listed figure of one slug, the sum over the rows of one parent, or the listed figure of one chain ("*" = all of them)."""
    if "chain" in case:
        rows = json.loads(body_of(recording, "/v2/chains"))
        return {"tvl_usd": round(sum(row["tvl"] for row in rows if case["chain"] in ("*", row["name"])), 2)}
    rows = [row for row in json.loads(body_of(recording, "llama.fi/protocols")) if row.get("parentProtocol") == case.get("parent", "-") or row["slug"] == case.get("slug")]
    found = {"tvl_usd": round(sum(row["tvl"] or 0 for row in rows), 2)}
    if "on" in case:
        found["chain_tvl_usd"] = round(sum(row["chainTvls"].get(case["on"], 0) for row in rows), 2)
    return found


def disruption(recording, case):
    """Lines: any status severity other than 10, 18 and 20. Airports: the code stands in an entry that is not a closure for some aircraft only."""
    if "airports" in case:
        text = body_of(recording, "nasstatus.faa.gov")
        entries = re.findall(r"<(Program|Ground_Delay|Delay|Airport)><ARPT>(\w+)</ARPT>(.*?)</\1>", text, re.S)
        return {"disrupted": any(code in case["airports"] and "CLSD TO " not in rest and "CLSD EXC" not in rest for _, code, rest in entries)}
    rows = json.loads(body_of(recording, "api.tfl.gov.uk"))
    wanted = [row for row in rows if row["id"] in case.get("lines", []) or row["modeName"] == case.get("mode")]
    return {"disrupted": any(item["statusSeverity"] not in (10, 18, 20) for row in wanted for item in row["lineStatuses"])}


def in_drop(recording, address):
    part = "drop_v6" if ":" in address else "drop_v4"
    blocks = [json.loads(line)["cidr"] for line in body_of(recording, part).splitlines() if "cidr" in line]
    return any(ipaddress.ip_address(address) in ipaddress.ip_network(block) for block in blocks)


def lines_of(recording, part):
    return {line.strip() for line in body_of(recording, part).splitlines()}


def address_hits(recording, address):
    """[DROP, Feodo, blocklist.de, IPsum] as booleans; the last three only where the list holds IPv4 addresses."""
    attacks = json.loads(next(held["body"] for key, held in recording["http"].items() if "blocklist.de" in key and f"ip {address}&" in key.replace("%3A", ":") + "&"))
    found = [in_drop(recording, address), int(attacks["attacks"]) > 0]
    if ":" not in address:
        found += [address in lines_of(recording, "feodotracker"), any(line.split("\t")[0] == address for line in lines_of(recording, "ipsum"))]
    return found


def name_hits(recording, host):
    """[Phishing.Database, Cloudflare 1.1.1.2, Quad9]: the lines of the list, and what `dig` printed at the two resolvers."""
    listed = any(name in lines_of(recording, part) for part in ("ACTIVE1", "ACTIVE2") for name in (host, "www." + host, host.removeprefix("www.")))
    cloudflare, quad9 = recording["filters"][f"1.1.1.2 {host}"], recording["filters"][f"9.9.9.9 {host}"]
    return [listed, bool(re.search(r"\sA\s+0\.0\.0\.0", cloudflare)), "NXDOMAIN" in quad9 and "EDE: 17" in quad9]


def threats(recording, case):
    hits = address_hits(recording, case["address"]) if "address" in case else name_hits(recording, case["host"])
    return {"malicious": any(hits), "lists_flagging": sum(hits)}


def detections(recording, case):
    host = case["host"]
    if re.fullmatch(r"[\d.]+", host):
        return {"detections": in_drop(recording, host) + (host in lines_of(recording, "feodotracker"))}
    addresses = re.findall(r"\sA\s+([\d.]+)", recording["filters"][f"8.8.8.8 {host}"])
    where = any(in_drop(recording, address) for address in addresses) + any(address in lines_of(recording, "feodotracker") for address in addresses)
    count = sum(name_hits(recording, host)) + where
    return {"detections": count, "safe": count == 0}


def transaction(recording, case):
    """Block, status and value from `cast receipt` and `cast tx`; the claim is searched in the receipt's Transfer logs."""
    (tx, chain), = case["receipts"]
    printed = [json.loads(recording["cast"][f"{chain} {kind} {tx} --json"]) for kind in ("receipt", "tx")]
    receipt, sent = (one.get("data") or one for one in printed)   # newer versions of cast wrap their output in an envelope
    good = int(receipt.get("status") or "0x1", 16) == 1   # receipts before October 2017 carry no status
    found = {"block_number": int(receipt["blockNumber"], 16), "status": "confirmed" if good else "reverted", "value_eth": float(Fraction(int(sent["value"], 16), 10**18))}
    if claim := case.get("claim"):
        raw = Fraction(claim["amount"]) * 10 ** claim["decimals"]
        found["matches_claim"] = any(log["address"].lower() == claim["contract"].lower() and log["topics"][0] == TRANSFER and int(log["data"], 16) == raw
                                     and log["topics"][1][-40:] == claim["from"][2:].lower() and log["topics"][2][-40:] == claim["to"][2:].lower() for log in receipt["logs"])
    return found


def reached(recording, case):
    """The status `curl -L` ended with; 000 = it got no answer."""
    code = int(recording["curl"][case["curl"]].split()[0])
    return {"up": 0 < code < 500, "status_code": code} if code else {"up": False}


PATHS = {"travel-disruption": disruption, "threat-ip": threats, "url-lists": detections, "tx-receipt": transaction, "endpoint-health": reached}
