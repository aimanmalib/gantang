"""Shapes of question the node asks in its epochs, in words of our own: monitor logs, AIS reports, single filings, stretches of day-ahead prices, two texts. No network."""
import asyncio
import datetime as dt
from zoneinfo import ZoneInfo

import pytest

from app import run
from servis import company_register, filing_watch
from teras import failan, identiti, katalog, laporanais, pasarzon, pemantau, ribut, syarikat, tempoh
from teras.klien import SourceDown
from ujian.test_soalan_nod_7 import said
from ukur.gerbang import alike
from ukur.rakaman import Replay

LIVE = katalog.live()
BERLIN = ZoneInfo("Europe/Berlin")
TODAY = dt.date(2026, 12, 30)


def asked(service, question, **params):
    return asyncio.run(run(LIVE[service], {"question": question, **params}, Replay(service)))


# --- endpoint-health: a monitor's log ---

NODES = "A pair of nodes serves the site. During one 24-hour day node A was unreachable 64 minutes, node B 38 minutes; both together 6 minutes. "


@pytest.mark.parametrize("question, uptime, met", [
    (NODES + "It is down if both are unreachable. Promised: 99.9%.", 99.5833, False),
    (NODES + "It is down if both are unreachable. Promised: 99.5%.", 99.5833, True),
    (NODES + "It is down whenever either is unreachable.", 93.3333, None)])
def test_two_servers_that_share_a_service(question, uptime, met):
    _, up, _, kept = pemantau.read(question)
    assert float(up) == pytest.approx(uptime, abs=1e-4) and kept is met


@pytest.mark.parametrize("question", [
    NODES + "What is the uptime?",   # nothing says when the service is down
    NODES.replace("together 6", "together 46") + "It is down if both are unreachable.",   # more together than B alone
    NODES + "It is down if both are unreachable. A third node was offline 12 minutes."])
def test_a_log_that_does_not_add_up_is_not_read(question):
    assert pemantau.read(question) is None


QUORUM = "cdn.marlow.example gets one check per minute from four regions, over 48 hours. {} Rule: down when at least 2 regions fail. We promised 99.9%."


def test_minutes_count_only_when_enough_regions_failed():
    sentence, up, _, met = pemantau.read(QUORUM.format("For 51 minutes only one region was down; for 12 minutes two or more regions were down."))
    assert float(up) == pytest.approx(100 - 1200 / 2880, abs=1e-6) and met is False and "12 of 2,880 minutes" in sentence
    assert pemantau.read(QUORUM.format("For 51 minutes one or more regions were down.")) is None   # in how many did two fail?


def test_probes_are_added_up_over_the_places():
    body = said("endpoint-health", "How available was api.marlow.example over the last 24 hours? Tokyo 200 probes, 2 failed, handshake 140 ms; "
                "New York 300 probes, 1 failed, handshake 35 ms; Paris 100 probes, 0 failed, handshake 22 ms. Which region is slowest?")
    assert body["uptime_pct"] == 99.5 and "3 of 600" in body["answer"] and "slowest place is Tokyo at 140 ms" in body["answer"]
    assert pemantau.read("Tokyo 200 probes, 201 failed; Paris 100 probes, 0 failed. Uptime?") is None


def test_an_endpoint_that_flips_is_degraded():
    assert pemantau.read("Every probe alternates between 200 and 503. What is its state?")[0].startswith("Degraded")
    assert pemantau.read("Every probe alternates between 200 and 204. What is its state?") is None


# --- vessel-position: reports in the question ---

LOG = ("At 2025-11-02 08:14:10 UTC, NORDLYS (MMSI 257301000) reported position 62.4711, 6.1520, "
       "speed over ground 14.3 kn, course over ground 211.0 degrees, heading 214 degrees. "
       "At 2025-11-02 08:20:10 UTC, HAVILA (MMSI 257302000) reported position 62.1000, 5.9000, "
       "speed over ground 0.1 kn, course over ground 12.0 degrees, heading 190 degrees.")


def test_only_the_ship_that_is_asked_is_told():
    text, row, figures = laporanais.read(f"Tell me heading and course of HAVILA. Do they match? {LOG}", "HAVILA")
    assert row["heading_deg"] == 190 and figures["heading_minus_course_deg"] == 178 and "do not match" in text and "lies still" in text
    assert "They match: 3°" in laporanais.read(f"Tell me heading and course of NORDLYS. Do they match? {LOG}", "NORDLYS")[0]
    assert laporanais.read(f"How fast is SOLVIK moving? {LOG}", "SOLVIK") is None


