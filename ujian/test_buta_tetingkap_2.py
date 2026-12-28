"""Second blind check of the two window services: retailers buyers ask about, members and holiday extensions, and the zone of a parcel inside Canada."""
import asyncio
import datetime as dt

import pytest

from app import run
from servis import return_window
from teras import katalog, pulangan, zonkanada
from teras.tetapan import services
from ukur.rakaman import Replay

REGIONS = next(entry for entry in services() if entry["name"] == "delivery-window")["options"]["ca_regions"]
CANADA = "Canada Post Xpresspost"


def ask(name, question, **params):   # the recorded client stands on 26 December 2026
    return asyncio.run(run((katalog.live() | katalog.spare())[name], params | {"question": question}, Replay(name)))


# --- return-window ---
@pytest.mark.parametrize(("shop", "days"), [
    ("Best Buy", 15), ("The Home Depot", 90), ("REI", 90), ("Lowe's", 90), ("Kohl's", 90), ("Macy's", 30), ("Sephora", 30), ("Ulta", 30), ("Wayfair", 30),
    ("Dick's Sporting Goods", 90), ("Old Navy", 30)])
def test_a_well_known_shop_is_held(shop, days):
    body = ask("return-window", f"How many days do I have to return a scarf to {shop}?")
    assert body["return_window_days"] == days and f"allows {days} days" in body["answer"]


@pytest.mark.parametrize(("question", "days"), [
    ("I am not an REI member. How long can I take to return a tent to REI?", 90), ("I'm an REI Co-op member. How long can I take to return a tent?", 365),
    ("As an REI member, how long can I take to return a GPS device?", 90), ("I have no paid membership. How long does Best Buy give for a monitor?", 15),
    ("I am a My Best Buy Plus member. How long does Best Buy give for a monitor?", 60), ("I am a My Best Buy Plus member. How long does Best Buy give for an iPhone?", 14),
    ("I don't have a Kohl's Card. How long does Kohl's give for a coat?", 90), ("I paid with my Kohl's Card. How long does Kohl's give for a coat?", 120)])
def test_a_membership_counts_only_when_the_buyer_has_it(question, days):
    assert ask("return-window", question)["return_window_days"] == days


def test_day_one_is_the_purchase_day_where_the_page_says_so():
    body = ask("return-window", "I picked up a keyboard at Best Buy on 4 May 2026 without a paid membership. Could I return it on 24 May 2026?")
    assert body["answer"].startswith("No, ") and body["window"]["last_day"] == "2026-05-18"
    assert ask("return-window", "I bought a scarf at Macy's on 4 May 2026. What is the last day to return it?")["window"]["last_day"] == "2026-06-03"


@pytest.mark.parametrize(("question", "last"), [
    ("I bought a TV at Best Buy on 28 November 2026. What is the last day to return it?", "2027-01-15"),
    ("I bought a phone at Best Buy on 28 November 2026. What is the last day to return it?", "2026-12-11"),
    ("I am a My Best Buy Total member and bought a TV at Best Buy on 28 November 2026. What is the last day to return it?", "2027-01-31"),
    ("I bought a scarf at Macy's on 4 October 2026. What is the last day to return it?", "2026-11-03"),
    ("I bought a scarf at Macy's on 5 October 2026. What is the last day to return it?", "2027-01-31"),
    ("I bought jeans at Old Navy on 20 December 2026. What is the last day to return them?", "2027-01-19"),
    ("I bought a novel on Amazon on 10 November 2026. What is the last day to return it?", "2027-01-31"),
    ("I bought an iPad on Amazon on 10 November 2026. What is the last day to return it?", "2027-01-15"),
    ("I bought a fridge at Wayfair on 10 November 2026. What is the last day to return it?", "2026-11-12")])
def test_the_holiday_extension_moves_the_last_day(question, last):
    body = ask("return-window", question)
    assert body["window"]["last_day"] == last and body["answer"].startswith(f"The last day is {last}")


def test_days_ago_fall_under_the_holiday_extension():
    body = ask("return-window", "I bought a lamp at Macy's 40 days ago. Can I still return it?")
    assert body["answer"].startswith("Yes, ") and body["window"]["holiday_extension"] is True


@pytest.mark.parametrize(("question", "start"), [("Can I return a dishwasher to Lowe's after a week?", "No, "), ("Can I return a coat to Kohl's after two months?", "Yes, ")])
def test_weeks_and_months_are_counted(question, start):
    assert ask("return-window", question)["answer"].startswith(start)


