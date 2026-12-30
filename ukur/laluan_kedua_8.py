"""Second path of European prices, single filings, legal entities, and of reports and logs that stand in the question. Same rule as ukur/laluan_kedua.py: nothing is
imported from the services or their helpers; prices are added up with fractions from the recorded file, and stated figures are typed into the case."""
import json
from datetime import datetime
from fractions import Fraction


def bodies(recording, *words):
    return [json.loads(held["body"]) for key, held in recording["http"].items() if all(word in key for word in words) and held["status"] == 200]


def market(recording, case):
    """The mean of the quarter hours from the moment typed into the case; with `lowest_run`, the lowest mean of that many whole hours in a row."""
    begin = round(datetime.fromisoformat(case["from"]).timestamp())
    prices = {at // 1000: Fraction(str(price)) for body in bodies(recording, f"/{case['series']}/DE/") for at, price in body["series"] if price is not None}
    row = [prices[begin + 900 * step] for step in range(int(case["hours"] * 4))]
    if "lowest_run" in case:
        size = case["lowest_run"] * 4
        value = min(sum(row[at:at + size]) / size for at in range(0, len(row) - size + 1, 4))
    else:
        value = sum(row) / len(row)
    return {"value": round(float(value), 4)}


def filing(recording, case):
    """[form, last day of filing, end of the period it reports on]: the last such row by date, read from the columns side by side."""
    form, until, *period = case["newest"]
    recent = bodies(recording, f"CIK{case['cik']:010d}")[0]["filings"]["recent"]
    held = [at for at, kind in enumerate(recent["form"]) if kind == form and recent["filingDate"][at] <= until and (not period or recent["reportDate"][at] == period[0])]
    last = sorted(held, key=lambda at: recent["filingDate"][at])[-1]
    return {"latest": {"form": form, "filingDate": recent["filingDate"][last], "accessionNumber": recent["accessionNumber"][last]}}


def entity(recording, case):
    row = next(row for body in bodies(recording, "api.gleif.org") for row in body["data"] if row["id"] == case["lei"])["attributes"]["entity"]
    return {"legal_entity": {"legal_name": row["legalName"]["name"], "registration_id": row["registeredAs"], "active": row["status"] == "ACTIVE"}}


def report(_, case):
    seen, *figures = case["told"]
    lat, lon, speed, course = (float(Fraction(str(figure)) if isinstance(figure, str) else figure) for figure in figures)
    return {"observed_at": f"{seen}Z", "latitude": round(lat, 5), "longitude": round(lon, 5), "speed_knots": speed, "course_deg": course}


def availability(_, case):
    lost, every = case["lost"]
    up = 100 - Fraction(100 * lost, every)
    return {"uptime_pct": round(float(up), 6), "compliant": up >= Fraction(case["goal"]) if "goal" in case else None}


PATHS = {"grid-price": ("series", market), "filing-watch": ("newest", filing), "vessel-position": ("told", report), "endpoint-health": ("lost", availability),
         "company-enrich": ("lei", entity)}


def expected(service, recording, case):
    """(True, figures) for a case of this file, else (False, None)."""
    key, path = PATHS.get(service, (None, None))
    return (True, path(recording, case)) if key in case else (False, None)
