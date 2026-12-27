"""route-eta: the two routing engines, the way of moving, the roads, the distance and the hour of arrival."""
import json

import pytest
from test_rizab import ENDS, ask, osrm

HERE = "from 60.0,25.0 to 60.5,25.5"


def way(seconds=3000, km=80.0, ferry=False, roads=((["I 90 West", "Kennedy"], 50.0), (["Side Street"], 2.0), (["I 190"], 28.0))):
    steps = [{"street_names": names, "length": length, "time": 1} for names, length in roads] + [{"length": 0.0, "time": 0}]
    return {"trip": {"summary": {"time": seconds + 0.4, "length": km, "has_ferry": ferry}, "legs": [{"maneuvers": steps}]}}


def refused(code):
    return {"error_code": code, "error": "x", "status_code": 400}


def test_valhalla_is_asked_first_and_osrm_is_left_alone():
    body = ask("route-eta", f"How long is the drive {HERE}?", {"valhalla": way(), "osrm": osrm()})
    assert (body["duration"], body["distance_km"], body["engine"]) == (3000, 80.0, "Valhalla") and len(body["evidence"]) == 1
    assert "Valhalla on data © OpenStreetMap" in body["limits"][-1]


@pytest.mark.parametrize(("valhalla", "seconds", "engine"), [
    (None, 3600, "OSRM"), (refused(154), 3600, "OSRM"), (way(ferry=True, seconds=5000), 3600, "OSRM"), (way(ferry=True), 3000, "Valhalla"), (refused(100), 3600, "OSRM")])
def test_when_osrm_takes_over(valhalla, seconds, engine):
    body = ask("route-eta", f"How long is the drive {HERE}?", {"valhalla": valhalla, "osrm": osrm()})
    assert (body["duration"], body["engine"]) == (seconds, engine)


def test_a_ferry_way_stands_when_osrm_is_down():
    body = ask("route-eta", f"How long is the drive {HERE}?", {"valhalla": way(ferry=True)})
    assert body["duration"] == 3000 and any("ferry or shuttle train is on the way" in line for line in body["limits"])


@pytest.mark.parametrize("code", [170, 171, 442])
def test_no_road_joins_the_ends(code):
    body = ask("route-eta", f"How long is the drive {HERE}?", {"valhalla": refused(code), "osrm": osrm()})
    assert body["verdict"] == "no_route" and body["duration"] is None


@pytest.mark.parametrize(("question", "mode", "word"), [
    ("How long does it take to walk", "pedestrian", "walking"), ("How long on foot", "pedestrian", "walking"), ("How long is the bike ride", "bicycle", "cycling"),
    ("How long is the drive", "auto", "driving"), ("Is it quicker to walk or drive", "auto", "driving"), ("How long by train", "auto", "driving")])
def test_the_way_of_moving(question, mode, word):
    seen = []

    def reply(params, path, payload):
        seen.append(json.loads(params["json"]))
        return way()

    body = ask("route-eta", f"{question} {HERE}?", {"valhalla": reply})
    assert seen[0]["costing"] == mode and body["answer"].startswith(f"The {word} time from ")
    assert all(end["search_cutoff"] == 5000 for end in seen[0]["locations"])


def test_a_walk_never_gets_the_time_of_a_car():
    asked = f"How long does it take to walk {HERE}?"
    assert ask("route-eta", asked, {"osrm": osrm()})["verdict"] == "source_unavailable"
    far = ask("route-eta", asked, {"valhalla": refused(154), "osrm": osrm()})
    assert far["verdict"] == "no_route" and "longer than the routing engine computes for walking" in far["answer"]


def test_the_roads_are_named_when_asked():
    assert ask("route-eta", f"Which route is fastest {HERE}?", {"valhalla": way()})["answer"].endswith("over 80 km, by I 90 and I 190.")
    plain = ask("route-eta", f"How long is the drive {HERE}?", {"valhalla": way()})
    assert "I 90" not in plain["answer"] and plain["main_roads"] == ["I 90", "I 190"]


def test_miles_are_told_when_the_distance_is_asked():
    assert "80 km (50 miles)" in ask("route-eta", f"How far is it {HERE}?", {"valhalla": way()})["answer"]
    assert "miles" not in ask("route-eta", f"How long is the drive {HERE}?", {"valhalla": way()})["answer"]


@pytest.mark.parametrize(("question", "told"), [
    (f"If I leave at 8am, when will I arrive {HERE}?", "leaving at 8:00 am you arrive at about 8:50 am, by the clock of that place"),
    (f"When do I get there if I depart at 23:30 {HERE}?", "leaving at 23:30 you arrive at about 00:20 1 day later"),
    (f"What time should I leave to arrive by 6:30 pm {HERE}?", "to arrive at 6:30 pm leave at about 5:40 pm"),
    (f"When must I set off to be there by 12:10 am {HERE}?", "to arrive at 12:10 am leave at about 11:20 pm 1 day earlier")])
def test_the_hour(question, told):
    assert told in ask("route-eta", question, {"valhalla": way()})["answer"]


@pytest.mark.parametrize("question", [
    f"How long is the drive {ENDS} leaving at 8am?", f"When do I arrive if I leave at 8 {HERE}?", f"When do I arrive if I leave at 13 pm {HERE}?"])
def test_no_hour_when_none_is_asked_or_it_is_unclear(question):
    assert "clock" not in ask("route-eta", question, {"valhalla": way()})["answer"]


def test_the_hour_names_the_town_whose_clock_it_is():
    from test_alamat import world
    body = ask("route-eta", {"origin": "JFK", "destination": "60.5,25.5", "question": "I leave at 14:00; when do I arrive?"}, world(valhalla=way()))
    assert "you arrive at about 14:50, by the clock of John F" in body["answer"]


def test_a_shuttle_train_counts_as_a_ferry():
    train = way(seconds=5000)
    train["trip"]["legs"][0]["maneuvers"][1]["type"] = 28
    assert ask("route-eta", f"How long is the drive {HERE}?", {"valhalla": train, "osrm": osrm()})["engine"] == "OSRM"
