#!/usr/bin/env python3
"""Record the sources behind the golden cases of a service and write the expected answers from the second path.

    uv run python skrip/rakam.py fx-midrate dns-records
    uv run python skrip/rakam.py --add tvl      # only the new cases, beside the readings already recorded

Reads the public sources once per case. The expected values never come from the service itself.
"""
import asyncio
import base64
import datetime as dt
import io
import ipaddress
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import run  # noqa: E402
from teras import katalog  # noqa: E402
from ukur import laluan_kedua, saksi  # noqa: E402
from ukur.rakaman import FOLDER, Recorder  # noqa: E402
from ukur.sijil_openssl import openssl  # noqa: E402


def witnesses(name, cases):
    """The output of grep, openssl, cast and the CSV file for the cases that name them."""
    more = {}
    if any("grep" in case for case in cases):
        more["grep"] = {" ".join(case["grep"]): saksi.grep(case["grep"]) for case in cases if "grep" in case}
    if any("seal" in case for case in cases):
        more["seal"] = {case["id"]: saksi.seal(case["seal"]) for case in cases if "seal" in case}
    if any("origin" in case for case in cases):
        more["dbip"] = saksi.dbip([case["ip"] for case in cases if "origin" in case])
        more["dig"] = {case["origin"]: saksi.dig_txt(case["origin"]) for case in cases if "origin" in case}
    calls = {(("code", case["code"]), chain) for case in cases if "code" in case for chain in case["on"]}
    calls |= {(("receipt", tx, "--json"), chain) for case in cases for tx, chain in case.get("receipts", [])}
    calls |= {(("tx", tx, "--json"), chain) for case in cases if name in ("tx-receipt", "tx-risk") for tx, chain in case.get("receipts", [])}
    calls |= {(("block", str(case["block"]), "--json"), "ethereum") for case in cases if "block" in case}
    past = [case["held"] for case in cases if "held" in case]
    calls |= {((what, address, "--block", str(block)), chain) for address, block, chain in past for what in ("balance", "nonce")}
    calls |= {(("call", case["code"], "owner()(address)"), chain) for case in cases if "owner" in case for chain in case["on"]}
    if any("curl" in case for case in cases):
        more["curl"] = {case["curl"]: saksi.curl(case["curl"]) for case in cases if "curl" in case}
    if any("host" in case for case in cases):
        more["filters"] = {key: text for host in sorted({case["host"] for case in cases if "host" in case and not re.fullmatch(r"[\d.]+", case["host"])})
                           for key, text in saksi.filtered(host).items()}
    if calls:
        more["cast"] = {f"{chain} {' '.join(arguments)}": saksi.cast(arguments, chain) for arguments, chain in sorted(calls)}
    return more


def slim(http):
    """A rewards reply lists the ideal reward of 2,048 balances (200 kB). Only the rows of the balances in this recording are kept."""
    balances = {value for key, held in http.items() for value in re.findall(r'"effective_balance":"(\d+)"', held["body"]) if "/validators" in key}
    for key, held in http.items():
        if "/rewards/attestations/" in key and held["status"] == 200:
            body = json.loads(held["body"])
            body["data"]["ideal_rewards"] = [row for row in body["data"]["ideal_rewards"] if row["effective_balance"] in balances]
            held["body"] = json.dumps(body, separators=(",", ":"))


POOL_FIELDS = ("pool", "project", "symbol", "chain", "poolMeta", "tvlUsd", "apyBase", "apyReward", "apy", "apyMean30d", "exposure", "ilRisk")


def slim_pools(http, cases):
    """13 MB of pools: kept are the pools of the projects and assets that the cases name, with the fields the service reads."""
    projects = {case["pool"]["project"] for case in cases if "pool" in case}
    symbols = {symbol for case in cases if "pool" in case for symbol in (case["pool"]["symbol"], case.get("asked"))}
    days = [dt.datetime.fromisoformat(case["day"]).replace(tzinfo=dt.UTC) for case in cases if "day" in case]
    for key, held in http.items():
        body = json.loads(held["body"])
        if "/chart/" in key:   # kept are the first reading and those close to the days that the cases name
            near = [row for row in body["data"] if any(abs(dt.datetime.fromisoformat(row["timestamp"]) - day) < dt.timedelta(days=3) for day in days)]
            held["body"] = json.dumps({"data": [body["data"][0], *(row for row in near if row != body["data"][0])]}, separators=(",", ":"))
            continue
        rows = [row for row in body["data"] if row["project"] in projects and row["symbol"].upper() in symbols]
        held["body"] = json.dumps({"data": [{field: row[field] for field in POOL_FIELDS} for row in rows]}, separators=(",", ":"))


