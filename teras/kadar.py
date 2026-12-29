"""Exchange-rate readings shared by the services. Every rate is held as USD per one unit of the currency."""
import asyncio
import datetime as dt
import statistics
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from teras import lalu
from teras.klien import SourceDown, stamp
from teras.tetapan import currencies

LATEST_ROUND, DECIMALS = "0xfeaf968c", "0x313ce567"


@dataclass(frozen=True)
class Rate:
    usd_per_unit: Decimal
    kind: str        # feed or central-bank
    name: str
    as_of: str       # when the publisher set it
    evidence: dict


async def feed(client, code, entry):
    """Latest round of an on-chain price feed: (roundId, answer, startedAt, updatedAt, answeredInRound)."""
    (words, reading), (decimals, _) = await asyncio.gather(client.eth_call(entry["chain"], entry["address"], LATEST_ROUND),
                                                           client.eth_call(entry["chain"], entry["address"], DECIMALS))
    if len(words) != 5 or len(decimals) != 1 or not 0 < words[1] < 2**255:
        raise SourceDown(f"the {code}/USD feed on {entry['chain']} returned no price")
    as_of = stamp(dt.datetime.fromtimestamp(words[3], dt.UTC))
    name = f"Chainlink {code}/USD on {lalu.label(entry['chain'])}"
    return code, Rate(Decimal(words[1]).scaleb(-decimals[0]), "feed", name, as_of, reading.evidence(contract=entry["address"], as_of=as_of))


async def ecb(client):
    reading = await client.fetch("ecb")
    try:
        day = next(node for node in ET.fromstring(reading.body).iter() if "time" in node.attrib)
        per_euro = {node.attrib["currency"]: Decimal(node.attrib["rate"]) for node in day}
        dollar = per_euro["USD"]
    except (ET.ParseError, StopIteration, KeyError, InvalidOperation):
        raise SourceDown(f"{reading.label} returned something unreadable") from None
    return {code: Rate(dollar / value, "central-bank", "ECB reference rate", day.attrib["time"], reading.evidence(as_of=day.attrib["time"]))
            for code, value in {**per_euro, "EUR": Decimal(1)}.items() if code != "USD"}


async def bank_of_canada(client, dates=""):
    """The newest daily averages, or with `dates` the last ones inside a span of days."""
    reading = await client.fetch("bank-of-canada", path=dates)
    try:
        latest = max((row for row in reading.json()["observations"] if "FXUSDCAD" in row), key=lambda row: row["d"])
        per_cad = {key[2:5]: Decimal(cell["v"]) for key, cell in latest.items() if key != "d"}  # Canadian dollars per unit
        dollar = per_cad.pop("USD")
    except (KeyError, ValueError, TypeError, InvalidOperation):
        raise SourceDown(f"{reading.label} returned something unreadable") from None
    return {code: Rate(value / dollar, "central-bank", "Bank of Canada daily average", latest["d"], reading.evidence(as_of=latest["d"]))
            for code, value in {**per_cad, "CAD": Decimal(1)}.items()}


async def on_day(client, day, back):
    """{code: Rate} of the last working day up to `day`, at most `back` days earlier. An empty `recent` takes the place of the one in the configured address,
    because the bank refuses dates beside a number of recent days."""
    return await bank_of_canada(client, f"&recent=&start_date={day - dt.timedelta(days=back)}&end_date={day}")


async def riksbank(client):
    reading = await client.fetch("riksbank")
    try:
        row = reading.json()
        rate = Rate(1 / Decimal(str(row["value"])), "central-bank", "Sveriges Riksbank", row["date"], reading.evidence(as_of=row["date"]))
    except (KeyError, TypeError, InvalidOperation, ZeroDivisionError):
        raise SourceDown(f"{reading.label} returned something unreadable") from None
    return {"SEK": rate}


async def read(client, codes, feed_max_age_h):
    """Readings per currency, best first: the newest feed inside the age limit, then central banks by date."""
    codes = [code for code in codes if code != "USD"]
    jobs = [feed(client, code, entry) for code in codes for entry in currencies()["feeds"].get(code, [])]
    count = len(jobs)
    jobs += [ecb(client), bank_of_canada(client), *([riksbank(client)] if "SEK" in codes else [])]
    done = await asyncio.gather(*jobs, return_exceptions=True)
    for item in done:
        if isinstance(item, Exception) and not isinstance(item, SourceDown):
            raise item
    oldest = stamp(client.now() - dt.timedelta(hours=feed_max_age_h))
    feeds, banks = {}, {}
    for item in done[:count]:
        if not isinstance(item, Exception) and item[1].as_of >= oldest:
            feeds.setdefault(item[0], []).append(item[1])
    for item in done[count:]:
        if not isinstance(item, Exception):
            for code, rate in item.items():
                banks.setdefault(code, []).append(rate)
    newest = {code: sorted(rates, key=lambda r: r.as_of, reverse=True) for code, rates in feeds.items()}
    return {code: newest.get(code, []) + sorted(banks.get(code, []), key=lambda r: r.as_of, reverse=True) for code in codes}


def middle(found):
    """(median, the readings it is taken from): the newest feed round and every central bank rate of the newest day a bank has published. An older rate, or a
    second feed of the same publisher, is no vote of its own. With two readings the median is their mean."""
    feeds, banks = [r for r in found if r.kind == "feed"], [r for r in found if r.kind == "central-bank"]
    day = max((r.as_of for r in banks), default="")
    votes = [*feeds[:1], *(r for r in banks if r.as_of == day)]
    return statistics.median(r.usd_per_unit for r in votes), votes
