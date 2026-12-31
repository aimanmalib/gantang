"""weather and ip-location: places, periods, agencies and address ranges. No network."""
import asyncio
import datetime as dt
import json

import pytest

from app import run
from servis import ip_location, weather
from teras import cuaca, katalog, tempat
from teras.klien import SourceDown
from ukur import rujukan
from ukur.rakaman import Replay

NOW = dt.datetime(2026, 12, 25, 14, 20)   # a Friday


def ask(name, params, client=None):
    return asyncio.run(run(katalog.live()[name], params, client or Replay(name)))


@pytest.mark.parametrize(("text", "place"), [
    ("What is the weather forecast for London tomorrow?", "London"),
    ("Will it rain in Kuala Lumpur tomorrow?", "Kuala Lumpur"),
    ("Weather forecast for Paris, Texas tomorrow", "Paris, Texas"),
    ("should i bring an umbrella in singapore tomorrow", "singapore"),
    ("Tokyo weather this weekend", "Tokyo"),
    ("Is it cold in Rio de Janeiro on Monday?", "Rio de Janeiro"),
    ("What will the weather be tomorrow?", None),
])
def test_the_place_in_a_question(text, place):
    assert cuaca.place_name(text) == place


@pytest.mark.parametrize(("text", "hours", "start", "end"), [
    ("tomorrow", None, "2026-12-26T00:00", "2026-12-27T00:00"),
    ("the day after tomorrow", None, "2026-12-27T00:00", "2026-12-28T00:00"),
    ("today", None, "2026-12-25T14:00", "2026-12-26T00:00"),
    ("tonight", None, "2026-12-25T18:00", "2026-12-26T06:00"),
    ("this weekend", None, "2026-12-26T00:00", "2026-12-28T00:00"),
    ("on Monday", None, "2026-12-28T00:00", "2026-12-29T00:00"),
    ("over the next 3 days", None, "2026-12-25T14:00", "2026-12-28T14:00"),
    ("next 48 hours", None, "2026-12-25T14:00", "2026-12-27T14:00"),
    ("", 6, "2026-12-25T14:00", "2026-12-25T20:00"),
    ("", None, "2026-12-25T14:00", "2026-12-26T14:00"),
    ("on 2 January", None, "2027-01-02T00:00", "2027-01-03T00:00"),   # the next one, not the last
    ("on December 31st", None, "2026-12-31T00:00", "2027-01-01T00:00"),
    ("on 2026-12-30", None, "2026-12-30T00:00", "2026-12-31T00:00"),
])
def test_the_period_in_a_question(text, hours, start, end):
    found = cuaca.window(text, hours, NOW)
    assert (found.start.isoformat(timespec="minutes"), found.end.isoformat(timespec="minutes")) == (start, end)


def test_an_agency_that_covers_part_of_the_period_is_left_out():
    start = dt.datetime(2026, 12, 26, tzinfo=dt.UTC)
    series = cuaca.Series("X", None, {start + dt.timedelta(hours=n): n for n in range(24)})
    assert series.inside(start, start + dt.timedelta(hours=24)) == (23, 0, None)
    assert series.inside(start, start + dt.timedelta(hours=48)) is None


def test_forecast_survives_the_loss_of_an_agency_and_says_less():
    params = {"location": "London"}
    both, one = ask("weather", params), ask("weather", params, Replay("weather", drop=("api.met.no",)))
    assert len(both["agencies"]) == 2 and both["confidence_rule"] == "agreed"
    assert len(one["agencies"]) == 1 and one["confidence_rule"] == "single" and one["temp_max_c"] is not None


KARACHI = {"question": "What is the current air temperature in Karachi, in degrees Celsius?"}


def test_current_temperature_without_a_station_is_a_named_forecast_value():
    """Regression: the search by area answered 204 for minutes on end and the scored field stayed empty."""
    body = ask("weather", KARACHI)
    assert body["station"]["id"] == "OPKC" and "measured at" in body["answer"]
    body = ask("weather", KARACHI, Replay("weather", drop=("tgftp", "aviationweather")))
    assert body["station"] is None and isinstance(body["temperature_c"], float) and body["confidence_rule"] == "partial"
    assert "forecast value for this hour" in body["answer"] and body["verdict"] == "forecast"