def slim_registers(http, cases):
    """The exploited list (2 MB) keeps the rows of the CVEs asked about; an NVD entry loses its product and link lists."""
    asked = {cve for case in cases for cve in case.get("cves", [])}
    for key, held in http.items():
        if held["status"] != 200 or not ("known_exploited" in key or "nvd.nist.gov" in key):
            continue
        body = json.loads(held["body"])
        if "known_exploited" in key:
            body = {"dateReleased": body["dateReleased"], "vulnerabilities": [row for row in body["vulnerabilities"] if row["cveID"] in asked]}
        else:
            for row in body["vulnerabilities"]:
                row["cve"] = {field: row["cve"][field] for field in ("id", "vulnStatus", "descriptions", "metrics")}
                row["cve"]["descriptions"] = [text for text in row["cve"]["descriptions"] if text["lang"] == "en"]
        held["body"] = json.dumps(body, separators=(",", ":"))


CLAIMS = ("P1128", "P452", "P159", "P856", "P31", "P1278", "P17", "P131")


def slim_items(http, cases):
    """A Wikidata item is 30-70 kB of statements: kept are the label and the statements the service reads."""
    for key, held in http.items():
        if "wbgetentities" in key and "claims" in key and held["status"] == 200:
            body = json.loads(held["body"])
            for item in body.get("entities", {}).values():
                item["claims"] = {name: [{"rank": row["rank"], "mainsnak": {"datavalue": row["mainsnak"]["datavalue"]}}
                                         | ({"qualifiers": {"P585": row["qualifiers"]["P585"]}} if "P585" in row.get("qualifiers", {}) else {})
                                         for row in rows if "datavalue" in row["mainsnak"]] for name, rows in item.get("claims", {}).items() if name in CLAIMS}
            held["body"] = json.dumps(body, separators=(",", ":"))


def slim_advisories(http, cases):
    """An OSV advisory carries its full text and every reference: kept are the ids, severities, summary and the fixed versions."""
    for held in http.values():
        body = json.loads(held["body"])
        for vuln in body.get("vulns", []):
            for name in [name for name in vuln if name not in ("id", "aliases", "severity", "database_specific", "summary", "affected", "withdrawn")]:
                del vuln[name]
            vuln["database_specific"] = {"severity": vuln.get("database_specific", {}).get("severity")}
            vuln["affected"] = [{"package": row.get("package", {}), "ranges": [{"events": span.get("events", [])} for span in row.get("ranges", [])]}
                                for row in vuln.get("affected", [])]
        held["body"] = json.dumps(body, separators=(",", ":"))


def slim_scores(http, cases):
    """The NVD entries as for vuln-triage; a CVE record keeps who scored it, the scores and the English description."""
    slim_registers(http, cases)
    for key, held in http.items():
        if "cveawg" in key and held["status"] == 200:
            containers = json.loads(held["body"]).get("containers", {})
            keep = [containers.get("cna", {})] + containers.get("adp", [])
            parts = [{"providerMetadata": {"shortName": part.get("providerMetadata", {}).get("shortName")}, "metrics": part.get("metrics", []),
                      "descriptions": [text for text in part.get("descriptions", []) if text.get("lang", "").startswith("en")]} for part in keep]
            held["body"] = json.dumps({"containers": {"cna": parts[0], "adp": parts[1:]}}, separators=(",", ":"))


CI_FIELDS = ("id", "name", "status", "conclusion", "head_sha", "html_url", "sha", "state", "context", "merged", "message", "web_url", "allow_failure")


def slim_runs(http, cases):
    """A list of check runs is 200 kB of links and app descriptions: kept are the names, states, commits and addresses the service reads."""
    def kept(item):
        return {field: item[field] for field in CI_FIELDS if field in item}

    for key, held in http.items():
        body = json.loads(held["body"])
        if isinstance(body, list):
            body = [kept(item) for item in body]
        elif "/pulls/" in key and "head" in body:
            body = kept(body) | {"head": {"sha": body["head"]["sha"]}}
        else:
            lists = {name: [kept(item) for item in body[name]] for name in ("jobs", "check_runs", "statuses") if name in body}
            body = kept(body) | ({"total_count": body["total_count"]} if "total_count" in body else {}) | lists
        held["body"] = json.dumps(body, separators=(",", ":"))


