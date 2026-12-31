"""The parts of a CAISO price (energy, congestion, loss), for a question that asks for them."""
import csv
import datetime as dt
import io
import re

ASKED = re.compile(r"\b(?:break\s?down|components?|congestion|marginal\s+(?:energy|loss)\w*|MCC|MCE|MLC|MCL|SMEP?)\b", re.I)
AHEAD, REAL = re.compile(r"\bday[- ]ahead\b|\bDAM?\b", re.I), re.compile(r"\breal[- ]time\b|\bRTM?\b", re.I)
NAMES = {"MCE": "energy", "MCC": "congestion", "MCL": "loss", "MGHG": "greenhouse gas"}


def both(question):
    """True when the question sets the day-ahead price beside the real-time one."""
    return bool(AHEAD.search(question) and REAL.search(question))


def rows(reading):
    return csv.DictReader(io.StringIO(reading.body.decode("utf-8", "replace")))


def when(row):
    return dt.datetime.fromisoformat(row["INTERVALSTARTTIME_GMT"])


def parts(reading, begin):
    """{"energy": 56.92, ...} of the interval that starts at `begin`, from the reply that gave the price."""
    held = {NAMES[row["LMP_TYPE"]]: float(row.get("MW") or row["VALUE"]) for row in rows(reading) if row.get("LMP_TYPE") in NAMES and when(row) == begin}
    return {name: held[name] for name in NAMES.values() if name in held and (name != "greenhouse gas" or held[name])}


def money(value):
    return f"{'-' if value < 0 else ''}${abs(value):,.2f}"


def told(split):
    return ": " + ", ".join(f"{name} {money(value)}" for name, value in split.items()) if split else ""


APART = " The real-time price of that hour is not in this reply: ask for it by itself, because the operator takes one request in five seconds."
