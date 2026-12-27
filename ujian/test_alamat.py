"""route-eta: which two places a sentence names, and where they are. Sources are typed in; no network."""
import time

import pytest
from test_rizab import BUILT, ENDS, ask, osrm

from servis import route_eta
from teras import alamat
from teras.tetapan import services


def row(name, lat, lon, land="GB", kind="PPL", people=1000):
    return {"name": name, "latitude": lat, "longitude": lon, "country_code": land, "country": land, "feature_code": kind, "population": people}


TOWNS = {"Big Ben": [row("Big Bend", 42.88, -88.2, "US")], "London": [row("London", 51.51, -0.13)], "Heathrow": [row("Heathrow", 28.77, -81.37, "US")],
         "Washington": [row("Washington D.C.", 38.9, -77.04, "US")], "New York City": [row("New York", 40.71, -74.01, "US")]}


def articles(*held):
    return {"query": {"pages": [{"index": index, "title": title} | ({"coordinates": [{"lat": lat, "lon": lon}]} if lat else {}) for index, title, lat, lon in held]}}


HILL, CLOCK, HORSE = (1, "Big Ben (hill)", -43.4, 171.7), (3, "Big Ben", 51.5, -0.12), (2, "Big Ben (horse)", None, None)


def street(**about):
    return {"features": [{"properties": about, "geometry": {"coordinates": [-122.08, 37.42]}}]}


def world(**more):
    return {"osrm": osrm(), "open-meteo-places": lambda params, path, payload: {"results": TOWNS.get(params["name"], [])}} | more


@pytest.mark.parametrize(("question", "pair"), [
    ("If I leave Chicago at 8am, when will I arrive in Detroit?", ("Chicago", "Detroit")),
    ("A truck leaves Denver at 6:30 am heading to Salt Lake City. ETA?", ("Denver", "Salt Lake City")),
    ("I'm in Austin, Texas and need to be in San Antonio. How long is the drive?", ("Austin, Texas", "San Antonio")),
    ("Route: Seattle -> Portland, ETA?", ("Seattle", "Portland")),
    ("NYC to Boston ETA", ("NYC", "Boston")), ("Washington, DC to Philadelphia, PA driving time", ("Washington, DC", "Philadelphia, PA")),
    ("I need to reach Melbourne from Sydney by car, how long?", ("Sydney", "Melbourne")),
    ("How far is Manchester from Liverpool by road, in miles?", ("Manchester", "Liverpool")), ("How far is Leeds from York?", ("Leeds", "York")),
    ("How far is it from Leeds to York?", ("Leeds", "York")), ("How long is the drive to Manchester?", None), ("How long is the trip to Leeds?", None)])
def test_the_two_ends_of_a_sentence(question, pair):
    assert route_eta.ends_in(question) == pair


def test_the_ends_of_a_long_text_are_searched_at_its_start_and_its_end():
    filler = "The parcel is blue and the box is heavy. " * 60
    asked = "How long is the drive from Paris to Lyon?"
    assert route_eta.ends_in(asked + " " + filler) == route_eta.ends_in(filler + asked) == ("Paris", "Lyon")
    assert route_eta.ends_in(filler + asked + " " + filler) is None   # in the middle of a long text it is not looked for


@pytest.mark.parametrize("part", ["leave a at b ", "I'm in a and ", "from a to ", "to a from ", "between a and ", "1,2,3,"])
def test_repetition_is_read_quickly(part):
    started = time.process_time()
    route_eta.ends_in((part * 8000)[:8000])
    assert time.process_time() - started < 0.5


@pytest.mark.parametrize(("written", "name"), [
    ("JFK", "John F. Kennedy"),
    ("LAX airport", "Los Angeles"), ("Heathrow Airport", "London Heathrow"), ("the Heathrow airport terminal 5", "London Heathrow"),
    ("Changi Airport", "Singapore Changi"), ("NYC", None), ("Heathrow", None), ("Xqzz Airport", None), ("airport", None), ("Big Ben", None)])
def test_airports(written, name):
    found = alamat.airport(written)
    assert (found and found.name.startswith(name)) if name else found is None


