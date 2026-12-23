"""The one reply shape. Every service returns a dict built here."""
import datetime as dt
import math
from decimal import Decimal

from teras.tetapan import limits

REQUIRED = ("answer", "method", "evidence", "confidence", "limits", "version")


def plain(value):
    """Decimals and dates to JSON types, without binary noise."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dt.date | dt.datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: plain(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [plain(item) for item in value]
    return value


def reply(answer, *, method, confidence, fields=None, verdict=None, value=None, unit=None, evidence=(), limitations=(), **details):
    """`confidence` is a rule name from config/had.yaml, not a number. `fields` are the names of the intent specification."""
    out = {"answer": answer}
    if verdict is not None:
        out["verdict"] = verdict
    if value is not None:
        out["value"] = value
        out["unit"] = unit
    out |= fields or {}
    out |= details
    out |= {"method": method, "evidence": list(evidence), "confidence": limits()["confidence"][confidence], "confidence_rule": confidence,
            "limits": list(limitations)}
    return plain(out)


def missing(names, example, method):
    """Input that is not enough is still an answer: it names what is missing."""
    listed = " and ".join(names)
    return reply(f"Not enough input: {listed} {'is' if len(names) == 1 else 'are'} missing. Example: {example}", verdict="insufficient_input",
                 method=method, confidence="none", missing=list(names), limitations=["Nothing was computed because the input is incomplete."])


def refused(reason, method):
    return reply(f"Refused: {reason}. This service reads public internet names and addresses only.", verdict="refused", method=method,
                 confidence="none", limitations=["No connection was made to the address in the question."])


def unavailable(reason, method):
    return reply(f"No answer right now: {reason}. No figure is given because none could be read.", verdict="source_unavailable", method=method,
                 confidence="none", limitations=["The source could not be read. Ask again later."])


def problems(body):
    """Contract check used by the tests and by the gate before registration."""
    found = [f"{key} missing" for key in REQUIRED if key not in body]
    if found:
        return found
    if not isinstance(body["answer"], str) or not body["answer"].strip():
        found.append("answer is empty")
    if "verdict" not in body and not ("value" in body and body.get("unit")):
        found.append("neither verdict nor value + unit")
    if not isinstance(body["confidence"], int | float) or not math.isfinite(body["confidence"]) or not 0 <= body["confidence"] <= 1:
        found.append("confidence is not a number from 0 to 1")
    for item in body["evidence"]:
        found += [f"evidence without {key}" for key in ("source", "url", "retrieved_at") if key not in item]
    if not isinstance(body["limits"], list):
        found.append("limits is not a list")
    return found
