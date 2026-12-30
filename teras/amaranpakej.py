"""What a security question asks beyond a list of vulnerabilities: whether one named advisory applies to a version, a verdict by the question's own rule for the
number of advisories, and whether a finding that is described in words was demonstrated."""
import re

from teras import petunjuk
from teras.pakej import numbers

ID = re.compile(r"\b(?:GHSA(?:-[23456789cfghjmpqrvwx]{4}){3}|CVE-\d{4}-\d{4,7}|PYSEC-\d{4}-\d+|RUSTSEC-\d{4}-\d{4}|GO-\d{4}-\d{4})\b", re.I)
VERSION = r"v?(\d+(?:\.\d+)*[\w.-]*)"
RANGES = [   # the affected versions as the question gives them: (pattern, whether the version named is itself affected)
    (re.compile(rf"\b(?:affect\w*|vulnerable)\b[^.;?]{{0,30}}?(?:before|below|prior\s+to|earlier\s+than|<(?!=))\s*{VERSION}", re.I), False),
    (re.compile(rf"\b(?:affect\w*|vulnerable)\b[^.;?]{{0,30}}?(?:up\s+to(?:\s+and\s+including)?|through|<=)\s*{VERSION}", re.I), True),
    (re.compile(rf"\b(?:fixed|patched)\s+(?:in|by|since|from)\s+(?:version\s+)?{VERSION}", re.I), False),
]
N = r"(?:no|none|zero|one|two|three|four|five|six|ten|\d{1,3})"
RULE = re.compile(
    rf"(?P<said>(?:(?:more|over)\s+(?:than\s+)?(?P<above>{N})|at\s+least\s+(?P<least>{N})|(?P<from>{N})\s*(?:\+|or\s+more|or\s+above|and\s+(?:more|above))"
    rf"|(?:(?:up\s+to|at\s+most)\s+)(?P<most>{N})"
    rf"|(?P<low>{N})\s*(?:to|-|–)\s*(?P<high>{N})|(?P<only>{N})))\s*(?:(?:known\s+|OSV\s+)?(?:advisor(?:y|ies)|vulnerabilit(?:y|ies)|findings?|CVEs?))?\s*(?:=|:|->"
    rf"|→|means|is)\s*"
    r"[\"'“]?(?P<verdict>[A-Za-z]+(?:\s[a-z]+){0,2})", re.I)