def test_a_slow_station_search_does_not_hold_the_forecast(monkeypatch):
    async def slow(client, place):
        await asyncio.sleep(30)
    monkeypatch.setattr(cuaca, "station", slow)
    monkeypatch.setitem(cuaca.settings()["station"], "wait_s", 0.05)
    assert ask("weather", {"location": "London"})["temp_max_c"] is not None


def test_a_question_about_snow_is_answered_about_snow():
    """Regression: "Will it snow?" got "Yes, rain is likely"."""
    body = ask("weather", {"question": "Will it snow in Kuala Lumpur tomorrow?"})
    assert body["answer"].startswith("No, snow is unlikely") and "Yes" not in body["answer"]


class Gazetteer(Replay):
    def __init__(self, rows):
        super().__init__()
        self.rows = rows

    async def _http(self, method, url, headers, body):
        return 200, json.dumps({"results": self.rows}).encode()


@pytest.mark.parametrize(("rows", "country"), [
    ([("PPL", "ID", None), ("ADM1", "MY", 1_740_000)], "MY"),            # regression: Penang was a village in Indonesia
    ([("PCLI", "SG", 5_600_000), ("PPLC", "SG", 5_600_000)], "SG"),
    ([("ADM1", "US", 19_000_000), ("PPL", "GB", 8_000_000)], "GB"),
])
def test_which_place_of_the_same_name(rows, country):
    table = [{"name": "Penang", "feature_code": code, "country_code": held, "country": held, "population": people, "latitude": 1.0, "longitude": 2.0}
             for code, held, people in rows]
    place, _ = asyncio.run(cuaca.find(Gazetteer(table), "Penang"))
    assert place.country == country


def test_nothing_readable_is_not_an_answer():
    body = ask("weather", KARACHI, Replay("weather", drop=("tgftp", "aviationweather", "api.met.no", "api.open-meteo.com")))
    assert body["verdict"] == "source_unavailable" and "temperature_c" not in body


@pytest.mark.parametrize(("text", "value"), [("2026/12/25 06:30\nOPKC 250630Z 34004KT 4000 HZ NSC 22/M01 Q1019 NOSIG\n", 22),
                                             ("2026/12/25 06:30\nBIRK 250630Z 18004KT 9999 M03/M05 Q0990", -3),
                                             ("2026/12/25 06:30\nXXXX 250630Z AUTO 18004KT 05/ Q0990", 5)])
def test_a_station_report(text, value):
    assert cuaca.report(text) == (dt.datetime(2026, 12, 25, 6, 30, tzinfo=dt.UTC), value)


@pytest.mark.parametrize("text", ["2026/12/25 06:30\nGMMC 250630Z 34004KT 1/2SM /////", "no date\nOPKC 250630Z 22/M01", ""])
def test_a_station_report_without_temperature_or_time(text):
    with pytest.raises(SourceDown):
        cuaca.report(text)


def test_an_old_station_report_is_not_current():
    replay = Replay("weather", drop=("aviationweather",))
    for key, held in replay.data["http"].items():
        if key.endswith("/OPKC.TXT"):
            held["body"] = "2022/01/12 07:00\nOPKC 120700Z 34004KT 40/M01 Q1019\n"
    assert ask("weather", KARACHI, replay)["station"] is None


def test_the_hour_nearest_to_now():
    hour = dt.datetime(2026, 12, 25, 7, tzinfo=dt.UTC)
    series = [cuaca.Series("A", None, {hour: 10.0}), None, cuaca.Series("B", None, {hour: 11.0})]
    assert weather.this_hour(series, hour - dt.timedelta(minutes=20)) == (10.5, ["A", "B"])
    assert weather.this_hour(series, hour + dt.timedelta(hours=3)) is None


