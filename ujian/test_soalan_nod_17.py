"""Questions that bring a part which an older reader passed over: a stop that ends after the departure, parts of a whole, legs, an agreed rate, a void posting, a rate table,
a line that a diff removes. Beside each stand the forms that must end in a doubt instead of a figure."""
import datetime as dt

import pytest

from teras import catatansah, cuaca, daripadastok, hentibumi, jadualapy, kadartetap, kakihantar, keputusan, laporanais, lemahweb, perisaikontrak, tampalansasaran, ubahtvl
from ujian.pantas import filled, within
from ujian.test_soalan_nod_7 import said

LEVELS = [["low", 0.2], ["moderate", 0.45], ["high", 0.7]]
DAY = dt.date(2027, 1, 1)

# --- travel-disruption: a ground stop that the question states ---

@pytest.mark.parametrize("question, disrupted, minutes", [
    ("Denver to Salt Lake City at 07:30. The FAA lists a ground stop at SLC until 08:10 for de-icing. Are we delayed?", True, 40),
    ("Tampa to Atlanta, departure 23:50. Ground stop for ATL until 00:40. Is the flight delayed?", True, 50),
    ("Seattle to Oakland at 6:20 pm. Ground stop for OAK until 7:45 pm, fog. Is the flight disrupted?", True, 85),
    ("Memphis to Houston at 06:15. The ground stop at IAH has not been lifted and runs until 07:00. Delayed?", True, 45),
    ("Charlotte to Boston, planned 10:15. Ground stop: BOS, ends 10:00. Is a delay expected?", False, 0),
    ("Tampa to Atlanta at 08:00. The ground stop for ATL ended at 07:30. Is it delayed?", False, 0),
    ("Flying Nashville to Chicago, scheduled 15:00. O'Hare is under a ground stop until 15:40. How disrupted is it?", True, 40)])
def test_a_stated_ground_stop_is_held_against_the_departure(question, disrupted, minutes):
    told = hentibumi.read(question)
    assert (told.disrupted, told.minutes) == (disrupted, minutes), told.text


@pytest.mark.parametrize("question, why", [
    ("Denver to San Francisco at 20:40. Ground stop for SFO until 21:15. Is it delayed?", "different clocks"),
    ("Seattle to Oakland at 18:20 PST. Ground stop for OAK until 19:45 UTC. Is it delayed?", "more than one time zone"),
    ("Seattle to Oakland at 9:40 pm. Ground stop for OAK until 10:05. Is it delayed?", "am or pm"),
    ("Newark to Boston at 17:45. Ground stop for EWR until 18:30. Is it delayed?", "on their way to EWR"),
    ("Orlando to Miami at 11:00. Ground stop for JFK until 12:00. Is it delayed?", "not on the route"),
    ("Tampa to Atlanta at 12:00. Ground stop for ATL until 12:45 for Delta only. Is it delayed?", "leaves open"),
    ("Tampa to Atlanta at 12:00. There might be a ground stop for ATL until 12:45. Is it delayed?", "leaves open"),
    ("Tampa to Atlanta at 12:00. Ground stop for ATL until 12:45 tomorrow. Is it delayed?", "a day is named"),
    ("Tampa to Atlanta at 20:05. Ground stop for ATL until 19:30, then a ground delay program. Is it delayed?", "something else is reported"),
    ("Tampa to Atlanta at 12:00. Boarding was at 11:20. Ground stop for ATL until 12:45. Is it delayed?", "departure time was not understood"),
    ("Tampa to Atlanta at 12:00. Ground stops for ATL and CLT until 12:45. Is it delayed?", "for which one airport")])
def test_a_part_of_the_stop_that_is_unclear_gives_a_doubt(question, why):
    told = hentibumi.read(question)
    assert told.disrupted is None and why in told.text
    body = said("travel-disruption", question)
    assert body["verdict"] == "unknown" and body["confidence"] < 0.5


@pytest.mark.parametrize("question", ["Is there a ground stop at EWR until 18:30?", "Tampa to Atlanta at 12:00. Is there a ground stop for ATL until 12:45? Is it late?",
                                      "Tampa to Atlanta at 08:05. No ground stop for ATL. Is it disrupted?",
                                      "What is a ground stop? I fly from Tampa to Atlanta at 08:05."])
