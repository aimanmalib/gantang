"""CVSS v3 base score of a CVE: every publisher's score side by side, each one recomputed from its own vector."""

import asyncio
import re

from teras import cvss, kerentanan
from teras.balasan import missing, reply
from teras.klien import SourceDown

VERSION = "1.0.2"
METHOD = (
    "cvss_score is the CVSS v3 base score that the NVD gives as its own (primary) score, v3.1 before v3.0; when the NVD has not scored the CVE, the score of the CVE "
    "Numbering Authority (CNA) that published it, then that of CISA's enrichment (ADP). Scores are read from the NVD API and from the CVE record, and every "
    "v3 score is recomputed from its vector string with the formulas of the FIRST specification; a published score that its vector does not give is named."
)
WHY_DISTINCT = "Shows each publisher's score and vector, recomputes every score from its vector, and says which one is reported when they differ."
NVD_ASKED = re.compile(r"\bNVD\b|\bNational Vulnerability Database\b", re.I)
OTHER_ASKED = re.compile(r"\bCVSS\s*(?:version\s*|v\s*)?(4(?:\.0)?|2(?:\.0)?)(?![\d.]*\d)", re.I)
EXAMPLE = "What is the CVSS v3 base score of CVE-2021-44228?"


def reading(score, vector, version, who, where):
    """One publisher's score. A published figure that is the vector's temporal score, not its base score, is reported as the base score of the vector."""
    computed, temporal, score = cvss.base_score(vector), cvss.temporal_score(vector), float(score)
    row = {
        "publisher": who,
        "where": where,
        "cvss_version": version,
        "base_score": score,
        "vector": vector,
        "computed_from_vector": computed,
        "vector_agrees": computed is not None and abs(computed - score) < 0.05,
    }
    if not row["vector_agrees"] and temporal is not None and abs(temporal - score) < 0.05:
        row |= {"base_score": computed, "published_temporal_score": score, "vector_agrees": True}
    return row


def from_nvd(metrics):
    """The v3 scores of an NVD entry, the NVD's own first."""
    rows = []
    for key, version in (("cvssMetricV31", "3.1"), ("cvssMetricV30", "3.0")):
        for row in sorted(metrics.get(key) or [], key=lambda row: row["source"] != "nvd@nist.gov"):
            own = row["source"] == "nvd@nist.gov"
            rows.append(reading(row["cvssData"]["baseScore"], row["cvssData"]["vectorString"], version, "NVD" if own else row["source"], "NVD"))
    return rows


def from_record(containers):
    """The v3 scores of the CVE record: the CNA's, then each ADP's."""
    rows = []
    for part, role in [(containers.get("cna", {}), "CNA"), *((adp, "ADP") for adp in containers.get("adp", []))]:
        who = part.get("providerMetadata", {}).get("shortName") or role
        for metric in part.get("metrics") or []:
            for key, version in (("cvssV3_1", "3.1"), ("cvssV3_0", "3.0")):
                if key in metric:
                    rows.append(reading(metric[key]["baseScore"], metric[key]["vectorString"], version, f"{who} ({role})", "CVE record"))
    return rows


def other_versions(metrics, containers):
    """CVSS v4.0 and v2.0 scores, shown beside the answer but never reported as the v3 score."""
    found = [
        (f"NVD ({row['source']})", "4.0" if key == "cvssMetricV40" else "2.0", row["cvssData"]["baseScore"])
        for key in ("cvssMetricV40", "cvssMetricV2")
        for row in metrics.get(key) or []
    ]
    for part in [containers.get("cna", {}), *containers.get("adp", [])]:
        for metric in part.get("metrics") or []:
            found += [
                (part.get("providerMetadata", {}).get("shortName", "CVE record"), key[5:].replace("_", "."), metric[key]["baseScore"])
                for key in ("cvssV4_0", "cvssV2_0")
                if key in metric
            ]
    return [{"publisher": who, "cvss_version": version, "base_score": float(score)} for who, version, score in found]


def asked_publisher(text, rows):
    """The row of the publisher the question asks for by name ("what does Red Hat give it?", "the CNA's score"); None for the usual choice."""
    for row in rows:
        name, _, role = row["publisher"].partition(" (")
        words = rf"{re.escape(name)}{'|CNA' if role.startswith('CNA') else ''}"
        if name != "NVD" and re.search(rf"\b(?:does|did|do|according to)\s+(?:the\s+)?(?:{words})\s+(?:give|assign|rate|score|publish|say)"
                                       rf"|\baccording to\s+(?:the\s+)?(?:{words})\s*(?:[?,.]|$)"
                                       rf"|\b(?:{words})(?:['’]s)?\s+(?:own\s+)?(?:CVSS\s+)?(?:base\s+)?(?:score|rating)\b", text, re.I):
            return row
    return None


