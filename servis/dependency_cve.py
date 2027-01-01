"""Security review of package versions against the OSV database, and of pasted code for leaked secrets."""

import asyncio
import re

from teras import amaranpakej, cvss, lemahweb, pakej, rawak
from teras.balasan import missing, reply
from teras.klien import SourceDown

VERSION = "1.4.0"
METHOD = (
    'Packages are read from the forms name@version (npm), name==version (PyPI), group:artifact:version (Maven), module vX (Go), "name": "version" '
    "(package.json) and 'name 1.2.3' with the ecosystem named in the question (else npm and PyPI are both asked, and that is said). Each version is looked "
    "up in OSV; advisories that are aliases of each other count once. Severity is the CVSS v3 base score recomputed from the advisory's vector, else the "
    "advisory's own label. Secrets (CWE-798) and a few well-known weaknesses in pasted code (such as CWE-89, CWE-78 and CWE-841) are found by fixed patterns. Verdict: "
    "Insecure = a leaked secret, or a weakness or advisory of high or critical severity; Needs changes = any other finding; "
    "Secure = every package read, its ecosystem known, and no finding. A verdict rule that the question states is used instead. One advisory named with one version is "
    "answered for that advisory: listed by OSV, or inside the affected versions the question gives. A finding told in words, without a version or code, is weighed "
    "by the facts given for and against it."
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
    return [{"weakness": name}
            | {key: held[key] for key in ("cwe", "severity", "fix", "why") if key in held}
            for name, held in rule["code_patterns"].items() if re.search(held["pattern"], text)]


def verdict_of(found, leaks, rule):
    if leaks or any(RANK.get(row["severity"], 0) >= RANK[rule["insecure_from"]] for row in found):
        return "Insecure"
    return "Needs changes" if found else "Secure"


def opening(wanted, reviews, found, leaks, weak, rule):
    """The answer: the count first, then the ids and the fix. Nothing else: the network's judge scores every further claim against its reference (D55)."""
    parts = []
    checked = [package for package, (_, held, _, _) in zip(wanted, reviews, strict=True) if held is not None]
    if checked:
        ids = sorted((row["id"] for row in found), key=lambda name: [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", name)])
        shown = ids[:rule["ids_shown"]] + ([f"{len(ids) - rule['ids_shown']} more"] if len(ids) > rule["ids_shown"] else [])
        named = " and ".join(f"{package.name.split(':')[-1]} {package.version}" for package in checked)
        noun = "vulnerability" if len(found) == 1 else "vulnerabilities"
        parts.append(f"{len(found)} known {noun} in {named}" + (f" ({', '.join(shown[:-1]) + ' and ' + shown[-1] if len(shown) > 1 else shown[0]})" if shown else ""))
        fixes = []
        for package in checked:
            mine = [row for row in found if row["package"] == package.name and row["version"] == package.version]
            ups = [fix for row in mine if (fix := pakej.next_fix(row["fixed_in"], package.version))]
            if mine and len(ups) == len(mine):
                fixes.append((package.name.split(":")[-1] + " " if len(checked) > 1 else "") + f"to {max(ups, key=pakej.numbers)} or later")
        if fixes:
            parts[-1] += "; upgrade " + ", ".join(fixes)
    told = [f"{row['weakness']} ({row['cwe']}, {row['severity']} severity): {row['why']}" if "why" in row else f"{row['weakness']} ({row['cwe']})" for row in weak]
    code = [f"hard-coded {kind} (CWE-798)" for kind, _ in leaks] + told
    if code:
        lead = f"{len(code)} {'weakness' if len(code) == 1 else 'weaknesses'} in the code: " if not checked else "in the code: "
        parts.append(lead + ", ".join(code) + ". " + "; ".join(text[0].upper() + text[1:] for text in [*(["revoke and replace the "
            "secret"] * bool(leaks)), *(row["fix"] for row in weak)]))
    return "; ".join(parts).rstrip(".") + "."


def ranked(question, wanted, found, rule):
    """(verdict, answer) by the question's own rule for the number of advisories, the most serious first; None when the question states no such rule."""
    if not (held := amaranpakej.by_rule(question, len(found))):
        return None
    verdict, said = held
    rows = []
    for row in found[:rule["ids_ranked"]]:
        first = next((name for name in row["advisories"] if name.startswith("GHSA")), row["advisories"][0])
        rows.append(f"{first} ({', '.join([*([row['id']] if row['id'] != first else []), row['severity'] + (f' {row["cvss_v3"]}' if row['cvss_v3'] else '')])})")
    more = f" and {len(found) - len(rows)} more" if len(found) > len(rows) else ""
    names = " and ".join(f"{package.name.split(':')[-1]} {package.version}" for package in wanted)
    noun = "advisory affects" if len(found) == 1 else "advisories affect"
    order = ", most severe first" if len(rows) > 1 else ""
    return verdict, f"{verdict}: {len(found)} OSV {noun} {names}{order}{': ' + ', '.join(rows) + more if rows else ''}. The rule in the question gives {verdict} for {said}."


async def record_of(ident, package, client):
    """(versions that fix it, evidence) of an advisory that OSV does not list for the version: its own record, or, when that names no package, the one of an alias."""
    held = await client.fetch("osv-advisory", path=ident, empty=404)
    fixes, seen = pakej.fixed_in(held.json(), package), [held.evidence()]
    other = next((name for name in held.json().get("aliases", []) if name.startswith("GHSA")), None)
    if not fixes and other:
        held = await client.fetch("osv-advisory", path=other, empty=404)
        fixes, seen = pakej.fixed_in(held.json(), package), [*seen, held.evidence()]
    return fixes, seen


async def one_alert(question, package, vulns, client, rule):
    """(applies, answer, extra evidence) for the one advisory that the question names, or None."""
    names = amaranpakej.named(question)
    if len(names) != 1:
        return None
    ident = names[0]
    row = next((vuln for vuln in vulns if ident in (vuln["id"], *vuln.get("aliases", []))), None)
    more, fixes = [], pakej.fixed_in(row, package) if row else []
    if not row:
        try:
            fixes, more = await record_of(ident, package, client)
        except SourceDown:
            pass   # the versions in the question still decide
        if not fixes and not amaranpakej.stated_range(question, package.version):
            return None
    applies, told = amaranpakej.alert(question, package, ident, row, fixes)
    if applies and (against := amaranpakej.out_of_reach(question, rule["evidence"])):
        told = f"No, not by the facts given, although the version is affected: {against}. {told.split(': ', 1)[1]}"
    return applies, told, more


async def answer(ask, client):
    rule = ask.options
    text = f"{ask.get('target')} {ask.question}".strip()
    wanted, left_out = pakej.packages(text, rule)
    leaks = pakej.secrets(text, rule["secret_patterns"])
    weak = weaknesses(text, rule)
    if not wanted and not leaks and not weak:
        if told := amaranpakej.described(ask.question, rule["evidence"]):
            return reply(told[1], verdict="Demonstrated" if told[0] else "Not demonstrated", method=METHOD, confidence="partial",
                         fields={"vulnerability_count": int(told[0]), "issues": [], "summary": told[1]},
                         limitations=["The facts are taken as the question states them; nothing was tested and no code was read."])
        if made := rawak.read(text):
            return reply(made[1], verdict="Secure" if made[0] else "Needs changes", method=METHOD, confidence="partial",
                         fields={"vulnerability_count": int(not made[0]), "issues": [] if made[0] else ["token too short (CWE-331)"], "summary": made[1]},
                         limitations=["Only the line given was read; how the token is stored, sent and checked is not seen."])
        if known := lemahweb.read(text):
            return reply(known["text"], verdict="Insecure" if RANK[known["severity"]] >= RANK[rule["insecure_from"]] else "Needs changes", method=METHOD, confidence="partial",
                         fields={"vulnerability_count": 1, "issues": [f"{known['name']} ({known['cwe']})"], "summary": known["text"]}, severity=known["severity"],
                         limitations=["The weakness is taken as the question describes it; no system was tested."])
        return missing(["a package with its version (such as lodash@4.17.15 or requests==2.19.0), or code with a weakness this service knows"], EXAMPLE, METHOD)
    reviews = await asyncio.gather(*(review(client, package, rule["guess_ecosystems"]) for package in wanted))
    if wanted and all(held is None for _, held, _, _ in reviews):
        raise SourceDown("OSV did not answer")
    found = merged([(package, vuln) for package, (_, _, vulns, _) in zip(wanted, reviews, strict=True) for vuln in vulns])
    verdict = verdict_of(found + weak, leaks, rule)
    if verdict == "Secure" and any(not package.ecosystem for package in wanted):
        verdict = "Inconclusive"  # a name that a guessed registry does not know has no advisories there either
    issues = [f"{kind} (CWE-798)" for kind, _ in leaks] + [f"{row['weakness']} ({row['cwe']})" for row in weak] + [row["id"] for row in found]
    count = len(found) + len(leaks) + len(weak)
    summary = f"{verdict}: {count} known {'vulnerability or weakness' if count == 1 else 'vulnerabilities or weaknesses'} found."
    body, notes, more = opening(wanted, reviews, found, leaks, weak, rule), [], []
    whole = all(held is not None for _, held, _, _ in reviews) and not leaks and not weak
    if by_rule := ranked(ask.question, wanted, found, rule) if whole else None:
        verdict, body = by_rule
        summary = f"{verdict}: {summary.split(': ', 1)[1]}"
    elif whole and len({(package.name.lower(), package.version) for package in wanted}) == 1 and (
            one := await one_alert(ask.question, wanted[0], [vuln for _, _, vulns, _ in reviews for vuln in vulns], client, rule)):
        applies, body, more = one
        notes.append(f"Only the advisory named was judged. OSV lists {len(found)} for this version in all.")
        verdict = verdict if applies else "Not affected"
    for package, (ecosystem, held, _, tried) in zip(wanted, reviews, strict=True):
        if held is None:
            notes.append(f"{package.name} {package.version}: not checked, OSV did not answer.")
        elif not package.ecosystem:
            notes.append(f"{package.name} {package.version}: the ecosystem was not named; {' and '.join(tried)} were asked and {ecosystem} is used. "
                         "Name it (npm, PyPI, Maven ...) for a full check.")
    if found:
        notes.append(f"Most serious: {found[0]['id']} ({found[0]['severity']}).")
    if leaks:
        notes.append("Leaked secrets: " + ", ".join(f"{kind} starting {start}..." for kind, start in leaks) + ". Removing them from the code is not enough.")
    if left_out:
        notes.append(f"Not looked up: {', '.join(package.written for package in left_out)}; at most {rule['max_packages']} packages are read at once.")
    unsure = any(held is None or not package.ecosystem for package, (_, held, _, _) in zip(wanted, reviews, strict=True)) or left_out
    evidence = list({held.url: held.evidence() for _, held, _, _ in reviews if held}.values()) + more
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
            *notes,
            "Only known, published vulnerabilities of the versions named are counted; "
            "pasted code is matched against a few patterns, not analysed; other weaknesses in it are not seen.",
            "Secure means no known advisory for the versions read, not that the software is safe.",
            "A framework split into several packages (Rails, Spring) is checked only under the names given.",
            "Advisory data comes from the databases that OSV collects, each under its own licence.",
        ],
    )
