"""route-eta: the figures that a question brings with it. A journey the question times itself is added up, not looked up."""
import pytest
from test_jalan import HERE, way
from test_rizab import ask

from teras import tiba

NO_MAP = {}


@pytest.mark.parametrize(("question", "seconds"), [
    ("The drive normally takes 80 minutes and current traffic adds 25 minutes. How long is it?", 6300),
    ("The usual travel time is 50 minutes but an accident causes a delay of 15 minutes. New ETA?", 3900),
    ("The route is 240 km long and the average speed is 80 km/h. A 30 minute rest stop is planned. How long will the trip take?", 12600),
    ("Leg 1 takes 1 h 20 min and leg 2 takes 45 min with a 15 min transfer. What is the total travel time?", 8400),
    ("The first leg takes 45 min and the second leg takes 45 min. Total travel time?", 5400),
    ("Estimated driving time is 5 hours and 30 minutes, with two 15-minute breaks. Total?", 21600),
    ("Rush hour makes the 40 minute drive 25% longer. How long is it?", 3000),
    ("The bypass saves 10 minutes on a drive that takes an hour and a half. How long is it?", 4800),
    ("Typical time is 35 minutes without traffic, 55 minutes with current traffic. ETA?", 3300),
    ("A truck is now 120 miles from Houston, moving at 60 mph. What is its ETA?", 7200),
    ("A truck has driven 120 miles of a 300 mile route at 60 mph. How long until it arrives?", 10800),
    ("A train covers 300 km in 2 hours 30 minutes with a 10 minute delay. How long is the trip?", 9600),
    ("The bus leaves Penang at 8:00 and arrives in Kuala Lumpur at 12:30. How long is the journey?", 16200),
    ("By sea at 14 knots, distance 10,500 nautical miles: how many days?", 2700000),
    ("A ferry covers 185.2 km at 20 knots. How long is the trip?", 18000),                 # 20 knots = 37.04 km/h; both units, so the length of the
    ("A ship sails 100 nautical miles at 37.04 km/h. How long is the trip?", 18000)])      # nautical mile no longer cancels out
def test_the_journey_is_added_up(question, seconds):
    body = ask("route-eta", question, NO_MAP)
    assert (body["duration"], body["confidence"], body["evidence"]) == (seconds, 0.99, [])


@pytest.mark.parametrize(("question", "told"), [
    ("It is now 2:30 PM. The drive normally takes 80 minutes, traffic adds 25 minutes. When do I arrive if I leave now?", "leaving at 2:30 pm you arrive at about 4:15 pm"),
    ("Google Maps shows 45 minutes. If I depart at 6:10 pm, what time do I arrive?", "leaving at 6:10 pm you arrive at about 6:55 pm"),
    ("A truck left at 9:15 AM and is now 120 miles from Houston at 60 mph. It is now 11:30 AM. ETA?", "counted from 11:30 am you arrive at about 1:30 pm")])
def test_the_hour_of_arrival_follows_from_the_stated_time(question, told):
    assert told in ask("route-eta", question, NO_MAP)["answer"].lower()


def test_the_hour_a_truck_left_does_not_time_the_rest_of_its_way():
    assert "arrive at" not in ask("route-eta", "A truck left at 9:15 AM and is now 120 miles from Houston at 60 mph. ETA?", NO_MAP)["answer"]


@pytest.mark.parametrize(("hour", "lead"), [("8:55 am", "Yes, the"), ("8:30 am", "No, the")])
def test_a_deadline_is_answered(hour, lead):   # the recorded way takes 50 minutes
    body = ask("route-eta", f"If I leave at 8:00 am can I be there by {hour} {HERE}?", {"valhalla": way()})
    assert body["answer"].startswith(lead) and "you arrive at about 8:50 am" in body["answer"]


@pytest.mark.parametrize(("more", "seconds"), [
    ("with a 30 minute lunch stop", 4800), ("if traffic makes it 20% longer", 3600), ("at an average of 100 km/h", 2880), ("with two 10-minute breaks", 4200)])
def test_what_the_question_adds_to_a_way_on_the_map(more, seconds):
    assert ask("route-eta", f"How long is the drive {HERE} {more}?", {"valhalla": way()})["duration"] == seconds


@pytest.mark.parametrize(("more", "named"), [
    ("I left 2 hours ago.", "2 hours"), ("It took 45-60 minutes last week.", "45-60 minutes"), ("I stop for a 15 minute break every 2 hours.", "2 hours"),
    ("The tank is 40% full.", "40%"), ("One route takes 40 minutes, another route takes 50 minutes.", "40 min")])
def test_a_figure_with_no_clear_part_is_named_and_not_used(more, named):
    body = ask("route-eta", f"How long is the drive {HERE}? {more}", {"valhalla": way()})
    assert body["duration"] == 3000 and body["confidence"] == 0.5 and named in body["limits"][0]


def test_a_limit_in_the_question_is_no_journey_time():
    assert tiba.read("Can I drive it in 3 hours?") == tiba.Own() and tiba.read("How long is the drive from Paris to Lyon?") == tiba.Own()


def test_a_flight_is_an_estimate_by_air_and_seeks_no_namesake():
    body = ask("route-eta", {"question": "How long is the flight?", "origin": "LHR", "destination": "JFK"}, NO_MAP)
    assert body["answer"].startswith("The flight time") and 6 * 3600 < body["duration"] < 8 * 3600 and body["confidence"] == 0.5


@pytest.mark.parametrize(("question", "told"), [
    (f"How long is the drive {HERE}?", "is about 50 minutes (3,010 seconds)"), (f"What is the driving time in seconds {HERE}?", "is 3,010 seconds (about 50 minutes)"),
    ("At 60 mph over 90 miles, how long is the trip?", "The trip takes 1 hour 30 minutes (5,400 seconds): 90 miles at 60 mph.")])
def test_hours_come_first_unless_seconds_are_asked_for(question, told):
    assert told in ask("route-eta", question, {"valhalla": way(seconds=3010)})["answer"]