def test_a_field_the_report_leaves_out_is_said_to_be_missing():
    question = ('What is the call sign and the IMO number of MMSI 257302000? {"reports":[{"time_utc":"2025-11-02 08:14:10 UTC","mmsi":257301000,"name":"NORDLYS",'
                '"call_sign":"LHCW"},'
                '{"time_utc":"2025-11-02 09:14:10 UTC","mmsi":257302000,"name":"HAVILA","call_sign":"LFGH","imo":"n/r","lat":"62.1","lon":"5.9"}]}')
    text, row, _ = laporanais.read(question)
    assert "call sign LFGH" in text and "does not give the IMO number" in text and "imo" not in row and "LHCW" not in text


def test_age_and_time_to_go_are_worked_out_from_the_report():
    text, _, figures = laporanais.read("MV Quiet Heron MMSI 419000111: AIS at 2026-11-04 06:00 UTC position 10.500,79.900, "
                                       "speed 9.0 kn, heading 12 degrees, "
                                       "declared destination Colombo (6.95,79.85); checked at 2026-11-04 08:30 UTC. Is the data current and how many hours to "
                                       "Colombo?", "MV Quiet Heron")
    assert figures["age_minutes"] == 150 and "not current" in text and figures["distance_nm"] == pytest.approx(213.0, abs=0.5)   # 3.55 degrees of latitude
    assert figures["hours_to_go"] == pytest.approx(figures["distance_nm"] / 9, abs=0.1)


def test_whole_numbers_need_their_divisors():
    raw = "ASTER BAY sends whole numbers{}. MMSI 563112233, 2026-12-21, UTC: 04:16:00 SOG=101 COG=1795 LAT=1490000 LON=62400500. Speed?"
    assert laporanais.read(raw.format(": divide SOG and COG by 10, and LAT and LON by 600,000"), "ASTER BAY")[1]["speed_knots"] == 10.1
    assert laporanais.read(raw.format(""), "ASTER BAY") is None


# --- filing-watch: one filing ---

ROWS = [{"form": "10-K", "filingDate": "2026-02-10", "reportDate": "2025-12-31", "accessionNumber": "0000000001-26-000001"},
        {"form": "10-Q", "filingDate": "2026-08-04", "reportDate": "2026-06-28", "accessionNumber": "0000000001-26-000002"},
        {"form": "10-Q", "filingDate": "2026-11-03", "reportDate": "2026-09-27", "accessionNumber": "0000000001-26-000003"}]


def test_the_newest_filing_up_to_a_day_and_for_a_period():
    assert failan.newest(ROWS, ["10-Q"], TODAY)["filingDate"] == "2026-11-03"
    assert failan.newest(ROWS, ["10-Q"], dt.date(2026, 10, 1))["filingDate"] == "2026-08-04"
    assert failan.newest(ROWS, ["10-Q"], TODAY, dt.date(2026, 6, 30))["filingDate"] == "2026-08-04"   # a quarter of 13 weeks
    assert failan.newest(ROWS, ["10-Q"], TODAY, dt.date(2026, 3, 31)) is None
    assert "for the fiscal year ended 2025-12-31 (accession 0000000001-26-000001)" in failan.told("Fenmark Inc", ROWS[0])


@pytest.mark.parametrize("question, day", [("How did it stand as of 15 September 2026?", dt.date(2026, 9, 15)),
                                           ("How did it stand as of November 2026?", dt.date(2026, 11, 30)),
                                           ("What was filed on 15 September 2026?", None)])
def test_the_day_a_question_looks_from(question, day):
    assert failan.as_of(question, TODAY) == day


def test_a_year_up_to_a_day_is_a_period_and_a_fiscal_year_is_not():
    held = failan.up_to("10-K reports sent in over the year to 20 December 2026", TODAY)
    assert (held.start, held.end) == (dt.date(2025, 12, 20), dt.date(2026, 12, 20))
    assert failan.up_to("a 10-K about the fiscal year ended 20 December 2026", TODAY) is None