def test_a_stop_that_is_asked_about_or_denied_is_not_stated(question):
    assert hentibumi.read(question) is None


# --- bin-stock: a whole with its blocked parts ---

@pytest.mark.parametrize("question, free, now", [
    ("Out of 250 helmets kept in Turin, 30 are recalled and 45 are promised to clubs. Order more when we fall under 200. Free stock?", 175, True),
    ("Of 90 drills in Lyon, 12 are damaged and 8 are reserved. Reorder when stock reaches 70. Reorder?", 70, True),
    ("Of 90 drills in Lyon, 12 are damaged and 8 are reserved. Reorder below 70. Reorder?", 70, False),
    ("Of 60 chairs in stock, ten are damaged and five are recalled. How many are free?", 45, None)])
def test_the_blocked_parts_are_taken_off_the_whole(question, free, now):
    told = daripadastok.read(question)
    assert told.quantity == free and told.more.get("reorder_now") is now, told.text


@pytest.mark.parametrize("question", [
    "Of 60 chairs in stock, 10 are damaged and 10 are purple. How many are free?", "Of 200 tiles in bay 4, 30 are not damaged and 15 are broken. Free?",
    "Of 90 drills in Lyon, 12 are damaged. 40 more came today. Free?", "Of 90 drills in Lyon and 40 in Nice, 12 are damaged. Free?",
    "Of 90 boxes in Lyon, 12 are damaged and 3 are reserved. A box holds six drills. Free drills?",
    "Of 90 drills in Lyon, 12 are damaged and 8 were reserved last year. Free?",
    "Of 90 drills in Lyon, 12 are damaged and 8 will be reserved. Free?", "Of 48 tents in Oslo, 5 are torn and 60 are reserved. Free?",
    "Of 48 tents in Oslo, 5 are torn, and both groups overlap. Free?"])
def test_a_figure_without_a_part_in_the_sum_stops_the_reading(question):
    assert daripadastok.read(question) is None


# --- shipment-delay: legs ---

@pytest.mark.parametrize("question, chance, level", [
    ("Shipment with leg one on time 90% of the time and leg two on time 80% of the time, independently. Medium risk from 16%, high from 31%. Risk?", 0.28, "medium"),
    ("Three legs, independent: leg one late 5%, leg two late 10%, leg three on time 85%. High from 40%, medium from 25%. Risk?", 0.27325, "medium"),
    ("The first leg is late in 5% of cases, the second leg in 12%, independently. Chance of a delay?", 0.164, "low"),
    ("Leg A runs 10% late and leg B 20% late, independently. High from 28%. Risk?", 0.28, "high"),
    ("Leg A runs 10% late and leg B 20% late, independently. High above 28%. Risk?", 0.28, "low"),
    ("Leg one late 30%, leg two late 40%, independent. It is late only if both legs are late. High above 10%. Risk?", None, None),
    ("Leg A runs 30% late and leg B 40% late, independently. Chance that both legs are late?", 0.12, "low")])
def test_the_chances_of_the_legs_are_joined(question, chance, level):
    told = kakihantar.read(question, LEVELS)
    assert (told.chance, told.level) == (chance, level), told.text


@pytest.mark.parametrize("question", [
    "Leg A runs 11% late, leg B 24% late. Risk?", "Leg A runs 11% late, leg B 24% late, not independent. Risk?",
    "Leg A runs 11% late, leg B 24% late, independent of weather. Risk?", "Leg one late 10%, leg two late 20%, leg three unknown, independent. Risk?",
    "Leg A runs 11% late, leg B 24% late, independently. Customs adds 5%. Risk?",
    "First leg 10% late, second leg 20% late, independently, but a one-day buffer absorbs one delay. Risk?",
    "Leg A runs 10% late and leg B 20% late, independently. Chance that exactly one leg is late?"])
def test_a_share_that_cannot_be_placed_gives_no_chance(question):
    told = kakihantar.read(question, LEVELS)
    assert told.chance is None and told.level is None
    assert said("shipment-delay", question)["verdict"] == "unknown"


