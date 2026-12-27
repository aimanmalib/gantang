#!/usr/bin/env python3
"""Write config/lapangan.csv, the airports with scheduled flights, from the OurAirports file (public domain).

    curl -o airports.csv https://davidmegginson.github.io/ourairports-data/airports.csv
    python3 skrip/lapangan_csv.py airports.csv
"""
import csv
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "config" / "lapangan.csv"
SIZES = {"large_airport": "large", "medium_airport": "medium"}


def rows(path):
    with open(path, encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["type"] in SIZES and row["scheduled_service"] == "yes" and len(row["iata_code"]) == 3:
                yield [row["iata_code"], row["name"], row["municipality"], row["iso_country"], round(float(row["latitude_deg"]), 5), round(float(row["longitude_deg"]), 5),
                       SIZES[row["type"]]]


if __name__ == "__main__":
    with open(OUT, "w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["iata", "name", "town", "country", "lat", "lon", "size"])
        writer.writerows(sorted(rows(sys.argv[1])))
    print(OUT.name, OUT.stat().st_size, "bytes")