def test_how_many_is_no_question_about_the_latest():
    assert failan.wants("When was the latest 10-K filed?") and not failan.wants("How many 10-K filings has it filed?")


def test_a_month_named_twice_is_one_month():
    text = "8-K filings since Oct 2025"
    assert tempoh.in_months(f"{text} since Oct 2025", TODAY) == tempoh.in_months(text, TODAY)


def test_the_reply_names_the_filing():
    body = asked("filing-watch", "As of 2026-09-15, what fiscal year is covered by the newest annual report (10-K) from Microsoft, and when did it come in?",
                 entity="Microsoft Corporation")
    assert "2026-07-29" in body["answer"] and "fiscal year ended 2026-06-30" in body["answer"] and body["latest"][0]["form"] == "10-K"


# --- grid-price: more than one interval ---

def quarters(day, prices):
    first = dt.datetime.combine(day, dt.time(), BERLIN).astimezone(dt.UTC)
    return {first + dt.timedelta(minutes=15 * at): price for at, price in enumerate(prices)}


def test_an_hour_needs_all_its_quarters():
    day = dt.datetime(2026, 12, 3, tzinfo=BERLIN)
    held = pasarzon.by_hour(quarters(day.date(), [1, 2, 3, 6, 10, 10, 10]), day)
    assert list(held.values()) == [3]


@pytest.mark.parametrize("day, hours", [(dt.date(2026, 3, 29), 23), (dt.date(2026, 10, 25), 25), (dt.date(2026, 12, 3), 24)])
def test_days_on_which_the_clocks_change(day, hours):
    assert pasarzon.whole_day(dt.datetime.combine(day, dt.time(), BERLIN)) == hours


def test_a_price_beside_the_mean_of_its_day():
    question = "Was it above the day's average?"
    assert pasarzon.beside(question, 90, 80).startswith(", above") and pasarzon.beside(question, 70, 80).startswith(", below")
    assert pasarzon.beside("What did it cost?", 90, 80) == "" and pasarzon.beside(question, 90, None) == ""


def test_hours_in_local_time_and_in_utc():
    day = dt.datetime(2026, 12, 3, tzinfo=BERLIN)
    assert pasarzon.between("the average from 07:00 to 11:00", day)[0].hour == 6 and pasarzon.between("the average from 07:00 to 11:00 UTC", day)[0].hour == 7
    assert pasarzon.between("the average of zones from 3 to 5", day) is None


def test_the_cheapest_stretch_and_a_quarter_hour():
    body = asked("grid-price", "Which four consecutive hours were cheapest for day-ahead electricity in the Netherlands on 6 December 2026?", node_or_zone="Netherlands")
    assert "4-hour stretch" in body["answer"] and body["value"] == pytest.approx(215.3931, abs=1e-3)
    body = asked("grid-price", "Price for the 15-minute interval starting 2026-06-03T17:30:00Z in Austria (AT)?", node_or_zone="AT", interval_start="2026-06-03T17:30:00Z")
    assert body["value"] == 156.29 and body["confidence"] > 0.8


@pytest.mark.parametrize("place", ["Sweden", "Italy", "northern Italy"])
def test_an_area_that_is_not_served_gets_no_price(place):
    body = said("grid-price", f"What did day-ahead power cost in {place} at noon on 5 March 2026?", node_or_zone=place)
    assert body["verdict"] == "insufficient_input" and body.get("value") is None


# --- storm-alert, text-overlap, company-enrich ---

WARNING = "Dayton, Ohio has a Severe Thunderstorm Warning from 1:10 PM to 1:55 PM. The race starts at {}. Will it still be in force?"


@pytest.mark.parametrize("hour, kept, start", [("1:30 PM", True, "Yes"), ("1:55 PM", False, "No"), ("3:00 PM", False, "No"), ("12:45 PM", False, "No")])
def test_a_warning_against_the_time_that_is_asked(hour, kept, start):
    told = ribut.in_effect(WARNING.format(hour))
    assert told[0] is kept and told[1].startswith(start)


@pytest.mark.parametrize("question", [WARNING.format("3:00 PM tomorrow"), WARNING.format("3"), "Will a Tornado Warning still be active at 3:00 PM?"])
def test_times_that_do_not_settle_it_are_not_judged(question):
    assert ribut.in_effect(question) is None


