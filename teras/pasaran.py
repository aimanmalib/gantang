"""Wholesale power markets beside New York: CAISO (OASIS, locational marginal prices) and the Nord Pool areas Elering publishes. One price for one interval."""

import csv
import datetime as dt
import io
import re
import zipfile

from teras.klien import SourceDown

UNZIPPED = 3_000_000  # one day of one node is some 25 kB


def opened(content, day=""):
    """The first file of a zip archive whose name starts with `day`, or the content itself when it is no archive. A file larger than the limit is refused."""
    if not content.startswith(b"PK\x03\x04"):
        return content
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            first = next(item for item in archive.infolist() if item.filename.startswith(day))
            if first.file_size > UNZIPPED:
                raise SourceDown("the archive is larger than expected")
            return archive.read(first)
    except (zipfile.BadZipFile, StopIteration):
        raise SourceDown("the archive could not be read") from None


async def caiso(client, node, start, real_time):
    """(price in USD per MWh, start of the interval, reading), the price None when nothing is published. `start` is in market time. Day-ahead by the hour,
    read a whole market day at a time; real-time by the five-minute interval."""
    begin = start.replace(minute=start.minute // 5 * 5 if real_time else 0, second=0, microsecond=0)
    midnight = begin.replace(hour=0)
    first, last = (begin, begin + dt.timedelta(minutes=5)) if real_time else (midnight, midnight + dt.timedelta(days=1))
    first, last, begin = (moment.astimezone(dt.UTC) for moment in (first, last, begin))
    query = {
        "queryname": "PRC_INTVL_LMP" if real_time else "PRC_LMP",
        "startdatetime": f"{first:%Y%m%dT%H:%M}-0000",
        "enddatetime": f"{last:%Y%m%dT%H:%M}-0000",
        "version": "3" if real_time else "12",
        "market_run_id": "RTM" if real_time else "DAM",
        "node": node,
        "resultformat": "6",
    }
    reading = await client.fetch("caiso", params=query, shrink=opened)
    for row in csv.DictReader(io.StringIO(reading.body.decode("utf-8", "replace"))):
        if row.get("LMP_TYPE") == "LMP" and dt.datetime.fromisoformat(row["INTERVALSTARTTIME_GMT"]) == begin:
            return float(row.get("MW") or row["VALUE"]), begin, reading
    return None, begin, reading


async def elering(client, area, start):
    """(price in EUR per MWh, start of the interval, reading). Quarter hours since 1 October 2025, hours before."""
    begin = start.replace(minute=0, second=0, microsecond=0)
    end = begin + dt.timedelta(minutes=59, seconds=59)
    reading = await client.fetch("elering", params={"start": f"{begin:%Y-%m-%dT%H:%M:%SZ}", "end": f"{end:%Y-%m-%dT%H:%M:%SZ}"})
    rows = ((reading.json().get("data") or {}).get(area)) or []
    held = max((row for row in rows if row["timestamp"] <= start.timestamp()), key=lambda row: row["timestamp"], default=None)
    return (held["price"], dt.datetime.fromtimestamp(held["timestamp"], dt.UTC), reading) if held else (None, begin, reading)


def node_of(text, nodes, written=True):
    """The zone or node with the longest listed name in the text, or None. A CAISO node written in full (`written`) needs no list. Names of two letters
    count only in capitals: "ee", "fi" and "lt" stand in many sentences."""
    if written and (found := re.search(r"\b(?:TH|DLAP|SLAP|PGAE|SCE)_[A-Z0-9_]+-(?:APND|ND\d*)\b|\b[A-Z0-9]{3,}_\d+?_[A-Z]\w+\b", text)):
        return found.group()
    held = [
        (-len(name), match.start(), node)
        for node, names in nodes.items()
        for name in [node, *names]
        if (match := re.search(rf"(?<![\w.]){re.escape(name.upper() if len(name) == 2 else name)}(?!\w)", text, 0 if len(name) == 2 else re.I))
    ]
    return min(held)[2] if held else None
