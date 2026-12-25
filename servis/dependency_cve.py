"""Security review of package versions against the OSV database, and of pasted code for leaked secrets."""

import asyncio
import re

from teras import cvss, pakej
from teras.balasan import missing, reply
from teras.klien import SourceDown

VERSION = "1.1.0"
METHOD = (
    'Packages are read from the forms name@version (npm), name==version (PyPI), group:artifact:version (Maven), module vX (Go), "name": "version" '
    "(package.json) and 'name 1.2.3' with the ecosystem named in the question (else npm and PyPI are both asked, and that is said). Each version is looked "
    "up in OSV; advisories that are aliases of each other count once. Severity is the CVSS v3 base score recomputed from the advisory's vector, else the "
    "advisory's own label. Secrets (CWE-798) and a few well-known weaknesses in pasted code (such as CWE-89, CWE-78 and CWE-841) are found by fixed patterns. Verdict: "
    "Insecure = a leaked secret, or a weakness or advisory of high or critical severity; Needs changes = any other finding; "
    "Secure = every package read, its ecosystem known, and no finding."
)
WHY_DISTINCT = "Counts advisories once across their aliases, recomputes each CVSS score from its vector, names the version that fixes each one, and never repeats a secret."
EXAMPLE = "Review lodash@4.17.15 and requests==2.19.0"
RANK = {"critical": 4, "high": 3, "medium": 2, "moderate": 2, "low": 1, "none": 0}


def severity(vuln):
    """(label, score or None): the highest v3 score its vectors give, else the database's own word."""
    scores = [cvss.base_score(item["score"]) for item in vuln.get("severity", []) if item.get("type") == "CVSS_V3"]
    scores = [score for score in scores if score is not None]
    if scores:
        return cvss.severity(max(scores)), max(scores)
    word = str(vuln.get("database_specific", {}).get("severity", "")).lower()
    return ("medium" if word == "moderate" else word if word in RANK else "unknown"), None


def name_of(vuln):
    """The CVE id when the advisory has one, else its own id."""
    return next((alias for alias in [vuln["id"], *vuln.get("aliases", [])] if alias.startswith("CVE-")), vuln["id"])


async def look_up(client, package, ecosystem):
    payload = {"version": package.version, "package": {"name": package.name, "ecosystem": ecosystem}}
    held = await client.fetch("osv", payload=payload, errors_ok=True)
    return held, [vuln for vuln in held.json().get("vulns", []) if not vuln.get("withdrawn")]


async def review(client, package, guesses):
    """(ecosystem used, reading or None, advisories, ecosystems tried): with no ecosystem named, the first guess that knows an advisory, else the first."""
    tried = [package.ecosystem] if package.ecosystem else guesses
    results = await asyncio.gather(*(look_up(client, package, ecosystem) for ecosystem in tried), return_exceptions=True)
    usable = [(ecosystem, *result) for ecosystem, result in zip(tried, results, strict=True) if not isinstance(result, BaseException)]
    if not usable:
        return tried[0], None, [], tried
    return next((row for row in usable if row[2]), usable[0]) + (tried,)


def merged(rows):
    """One entry per vulnerability: advisories that share an id or alias are joined."""
    groups = []
    for package, vuln in rows:
        ids = {vuln["id"], *vuln.get("aliases", [])}
        group = next((group for group in groups if group["ids"] & ids), None)
        if group:
            group["ids"] |= ids
            group["advisories"].append((package, vuln))
        else:
            groups.append({"ids": ids, "advisories": [(package, vuln)]})
    out = []
    for group in groups:
        rated = [severity(vuln) for _, vuln in group["advisories"]]
        label, score = max(rated, key=lambda pair: (RANK.get(pair[0], 0), pair[1] or 0))
        package, vuln = group["advisories"][0]
        out.append(
            {
                "id": name_of(vuln),
                "advisories": sorted({vuln["id"] for _, vuln in group["advisories"]}),
                "package": package.name,
                "version": package.version,
                "severity": label,
                "cvss_v3": score,
                "fixed_in": pakej.fixed_in(vuln, package),
                "summary": (vuln.get("summary") or vuln.get("details", ""))[:160],
            }
        )
    return sorted(out, key=lambda row: (-RANK.get(row["severity"], 0), -(row["cvss_v3"] or 0), row["id"]))


def weaknesses(text, rule):
    """[{"weakness", "cwe", "severity", "fix"}] for each code pattern of the configuration that the text shows."""
    return [{"weakness": name, **{key: held[key] for key in ("cwe", "severity", "fix")}} for name, held in rule["code_patterns"].items() if re.search(held["pattern"], text)]