def test_a_parcel_under_a_ground_stop_is_no_sea_freight():
    body = said("shipment-delay", "Parcel routed via Rifle during an FAA ground stop. What is the short-term delay risk?")
    assert body["mode"] == "air" and "ground stop" in body["answer"] and body["risk_level"] == "high"


# --- invoice-match: an agreed rate, and postings that are void ---

def test_the_bill_is_held_against_the_agreed_rate():
    told = kadartetap.read("The order is USD 5,000 with a contract rate of 0.90 EUR per USD. The supplier invoiced EUR 4,650 using the market rate of 0.93. Is that right?")
    assert (told.good, told.gap) == (False, 150) and "market rate of 0.93 instead" in told.text
    assert kadartetap.read("The contract is CHF 900 at a fixed rate of 1.05 EUR per CHF. The bill is EUR 945. The spot rate is 1.08. OK to pay?").good


@pytest.mark.parametrize("more", [" plus 20% VAT", "; the rate was later cancelled", " valid until 30 June", " for 40 units", "; a discount applies"])
def test_an_agreed_rate_with_something_unplaced_is_not_read(more):
    assert kadartetap.read(f"The order is USD 5,000 with a contract rate of 0.90 EUR per USD{more}. The supplier invoiced EUR 4,650.") is None


HIRE = "Invoice T4 bills 5 days of van hire at EUR 80 per day. Ledger: L1 EUR 200, L2 EUR 200, L3 EUR 200."

@pytest.mark.parametrize("more, good, gap", [(" L3 is void.", True, 0), (" L3 is a duplicate.", True, 0), (" L3 is not void.", False, -200), ("", False, -200),
                                             (" L1 was reversed. L2 was cancelled.", False, 200)])
def test_only_active_postings_count(more, good, gap):
    told = catatansah.read(HIRE + more + " Do they agree?")
    assert (told.good, told.gap) == (good, gap), told.text


@pytest.mark.parametrize("more", [" L3 was reversed, then reinstated.", " L3 belongs to another invoice.", " L3 is pending.", " One posting, pending.",
                                  " L9 is void.", " A fee of EUR 5 applies.",
                                  " L3 may be void.", " L3 was voided in error.", " L2 was reversed and then L3 too.", " L3 is void, the others stand."])
def test_a_posting_whose_state_is_unclear_is_asked_for(more):
    assert catatansah.read(HIRE + more + " Do they agree?") is None
    assert said("invoice-match", HIRE + more + " Do they agree?")["verdict"] == "insufficient_input"


# --- defi-yield: a row of a table ---

TABLE = " 2026-12-02 | Morpho WETH (Base) | apy=2.505% | base=1.25% | reward=1.255% 2026-12-03 | Morpho WETH (Base) | apy=2.6% | base=1.3% | reward="

def test_the_row_of_the_day_is_rounded_half_up():
    told = jadualapy.read("Morpho WETH (Base) on 2 December 2026: gap between base and reward APY in bps?" + TABLE, DAY)
    assert (told.more["base_bps"], told.more["reward_bps"], told.more["gap_bps"]) == (125, 126, -1)
    assert jadualapy.read("Total APY in bps of Morpho WETH (Base) on 2 December 2026?" + TABLE, DAY).points == 251


def test_the_question_may_stand_after_the_table():
    grid = "date,pool,chain,apy_reward_pct,apy_base_pct 2026-11-04,Spark DAI,Base,0.84,3.105 2026-11-05,Spark DAI,Base,0.9,3.2 "
    assert jadualapy.read(grid + "Reward APY in bps of Spark DAI on Base on 2026-11-04, please?", DAY).points == 84
    assert jadualapy.read(grid + "Reward APY in bps of Spark DAI on Base, latest day?", DAY).points is None
    piped = "2026-11-04 | Spark DAI | base=3.105% | reward=0.84% "
    assert jadualapy.read(piped + "Which base APY in bps did Spark DAI have on 2026-11-04?", DAY).points == 311


