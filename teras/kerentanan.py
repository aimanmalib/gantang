"""What the public registers say about a CVE: CVSS score (NVD, else the CVE record), known exploitation (CISA KEV) and exploit probability (EPSS)."""

import asyncio
import re
from dataclasses import dataclass, field
from functools import lru_cache

import yaml

from teras.klien import SourceDown
from teras.tetapan import ROOT

CVE = re.compile(r"\bCVE[-\s–](\d{4})[-\s–](\d{4,})\b", re.I)
SETS = [("cvssMetricV31", "3.1"), ("cvssMetricV30", "3.0"), ("cvssMetricV40", "4.0"), ("cvssMetricV2", "2.0")]
RECORD = [("cvssV3_1", "3.1"), ("cvssV3_0", "3.0"), ("cvssV4_0", "4.0"), ("cvssV2_0", "2.0")]


@dataclass
class Finding:
    cve: str
    score: float | None = None
    version: str | None = None
    vector: str | None = None
    scorer: str | None = None
    about: str = ""
    known: bool | None = None  # None = neither register answered for it
    kev: dict | None = None
    kev_read: bool = False
    epss: float | None = None
    percentile: float | None = None
    epss_day: str | None = None
    said_exploited: bool = False  # by the question itself, not by a register
    down: list = field(default_factory=list)
    readings: list = field(default_factory=list)


@lru_cache
def known_names():
    return yaml.safe_load((ROOT / "config/nama-cve.yaml").read_text())


def named(text):
    """The CVE ids of a text. A widely known name ("Heartbleed") counts as its id when the text writes no id."""
    if not CVE.search(text):
        low = " ".join(text.lower().split())
        return list(dict.fromkeys(cve for name, cve in known_names().items() if re.search(rf"\b{re.escape(name)}\b", low)))
    return list(dict.fromkeys(f"CVE-{year}-{number}" for year, number in CVE.findall(text)))


def nvd_score(metrics):
    """(score, version, vector, scorer): version 3.1 first; within a version the NVD's own (primary) score first."""
    for key, version in SETS:
        rows = sorted(metrics.get(key) or [], key=lambda row: (row["type"] != "Primary", row["source"] != "nvd@nist.gov"))
        if rows:
            return float(rows[0]["cvssData"]["baseScore"]), version, rows[0]["cvssData"]["vectorString"], "NVD" if rows[0]["source"] == "nvd@nist.gov" else rows[0]["source"]
    return None


def record_score(containers):
    for part in [containers.get("cna", {}), *containers.get("adp", [])]:
        for key, version in RECORD:
            for metric in part.get("metrics") or []:
                if key in metric:
                    return float(metric[key]["baseScore"]), version, metric[key]["vectorString"], part.get("providerMetadata", {}).get("shortName", "the CVE record")
    return None


def english(rows):
    return " ".join(next((row["value"] for row in rows or [] if row["lang"].startswith("en")), "").split())


async def _score(client, found):
    """The NVD entry; the CVE record when the NVD does not answer or has not scored it."""
    scored = None
    try:
        reading = await client.fetch("nvd", params={"cveId": found.cve})
        rows = reading.json().get("vulnerabilities") or []
        found.readings.append(reading)
        found.known = bool(rows)
        if rows:
            scored, found.about = nvd_score(rows[0]["cve"].get("metrics", {})), english(rows[0]["cve"].get("descriptions"))
    except SourceDown:
        found.down.append("NVD")
    if not scored:
        try:
            reading = await client.fetch("cve-record", path=f"/{found.cve}", empty=404)
            containers = reading.json().get("containers")
            found.readings.append(reading)
            found.known = bool(containers) or bool(found.known)
            if containers:
                scored = record_score(containers)
                found.about = found.about or english(containers.get("cna", {}).get("descriptions"))
        except SourceDown:
            found.down.append("CVE record")
    if scored:
        found.score, found.version, found.vector, found.scorer = scored


@lru_cache(maxsize=2)
def _catalogue(reading):
    return {row["cveID"]: row for row in reading.json()["vulnerabilities"]}


async def _exploited(client, all_found):
    try:
        reading = await client.fetch("cisa-kev")
        catalogue = _catalogue(reading)
    except (SourceDown, KeyError):
        for found in all_found:
            found.down.append("CISA KEV")
        return
    for found in all_found:
        found.kev, found.kev_read = catalogue.get(found.cve), True
        found.readings.append(reading)


async def _probability(client, all_found):
    try:
        reading = await client.fetch("epss", params={"cve": ",".join(found.cve for found in all_found)})
        rows = {row["cve"]: row for row in reading.json()["data"]}
    except (SourceDown, KeyError):
        for found in all_found:
            found.down.append("EPSS")
        return
    for found in all_found:
        found.readings.append(reading)
        if row := rows.get(found.cve):
            found.epss, found.percentile, found.epss_day = float(row["epss"]), float(row["percentile"]), row["date"]


async def look_up(client, cves):
    all_found = [Finding(cve) for cve in cves]
    await asyncio.gather(*(_score(client, found) for found in all_found), _exploited(client, all_found), _probability(client, all_found))
    return all_found
