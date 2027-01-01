"""Second path of cases about a credit from a table of tiers, bullion counted in bars, DMARC told in words, a test card, and months of US agencies.
Nothing is imported from the services or their helpers."""
import json
from fractions import Fraction


def credit_table(_, case):
    """{uptime, or down and of; fee; tiers: [[uptime below, share]...]}"""
    told = case["credit_table"]
    uptime = Fraction(told["uptime"]) if "uptime" in told else 100 * Fraction(told["of"] - told["down"], told["of"])
    share = max((Fraction(share) for low, share in told["tiers"] if uptime < Fraction(low)), default=Fraction(0))
    return {"uptime_pct": round(float(uptime), 6), "credit_pct": float(share), "credit_amount": float(Fraction(told["fee"]) * share / 100)}


def bars(_, case):
    """{held, others, each: weight of a bar, tokens of one unit of that weight}"""
    told = case["bars"]
    ratio = Fraction((told["held"] - told["others"]) * told["each"], told["tokens"])
    return {"reserve_ratio": round(float(ratio), 8), "fully_backed": ratio >= 1}


def dmarc_words(_, case):
    """{spf, dkim: [result, domain], home, strict: tags with s, p, sp when the record is the one of a parent}"""
    told = case["dmarc_words"]

    def counts(way, tag):
        result, name = told[way]
        same = name == told["home"] if tag in told["strict"] else name.split(".")[-2:] == told["home"].split(".")[-2:]
        return result == "pass" and same
    return {"dmarc_pass": counts("spf", "aspf") or counts("dkim", "adkim"), "policy": told.get("sp", told["p"])}


def test_card(_, case):
    """Luhn by hand, and the code that Stripe's page lists for the number."""
    digits = [int(digit) for digit in reversed(case["test_card"])]
    total = sum(digits[::2]) + sum(sum(divmod(2 * digit, 10)) for digit in digits[1::2])
    listed = {"4000000000000002": "generic_decline", "4000000000009995": "insufficient_funds", "4000000000009987": "lost_card"}
    return {"valid": total % 10 == 0, "decline_code": listed[case["test_card"]]}


def agency(recording, case):
    """[series, year, month]: the value of that month, or for the price index its rise over twelve months."""
    name, year, month = case["agency"]
    page = next(json.loads(row["body"]) for key, row in recording["http"].items() if name in key)
    held = {(row["year"], row["period"]): float(row["value"]) for row in page["Results"]["series"][0]["data"] if row["value"][0].isdigit()}
    now = held[str(year), f"M{month:02d}"]
    return {"rate_pct": round(100 * (now / held[str(year - 1), f"M{month:02d}"] - 1), 1) if name == "CUUR0000SA0" else now}


def treasury(recording, case):
    row = next(row for key, held in recording["http"].items() if "debt_to_penny" in key for row in json.loads(held["body"])["data"] if row["record_date"] == case["treasury"])
    return {"value": float(row["tot_pub_debt_out_amt"]), "as_of": case["treasury"]}


PATHS = {"credit_table": credit_table, "bars": bars, "dmarc_words": dmarc_words, "test_card": test_card, "agency": agency, "treasury": treasury}
