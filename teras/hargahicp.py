"""The harmonised inflation rate of one month for the euro area, the EU and its members, from Eurostat: given in place of the rate of the whole year."""
import calendar

from teras import arah, statistikas
from teras.balasan import reply
from teras.klien import SourceDown

INFLATION = "FP.CPI.TOTL.ZG"


async def monthly(client, question, body, areas, method):
    """`body` is the reply of the yearly series. It is replaced when it tells the inflation of a place Eurostat covers and the question names one month."""
    place, months = areas.get(body.get("country")), statistikas.months_of(question)
    if body.get("indicator") != INFLATION or body.get("figures") or not place or len(months) != 1:
        return body
    year, month = months[0]
    try:
        held = await client.fetch("eurostat-hicp", params={"geo": place["geo"], "coicop18": "TOTAL", "unit": "RCH_A", "time": f"{year}-{month:02d}"}, empty=(400, 404))
    except SourceDown:
        return body
    values = held.json().get("value") or {}
    when = f"{calendar.month_name[month]} {year}"
    if len(values) != 1:
        return body
    rate = float(next(iter(values.values())))
    text = (f"{place['name'][0].upper()}{place['name'][1:]} HICP inflation was {rate:.1f}% in {when}, by Eurostat (HICP, all items, annual rate of change, "
            f"prc_hicp_minr).")
    said = arah.compared(question, rate)
    return reply(f"{said}. {text}" if said else text, value=rate, unit="percent", method=method, confidence="single", fields={"rate_pct": rate}, country=body["country"],
                 series="prc_hicp_minr", as_of=f"{year}-{month:02d}", evidence=[held.evidence()],
                 limitations=["The rate compares the month with the same month a year before.", "Eurostat can revise it; the euro area has the members of that time."])
