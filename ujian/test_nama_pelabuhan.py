"""Which ports a question names, and what is said about one, two or none of them. The list of ports here is made up of a few rows in the shape of the source."""
import datetime as dt
import re

import pytest

from teras import katalog, nama_pelabuhan
from ujian.test_rizab import NOW, ask, daily

RULE = (katalog.live() | katalog.spare())["port-congestion"].entry["options"]
LIST = [("port1", "Rotterdam", "Netherlands", 9), ("port2", "Antwerp", "Belgium", 8), ("port3", "Los Angeles-Long Beach", "United States", 7),
        ("port4", "Vancouver", "Canada", 6),
        ("port5", "Vancouver", "United States", 2), ("port6", "London", "United Kingdom", 5), ("port7", "Melbourne", "Australia", 5),
        ("port8", "Victoria", "Malaysia", 4),
        ("port9", "Port Klang", "Malaysia", 9), ("port10", "Houston (US-TX)", "United States", 9), ("port11", "Shekou (Shenzhen)", "China", 3),
        ("port12", "Bar", "Montenegro", 1),
        ("port13", "Barcelona", "Spain", 9), ("port14", "Newcastle", "Australia", 5), ("port15", "New York-New Jersey", "United States", 9),
        ("port16", "Colombo", "Sri Lanka", 9)]
ROWS = [{"portid": key, "portname": name, "country": land, "lat": 10.0, "lon": 10.0, "LOCODE": {"port1": "NL RTM"}.get(key), "vessel_count_total": ships}
        for key, name, land, ships in LIST]


def listed(params, path, payload):
    """Answers like the source: IN and LIKE on the name, IN on the code."""
    where = params["where"]
    names = set(re.findall(r"'([^']*)'", "".join(re.findall(r"portname\) IN \(([^)]*)\)", where))))
    starts = re.findall(r"LIKE '([^']*)%'", where)
    codes = set(re.findall(r"'([^']*)'", "".join(re.findall(r"LOCODE IN \(([^)]*)\)", where))))
    return {"features": [{"attributes": row} for row in ROWS
                         if row["portname"].upper() in names or row["portname"].upper().startswith(tuple(starts) or "?") or row["LOCODE"] in codes]}


def port(question="", last=7, **more):
    return ask("port-congestion", {"question": question, **more} if question else more, {"portwatch-ports": listed, "portwatch-daily": daily(last)})


@pytest.mark.parametrize(("question", "name"), [
    ("Vessels held up at Rotterdam today?", "Rotterdam"), ("rotterdam harbour: how full is it", "Rotterdam"), ("STATUS OF ROTTERDAM PORT", "Rotterdam"),
    ("Colombo, any backlog this week?", "Colombo"), ("Backlog off Long Beach", "Los Angeles-Long Beach"), ("LA port backlog", "Los Angeles-Long Beach"),
    ("Houston anchorage queue", "Houston (US-TX)"), ("Shenzhen vessel queue", "Shekou (Shenzhen)"), ("New York/New Jersey backlog", "New York-New Jersey"),
    ("Klang berth queue", "Port Klang"), ("How full is the port of Bar?", "Bar"), ("Backlog at Newcastle Australia", "Newcastle"),
    ("Melbourne, Victoria berth queue", "Melbourne"),
    ("Any backlog at NLRTM?", "Rotterdam"), ("Port: Rotterdam. Metric: hours of wait", "Rotterdam")])
def test_a_port_is_found_by_the_names_in_the_list(question, name):
    assert port(question)["port"] == name


@pytest.mark.parametrize("question", ["Backlog at East London", "New London berth queue", "How full is the Panama Canal?", "Ships queue in the Suez Canal",
                                      "How long is the queue at the bar?"])
def test_part_of_a_longer_name_is_not_a_port(question):
    body = port(question)
    assert body["verdict"] == "insufficient_input" and "congestion_level" not in body


def test_a_port_that_begins_with_another_name_is_not_taken():
    assert all("Barcelona" not in port(text)["answer"] for text in ("How full is the port of Bar?", "Backlog at Barce"))
    assert not nama_pelabuhan.same({"portname": "Barcelona"}, "bar", RULE) and nama_pelabuhan.same({"portname": "Houston (US-TX)"}, "houston", RULE)