def test_the_temperature_reference_is_read_between_the_two_hours(monkeypatch):
    hour = dt.datetime.now(dt.UTC).replace(minute=0, second=0, microsecond=0)
    rows = [{"time": (hour + dt.timedelta(hours=n)).isoformat(), "data": {"instant": {"details": {"air_temperature": value}}}} for n, value in enumerate((8.0, 8.0, 20.0))]

    class Page:
        def raise_for_status(self):
            return self

        def json(self):
            return {"properties": {"timeseries": rows}}
    monkeypatch.setattr("httpx.Client.get", lambda self, url, params: Page())
    assert rujukan.thermometers({"met-norway": "x", "cities": {"London": {"lat": 1, "lon": 2}}}) == {"London": 8.0}
    assert rujukan.between([(hour, 4.0), (hour + dt.timedelta(hours=1), 6.0)], hour + dt.timedelta(minutes=30)) == 5.0


# --- ip-location --------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("address", ["10.0.0.1", "127.0.0.1", "169.254.1.1", "100.64.0.1", "224.0.0.1", "0.0.0.0", "::1", "fe80::1", "fc00::1", "2001:db8::1",
                                     "::ffff:192.168.0.1"])
def test_addresses_without_a_place(address):
    body = ask("ip-location", {"ip": address})
    assert body["verdict"] == "not_public" and body["country"] is None and body["evidence"] == []


@pytest.mark.parametrize(("text", "found"), [("Locate 8.8.8.8.", "8.8.8.8"), ("host 2001:4860:4860::8888, please", "2001:4860:4860::8888"), ("version 1.2.3.4.5", None),
                                             ("at 12:30:45 today", None), ("300.1.1.1", None)])
def test_the_address_in_a_question(text, found):
    assert str(ip_location.address_of(text)[0]) == str(found)


def test_two_countries_are_both_given():
    body = ask("ip-location", {"ip": "2001:4860:4860::8888"})
    assert body["country_code"] != body["registered_country"] and "registered in" in body["answer"] and body["confidence_rule"] == "differs"


def test_the_country_of_registration_is_never_called_the_place():
    """Team Cymru says its country codes are registry data and not locations."""
    body = ask("ip-location", {"ip": "175.139.142.25"}, Replay("ip-location", drop=("local:",)))
    assert body["verdict"] == "registered_only" and body["country"] is None and body["registered_country"] == "MY" and body["confidence_rule"] == "partial"
    assert "The place of the address itself is not known" in body["answer"] and "located in" not in body["answer"]


def test_the_place_alone_when_routing_cannot_be_read():
    body = ask("ip-location", {"ip": "175.139.142.25"}, Replay("ip-location", drop=("cloudflare-dns",)))
    assert body["country_code"] == "MY" and body["isp"] is None and body["confidence_rule"] == "single"


def test_coordinates_as_people_write_them():
    assert tempat.by_figures("51.5074\u00b0 N, 0.1278\u00b0 W") == (51.5074, -0.1278) and tempat.by_figures("33.87 S 151.21 E") == (-33.87, 151.21)
    assert tempat.by_figures("lat 35.68, lon 139.69") == (35.68, 139.69) and tempat.by_figures("latitude: -1.29 and longitude: 36.82") == (-1.29, 36.82)
    assert tempat.by_figures("40.7, -74.0") == (40.7, -74.0) and tempat.by_figures("near 40.7, -74.0") is None
    assert tempat.by_figures("near 40.7, -74.0", whole=False) == (40.7, -74.0) and tempat.by_figures("Paris, Texas") is None


@pytest.mark.parametrize(("rest", "state"), [(["AZ"], "arizona"), (["IL", "USA"], "illinois"), (["Texas"], "texas"), (["USA"], None), (["France"], None),
                                              (["Washington", "US"], "washington")])
def test_the_state_after_a_town(rest, state):
    assert tempat.state_in(rest) == state