WORDS = {"no": 0, "none": 0, "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "ten": 10}
SHOWN = re.compile(r"\b(?:demonstrat\w+|exploit(?:ed|able)|prove[nd]?|show[ns]?|confirm\w*|reproduc\w+|valid|reachable|establish\w*|justified|supported"
                   r"|true\s+positive|false\s+positive)\b", re.I)
FINDING = re.compile(r"\b(?:report|finding|scan\w*|flag\w*|claim\w*|alert|bypass|injection|traversal|vulnerab\w+|exploit\w*|attack|smuggling|disclosure|escalation"
                     r"|overflow)\b", re.I)
FALSE_ONE = re.compile(r"\bfalse\s+(?:positive|alarm)\b|\bnot\s+(?:affected|vulnerable|exploitable|valid)\b|\bsafe\b", re.I)


def count(word):
    return WORDS[word.lower()] if word.lower() in WORDS else int(word)


def bounds(m):
    """(least, most or None) of one step of a rule."""
    if m["above"]:
        return count(m["above"]) + 1, None
    if low := m["least"] or m["from"]:
        return count(low), None
    if m["most"]:
        return 0, count(m["most"])
    return count(m["low"] or m["only"]), count(m["high"] or m["only"])


def by_rule(question, found):
    """(verdict, the rule as written) for `found` advisories by a rule such as "0 = Secure; 1 to 4 = Needs changes", or None.
    The rule must have two steps or more, and one that fits."""
    steps = []
    for m in RULE.finditer(question):
        low, high = bounds(m)
        steps.append((low, high, m["verdict"].strip(), " ".join(m["said"].split())))
    fits = [(verdict, said) for low, high, verdict, said in steps if low <= found and (high is None or found <= high)]
    return fits[0] if len(steps) > 1 and len({verdict for verdict, _ in fits}) == 1 else None


def named(question):
    return list(dict.fromkeys(m[0].upper() if not m[0].upper().startswith("GHSA") else "GHSA" + m[0][4:].lower() for m in ID.finditer(question)))


def stated_range(question, version):
    """(affected or not, words of the range, the fixing version or None) from the versions that the question gives, or None."""
    for form, inside in RANGES:
        if m := form.search(question):
            edge = m[1].rstrip(".-")
            hit = numbers(version) < numbers(edge) or inside and numbers(version) == numbers(edge)
            return hit, f"{'up to' if inside else 'before'} {edge}", None if inside else edge
    return None


def lead(question, applies):
    """The opening words, facing the way the question is put."""
    if FALSE_ONE.search(question):
        return "No, it is not a false positive" if applies else "Yes, it is a false positive"
    if re.search(r"\b(?:alert|valid|finding|flag\w*)\b", question, re.I):
        return "Yes, the alert is valid" if applies else "No, the alert is not valid"
    return "Yes" if applies else "No"


def alert(question, package, ident, row, fixes):
    """(applies, answer) for one advisory and one version. `row` = the advisory as OSV lists it for this version, or None; `fixes` = versions that fix it."""
    version, given = package.version, stated_range(question, package.version)
    name, inside = f"{package.name.split(':')[-1]} {version}", bool(given and given[0])
    if row or inside:
        fix = given[2] if given and given[2] else next((f for f in fixes if numbers(f) > numbers(version)), None)
        why = f"{version} is {given[1]}" if inside and given[2] else f"the affected versions are those {given[1]}" if inside else "OSV lists it for this version"
        only = "" if row else ", by the versions in the question; OSV does not list it for this version"
        return True, f"{lead(question, True)}: {name} is affected by {ident}, because {why}{only}." + (f" Upgrade to {fix} or later." if fix else "")
    fix = given[2] if given else fixes[-1] if fixes else None
    if fix and numbers(version) >= numbers(fix):
        why = f"it already has the fix, which came with {fix}"
        if lead(question, False) == "No, the alert is not valid":
            return False, f"No, the alert is not valid. {name} already has the fix for {ident}, which came with {fix}."
    else:
        why = f"{version} is not among the versions {given[1]}" if given else "OSV does not list it for this version"
    return False, f"{lead(question, False)}: {name} is not affected by {ident}, because {why}."


REACHED = re.compile(r"\b(?:reachable|exploitable|exposed|exploited|applicable)\b", re.I)


def out_of_reach(question, rule):
    """The facts, quoted, that speak against an affected package being reachable, when the question asks for that; else ""."""
    if not REACHED.search(" ".join(re.findall(r"[^.?!]*\?", question))):
        return ""
    signs = petunjuk.read(question, rule, words_max=30)
    return "; ".join(f"«{s.text}»" for s in signs[:4]) if signs and all(s.good for s in signs) else ""


def described(question, rule):
    """(shown, answer) for a finding told in words, with no package version and no code: do the facts show that it works? None when the question asks something else."""
    asked = [part for part in re.findall(r"[^.?!]*\?", question)]
    if not asked or not SHOWN.search(asked[-1]) or not FINDING.search(question):
        return None
    signs = petunjuk.read(question, rule, words_max=30)
    proofs, guards = [s.text for s in signs if not s.good], [s.text for s in signs if s.good]
    quoted = lambda said: "; ".join(f"«{text}»" for text in said[:4])  # noqa: E731
    if proofs and not guards:
        return True, f"Yes, the finding was demonstrated: {quoted(proofs)}."
    if not guards and not proofs:
        return None
    but = f" There is also a sign for it: {quoted(proofs)}." if proofs else " No request or test that got through is described."
    return False, (f"No, the finding was not demonstrated: the facts given speak against it, {quoted(guards)}.{but} A report can list it as checked and not reproduced, "
                   "not as a confirmed vulnerability.")