def slim_filings(http, cases):
    """An EDGAR record carries 20 columns for up to 1,000 filings and the company's addresses: kept are the name, the older files and the columns read."""
    for key, held in http.items():
        if "data.sec.gov/submissions" in key and held["status"] == 200:
            body = json.loads(held["body"])
            recent = body["filings"]["recent"]
            columns = {name: recent[name] for name in ("form", "filingDate", "accessionNumber", "primaryDocument", "reportDate") if name in recent}
            held["body"] = json.dumps({"name": body.get("name"), "filings": {"recent": columns, "files": body["filings"].get("files", [])}}, separators=(",", ":"))


def slim_zones(http, cases):
    """A NYISO real-time file has a row per zone every five minutes (230 kB): kept are the header and the rows of the zones the cases name."""
    zones = {case["zone"] for case in cases if "zone" in case}
    for key, held in http.items():
        if "mis.nyiso.com" in key and "b64" in held:   # the archive of a month: only the days of the cases
            days, kept = {case["day"].replace("-", "") for case in cases if "day" in case}, io.BytesIO()
            with zipfile.ZipFile(io.BytesIO(base64.b64decode(held["b64"]))) as whole, zipfile.ZipFile(kept, "w", zipfile.ZIP_DEFLATED) as small:
                for name in whole.namelist():
                    if name[:8] in days:
                        small.writestr(zipfile.ZipInfo(name), whole.read(name))
            held["b64"] = base64.b64encode(kept.getvalue()).decode()
        elif "mis.nyiso.com" in key and held["status"] == 200:
            lines = held["body"].splitlines()
            held["body"] = "\n".join([lines[0], *(line for line in lines[1:] if line.split(",")[1].strip('"') in zones)]) + "\n"


INCIDENT_FIELDS = ("impact", "created_at", "started_at", "resolved_at")


def slim_incidents(http, cases):
    """A status page's incident history carries every update's text (300 kB): kept are the impacts and times the service reads."""
    for key, held in http.items():
        if "/api/v2/incidents.json" in key and held["status"] == 200:
            body = json.loads(held["body"])
            held["body"] = json.dumps({"incidents": [{field: row.get(field) for field in INCIDENT_FIELDS} for row in body["incidents"]]},
                                      separators=(",", ":"))


PROTOCOL_FIELDS = ("name", "slug", "tvl", "chainTvls", "parentProtocol", "category", "change_1d", "change_7d")


def slim_protocols(http, cases):
    """10 MB of protocols: kept are the families and slugs the cases name, with the fields the service reads."""
    parents, slugs = {case.get("parent") for case in cases} - {None}, {case.get("slug") for case in cases}
    for key, held in http.items():
        if key.endswith("llama.fi/protocols"):
            rows = [row for row in json.loads(held["body"]) if row.get("parentProtocol") in parents or row["slug"] in slugs]
            held["body"] = json.dumps([{field: row.get(field) for field in PROTOCOL_FIELDS} for row in rows], separators=(",", ":"))
        elif "/protocol/" in key and held["status"] == 200:   # up to 32 MB: kept are the daily totals, of the chains the cases name too
            body, named = json.loads(held["body"]), {case.get("on") for case in cases}

            def days(part):
                rows = part["tvl"]
                asked = {case["day"] for case in cases if "day" in case}
                near = [row for row in rows if any(abs(row["date"] - dt.datetime.fromisoformat(day).replace(tzinfo=dt.UTC).timestamp()) < 4 * 86400 for day in asked)]
                return {"tvl": [{"date": row["date"], "totalLiquidityUSD": row["totalLiquidityUSD"]} for row in [rows[0], *near]]}
            held["body"] = json.dumps(days(body) | {"chainTvls": {name: days(part) for name, part in body["chainTvls"].items() if name in named}}, separators=(",", ":"))
        elif key.endswith("/v2/chains"):
            held["body"] = json.dumps([{"name": row["name"], "tvl": row["tvl"]} for row in json.loads(held["body"])], separators=(",", ":"))


def slim_lines(http, cases):
    """TfL's line status without the links and disruption copies."""
    for key, held in http.items():
        if "api.tfl.gov.uk" in key:
            held["body"] = json.dumps([{field: row[field] for field in ("id", "name", "modeName")}
                                       | {"lineStatuses": [{field: item.get(field) for field in ("statusSeverity", "statusSeverityDescription", "reason")}
                                                           for item in row["lineStatuses"]]} for row in json.loads(held["body"])], separators=(",", ":"))