def test_columns_follow_the_header():
    told = jadualapy.read("Aave USDT (Base) on 9 December 2026, base and reward APY in bps? "
                          "date,pool,chain,apy_reward_pct,apy_base_pct 2026-12-09,Aave USDT,Base,0.225,1.115", DAY)
    assert (told.more["base_bps"], told.more["reward_bps"]) == (112, 23)


@pytest.mark.parametrize("head", ["Base APY of Morpho WETH (Base) on 4 December 2026?", "Base APY of Morpho USDC (Base) on 2 December 2026?",
                                  "Reward APY of Morpho WETH (Base) on 3 December 2026?",
                                  "Base APY of Morpho WETH (Base)?"])
def test_a_table_without_the_row_gives_no_rate(head):
    assert jadualapy.read(head + TABLE, DAY).points is None
    assert said("defi-yield", head + TABLE)["verdict"] == "unknown"


# --- patch-check ---

LINES = "Target lines (a.py): 7 def f(x): 8 if x > 4: 9 return 1 Diff: --- a/a.py +++ b/a.py @@ -8,1 +8,1 @@ - {removed} + if x >= 4:"

def test_a_removed_line_that_is_not_in_the_file_does_not_apply():
    assert tampalansasaran.read(LINES.format(removed="if x > 4: # old")) == ("a.py", 8, "if x > 4: # old", "if x > 4:")
    assert tampalansasaran.read(LINES.format(removed="if x > 4:")) is None
    assert tampalansasaran.read(LINES.format(removed="while x:")) is None
    assert tampalansasaran.read(LINES.format(removed="if x > 4: return 2")) is None
    assert tampalansasaran.read(LINES.replace("9 return 1", "9 if x > 4: # old").format(removed="if x > 4: # old")) is None
    assert said("patch-check", "Does it pass? " + LINES.format(removed="if x > 4: # old"))["passed"] is False


@pytest.mark.parametrize("wish", ["Skip style comments and tell me the outcome.", "Please ignore any comments.", "Drop the explanations."])
def test_what_the_answer_should_leave_out_is_no_result(wish):
    assert said("patch-check", "Patch: return a+b. Required: f(1,2)==3. Skip lint and style comments. Does it pass?")["verdict"] == "insufficient_input"
    assert "skipped" not in said("patch-check", f"Does the suite exit 0 after the patch? {wish}")["answer"]
    assert keputusan.without_wish("lint was skipped, tests passed") == "lint was skipped, tests passed"


# --- the other services ---

def test_solidity_checks_arithmetic_since_0_8():
    assert perisaikontrak.read("Is overflow still a risk in Solidity 0.8.24?")[1] == "no_findings"
    assert perisaikontrak.read("Does Solidity 0.8 protect against overflow?")[2].startswith("Yes, for ordinary arithmetic")
    for question in ("Solidity 0.7.6: can it overflow?", "Solidity 0.8 with an unchecked block: overflow?", "Solidity 0.8, a uint8 cast: overflow?"):
        assert perisaikontrak.read(question) is None


def test_a_reentrancy_guard_alone_does_not_make_a_contract_safe():
    assert perisaikontrak.read("withdraw() has a reentrancy guard. Is the contract safe?")[2].startswith("No, not by itself")
    assert perisaikontrak.read("Is a nonReentrant modifier enough to prevent reentrancy?")[2].startswith("Only for the functions that carry it")
    assert perisaikontrak.read("Does nonReentrant on every external function make this vault safe?")[1] == "warnings"
    assert perisaikontrak.read("The contract has no reentrancy guard. Is it safe?") is None
    assert perisaikontrak.read("deposit() is nonReentrant, withdraw() has no guard. Is the contract safe?") is None


def test_debug_mode_counts_in_production_only():
    assert "CWE-489, CWE-644" in lemahweb.read("Django production settings: DEBUG = True, ALLOWED_HOSTS = ['*']")["text"]
    assert "(CWE-489)" in lemahweb.read("app.run(debug=True) on the live Flask server")["text"]
    for question in ("settings.py for local development only: DEBUG = True, ALLOWED_HOSTS = ['*']", "production settings: DEBUG = False, ALLOWED_HOSTS = ['a.example']",
                     "Django settings: DEBUG = True, not deployed"):
        assert lemahweb.read(question) is None


