"""storm-alert: areas of the US weather service, past days, figures given in the question, and yes or no to what was asked. No network."""
import datetime as dt

import pytest
from test_rizab import NOW, PLACE, Typed, alert, ask, hours

from teras import kawasan, ribut
from teras.tetapan import services

RULE = next(entry["options"] for entry in services() if entry["name"] == "storm-alert")


def held(**more):
    return {"open-meteo-places": PLACE, "open-meteo": hours(30), "nws": {"features": []}, **more}


# --- areas ---

@pytest.mark.parametrize(("name", "first", "code", "others"), [
    ("Lake County, OR", "Lake County, Oregon, United States", "ORC037", 0), ("Suffolk County, New York", "Suffolk County, New York, United States", "NYC103", 0),
    ("Santa Fe County New Mexico", "Santa Fe County, New Mexico, United States", "NMC049", 0), ("Orleans Parish, LA", "Orleans, Louisiana, United States", "LAC071", 0),
    ("South Laramie Range", "South Laramie Range, Wyoming, United States", "WYZ116", 0), ("Bell; Harlan; Letcher; Pike", "Bell, Kentucky, United States", "KYZ087", 3),
    ("Columbia, FL; Gilchrist, FL", "Columbia County, Florida, United States", "FLC023", 1),
    ("Coastal waters from Cape Henlopen to Fenwick Island", "Coastal waters from Cape Henlopen to Fenwick Island DE out 20 NM", "ANZ455", 0),
    ("Coastal St. Johns; Inland Duval", "Northeast Coastal St. Johns, Florida, United States", "FLZ233", 0)])
def test_an_area_is_placed_as_the_warnings_write_it(name, first, code, others):
    found = kawasan.read(name)
    assert (found.place.name, found.codes[0], found.others) == (first, code, others)


def test_a_county_brings_the_zones_its_warnings_are_issued_for():
    assert kawasan.read("Lake County, OR").codes == ("ORC037", "ORZ030", "ORZ031")


def test_a_county_that_several_states_have_is_not_guessed():
    found = kawasan.read("Lake County")
    assert found.place is None and {"FL", "OR", "IL"} <= set(found.choices)
    body = ask("storm-alert", "Is there a storm risk for Lake County today?", held())
    assert body["verdict"] == "insufficient_input" and "the state of" in body["answer"] and "OR" in body["answer"]


def test_a_name_that_fits_too_many_areas_names_none():
    assert kawasan.read("Coastal waters") is None


@pytest.mark.parametrize("name", ["Miami", "Houston", "San Francisco", "Paris, Texas", "London"])
def test_a_bare_town_is_never_read_as_an_area_first(name):
    assert kawasan.read(name, sure=True) is None and kawasan.in_text(f"What is the storm risk in {name} tomorrow?") is None


@pytest.mark.parametrize(("name", "state"), [("Florida", "FL"), ("Georgia", "GA"), ("New York", None), ("New York State", "NY"), ("Washington", None), ("London", None)])
def test_a_state_alone(name, state):
    found = kawasan.whole_state(name, RULE["city_states"])
    assert (found and found.state) == state


@pytest.mark.parametrize(("question", "code"), [
    ("What storm alerts are in effect for Grande Ronde Valley; Foothills of the Northern Blue Mountains of Oregon?", "ORZ049"),
    ("What is the risk for the coastal waters from Cape Henlopen to Fenwick Island DE out 20 nm on 26 December 2026?", "ANZ455"),
    ("Is it safe in the next 24 hours for Lake County, OR on December 26?", "ORC037"), ("How bad was the storm in King County, Washington yesterday?", "WAC033")])
def test_an_area_is_found_inside_a_question(question, code):
    assert kawasan.in_text(question).codes[0] == code


def test_warnings_are_asked_for_every_zone_of_the_area():
    paths = []
    ask("storm-alert", "Storm risk for Lake County, OR over the next 12 hours", held(nws=lambda params, path, payload: paths.append(path) or {"features": []}))
    ask("storm-alert", "Any storm alerts for Florida tonight?", held(nws=lambda params, path, payload: paths.append(path) or {"features": []}))
    assert paths == ["/alerts/active?zone=ORC037,ORZ030,ORZ031", "/alerts/active?area=FL"]


# --- the past ---

def events(*rows):
    return {"events": [{"name": name, "issue": begins, "expire": ends} for name, begins, ends in rows]}


def on(day, first, last):
    return f"{day}T{first}:00:00Z", f"{day}T{last}:00:00Z"


def test_a_past_day_has_its_own_weather_and_the_warnings_of_that_day():
    day, table = NOW.date() - dt.timedelta(days=1), hours(100)
    start = dt.datetime.combine(day - dt.timedelta(days=1), dt.time())
    table["hourly"]["time"] = [(start + dt.timedelta(hours=at)).strftime("%Y-%m-%dT%H:%M") for at in range(len(table["hourly"]["time"]))]
    archive = events(("Hurricane Warning", *on(day, 10, 20)), ("Gale Warning", *on(day, 20, 10)), ("Heat Advisory", *on(day, 10, 20)),
                     ("Wind Advisory", *on(day - dt.timedelta(days=3), 10, 20)))
    body = ask("storm-alert", "What was the storm risk in Miami yesterday?", held(**{"open-meteo": table, "iem-warnings": archive}))
    assert body["window"].startswith(f"{day} 00:00") and " was SEVERE" in body["answer"] and body["decided_by"] == "the Hurricane Warning in force"
    assert [row["event"] for row in body["alerts"]] == ["Hurricane Warning"] and "gusts reached 100 km/h" in body["answer"]