def test_a_landmark_falls_back_to_its_town():
    assert tempat.shorter("Denver International Airport") == ["Denver"] and tempat.shorter("San Francisco Bay Area") == ["San Francisco"]
    assert tempat.shorter("New York Central Park")[-1] == "New York" and tempat.shorter("London") == []
    assert tempat.shorter("How long is the drive") == []


TOWNS = {"springfield": [("Missouri", "US", 169176), ("Illinois", "US", 114394)], "phoenix": [("Arizona", "US", 1608139)], "denver": [("Colorado", "US", 715522)],
        "baku": [("Baku City", "AZ", 1116513)], "new york": [("New York", "US", 8804190)], "tokyo": [("Tokyo", "JP", 9733276)]}


class TownList:
    """Answers the place search from TOWNS; the client of a test, not a recording."""

    async def fetch(self, name, params=None, **_):
        lands = {"US": "United States", "AZ": "Azerbaijan", "JP": "Japan"}
        rows = [{"name": params["name"], "admin1": region, "country_code": code, "country": lands[code], "population": people, "feature_code": "PPL",
                 "latitude": 1.0, "longitude": 2.0} for region, code, people in TOWNS.get(params["name"].lower(), [])]
        return Told({"results": rows})


class Told:
    def __init__(self, data):
        self.data = data

    def json(self):
        return self.data


@pytest.mark.parametrize(("name", "place"), [
    ("Phoenix, AZ", "Phoenix, Arizona, United States"),
    ("Springfield, IL, USA", "Springfield, Illinois, United States"),
    ("Springfield, IL", "Springfield, Illinois, United States"),
    ("Springfield, USA", "Springfield, Missouri, United States"),
    ("Baku, AZ", "Azerbaijan"),                                # not Arizona: no such town there
    ("Denver International Airport", "Denver, Colorado, United States"),
    ("Denver International Airport (KDEN)", "Denver Intl (KDEN)"),
    ("KLAX", "Los Angeles Intl (KLAX)"),
    ("New York Central Park", "New York, New York, United States"),
])
def test_the_place_that_is_meant(name, place):
    found = asyncio.run(cuaca.find(TownList(), name))[0]
    assert found.name.endswith(place), found.name


def test_a_place_nobody_knows_stays_unknown():
    assert asyncio.run(cuaca.find(TownList(), "Nowhere Such Place"))[0] is None


@pytest.mark.parametrize("text, pair", [
    ("Was there a storm in Tampa on 8, 9 and 10 October 2024?", None), ("Oslo, October 9, 10 and 11, 2025: rain?", None), ("How warm was Bergen on 3, 4 May 2026?", None),
    ("Weather in Oslo in 6, 12 and 24 hours?", None), ("Will it snow in Oslo on 2, 3 or 4 January 2027?", None), ("Rain in Kuala Lumpur on January 5, 10 am?", None),
    ("Weather at 59.91, 10.75 tomorrow?", "59.91, 10.75"), ("Weather at 10, 20 tomorrow?", "10, 20"), ("Weather at 10, 20 on 5 January 2027?", "10, 20"),
    ("Weather at 40, -74 on 5 January 2027?", "40, -74"), ("Weather at 40.7, -74.0, 5 January 2027?", "40.7, -74.0"), ("Weather at 45, 20, 5 January 2027?", "45, 20"),
    ("Rain on 5, 6 and 7 January 2027 at 59.91, 10.75?", "59.91, 10.75")])
def test_days_in_a_row_are_no_coordinates(text, pair):
    found = tempat.pair_in(text)
    assert (found.group() if found else None) == pair


@pytest.mark.parametrize("name", ["weather", "storm-alert", "air-temp"])
def test_the_town_is_looked_up_when_the_days_stand_in_a_row(name, monkeypatch):
    looked_up = []

    async def find(_client, place):
        looked_up.append(place)
        return None, None
    monkeypatch.setattr(cuaca, "find", find)
    asyncio.run(run(katalog.live()[name], {"question": "How was the weather in Tampa on 8, 9 and 10 October 2024?"}, Replay(name)))
    assert looked_up == ["Tampa"]