def test_card_holders_and_too_long_and_the_deadline_are_read():
    assert ask("return-window", "Does Home Depot give credit card holders longer to return things?")["return_window_days"] == 365
    assert ask("return-window", "Is 95 days too long to return a tent to REI?")["answer"].endswith("95 days is past it.")
    assert ask("return-window", "What is the return deadline for a lamp bought at Macy's on 5 July 2026?")["answer"].startswith("The last day is 2026-08-04")


def test_the_days_left_come_first():
    assert ask("return-window", "How many days do I have left to return a coat I bought at Macy's on 1 December 2026?")["answer"].startswith("36 days are left")


def test_figures_quoted_by_others_carry_less_confidence_and_say_so():
    second, own = ask("return-window", "What is REI's return policy?"), ask("return-window", "What is Best Buy's return policy?")
    assert second["confidence"] < own["confidence"] and (second["verified"], own["verified"]) == (False, True)
    assert "refused automated reading" in second["limits"][0] and len({item["url"] for item in second["evidence"]}) == 2


@pytest.mark.parametrize(("question", "shop"), [("I bought a Samsung TV at Micro Center on 1 December 2026. Can I return it?", "Micro Center"),
                                                ("How long do I have to return Nike shoes to Foot Locker?", "Foot Locker")])
def test_a_brand_does_not_stand_in_for_a_shop_that_is_not_held(question, shop):
    body = ask("return-window", question)
    assert body["verdict"] == "not_listed" and body["answer"].startswith(f"No return policy of {shop} is held here")
    assert "Best Buy" in body["limits"][0] and "Wayfair" in body["limits"][0]


def test_the_shop_wins_over_the_brand_and_a_brand_shop_still_answers():
    assert return_window.found_retailer("a Samsung TV from Lowe's") == "lowes"
    assert return_window.found_retailer("What is the return window of Samsung?") == "samsung"
    assert return_window.found_retailer("Macy’s returns") == "macys"


def test_two_shops_are_compared():
    assert ask("return-window", "Which gives longer to return a coat, Macy's or Kohl's?")["answer"].startswith("Kohl's gives the longest time: Kohl's 90 days")


def test_a_stated_policy_gives_the_last_day_first():
    body = ask("return-window", "The shop's policy is 45 days. I bought a chair on 14 August 2026. What is the last day to return it?")
    assert body["answer"].startswith("The last day was 2026-09-28")


def test_every_holiday_rule_ends_after_it_starts():
    for key, entry in return_window.table().items():
        for rule in entry.get("holiday", []):
            assert rule["from"] < rule["to"] <= rule["until"] and all(isinstance(rule[at], dt.date) for at in ("from", "to", "until")), key


def test_a_long_question_is_read_quickly():
    text = "not a " * 1500
    assert pulangan.plain_member(text) == text


# --- the second table of retailers ---
@pytest.mark.parametrize(("question", "days"), [
    ("How long do I have to return a jacket to Zara in the US?", 30), ("How long do I have to return a dress to H&M?", 30),
    ("What is ASOS's return policy?", 28), ("How many days does Lululemon give for returns?", 30),
    ("How long do I have to return a lamp to Crate and Barrel?", 30), ("How long do I have to return a coat to Next?", 28),
    ("How long do I have to return a kettle to John Lewis?", 30), ("How long do I have to return a tent to Decathlon?", 30),
    ("How long does B&M give for a return?", 30), ("How long do I have to return a kettle to Tesco?", 30),
    ("How long do I have to return a jacket from Tu Clothing?", 30), ("How long do I have to return jeans to Gap?", 30),
    ("What is Uniqlo's return policy?", 30), ("How long do I have to return a candle to Bath & Body Works?", 90),
    ("How long do I have to return pajamas to Victoria's Secret?", 30), ("How long do I have to return a coat to TJ Maxx?", 30),
    ("How long do I have to return a coat I ordered online from Marshalls?", 40), ("How long do I have to return trainers to Adidas?", 30),
    ("How long do I have to return a monitor to Newegg?", 30), ("How long do I have to return a dog bed to Chewy?", 365),
    ("How long do I have to return a laptop to Currys?", 30), ("How long do I have to return a hairdryer to Boots?", 35),
    ("How long do I have to return a coat to TK Maxx?", 28)])
def test_a_shop_of_the_second_table_is_held(question, days):
    body = ask("return-window", question)
    assert body["return_window_days"] == days and f"allows {days} days" in body["answer"]