def slim_lists(http, cases):
    """The threat lists are up to 10 MB: kept are the lines that concern the hosts and addresses of the cases, and the first few of each file."""
    names = {name for case in cases if "host" in case for name in (case["host"], "www." + case["host"], case["host"].removeprefix("www."))}
    asked = {case["address"] for case in cases if "address" in case} | names
    for key, held in http.items():
        lines = held["body"].splitlines()
        if "drop_v" in key:
            keep = [line for line in lines[30:] if '"cidr"' in line and any(ipaddress.ip_address(a) in ipaddress.ip_network(json.loads(line)["cidr"])
                                                                          for a in asked if re.fullmatch(r"[\d.]+|[0-9a-f]*:[0-9a-f:]+", a))]
        elif any(part in key for part in ("phishing-domains", "phishing-links", "ipsum.txt", "torbulkexitlist")):
            keep = [line for line in lines[30:] if line.split("\t")[0] in asked]
        elif "rdap/dns.json" in key:
            ends = {name.rsplit(".", 1)[-1] for name in names}
            body = json.loads(held["body"])
            held["body"] = json.dumps({"services": [row for row in body["services"] if ends & set(row[0])]}, separators=(",", ":"))
            continue
        else:
            continue
        held["body"] = "\n".join(lines[:30] + keep) + "\n"


def slim_registry(client):
    """A registry's reply names people and companies: kept are the name and the dates."""
    for held in client.lists.values():
        if "/domain/" in held["url"] and held["status"] == 200:
            body = json.loads(base64.b64decode(held["body"]))
            held["body"] = base64.b64encode(json.dumps({"ldhName": body.get("ldhName"), "events": body.get("events", [])}).encode()).decode()


def slim_ships(http, cases):
    """The ship register and the list of positions name some 900 ships: kept are those of the cases and, for a port, those at anchor near it or close to the shore."""
    asked = {case["mmsi"] for case in cases if "mmsi" in case}
    for key, held in http.items():
        body = json.loads(held["body"])
        if key.endswith("/vessels"):
            kept = [ship for ship in body if ship["mmsi"] in asked or "BAM" in ship["name"]]
            held["body"] = json.dumps([{field: ship.get(field) for field in ("mmsi", "imo", "name", "destination")} for ship in kept])
        elif key.endswith("/locations"):
            held["body"] = json.dumps({"features": [{"mmsi": row["mmsi"], "geometry": row["geometry"], "properties": {field: row["properties"][field] for field in
                                       ("sog", "cog", "navStat", "timestampExternal")}} for row in body["features"] if abs(row["geometry"]["coordinates"][1] - 60.15) < 0.6
                                       and abs(row["geometry"]["coordinates"][0] - 24.95) < 1.2]}, separators=(",", ":"))


def slim_lookups(http, cases):
    """A lookup lists the packages that hold the file: kept are the marks the service reads."""
    for held in http.values():
        body = json.loads(held["body"])
        if "MD5" in body:
            fields = ("FileName", "FileSize", "KnownMalicious", "MD5", "SHA-1", "SHA-256", "hashlookup:trust")
            held["body"] = json.dumps({field: body[field] for field in fields if field in body})


def slim_ways(http, cases):
    """A way of Valhalla describes every turn: kept are the length, time and road of each step."""
    for key, held in http.items():
        if "valhalla1." in key and "trip" in (body := json.loads(held["body"])):
            fields = ("type", "length", "time", "street_names")
            legs = [{"maneuvers": [{field: step[field] for field in fields if field in step} for step in leg["maneuvers"]]} for leg in body["trip"]["legs"]]
            held["body"] = json.dumps({"trip": {"summary": body["trip"]["summary"], "legs": legs}}, ensure_ascii=False, separators=(",", ":"))


PAPER = ("id", "source", "doi", "title", "pubYear", "journalTitle", "authorString", "abstractText", "citedByCount", "pubTypeList", "pmid", "isOpenAccess")
UNREAD_PAPERS = ("PPR1387792", "PPR1319595")   # no case reads them, and their words are not accepted by the check of this repository's text