def test_days_in_the_field_for_hours():
    assert ribut.days_ahead("a windstorm over the next 4 days") == 4 and ribut.days_ahead("a windstorm over the next 4 hours") is None


OLD, NEW = "Marlow Mill is an old bakery with modern ovens in town.", "Marlow Mill is a modern bakery with old ovens in town."


def test_words_that_changed_places_change_the_meaning():
    assert said("text-overlap", f"Has text B kept the meaning of A? A: {OLD} B: {NEW}")["verdict"] == "meaning_changed"
    assert said("text-overlap", f"Did B copy A? A: {OLD} B: {NEW}")["verdict"] != "meaning_changed"
    assert said("text-overlap", f"Has text B kept the meaning of A? A: {OLD} B: {OLD}")["verdict"] != "meaning_changed"


def test_one_text_after_a_question_is_not_two_texts():
    body = said("text-overlap", f"Is this copied from somewhere? Submission: {OLD}")
    assert body["verdict"] == "insufficient_input"


def test_legal_forms_that_mean_the_same():
    assert identiti.without_form("Fenmark Holding Inc.") and identiti.without_form("Fenmark") is None
    assert syarikat.form("Fenmark S.p.A.") == syarikat.form("Fenmark SPA") and syarikat.form("Fenmark S.p.A.") != syarikat.form("Fenmark S.r.l.")


def test_a_company_that_no_register_answers_for_has_no_legal_name():
    class Dead(Replay):
        async def _http(self, method, url, headers, body):
            raise SourceDown("not asked")

    body = asyncio.run(run(LIVE["company-enrich"], {"question": "Give the legal entity name of Leonardo S.p.A.", "company": "Leonardo S.p.A."}, Dead("company-enrich")))
    assert body["confidence"] < 0.5 and not body.get("legal_entity")


def test_one_failed_search_does_not_cost_the_answer():
    class Once(Replay):
        async def _http(self, method, url, headers, body):
            if "keysTyped=Microsoft+Corporation" in url or "keysTyped=Microsoft%20Corporation" in url:
                raise SourceDown("500")
            return await super()._http(method, url, headers, body)

    question = "As of 2026-09-15, when was the latest 10-K of Microsoft filed?"
    body = asyncio.run(run(LIVE["filing-watch"], {"question": question, "entity": "Microsoft Corporation"}, Once("filing-watch")))
    assert "2026-07-29" in body["answer"]


def test_a_record_is_compared_key_by_key():
    body = {"latest": [{"form": "10-K", "filingDate": "2026-07-29"}, {"form": "10-Q", "filingDate": "2026-04-29"}]}
    assert alike(body["latest"], {"form": "10-K"}) and not alike(body["latest"], {"form": "10-Q"}) and not alike(None, {"form": "10-K"}) and not alike([], {"form": "10-K"})
    assert not alike(body["latest"], {"form": "10-K", "accessionNumber": "1"}) and alike(None, None) and not alike(0, None) and not alike(1, True)


@pytest.mark.parametrize("question", ["Was it cheaper than the day's average?", "Was it more expensive than that day's average?"])
def test_cheaper_and_dearer_compare_too(question):
    assert "below" in pasarzon.beside(question, 70, 80)


def test_the_accession_number_of_a_filing_is_no_count():
    assert failan.wants("Give the accession number of the newest 8-K.") and not failan.wants("Give the number of the 8-K filings.")


def test_a_ship_named_after_the_time_and_a_question_after_the_second_text():
    question = "At 2026-05-04 11:02 UTC MV SOLVIK (MMSI 259123000) was at 59.9012, 10.7123, speed 7.4 knots. How fast is SOLVIK?"
    assert laporanais.read(question, "SOLVIK")[1]["name"] == "MV SOLVIK"
    body = said("text-overlap", "A: The red barn stands beside the wide river. B: The wide barn stands beside the red river. Does B keep the same meaning?")
    assert body["verdict"] == "meaning_changed"


@pytest.mark.parametrize("words, first, last", [("from 8 am to noon", 7, 11), ("from noon to 3 pm", 11, 14), ("between midnight and 6 am", 23, 5),
                                                ("from 18:00 to midnight", 17, 23)])
def test_noon_and_midnight_are_times(words, first, last):
    held = pasarzon.between(f"mean price {words}", dt.datetime(2026, 12, 7, tzinfo=BERLIN))
    assert [at.hour for at in held] == [first, last] and held[1] > held[0]