@pytest.mark.parametrize(("question", "last"), [
    ("I bought a jacket at Zara on 10 December 2026. What is the last day to return it?", "2027-01-09"),
    ("I bought a dress at H&M on 10 November 2026. What is the last day to return it?", "2027-01-31"),
    ("I bought a sofa at Crate & Barrel on 10 November 2026. What is the last day to return it?", "2026-12-10"),
    ("I ordered a coat online from TJ Maxx on 10 November 2026. What is the last day to return it?", "2027-02-04"),
    ("I bought a laptop at Currys on 10 November 2026. What is the last day to return it?", "2027-01-23")])
def test_the_last_day_at_a_shop_of_the_second_table(question, last):
    body = ask("return-window", question)
    assert body["window"]["last_day"] == last and body["answer"].startswith(f"The last day is {last}" if last > "2026-12-26" else "The last day")


def test_a_return_after_the_window_of_a_new_shop_is_a_no():
    assert ask("return-window", "Can I return a jacket to Zara after 45 days?")["answer"].startswith("No, ")
    assert ask("return-window", "I bought a helmet at Decathlon. Can I return it?")["verdict"] == "no_window"


@pytest.mark.parametrize(("question", "held"), [
    ("How long do I have to return boots to Zara?", "zara"), ("How long do I have to return boots?", None), ("Can I return it up to next week?", None),
    ("Is there a gap in the return window?", None), ("returns at Boots", "boots"), ("Next returns policy", "next-uk")])
def test_a_shop_named_like_an_ordinary_word_counts_only_as_a_name(question, held):
    assert return_window.found_retailer(question) == held


def test_the_two_tables_share_no_name():
    names = [name for entry in return_window.table().values() for name in {name.lower() for name in entry["names"] + entry.get("proper", [])}]
    assert len(return_window.table()) == 75 and len(names) == len(set(names))


# --- delivery-window ---
@pytest.mark.parametrize(("route", "days", "word"), [
    ("Halifax, NS to Vancouver, BC", (2, 2), "national"), ("Toronto to Calgary", (2, 2), "national"), ("Montreal to Ottawa", (1, 1), "regional"),
    ("Winnipeg, MB to Vancouver, BC", (1, 1), "regional"), ("Toronto to Toronto", (1, 1), "local")])
def test_the_route_decides_the_zone(route, days, word):
    body = ask("delivery-window", "How long does it take?", carrier=CANADA, route=route)
    assert (body["transit_days_min"], body["transit_days_max"]) == days and f"the {word} standard" in body["answer"] and body["confidence"] == 0.85


@pytest.mark.parametrize("question", ["How long does Xpresspost take in Canada?", "How long does Xpresspost take from Toronto, Ontario?"])
def test_without_both_ends_the_range_has_its_condition(question):
    body = ask("delivery-window", question)
    assert body["answer"].endswith("takes 1 to 2 business days: 1 day local, 1 day regional, 2 days national.") and body["confidence"] < 0.85


def test_other_canadian_services_take_their_zone_and_the_north_is_outside():
    assert ask("delivery-window", "How long does Regular Parcel take from Calgary to Winnipeg?")["transit_days_max"] == 6
    assert ask("delivery-window", "How long does Xpresspost take from Toronto to Whitehorse?")["verdict"] == "not_covered"


def test_other_carriers_stay_as_they_were():
    assert ask("delivery-window", "How long does FedEx Ground take from Texas to Ohio?")["answer"] == "FedEx Ground takes 1 to 5 business days."


def test_quebec_city_is_a_town_of_its_province():
    assert zonkanada.zone("Montreal to Quebec City", REGIONS) == "regional" and zonkanada.zone("from Quebec City", REGIONS) == ""


@pytest.mark.parametrize(("question", "days", "opening"), [
    ("Our shop gives 30 days from delivery. The parcel arrived on 4 December 2026. Is a return on 6 January 2027 in time?", 30, "No, 33 days have passed"),
    ("The seller allows 2 weeks for returns. I got the lamp on 10 December 2026; is 22 December 2026 still in time?", 14, "Yes, 12 days have passed"),
    ("The store offers 14 days of free trial. How long can I return things at Target?", 90, "Target allows 90 days")])
def test_a_window_the_seller_gives_in_the_question_is_used(question, days, opening):
    body = ask("return-window", question)
    assert body["return_window_days"] == days and body["answer"].startswith(opening)


def test_a_member_window_names_the_membership_in_the_first_sentence():
    body = ask("return-window", "I'm an REI Co-op member. How long can I take to return a tent?")
    assert "most items by " in body["answer"].split(". ")[0] and "Member" in body["answer"].split(". ")[0]
    assert "by " not in ask("return-window", "How long can I take to return a tent to REI?")["answer"].split(". ")[0]
