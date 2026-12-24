"""Values from publishers that no service reads, for the intents the network scores on a number.

One function per intent: it returns {key of the question: expected value}. An intent that is scored on a field and has no function here
cannot pass the gate.
"""
import csv
import io

import httpx

from teras.tetapan import limits


def norges_bank(url):
    """Units of each currency for one US dollar, crossed through the Norwegian krone."""
    reply = httpx.get(url, headers={"User-Agent": limits()["user_agent"]}, timeout=20)
    reply.raise_for_status()
    return crossed(reply.text)


def crossed(text):
    kroner = {row["BASE_CUR"]: float(row["OBS_VALUE"]) / 10 ** int(row["UNIT_MULT"]) for row in csv.DictReader(io.StringIO(text), delimiter=";")}
    return {code: kroner["USD"] / value for code, value in kroner.items()}


def rates(urls):
    return norges_bank(urls["norges-bank"])


def hundred_dollars(urls):
    return {code: 100 * rate for code, rate in rates(urls).items()}


REFERENCES = {"FX_NOW_EUR": rates, "FX_NOW_CAD": rates, "FX_NOW_SEK": rates, "CURRENCY_EXCHANGE_CONVERT": hundred_dollars}
