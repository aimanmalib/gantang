#!/usr/bin/env python3
"""Write config/kawasan.csv, the forecast zones, counties and sea areas that US weather warnings name, from three files of the National Weather Service (public domain).

    base=https://www.weather.gov/source/gis/Shapefiles
    curl -O $base/County/bp16ap26.dbx -O $base/WSOM/mz16ap26.zip -O $base/WSOM/oz16ap26.zip
    python3 skrip/kawasan_csv.py bp16ap26.dbx mz16ap26.zip oz16ap26.zip
"""
import csv
import struct
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "config" / "kawasan.csv"


def middle(points):
    """The mean position. Islands on both sides of the date line are counted on one side of it."""
    lat = sum(point[0] for point in points) / len(points)
    lon = sum(point[1] - 360 if point[1] > 0 and point[0] > 30 else point[1] for point in points) / len(points)
    return round(lat, 3), round(lon + 360 if lon < -180 else lon, 3)


def land(path):
    """Zones as they are; a county at the mean position of its zones, which it lists.
    Columns: state, zone, office, name, id, county, FIPS, time zone, part, latitude, longitude."""
    counties = defaultdict(list)
    for line in Path(path).read_text(encoding="latin-1").splitlines():
        state, zone, _, name, _, county, fips, _, _, lat, lon = line.split("|")
        yield f"{state}Z{int(zone):03d}", "zone", name, state, round(float(lat), 3), round(float(lon), 3), ""
        counties[f"{state}C{fips[-3:]}", county, state].append((float(lat), float(lon), f"{state}Z{int(zone):03d}"))
    for (code, name, state), points in counties.items():
        yield code, "county", name, state, *middle(points), " ".join(sorted({point[2] for point in points}))


def sea(path):
    """The rows of the table inside a shape file."""
    with zipfile.ZipFile(path) as held:
        table = held.read(next(name for name in held.namelist() if name.endswith(".dbf")))
    count, start, size = struct.unpack("<IHH", table[4:12])
    columns, at = [], 32
    while table[at] != 13:
        columns.append((table[at:at + 11].split(b"\0")[0].decode(), table[at + 16]))
        at += 32
    for number in range(count):
        at, row = start + number * size + 1, {}
        for name, width in columns:
            row[name] = table[at:at + width].decode("latin-1").strip()
            at += width
        yield row["ID"], "sea", row["NAME"], "", round(float(row["LAT"]), 3), round(float(row["LON"]), 3), ""


if __name__ == "__main__":
    rows = sorted({*land(sys.argv[1]), *(row for path in sys.argv[2:] for row in sea(path))})
    with open(OUT, "w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["code", "kind", "name", "state", "lat", "lon", "zones"])
        writer.writerows(rows)
    print(OUT.name, len(rows), "rows,", OUT.stat().st_size, "bytes")