@pytest.mark.parametrize(("written", "town", "same"), [
    ("Boston", "Boston, Massachusetts, United States", True), ("London UK", "London, United Kingdom", True), ("Washington, DC", "Washington D.C., District of Columbia", True),
    ("New York City", "New York, New York", True), ("Big Ben", "Big Bend, Wisconsin", False), ("Heathrow Airport", "Heathrow, Florida", False)])
def test_a_town_is_taken_only_by_its_own_name(written, town, same):
    assert alamat.same_town(written, town) is same


def test_the_other_end_tells_which_landmark_is_meant():
    body = ask("route-eta", "ETA from Heathrow Airport to Big Ben by car", world(wikipedia=articles(CLOCK, HORSE, HILL)))
    assert body["duration"] == 3600 and body["destination_coordinates"] == [51.5, -0.12] and body["origin"] == "London Heathrow Airport"


def test_the_town_after_a_comma_places_a_landmark():
    body = ask("route-eta", {"origin": "Big Ben, London", "destination": "-43.0,171.0"}, world(wikipedia=articles(HILL, HORSE, CLOCK)))
    assert body["origin_coordinates"] == [51.5, -0.12]


def test_a_street_address_goes_to_the_map_and_never_to_another_name():
    asked = {"origin": "1600 Amphitheatre Parkway, Mountain View", "destination": "JFK"}
    body = ask("route-eta", asked, world(photon=street(housenumber="1600", street="Amphitheatre Parkway", city="Mountain View", country="United States")))
    assert body["origin"].startswith("1600 Amphitheatre Parkway, Mountain View") and body["duration"] == 3600
    assert ask("route-eta", asked, world(photon=street(name="Car park", city="Oslo")))["verdict"] == "insufficient_input"
    assert ask("route-eta", asked, world())["verdict"] == "source_unavailable"


def test_an_article_about_something_else_is_no_place():
    body = ask("route-eta", "ETA from JFK to Xqzz Tower Hall", world(wikipedia=articles((1, "London", 51.5, -0.12)), photon={"features": []}))
    assert body["verdict"] == "insufficient_input"
    assert ask("route-eta", "ETA from JFK to Xqzz Tower Hall", world(wikipedia=articles()))["verdict"] == "insufficient_input"   # the map search is down


def test_a_landmark_register_that_is_down_leaves_the_map_search():
    body = ask("route-eta", "ETA from JFK to Big Ben", world(photon=street(name="Big Ben", city="London", country="United Kingdom")))
    assert body["destination"] == "Big Ben, London, United Kingdom"


def test_coordinates_as_an_object():
    assert ask("route-eta", {"origin": '{"lat": 60.0, "lng": 25.0}', "destination": "[60.5, 25.5]"}, {"osrm": osrm()})["origin_coordinates"] == [60.0, 25.0]


@pytest.mark.parametrize(("question", "seconds"), [
    ("A van leaves Paris for Lyon averaging 90 km/h over 465 km. ETA?", 18600),
    ("How long is a 300 mile drive at 60 mph?", 18000), ("I drive 1,200 km at 100 kph. How long?", 43200)])
def test_distance_and_speed_of_the_question(question, seconds):
    body = ask("route-eta", question, {})
    assert (body["duration"], body["confidence"], body["evidence"]) == (seconds, 0.99, [])


@pytest.mark.parametrize("more", ["The limit is 100 km/h.", "It is 88 km.", "At 90 km/h or 100 km/h over 465 km.", "At 0 km/h over 5 km."])
def test_figures_that_do_not_make_a_pair_change_nothing(more):
    assert ask("route-eta", f"How long is the drive {ENDS}? {more}", {"osrm": osrm()})["duration"] == 3600


def test_the_reserve_names_what_it_replaces():
    assert BUILT["route-eta"].entry["replaces"] in {entry["name"] for entry in services()}


CITIES = {"London": [row("London", 51.51, -0.13, people=8961989)], "Park": [row("Park", 39.1, -100.3, "US", people=150)], "Heathrow": TOWNS["Heathrow"]}


def cities(**more):
    return world(**({"open-meteo-places": lambda params, path, payload: {"results": CITIES.get(params["name"], [])}} | more))