@pytest.mark.parametrize("question", ["Melbourne, Victoria berth queue", "Los Angeles or Long Beach: where is the queue worse?"])
def test_a_region_or_a_second_name_of_one_port_is_no_second_port(question):
    assert "ports" not in port(question)


@pytest.mark.parametrize(("question", "land"), [("How full is Vancouver?", "Canada"), ("How full is Vancouver, Washington?", "United States"),
                                                ("Vancouver BC backlog", "Canada"),
                                                ("Backlog at Vancouver, USA", "United States")])
def test_of_two_ports_with_one_name_the_country_decides(question, land):
    body = port(question)
    assert body["country"] == land and f"Vancouver ({land})" in body["answer"] and any("Other ports with this name" in note for note in body["limits"])


def test_ports_named_together_are_ranked():
    def table(params, path, payload):
        return daily(9 if "'port2'" in params["where"] else 7)
    body = ask("port-congestion", "Rotterdam or Antwerp: where is the queue worse?", {"portwatch-ports": listed, "portwatch-daily": table})
    assert body["port"] == "Antwerp" and [row["port"] for row in body["ports"]] == ["Antwerp", "Rotterdam"]
    assert body["answer"].startswith("Antwerp is the most congested of the 2") and body["wait_hours"] is None


def test_of_many_ports_the_first_four_are_read_and_the_rest_named():
    limits = port("Rank the queue at Rotterdam, Antwerp, Colombo, London, Barcelona and Foobarport")["limits"]
    assert "Not read: Barcelona." in limits and "Not in the list of ports: Foobarport." in limits


def test_a_second_port_that_is_not_listed_is_named():
    assert "Not in the list of ports: Foobarport." in port("Rotterdam or Foobarport: where is the queue worse?")["limits"]


@pytest.mark.parametrize(("question", "last", "start"), [
    ("Is Rotterdam congested?", 7, "No: "), ("Is Rotterdam congested?", 12, "Yes: "), ("Is Rotterdam congested?", 8, "Congestion at"),
    ("Is congestion at Rotterdam severe?", 10, "No: "), ("Is congestion at Rotterdam severe?", 12, "Yes: "), ("How congested is Rotterdam?", 12, "Congestion at")])
def test_yes_or_no_only_where_the_level_settles_it(question, last, start):
    assert port(question, last)["answer"].startswith(start)


def test_what_the_counts_cannot_say_is_said():
    assert port("Will there be a queue at Rotterdam next week?")["answer"].startswith("No forecast is made here")
    assert "do not show whether the port is closed" in port("Has a strike shut Rotterdam?")["answer"]


@pytest.mark.parametrize(("question", "said"), [("Is Rotterdam busier than a month ago?", "A month earlier it was 10.0"),
                                                ("Is Rotterdam busier than last month?", "A month earlier it was 10.0"),
                                                ("Is Rotterdam busier than last week?", "A week earlier it was 9.0")])
def test_an_earlier_week_or_month_is_a_comparison_and_not_the_day_asked(question, said):
    table = daily(12)
    for row in table["features"][7:14]:
        row["attributes"]["portcalls"] = 9
    body = ask("port-congestion", question, {"portwatch-ports": listed, "portwatch-daily": table})
    assert f"{said} calls a day, so it is busier now." in body["answer"] and " is " in body["answer"] and body["calls_per_day"] == 12


@pytest.mark.parametrize(("question", "wait"), [
    ("At Rotterdam 12 tankers wait and 6 are served per day. Hours?", 48), ("At Rotterdam 12 vessels are waiting and 8 ships berth per day. Hours?", 36)])
def test_a_rate_told_with_a_verb(question, wait):
    body = ask("port-congestion", question, {})
    assert body["wait_hours"] == wait and body["evidence"] == []