def test_hours_in_a_row_before_the_word_that_ranks_them():
    held = pasarzon.SWAPPED.search("Which six hours in a row were dearest in Austria?")
    assert held["count"] == "six" and held["high"] == "dearest" and not held["low"]


def test_a_span_of_hours_that_is_not_read_gets_no_mean_of_the_day():
    body = said("grid-price", "Give me the average for Poland, 14 to 18 h, on 8 December 2026", node_or_zone="Poland")
    assert body["verdict"] == "insufficient_input" and body.get("value") is None


def test_a_longer_name_is_another_ship():
    log = "At 2026-07-01 10:00 UTC KESTREL (MMSI 235000001) was at 50.1, -1.2, speed 11 knots, course 200."
    assert laporanais.read(f"{log} Is KESTREL BAY moving?", "KESTREL BAY") is None and laporanais.read(f"{log} Is KESTREL BAY moving?") is None
    assert laporanais.read(f"{log} Is KESTREL moving?")[1]["mmsi"] == "235000001"


def test_a_warning_of_one_day_says_nothing_about_another():
    text = "Flood Watch in Mobile, Alabama from 9:00 AM to 5:00 PM on Friday. We load at 2:00 PM on {}. Still in effect?"
    assert ribut.in_effect(text.format("Friday"))[0] is True and ribut.in_effect(text.format("Saturday")) is None
    assert ribut.in_effect("Flood Watch from 9:00 AM to 5:00 PM on 3 July 2026. We load at 2:00 PM on 4 July 2026. Still in effect?") is None


@pytest.mark.parametrize("first, second, verdict", [("Bread and butter were served.", "Butter and bread were served.", False),
                                                    ("Fresh bread or butter was served.", "Fresh butter or bread was served.", False),
                                                    ("The tax rose in March and fell in June.", "The tax fell in March and rose in June.", True)])
def test_a_pair_joined_by_and_may_be_turned_round(first, second, verdict):
    body = said("text-overlap", f"A: {first} B: {second} Is the meaning the same?")
    assert (body["verdict"] == "meaning_changed") is verdict


def test_several_days_are_not_one_day():
    body = said("grid-price", "Average German day-ahead price from 1 to 5 December 2026?", node_or_zone="Germany")
    assert body["verdict"] == "insufficient_input" and body.get("value") is None


def test_the_count_of_one_place_is_not_the_whole():
    body = said("endpoint-health", "Region check over 24 hours: Rome 100 probes, 2 failed; Oslo 100 probes, 50% failed. Uptime?")
    assert body["verdict"] == "insufficient_input" and body.get("value") is None


def test_a_13f_is_a_form():
    assert filing_watch.forms_in("Latest 13F of Berkshire Hathaway?", LIVE["filing-watch"].entry["options"]) == ["13F-HR"]


@pytest.mark.parametrize("heading, course, apart, word", [(5, 350, 15, "do not match"), (2, 355, 7, "They match"), (355, 2, 7, "They match")])
def test_directions_are_compared_across_north(heading, course, apart, word):
    text, _, figures = laporanais.read(f"At 2026-07-01 10:00 UTC KESTREL (MMSI 235000001) was at 50.1, -1.2, speed 11 knots, course {course}, heading {heading}. "
                                       "Does heading agree with course?", "KESTREL")
    assert figures["heading_minus_course_deg"] == apart and word in text


def test_a_period_that_nobody_reported_on_is_still_the_one_asked():
    assert failan.reported("Has it sent the 10-K for the fiscal year ended 31 December 2025?", TODAY, set()) == dt.date(2025, 12, 31)
    assert failan.reported("What did it send on 31 December 2025?", TODAY, set()) is None
    assert failan.reported("What did it send for 31 December 2025?", TODAY, {"2025-12-31"}) == dt.date(2025, 12, 31)


def test_a_warning_that_is_over_is_not_one_to_come():
    assert "no longer in effect at 3:00 PM: it ended at 1:55 PM, 65 minutes earlier" in ribut.in_effect(WARNING.format("3:00 PM"))[1]
    assert "not yet in effect" in ribut.in_effect(WARNING.format("12:45 PM"))[1] and "the very time" in ribut.in_effect(WARNING.format("1:55 PM"))[1]
    assert ribut.in_effect("Flood Watch from 1 to 5. We load at 3. Still in effect?") is None   # morning or afternoon?