@pytest.mark.parametrize("written", ["central London", "Central London", "the centre of London", "city center of London", "Inner London"])
def test_the_middle_of_a_city_is_the_city(written):
    body = ask("route-eta", f"How long does it take to get from Heathrow to {written} by car?", cities())
    assert body["destination_coordinates"] == [51.51, -0.13] and body["origin"].startswith("London Heathrow Airport")


def test_central_park_is_not_the_town_of_park():
    body = ask("route-eta", "ETA from JFK to Central Park", cities(wikipedia=articles((1, "Central Park", 40.78, -73.97))))
    assert body["destination"] == "Central Park"


def test_a_park_near_the_town_of_park_is_still_the_park():
    body = ask("route-eta", {"origin": "39.0,-98.0", "destination": "Central Park"}, cities(wikipedia=articles((1, "Central Park", 39.5, -98.5))))
    assert body["destination_coordinates"] == [39.5, -98.5]


NAMES = {"Boston": [row("Boston", 42.36, -71.06, "US", people=650000), row("Boston", 52.97, -0.03, people=45000)],
         "Manchester": [row("Manchester", 53.48, -2.24, people=550000), row("Manchester", 43.0, -71.45, "US", people=115000)],
         "Central Park": [row("Central Park", 46.97, -123.69, "US", people=2685)], "New York": [row("New York", 40.71, -74.01, "US", people=8000000),
                      row("New York", 53.08, -0.14)],
         "Paris": [row("Paris", 48.85, 2.35, "FR", people=2100000)]}


@pytest.mark.parametrize(("question", "ends"), [
    ("ETA from Boston to Manchester", ([42.36, -71.06], [43.0, -71.45])), ("ETA from Manchester to Boston", ([43.0, -71.45], [42.36, -71.06])),
    ("ETA from JFK to Central Park", ([40.639447, -73.779317], [40.78, -73.97])), ("ETA from Paris to New York", ([48.85, 2.35], [40.71, -74.01])),
    ("ETA from Boston to Manchester, GB", ([52.97, -0.03], [53.48, -2.24]))])
def test_of_two_places_with_one_name_the_one_within_reach_is_meant(question, ends):
    """Boston to Manchester, GB starts at the English Boston: the other one is over the sea."""
    held = world(wikipedia=articles((1, "Central Park", 40.78, -73.97)), **{"open-meteo-places": lambda params, path, payload: {"results": NAMES.get(params["name"], [])}})
    body = ask("route-eta", question, held)
    assert [[round(part, 2) for part in body[key]] for key in ("origin_coordinates", "destination_coordinates")] == [[round(part, 2) for part in end] for end in ends]


def test_every_airport_known_by_a_plain_name_is_in_the_file():
    for name, code in BUILT["route-eta"].entry["options"]["airport_names"].items():
        row = alamat.airports()[code]
        assert name.removesuffix("airport") in alamat.cuaca.fold(row["name"] + row["town"]) or name == "klia"


def test_the_airport_of_a_city_is_not_the_one_of_its_neighbour():
    assert alamat.airport("Mumbai Airport").name.startswith("Chhatrapati Shivaji") and alamat.airport("Navi Mumbai Airport").name.startswith("Navi Mumbai")


@pytest.mark.parametrize(("title", "people", "where"), [
    ("White House", 13000, [38.9, -77.04]), ("White House", 500000, [36.47, -86.65]), ("White House Farm", 13000, [36.47, -86.65])])
def test_a_small_town_gives_way_to_the_landmark_of_its_name(title, people, where):
    towns = lambda params, path, payload: {"results": [row("White House", 36.47, -86.65, "US", people=people)] if params["name"] == "White House" else []}  # noqa: E731
    pages = articles((1, title, 38.9, -77.04))
    body = ask("route-eta", {"origin": "38.90,-77.01", "destination": "the White House"}, world(**{"open-meteo-places": towns, "wikipedia": pages}))
    assert body["destination_coordinates"] == where


def test_a_landmark_register_that_is_down_leaves_the_small_town():
    towns = {"results": [row("White House", 36.47, -86.65, "US")]}
    assert ask("route-eta", {"origin": "38.90,-77.01", "destination": "White House"}, world(**{"open-meteo-places": towns}))["destination_coordinates"] == [36.47, -86.65]