def test_one_request_names_only_words_of_the_question():
    asked = []

    def table(params, path, payload):
        asked.append(params["where"])
        return listed(params, path, payload)
    ask("port-congestion", "How full is Rotterdam?", {"portwatch-ports": table, "portwatch-daily": daily(7)})
    assert len(asked) == 1
    assert {held.rstrip("%") for held in re.findall(r"'([^']*)'", asked[0])} == {"ROTTERDAM", "PORT ROTTERDAM", "ROTTERDAM PORT", "ROTTERDAM (", "ROTTERDAM-"}
    assert nama_pelabuhan.literal("l'x") == "L''X" and NOW.tzinfo is dt.UTC


@pytest.mark.parametrize(("question", "wait", "level"), [
    ("Rotterdam: queue and hours, graded medium (from 20 h) or severe (from 50 h)?", None, "low"),
    ("Ships at Rotterdam face a wait of 30 hours. Call it moderate from 20 h and severe from 50 h. Which is it?", 30, "moderate"),
    ("Ships at Rotterdam face a wait of 60 hours. Call it moderate from 20 h and severe from 50 h. Which is it?", 60, "severe"),
    ("Ships at Rotterdam face a wait of 9 hours. Call it moderate from 20 h and severe from 50 h. Which is it?", 9, "low"),
    ("Ships at Rotterdam face a wait of 30 hours. Which level is it?", 30, "high")])
def test_limits_in_the_question_are_no_wait_and_grade_it(question, wait, level):
    body = port(question)
    assert (body["wait_hours"], body["congestion_level"]) == (wait, level) and ("limits in the question" in body["answer"]) is ("from 50 h" in question)


def test_ships_that_await_a_berth_are_a_queue():
    body = port("Grade Rotterdam: 14 box ships awaiting berths, yard dwell at 6 days")
    assert (body["vessels_waiting"], body["wait_hours"], body["congestion_level"]) == (14, 48, "high") and "A dwell of 6 days is stated as well." in body["answer"]


def test_counts_prove_nothing_about_containers():
    assert port("Does this prove that Rotterdam has no boxes stuck in the yard?")["answer"].startswith("No, ship calls alone cannot prove that")
    assert port("Yard occupancy at Rotterdam?")["answer"].endswith("Ship calls do not show dwell or berth use.")
    assert "do not show dwell" not in port("How full is Rotterdam?")["answer"]


def test_an_empty_anchorage_is_low_whatever_the_ship_calls():
    from ujian.test_rizab import PORTS, vessel
    held = {"portwatch-ports": PORTS, "portwatch-daily": daily(12), "ais-locations": {"features": [vessel(at, 60.0, 25.0) for at in range(6)]}}
    body = ask("port-congestion", "Ships queueing off Kotka?", held)
    assert (body["vessels_waiting"], body["wait_hours"], body["congestion_level"]) == (0, 0, "low") and body["as_of"] == f"{NOW:%Y-%m-%dT%H:%M:%SZ}"
    assert body["answer"].startswith("No ships wait at anchor at Kotka, so the average wait is 0 hours")
    held["ais-locations"] = {"features": [vessel(at, 60.0, 25.0, state=1) for at in range(6)]}
    assert ask("port-congestion", "Ships queueing off Kotka?", held)["congestion_level"] == "severe"


@pytest.mark.parametrize(("question", "waiting", "wait", "level"), [
    ("Seven ships at anchor at Rotterdam and berths clearing two a day. Hours?", 7, 84, "severe"),
    ("The queue is 9 ships at Rotterdam and 6 are handled per day.", 9, 36, "high"),
    ("The wait at Rotterdam climbed to 3 days", None, 72, "severe"),
    ("Is Rotterdam severe if the threshold for severe is a 2 day wait?", None, None, "low"),
    ("No ships are waiting at Rotterdam this morning. Grade it.", 0, 0, "low"), ("Are no ships waiting at Rotterdam?", None, None, "severe"),
    ("Rotterdam with a wait of 15 hours. Grade: low (<10 h), moderate (10-30 h), high (>30 h).", None, 15, "moderate")])
def test_figures_told_in_other_forms(question, waiting, wait, level):
    body = port(question, last=12 if "Are no" in question or "No ships" in question else 7)
    assert (body["vessels_waiting"], body["wait_hours"], body["congestion_level"]) == (waiting, wait, level)
