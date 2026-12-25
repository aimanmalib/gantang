"""CVSS v3.0 and v3.1 base score from the vector string, by the formulas of the FIRST specification (sections 7.1 and 7.4, appendix A of v3.1)."""

import math
import re

WEIGHTS = {
    "AV": {"N": 0.85, "A": 0.62, "L": 0.55, "P": 0.2},
    "AC": {"L": 0.77, "H": 0.44},
    "UI": {"N": 0.85, "R": 0.62},
    "C": {"H": 0.56, "L": 0.22, "N": 0.0},
}
PRIVILEGES = {"U": {"N": 0.85, "L": 0.62, "H": 0.27}, "C": {"N": 0.85, "L": 0.68, "H": 0.5}}
VECTOR = re.compile(r"^CVSS:(3\.[01])/(.+)$")
WRITTEN = re.compile(r"(CVSS:3\.[01]/)?(AV:[NALP](?:/[A-Z]{1,3}:[A-Z])+)", re.I)  # inside a sentence
NEEDED = ("AV", "AC", "PR", "UI", "S", "C", "I", "A")


def roundup(value, version):
    """v3.1 rounds up on whole hundred-thousandths, so that 4.000001 stays 4.0; v3.0 rounds up directly."""
    if version == "3.0":
        return math.ceil(value * 10) / 10
    whole = round(value * 100000)
    return whole / 100000.0 if whole % 10000 == 0 else (math.floor(whole / 10000) + 1) / 10.0


def parts(vector):
    """{'AV': 'N', ...} and the version, or None for a string that is not a complete v3 vector."""
    found = VECTOR.match(vector or "")
    if not found:
        return None
    metrics = dict(item.split(":", 1) for item in found[2].split("/") if ":" in item)
    if any(key not in metrics for key in NEEDED) or metrics["S"] not in PRIVILEGES:
        return None
    return found[1], metrics


def base_score(vector):
    """The base score the vector gives, or None when the vector cannot be read."""
    read = parts(vector)
    if not read:
        return None
    version, m = read
    try:
        worst = 1 - (1 - WEIGHTS["C"][m["C"]]) * (1 - WEIGHTS["C"][m["I"]]) * (1 - WEIGHTS["C"][m["A"]])
        reach = 8.22 * WEIGHTS["AV"][m["AV"]] * WEIGHTS["AC"][m["AC"]] * PRIVILEGES[m["S"]][m["PR"]] * WEIGHTS["UI"][m["UI"]]
    except KeyError:
        return None
    harm = 6.42 * worst if m["S"] == "U" else 7.52 * (worst - 0.029) - 3.25 * (worst - 0.02) ** 15
    if harm <= 0:
        return 0.0
    total = harm + reach if m["S"] == "U" else 1.08 * (harm + reach)
    return roundup(min(total, 10), version)


TEMPORAL = {"E": {"X": 1, "H": 1, "F": 0.97, "P": 0.94, "U": 0.91}, "RL": {"X": 1, "U": 1, "W": 0.97, "T": 0.96, "O": 0.95}, "RC": {"X": 1, "C": 1, "R": 0.96, "U": 0.92}}


def temporal_score(vector):
    """The temporal score, for a vector that carries exploit maturity, remediation level or report confidence; else None. Some publishers put this figure
    in the base score field."""
    read = parts(vector)
    base = base_score(vector)
    if not read or base is None or not any(key in read[1] for key in TEMPORAL):
        return None
    try:
        factor = math.prod(TEMPORAL[key][read[1].get(key, "X")] for key in TEMPORAL)
    except KeyError:
        return None
    return roundup(base * factor, read[0])


def severity(score):
    return "none" if score == 0 else "low" if score < 4 else "medium" if score < 7 else "high" if score < 9 else "critical"
