"""The system price of Great Britain for one settlement period, from Elexon: one price for a half hour, the same for buying and selling since November 2015."""
import datetime as dt
import re
from zoneinfo import ZoneInfo

from teras import tarikh
from teras.balasan import reply

LONDON, HALF = ZoneInfo("Europe/London"), dt.timedelta(minutes=30)
BRITAIN = re.compile(r"\b(?:GB|UK|Elexon|BMRS|NESO|(?i:great britain|britain|british|united kingdom|national grid eso))\b")
SYSTEM = re.compile(r"\b(?:system (?:sell |buy )?prices?|imbalance (?:price|settlement)|cash-?out price|SSP|SBP|settlement period)\b", re.I)
PERIOD = re.compile(r"\b(?:settlement period|SP|period)\s*(?:number|no\.?|#)?\s*(\d{1,2})\b", re.I)
CLOCK = re.compile(r"(?<![\d:.])([01]?\d|2[0-3]):([0-5]\d)(?![\d.])")
UTC = re.compile(r"\b(?:UTC|GMT)\b|\d\dZ\b")
CREDIT = "Contains BMRS data © Elexon Limited copyright and database right {year}."


def asked(given, start, question, today):
    """(day, settlement period) of a question about the British system price, or None."""
    text = f"{given} {question}"
    if not BRITAIN.search(text) or not SYSTEM.search(question):
        return None
    days = [day for _, day in sorted(tarikh.dates(start or "", today))] or [day for _, day in sorted(tarikh.dates(question, today))]
    if not days:
        return None
    if found := PERIOD.search(question):
        return days[0], int(found[1])
    clocks = {found.groups() for found in CLOCK.finditer(question)} or {found.groups() for found in CLOCK.finditer(start or "")}
    if len(clocks) != 1:
        return None
    hour, minute = map(int, clocks.pop())
    when = dt.datetime.combine(days[0], dt.time(hour, minute), dt.UTC if UTC.search(text + (start or "")) else LONDON).astimezone(dt.UTC)
    day = when.astimezone(LONDON).date()
    return day, (when - dt.datetime.combine(day, dt.time(), LONDON).astimezone(dt.UTC)) // HALF + 1


async def read(client, given, start, question, method):
    """The reply, or None for a question about another price."""
    found = asked(given, start, question, client.now().date())
    if not found:
        return None
    day, period = found
    first = dt.datetime.combine(day, dt.time(), LONDON).astimezone(dt.UTC) + (period - 1) * HALF
    where = f"settlement period {period} on {day.day} {day:%B %Y}"
    fields = {"lmp_usd_per_mwh": None, "node_or_zone": "GB", "market": "Elexon system price", "interval_start": first.isoformat(), "currency": "GBP"}
    held = await client.fetch("elexon-system-price", path=f"/{day.isoformat()}/{period}", params={"format": "json"}, empty=(400, 404))
    row = next(iter(held.json().get("data") or []), None) if held.body.startswith(b"{") else None
    if not row or row.get("systemSellPrice") is None:
        return reply(f"Elexon has published no system price for {where}. No figure is given.", verdict="not_published", method=method, confidence="single", fields=fields,
                     evidence=[held.evidence()], limitations=["A day has 48 settlement periods (46 or 50 when the clock changes)."])
    price, other = float(row["systemSellPrice"]), float(row["systemBuyPrice"])
    end, local = first + HALF, first.astimezone(LONDON)
    hours = f"{local:%H:%M} to {end.astimezone(LONDON):%H:%M} London time"
    two = f" (sell price; the buy price was {money(other)})" if other != price else ""
    return reply(f"The system price of GB for {where} ({hours}) was {money(price)} per MWh{two}, by Elexon.", value=round(price, 4), unit="GBP/MWh", method=method,
                 confidence="single", fields=fields, settlement_period=period, net_imbalance_volume_mwh=row.get("netImbalanceVolume"), evidence=[held.evidence()],
                 limitations=[CREDIT.format(year=day.year), "Later settlement runs can change the price of a period."])


def money(value):
    return f"{'-' if value < 0 else ''}£{abs(value):,.2f}"