def test_today_is_no_past():
    assert " is LOW" in ask("storm-alert", f"What is the storm risk in Miami on {NOW.day} {NOW:%B %Y}?", held())["answer"]


def test_yesterday_follows_the_clock_of_the_place():
    now, west = dt.datetime(2026, 12, 28, 2, 30, tzinfo=dt.UTC), dt.timezone(dt.timedelta(hours=-6))
    assert ribut.past_window("How bad was it yesterday?", None, now, west).start == dt.datetime(2026, 12, 26)
    assert ribut.past_window("How bad was it yesterday?", None, now, dt.UTC).start == dt.datetime(2026, 12, 27)


@pytest.mark.parametrize(("text", "length", "start", "end"), [
    ("risk at 21:00 UTC on 23 December 2026", 12, dt.datetime(2026, 12, 23, 15), dt.datetime(2026, 12, 24, 3)),
    ("risk on 23 December 2026", None, dt.datetime(2026, 12, 23), dt.datetime(2026, 12, 24)),
    ("risk on 23 December 2026", 24, dt.datetime(2026, 12, 23), dt.datetime(2026, 12, 24)),
    ("risk on 23 December 2026", 6, dt.datetime(2026, 12, 23), dt.datetime(2026, 12, 23, 6)),
    ("over the past 6 hours", None, dt.datetime(2026, 12, 27, 14), dt.datetime(2026, 12, 27, 20))])
def test_past_windows(text, length, start, end):
    found = ribut.past_window(text, length, dt.datetime(2026, 12, 28, 2, 30, tzinfo=dt.UTC), dt.timezone(dt.timedelta(hours=-6)))
    assert (found.start, found.end) == (start, end)


@pytest.mark.parametrize("text", ["risk over the next 48 hours", "risk on 2 January 2027", "risk tomorrow"])
def test_the_future_is_no_past(text):
    assert ribut.past_window(text, None, dt.datetime(2026, 12, 28, 2, 30, tzinfo=dt.UTC), dt.UTC) is None


def test_a_year_is_not_one_storm():
    assert "a year is too long" in ask("storm-alert", "What was the storm risk in Miami in 2023?", held())["answer"]


@pytest.mark.parametrize(("days", "source"), [(1, "open-meteo"), (7, "open-meteo"), (30, "open-meteo-archive")])
def test_old_days_come_from_the_analysis(days, source):
    end = NOW - dt.timedelta(days=days)
    assert ribut.span(Typed({}), end - dt.timedelta(days=1), end)[0] == source


# --- figures and warnings in the question ---

@pytest.mark.parametrize(("text", "gust", "rain", "warning"), [
    ("Gusts of 95 km/h and 40 mm of rain are forecast.", 95, 40, ""), ("Winds gusting to 60 mph, 2 inches of rain. Risk?", 96.6, 50.8, ""),
    ("gusts of 45-60 mph", 96.6, None, ""), ("50 knot winds are expected", 92.6, None, ""), ("Gusts reach 25 m/s.", 90, None, ""),
    ("Rainfall of 3 cm fell and gusts were 70 kph", 70, 30, ""), ("Will gusts exceed 90 km/h in Dublin?", None, None, ""),
    ("Is more than 50 mm of rain expected?", None, None, ""),
    ("A High Wind Warning is in effect for Cheyenne. Risk?", None, None, "High Wind Warning"), ("Is a Tornado Warning in effect for Tulsa?", None, None, ""),
    ("What is the storm risk in Miami over the next 48 hours?", None, None, "")])
def test_facts_of_the_question(text, gust, rain, warning):
    found = ribut.stated(text)
    assert (found.gust_kmh, found.rain_mm, found.warning) == (gust, rain, warning)


def test_given_figures_are_scored_without_reading_anything():
    client = Typed({})
    body = ask("storm-alert", "Gusts of 118 km/h are forecast for Galway. How high is the storm risk?", client)
    assert (body["risk_score"], body["risk_level"], body["location"], body["precipitation_mm"]) == (0.85, "SEVERE", "Galway", None) and client.asked == []


def test_a_stated_warning_sets_the_floor():
    body = ask("storm-alert", "A High Wind Warning is in effect for Miami. What is the storm risk?", held())
    assert (body["risk_score"], body["decided_by"]) == (0.6, "the High Wind Warning in force")


# --- yes or no ---

@pytest.mark.parametrize(("question", "opening"), [
    ("Is a hurricane warning in force for Miami right now?", "Yes, a Hurricane Warning applies: the storm risk"),
    ("Is a tornado warning in force for Miami right now?", "No tornado warning was found in force: the storm risk"),
    ("Are there any storm alerts for Miami?", "Yes, a Hurricane Warning applies"),
    ("Is there an active storm warning for Miami?", "Yes, a Hurricane Warning applies"),
    ("Is there a hurricane watch for Miami?", "No hurricane watch was found in force"),
    ("Will gusts exceed 20 km/h in Miami tomorrow?", "Yes, the strongest gust is 30 km/h: the"),
    ("Will gusts exceed 40 km/h in Miami tomorrow?", "No, the strongest gust is 30 km/h: the"),
    ("Will gusts stay below 40 km/h in Miami tomorrow?", "Yes, the strongest gust"),
    ("Is there a storm risk in Miami?", "Yes, the storm risk"), ("How high is the storm risk in Miami?", "The storm risk")])
def test_the_answer_opens_with_what_was_asked(question, opening):
    notice = alert("Hurricane Warning", "Extreme", ends=(NOW + dt.timedelta(days=3)).isoformat())
    assert ask("storm-alert", question, held(nws=notice))["answer"].startswith(opening)