def verdict_of(found, leaks, rule):
    if leaks or any(RANK.get(row["severity"], 0) >= RANK[rule["insecure_from"]] for row in found):
        return "Insecure"
    return "Needs changes" if found else "Secure"


async def answer(ask, client):
    rule = ask.options
    text = f"{ask.get('target')} {ask.question}".strip()
    wanted, left_out = pakej.packages(text, rule)
    leaks = pakej.secrets(text, rule["secret_patterns"])
    weak = weaknesses(text, rule)
    if not wanted and not leaks and not weak:
        return missing(["a package with its version (such as lodash@4.17.15 or requests==2.19.0), or code with a weakness this service knows"], EXAMPLE, METHOD)
    reviews = await asyncio.gather(*(review(client, package, rule["guess_ecosystems"]) for package in wanted))
    if wanted and all(held is None for _, held, _, _ in reviews):
        raise SourceDown("OSV did not answer")
    found = merged([(package, vuln) for package, (_, _, vulns, _) in zip(wanted, reviews, strict=True) for vuln in vulns])
    verdict = verdict_of(found + weak, leaks, rule)
    if verdict == "Secure" and any(not package.ecosystem for package in wanted):
        verdict = "Inconclusive"  # a name that a guessed registry does not know has no advisories there either
    issues = [f"{kind} (CWE-798)" for kind, _ in leaks] + [f"{row['weakness']} ({row['cwe']})" for row in weak] + [row["id"] for row in found]
    lines = []
    for package, (ecosystem, held, _, tried) in zip(wanted, reviews, strict=True):
        where = f"{package.name} {package.version} ({ecosystem}{', ecosystem guessed: ' + ' and '.join(tried) + ' asked' if not package.ecosystem else ''})"
        if held is None:
            lines.append(f"{where}: not checked, OSV did not answer")
            continue
        mine = [row for row in found if row["package"] == package.name and row["version"] == package.version]
        fixes = [fix for row in mine if (fix := pakej.next_fix(row["fixed_in"], package.version))]
        upgrade = f"; upgrade to {max(fixes, key=pakej.numbers)} or later" if fixes and len(fixes) == len(mine) else ""
        lines.append(f"{where}: {len(mine)} known {'vulnerability' if len(mine) == 1 else 'vulnerabilities'}{upgrade}" if mine else f"{where}: none known")
    count = len(found) + len(leaks) + len(weak)
    first = f"{verdict}: {count} known {'vulnerability or weakness' if count == 1 else 'vulnerabilities or weaknesses'} found"
    summary = f"{first}{', most serious ' + found[0]['id'] + ' (' + found[0]['severity'] + ')' if found else ''}."
    body = f"{summary} {'; '.join(lines)}." if lines else summary
    if leaks:
        body += (
            " Leaked secrets: " + ", ".join(f"{kind} starting {start}..." for kind, start in leaks) + ". Revoke and replace them; removing them from the code is not enough."
        )
    if weak:
        body += " In the code: " + "; ".join(f"{row['weakness']} ({row['cwe']}, {row['severity']}), {row['fix']}" for row in weak) + "."
    if verdict == "Inconclusive":
        body += " The ecosystem was not named, so this is no proof that the package is safe; name it (npm, PyPI, Maven ...) for a full check."
    if left_out:
        body += f" Not looked up: {', '.join(package.written for package in left_out)}; at most {rule['max_packages']} packages are read at once."
    unsure = any(held is None or not package.ecosystem for package, (_, held, _, _) in zip(wanted, reviews, strict=True)) or left_out
    evidence = list({held.url: held.evidence() for _, held, _, _ in reviews if held}.values())
    return reply(
        body,
        verdict=verdict,
        method=METHOD,
        confidence="partial" if unsure or weak else "single" if wanted else "computed",
        fields={"vulnerability_count": count, "issues": issues, "summary": summary},
        packages=[
            {
                "name": package.name,
                "version": package.version,
                "ecosystem": ecosystem,
                "vulnerabilities": len([row for row in found if row["package"] == package.name and row["version"] == package.version]),
            }
            for package, (ecosystem, _, _, _) in zip(wanted, reviews, strict=True)
        ],
        vulnerabilities=found,
        weaknesses=weak,
        secrets=[{"kind": kind, "starts_with": start} for kind, start in leaks],
        evidence=evidence,
        limitations=[
            "Only known, published vulnerabilities of the versions named are counted; "
            "pasted code is matched against a few patterns, not analysed; other weaknesses in it are not seen.",
            "Secure means no known advisory for the versions read, not that the software is safe.",
            "A framework split into several packages (Rails, Spring) is checked only under the names given.",
            "Advisory data comes from the databases that OSV collects, each under its own licence.",
        ],
    )