def not_the_one(text, cve, best, others, down):
    """What has to be said before the v3 score, when the question asks for the NVD's own score or for CVSS v4 or v2 and that one is not what follows."""
    said, version = "", OTHER_ASKED.search(text)
    if version:
        number = f"{version[1][0]}.0"
        held = [row for row in others if row["cvss_version"] == number]
        said = (f"The CVSS v{number} base score of {cve} is {held[0]['base_score']:.1f}, from {held[0]['publisher']}. " if held else
                f"No CVSS v{number} base score of {cve} was found{' in what could be read' if down else ' in the NVD or the CVE record'}. ")
    elif NVD_ASKED.search(text) and best and best["publisher"] != "NVD":
        said = (f"The NVD's score of {cve} cannot be told now, because the NVD did not answer. Another publisher's: " if "the NVD" in down else
                f"The NVD gives no CVSS v3 score of its own for {cve}. Another publisher's: ")
    return said


def graded(text, score):
    """"Yes: " or "No: " for "is it critical?", empty for any other question."""
    held = re.match(r"\W*(?:is|was|does|did|has)\b(?![^?]{0,300}\bnot\b)[^?]{0,300}?\b(critical|high|medium|low)\b(?![\s-]*(?:priority|risk|enough))", text, re.I)
    return "" if not held or " or " in text else "Yes: " if held[1].lower() == cvss.severity(score) else "No, not " + held[1].lower() + ": "


async def nvd(client, cve, tries=2):
    """The NVD often fails once and answers right after, and its own score is the one that is reported, so it is asked a second time."""
    try:
        held = await client.fetch("nvd", params={"cveId": cve})
        rows = held.json().get("vulnerabilities") or []
        return held, (rows[0]["cve"] if rows else None)
    except SourceDown:
        return await nvd(client, cve, tries - 1) if tries > 1 else (None, None)


async def in_time(call, seconds):
    try:
        async with asyncio.timeout(seconds):
            return await call
    except TimeoutError:
        return None, None


async def record(client, cve):
    try:
        held = await client.fetch("cve-record", path=f"/{cve}", empty=404)
        return held, held.json().get("containers")
    except SourceDown:
        return None, None


def chosen(rows):
    """The NVD's own score, else the CNA's, else an ADP's; v3.1 before v3.0 within each."""
    for test in (lambda row: row["publisher"] == "NVD", lambda row: row["publisher"].endswith("(CNA)"), lambda row: True):
        picked = [row for row in rows if test(row)]
        if picked:
            return sorted(picked, key=lambda row: row["cvss_version"] != "3.1")[0]
    return None


def same_reading(nvd_rows, record_rows):
    """The NVD repeats the CNA's and CISA's scores under an e-mail address or a number; the record names them, so with the record read only the
    NVD's own scores are kept from the NVD."""
    return [row for row in nvd_rows if row["publisher"] == "NVD" or not record_rows] + record_rows


def from_vector(text):
    """The base score of a vector string given without a CVE id; None when there is none that can be read."""
    found = cvss.WRITTEN.search(text)
    vector = found and (found[1] or "CVSS:3.1/").upper() + found[2].upper()
    score = cvss.base_score(vector)
    if score is None:
        return None
    version = vector[5:8]
    return reply(f"The CVSS v{version} base score of the vector {vector} is {score:.1f} ({cvss.severity(score)}), computed with the formulas of the FIRST specification.",
                 verdict=cvss.severity(score), method=METHOD, confidence="computed" if found[1] else "partial", fields={"cvss_score": score}, cve_id=None,
                 cvss_version=version, vector=vector, limitations=["The vector is taken as given; no CVE was named, so no published score was compared.",
                                                                  *([] if found[1] else ["No version was written before the vector; it was read as v3.1."])])


