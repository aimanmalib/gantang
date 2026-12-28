"""Ports: where a named port is (IMF PortWatch port database), disruption events near it (PortWatch), and the gust forecast there (Open-Meteo)."""
import datetime as dt
import re

from teras.klien import SourceDown


def safe_name(name):
    """A port name as a literal in the ArcGIS where clause: letters, spaces, dots and dashes only, quotes doubled."""
    return re.sub(r"[^A-Za-z .'-]", "", name).strip().upper().replace("'", "''")


async def find(client, name):
    """(port dict, reading) or (None, reading). A name PortWatch does not know is not guessed."""
    for where in (f"UPPER(portname)='{safe_name(name)}'", f"UPPER(portname) LIKE '{safe_name(name)}%'"):  # "Los Angeles" is "Los Angeles-Long Beach"
        reading = await client.fetch("portwatch-ports", params={"where": where, "outFields": "portid,portname,country,lat,lon,LOCODE", "returnGeometry": "false",
                                                                "f": "json"})
        rows = [row["attributes"] for row in reading.json().get("features") or []]
        if rows:
            break
    rows.sort(key=lambda row: row["portid"])
    return (rows[0] if rows else None), reading


async def by_code(client, code):
    """The same for a UN/LOCODE such as USLAX or "NL RTM"."""
    bare = code.replace(" ", "").upper()
    reading = await client.fetch("portwatch-ports", params={"where": f"LOCODE IN ('{bare}','{bare[:2]} {bare[2:]}')",
                                                            "outFields": "portid,portname,country,lat,lon,LOCODE", "returnGeometry": "false", "f": "json"})
    rows = sorted((row["attributes"] for row in reading.json().get("features") or []), key=lambda row: row["portid"])
    return (rows[0] if rows else None), reading


async def disruptions(client, port, start, end, max_km):
    """Events within `max_km` of the port whose dates overlap [start, end]. PortWatch dates are epoch milliseconds."""
    reading = await client.fetch("portwatch-disruptions", params={"where": f"portid='{port['portid']}'", "outFields": "eventid,eventname,fromdate,todate,distance_km",
                                                                  "returnGeometry": "false", "f": "json"})
    found = {}
    for row in (r["attributes"] for r in reading.json().get("features") or []):
        try:
            begins = dt.datetime.fromtimestamp(row["fromdate"] / 1000, dt.UTC).date()
            ends = dt.datetime.fromtimestamp(row["todate"] / 1000, dt.UTC).date()
        except (TypeError, ValueError, OverflowError, OSError):
            continue
        if begins <= end and ends >= start and (row.get("distance_km") or 0) <= max_km:
            found[row["eventid"]] = {"event": row["eventname"], "from": begins.isoformat(), "to": ends.isoformat(), "distance_km": round(row["distance_km"] or 0)}
    return list(found.values()), reading


async def gusts(client, port, start, end):
    """(highest daily gust in km/h over [start, end], days covered, reading); None when the window is outside the forecast."""
    reading = await client.fetch("open-meteo", params={"latitude": round(port["lat"], 3), "longitude": round(port["lon"], 3), "daily": "wind_gusts_10m_max",
                                                       "timezone": "UTC", "forecast_days": 16})
    daily = reading.json().get("daily") or {}
    try:
        days = [(dt.date.fromisoformat(day), value) for day, value in zip(daily["time"], daily["wind_gusts_10m_max"], strict=True)]
    except (KeyError, TypeError, ValueError):
        raise SourceDown("Open-Meteo returned no daily gust forecast") from None
    inside = [value for day, value in days if start <= day <= end and value is not None]
    return (max(inside) if inside else None), len(inside), reading