def slim_papers(http, cases):
    """A Europe PMC reply carries the institutions, grants and links of 20 papers (175 kB): kept is what the service reads. `left_out` names what was cut whole."""
    for key, held in http.items():
        if "europepmc" not in key or held["status"] != 200:
            continue
        body = json.loads(held["body"])
        rows = body["resultList"]["result"]
        gone = [row["id"] for row in rows if row["id"] in UNREAD_PAPERS]
        kept = []
        for row in rows:
            if row["id"] in UNREAD_PAPERS:
                continue
            slimmed = {name: row[name] for name in PAPER if name in row}
            if "authorList" in row:
                slimmed["authorList"] = {"author": [{name: one[name] for name in ("lastName", "firstName", "initials") if name in one} for one in row["authorList"]["author"]]}
            if "journalInfo" in row:
                slimmed["journalInfo"] = {"journal": {"title": row["journalInfo"].get("journal", {}).get("title")}}
            if "bookOrReportDetails" in row:
                slimmed["bookOrReportDetails"] = {"publisher": row["bookOrReportDetails"].get("publisher")}
            kept.append(slimmed)
        held["body"] = json.dumps({"hitCount": body["hitCount"], "resultList": {"result": kept}}, ensure_ascii=False, separators=(",", ":"))
        if gone:
            held["left_out"] = f"{len(gone)} of the {len(rows)} results, {' and '.join(gone)}: no case reads them; hitCount is as received"


# The NVD allows five requests in 30 seconds without a key; Wikidata ten a minute for a client that sends no contact; arXiv one every three seconds.
PAUSE_S = {"route-eta": 1.1, "onchain-metric": 0.5, "filing-watch": 0.5, "vuln-triage": 6.5, "cve-score": 13, "company-enrich": 20, "paper-search": 3.5}
TOGETHER = {"endpoint-health"}   # every case asks another host, three times each
SLIM = {"defi-yield": slim_pools, "vuln-triage": slim_registers, "cve-score": slim_scores, "company-enrich": slim_items, "dependency-cve": slim_advisories,
        "patch-check": slim_runs, "filing-watch": slim_filings, "grid-price": slim_zones,
        "sla-math": slim_incidents, "tvl": slim_protocols, "travel-disruption": slim_lines, "url-lists": slim_lists, "threat-ip": slim_lists,
        "vessel-position": slim_ships, "port-congestion": slim_ships, "malware-hash": slim_lookups, "route-eta": slim_ways, "paper-search": slim_papers}


async def record(name, add=False):
    path = ROOT / "ujian" / "emas" / f"{name}.json"
    cases = json.loads(path.read_text(encoding="utf-8"))
    old = json.loads((FOLDER / f"{name}.json").read_text(encoding="utf-8")) if add else None
    known = [case for case in cases if add and ("expected" in case or "verdict" in case)]   # a new case that expects a verdict reads nothing new
    client, more, service = Recorder(), {}, (katalog.live() | katalog.spare())[name]
    if name in TOGETHER:
        await asyncio.gather(*(run(service, case["params"], client) for case in cases))
    for case in [case for case in cases if case not in known] if name not in TOGETHER else []:
        await run(service, case["params"], client)
        await asyncio.sleep(PAUSE_S.get(name, 0))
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
    more |= witnesses(name, cases)
    if name == "malware-hash":
        held = [json.loads(reply["body"]) for key, reply in client.http.items() if "hashlookup" in key]
        more["mhr"] = saksi.registry(sorted({body["MD5"].lower() for body in held if "MD5" in body} | {case["digest"] for case in cases if len(case.get("digest", "")) == 32}))
    if name == "validator-duty":
        slim(client.http)
    if name in SLIM:
        SLIM[name](client.http, cases)
    slim_registry(client)
    if old:
        client.keep(old)
        more = {key: (value | old.get(key, {}) if isinstance(value, dict) else value) for key, value in more.items()}
        more |= {key: value for key, value in old.items() if key not in more and key not in ("recorded_at", "http", "dns", "local", "resolve", "tls", "guarded", "probes")}
    client.save(name, **more)
    recording = json.loads((FOLDER / f"{name}.json").read_text(encoding="utf-8"))
    for case in cases:
        figures = laluan_kedua.expected(name, recording, case)
        if figures:
            case["expected"] = figures
    path.write_text("[\n" + ",\n".join(" " + json.dumps(case, ensure_ascii=False) for case in cases) + "\n]\n", encoding="utf-8")
    print(f"{name}: {len(cases)} cases, {len(client.http)} http readings, {len(client.dns)} name server readings")


async def main(names):
    add = "--add" in names
    await asyncio.gather(*(record(name, add) for name in names if name != "--add"))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