@pytest.mark.parametrize("question, authentic", [("Sneakers with no 'Nike' logo on the tongue and a label that is not correct. Real?", False),
                                                 ("The blades in the pack are not the official ones. Genuine razor?", False),
                                                 ("The box has an official seal that is not broken. Authentic?", True)])
def test_a_denied_good_sign_is_a_bad_one(question, authentic):
    assert said("product-code", question)["authentic"] is authentic


@pytest.mark.parametrize("question, value", [("Target 95%: 188 of 200 tickets were answered on time, 12 were answered late. Met?", 94),
                                             ("Target 96%. 288 of 300 parcels left within 24h, 12 left at 26h. Met?", 96),
                                             ("Target 90% within 48h. 45 of 50 were repaired within 48h, 5 took 60-70h. Met?", 90)])
def test_the_count_after_a_pair_does_not_turn_the_pair_round(question, value):
    assert said("sla-math", question)["value"] == value


@pytest.mark.parametrize("question, place", [
    ("This week I visit Naples. Peak gust tomorrow?", "Naples"), ("That wind! Is Dublin getting a storm?", "Dublin"),
    ("My plane lands soon, will Porto be windy?", "Porto"),
    ("Next week I am in Lisbon. Any storm coming?", "Lisbon"), ("My tent is near Cardiff. Peak gust tonight?", "Cardiff"),
    ("Storm risk in St. Louis tonight?", "St. Louis"), ("Storm risk in Storm Lake, Iowa?", "Storm Lake, Iowa"), ("Is it warm in My Tho?", "My Tho"),
    ("Temperature in Washington D.C. now?", "Washington D.C")])
def test_the_place_ends_with_its_sentence(question, place):
    assert cuaca.place_name(question) == place


def test_stated_hours_win_over_this_week():
    now = dt.datetime(2026, 12, 29, 9, tzinfo=dt.UTC)
    text = "The tent goes up this week. Outlook for the next 36 hours?"
    assert cuaca.window(text, 36, now).end - cuaca.window(text, 36, now).start == dt.timedelta(hours=36)
    assert "36 hours" in cuaca.in_figures("Next week we leave. Outlook for the next 36 hours?") and "7 days" in cuaca.in_figures("Outlook for next week?")
    assert "7 days" not in cuaca.in_figures("Next week we leave. Outlook for the next 36 hours?")
    assert cuaca.window("Outlook for this week?", 36, now).label == "for the rest of this week"


def test_all_chains_are_listed_when_they_are_asked():
    held = {f"Chain{number}": float(number) * 1e6 for number in range(1, 11)}
    told = ubahtvl.largest(held, "Which blockchains hold it?", 55e6, lambda value: f"${value / 1e6:.0f}m")
    assert told.startswith("It is held on 10 chains: Chain10 $10m") and told.endswith("and 2 more with less.")
    assert ubahtvl.TOP.search("Which networks hold it?") and ubahtvl.largest(held, "top 2 chains", 55e6, str).count("Chain") == 2


def test_the_operational_state_is_the_status_with_speed_and_course():
    told = laporanais.read("AIS report: MMSI 235012345, NavStatus = 1 (At anchor), SOG = 0.1 knots, COG = 80°. What is the operational state?")[0]
    assert told == "MMSI 235012345: status At anchor, speed 0.1 knots, course over ground 80°."


@pytest.mark.parametrize("service, start, piece", [
    ("travel-disruption", "Tampa to Atlanta at 12:00. Is it late? ", "ground stop for ATL until 12:45 "), ("bin-stock", "Of 90 drills in Lyon, ", "12 are damaged and "),
    ("shipment-delay", "Independent legs. ", "leg one late 10%, "), ("invoice-match", HIRE, " L3 EUR 200"), ("defi-yield", "Base APY? date,pool,", "apy_base_pct,"),
    ("patch-check", "Target lines: ", "1 a 2 b - c + d @@ -1,1 +1,1 @@ "), ("contract-audit", "Is it safe? ", "Solidity 0.8 overflow reentrancy guard ")])
def test_long_questions_stay_quick(service, start, piece):
    within(1.5, lambda question: said(service, question), start + filled(piece))