async def answer(ask, client):
    named = kerentanan.named(ask.text())
    if not named and (scored := from_vector(ask.text())):
        return scored
    if not named:
        return missing(["the CVE id (such as CVE-2021-44228) or a CVSS v3 vector"], EXAMPLE, METHOD)
    cve = named[0]
    (nvd_held, entry), (record_held, containers) = await asyncio.gather(in_time(nvd(client, cve), ask.options["nvd_wait_s"]), record(client, cve))
    if not nvd_held and not record_held:
        raise SourceDown("neither the NVD nor the CVE Program answered")
    held = [item for item in (nvd_held, record_held) if item]
    down = [name for name, item in (("the NVD", nvd_held), ("the CVE record", record_held)) if not item]
    metrics, containers = (entry or {}).get("metrics", {}), containers or {}
    rows = same_reading(from_nvd(metrics), from_record(containers))
    others = other_versions(metrics, containers)
    limits = ["This product uses the NVD API but is not endorsed or certified by the NVD.", "A base score leaves out the environment and whether an exploit exists."]
    extra = f" Not read, because it did not answer: {' and '.join(down)}." if down else ""
    if len(named) > 1:
        extra += f" Only the first CVE named was looked up; not looked up: {', '.join(named[1:])}."
    evidence = [item.evidence() for item in held]
    if not entry and not containers:
        return reply(
            f"{cve} is not in the NVD or in the CVE list: it is not published, or the number is wrong. No score is given.{extra}",
            verdict="not_found",
            method=METHOD,
            confidence="partial" if down else "single",
            fields={"cvss_score": None},
            cve_id=cve,
            evidence=evidence,
            limitations=limits + ["A reserved CVE number has no public record until its details are published."],
        )
    best = (None if NVD_ASKED.search(ask.question) else asked_publisher(ask.question, rows)) or chosen(rows)
    first = not_the_one(ask.question, cve, best, others, down)
    foreign = first.startswith("The NVD")   # the figure asked for is the NVD's, and it is not here
    if not best:
        aside = "; ".join(f"CVSS v{row['cvss_version']} {row['base_score']:.1f} from {row['publisher']}" for row in others)
        return reply(
            f"{first}{cve} has no CVSS v3 base score yet{': only ' + aside if aside else ''}.{extra}",
            verdict="no_v3_score",
            method=METHOD,
            confidence="partial" if down else "single",
            fields={"cvss_score": None},
            cve_id=cve,
            other_versions=others,
            evidence=evidence,
            limitations=limits,
        )
    score = best["base_score"]
    who = "the NVD" if best["publisher"] == "NVD" else best["publisher"]
    lead = graded(ask.question, score) if not first else ""
    text = f"{lead}{'the' if lead else 'The'} CVSS v{best['cvss_version']} base score of {cve} is {score:.1f} ({cvss.severity(score)}), from {who}; vector {best['vector']}."
    differ = [row for row in rows if row is not best and abs(row["base_score"] - score) >= 0.05]
    agree = [row["publisher"] for row in rows if row is not best and row not in differ]
    if agree:
        text += f" The same score from {', '.join(dict.fromkeys(agree))}."
    if differ:
        text += " Different scores: " + "; ".join(f"{row['publisher']} gives {row['base_score']:.1f} (v{row['cvss_version']}, {row['vector']})" for row in differ) + "."
    temporal = [row for row in rows if "published_temporal_score" in row]
    if temporal:
        text += (
            " "
            + "; ".join(
                f"{row['publisher'][0].upper()}{row['publisher'][1:]} publishes {row['published_temporal_score']:.1f}, the temporal score of its vector; "
                f"its base score is {row['base_score']:.1f}"
                for row in temporal
            )
            + "."
        )
    broken = [row for row in rows if not row["vector_agrees"]]
    if broken:
        text += (
            " The vector does not give the published score for "
            + "; ".join(
                f"{row['publisher']} ({row['base_score']:.1f} published, {row['computed_from_vector'] if row['computed_from_vector'] is not None else 'unreadable'} computed)"
                for row in broken
            )
            + "."
        )
    if not broken:
        text += " Every v3 score above was recomputed from its vector and matches."
    rule = "partial" if down or broken else "differs" if differ else "agreed" if agree else "single"
    return reply(
        first + text + extra,
        verdict="nvd_score_not_read" if foreign and down else "no_nvd_score" if foreign else cvss.severity(score),
        method=METHOD,
        confidence="partial" if foreign else rule,
        fields={"cvss_score": None if foreign else score},
        cve_id=cve,
        cvss_version=best["cvss_version"],
        vector=best["vector"],
        scored_by=best["publisher"],
        scores=rows,
        other_versions=others,
        description=kerentanan.english((entry or {}).get("descriptions")) or kerentanan.english(containers.get("cna", {}).get("descriptions")),
        evidence=evidence,
        limitations=limits,
    )