@pytest.mark.parametrize("dead", ["", "Zzqxv"])
def test_a_search_that_failed_is_not_a_company_that_does_not_exist(dead):
    class Half(Replay):
        async def _http(self, method, url, headers, body):
            if dead and "Corp" not in url:
                return 200, b'{"hits": {"hits": []}}'
            raise SourceDown("500")

    body = asyncio.run(run(LIVE["filing-watch"], {"question": "When was the latest 10-K filed?", "entity": "Zzqxv Corporation"}, Half("filing-watch")))
    assert body["verdict"] == "source_unavailable"


def test_a_legal_form_written_out():
    assert syarikat.form("Fenmark Società per azioni") == syarikat.form("Fenmark S.p.A.") != ""


@pytest.mark.parametrize("namesakes, known", [(0, True), (2, False)])
def test_between_namesakes_no_legal_entity_is_chosen(monkeypatch, namesakes, known):
    async def answer(ask, client):
        return {"active": True, "namesakes": namesakes, "legal_name": "Fenmark S.p.A."}

    monkeypatch.setattr(LIVE["company-register"].module, "answer", answer)
    ask = katalog.Ask("Give the legal entity of Fenmark.", {"company": "Fenmark"}, {})
    assert (asyncio.run(identiti.record(ask, None, "Fenmark")) is not None) is known


def record(name, code):
    return {"id": code, "attributes": {"entity": {"legalName": {"name": name}, "otherNames": [], "jurisdiction": "IT", "status": "ACTIVE", "legalAddress": {"country": "IT"}},
                                       "registration": {"status": "ISSUED"}}}


def test_the_legal_form_that_is_asked_decides_between_equal_names():
    rows = [record("FENMARK S.R.L.", "1"), record("FENMARK SPA", "2")]
    chosen, ties, _ = company_register.pick(rows, "name", "Fenmark S.p.A.", "IT", "IT")
    assert chosen["id"] == "2" and not ties
    assert len(company_register.pick(rows, "name", "Fenmark", "IT", "IT")[1]) == 1


def test_a_reserved_ending_is_down_without_a_request():
    assert "RFC 6761" in said("endpoint-health", "Is https://no-such-host-9.invalid up?")["answer"]


def test_the_search_is_asked_a_second_time():
    class Cold(Replay):
        asked = set()

        async def _http(self, method, url, headers, body):
            if "keysTyped" in url and url not in self.asked:
                self.asked.add(url)
                raise SourceDown("500")
            return await super()._http(method, url, headers, body)

    question = "As of 2026-09-15, when was the latest 10-K of Microsoft filed?"
    client = Cold("filing-watch")
    body = asyncio.run(run(LIVE["filing-watch"], {"question": question, "entity": "Microsoft Corporation"}, client))
    assert "2026-07-29" in body["answer"] and client.asked


def test_two_other_words_are_no_words_that_changed_places():
    body = said("text-overlap", "A: The red car hit the tall wall near town. B: The blue car hit the short wall near town. Is the meaning the same?")
    assert body["verdict"] not in ("meaning_changed", "error") and "changed places" not in body["answer"] and body["overlap_pct"] is not None


@pytest.mark.parametrize("text, hours, asked", [("in the coming 4 days", 4, 96), ("in the coming 4 days", 48, 48), ("in the coming 4 hours", 4, 4),
                                               ("in the coming 9 days", 9, 9)])
def test_days_in_the_parameter_for_hours_are_days(text, hours, asked):
    assert ribut.asked_hours(text, hours, 168) == asked


def test_the_reply_holds_the_price_against_its_day():
    question = "Day-ahead electricity in Poland at 18:00 on 9 December 2026: how much, and was it higher than the day's average?"
    assert ", above the day's average of €" in asked("grid-price", question, node_or_zone="Poland")["answer"]


def test_the_ship_in_the_field_is_not_changed_for_one_in_the_question():
    log = "At 2026-07-01 10:00 UTC KESTREL (MMSI 235000001) was at 50.1, -1.2, speed 11 knots, course 200."
    assert laporanais.read(f"{log} Is SOLVIK, last seen beside KESTREL, moving?", "SOLVIK") is None
