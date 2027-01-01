"""Questions whose own figures an older reader passed over: a log under one date, a table of credits, bullion in bars, DMARC told in words, a resolver that is no expected
value, a period named beside "this week", a test card, a US month. Beside each stand the forms that must end in a doubt or in the older answer."""
import asyncio
import datetime as dt
import json

import pytest

from servis import dns_records
from teras import bar, cuaca, kapal, kepalasurat, kreditsla, laporanais, rizab, statistikas
from teras.katalog import Ask
from teras.klien import Reading
from ujian.pantas import filled, within
from ujian.test_soalan_nod_7 import LIVE, said

MONTH = 30 * 1440
RULE = LIVE["macro-print"].entry["options"]["us"]

# --- sla-math: the credit of a table ---

TABLE = "Credits: below 99.9%: 10%; below 99.0%: 25%; below 95%: 100%."


@pytest.mark.parametrize("question, share, credit", [
    (f"Fee $800 a month, uptime 99.4%. {TABLE} Credit due?", 10, 80), (f"Fee $800 a month, uptime 98.2%. {TABLE} Credit due?", 25, 200),
    (f"Fee $800 a month, uptime 99.9%. {TABLE} Credit due?", 0, 0), (f"Fee $800 a month, uptime 94%. {TABLE} Credit due?", 100, 800),
    (f"Monthly bill €1,250.50, downtime 5 hours. {TABLE} Credit?", 10, 125.05),
    ("Credits are 10% between 99.0% and 99.9% and 25% below 99.0%. Uptime was 99.4%, monthly fee $600. Credit?", 10, 60),
    ("We pay $300 a month. 15% credit if uptime falls below 99.5%, 30% credit if it falls below 98%. Measured uptime: 97.1%. Credit?", 30, 90),
    ("Credit tiers: <99.9% 10%, <99.0% 25%. Uptime was 98.5% and the monthly fee is $1,000. Credit?", 25, 250),
    ("Uptime 99.2%. Fee $500 monthly. 10% below 99.9%, 25% below 99.5%, 50% below 99.0%. Credit due?", 25, 125)])
def test_the_lowest_tier_reached_gives_the_credit(question, share, credit):
    told = kreditsla.read(question, MONTH)
    assert (told.share, float(told.credit)) == (share, credit), told.text


@pytest.mark.parametrize("question, why", [
    (f"Fee $800 a month, downtime 300 minutes out of 43,200, of which 200 were planned maintenance. {TABLE} Credit?", '"planned"'),
    (f"Fee $800 a month, uptime 99.4%. {TABLE} The tiers add up. Credit?", '"add up"'),
    (f"Fee $800 a month, uptime 99.4%. {TABLE} Credits are capped at $50. Credit?", "more than one amount"),
    (f"Fee $800 a month, uptime 99.4% in May and uptime 98% in June. {TABLE} Credit?", "no single uptime"),
    (f"Fee $800 a month, downtime 30 minutes of 44,640 minutes. {TABLE} Credit?", "the period has 43,200 minutes"),
    (f"Fee $800 a month, uptime 99.4% over 3 regions. {TABLE} Credit?", '"over"'), (f"Fee $800 a month for 12 seats, uptime 99.4%. {TABLE} Credit?", "a figure"),
    ("Fee $800 a month, uptime 99.4%. Credits: below 99.9%: 25%; below 99.0%: 10%. Credit?", "do not rise"),
    ("Fee $800 a month, uptime 97%. Credits are 10% between 99.0% and 99.9%. Credit?", "leave a gap")])
def test_a_table_that_is_not_understood_gives_a_doubt(question, why):
    told = kreditsla.read(question, MONTH)
    assert told.uptime is None and why in told.text, told.text


def test_a_doubt_about_the_credit_is_said_by_the_service():
    body = said("sla-math", f"Fee $800 a month, uptime 99.4%. {TABLE} The tiers add up. Credit?")
    assert body["verdict"] == "unknown" and body["confidence"] < 0.5 and "$" not in body["answer"]


@pytest.mark.parametrize("question", ["Uptime was 99.95% in May 2026 against a 99.9% SLA. Are we due a credit?", "Is 99.4% below 99.9%: 10% worse?"])
def test_a_question_without_a_table_keeps_its_older_answer(question):
    assert kreditsla.read(question) is None


# --- reserve-ratio: bars ---

def bullion(held, more="", token="One BULX token represents 1 ounce."):
    sheet, made = bar.read(f"{token} 90,000 tokens circulate. In custody: {held}. {more} Coverage?", rizab.read)
    return made and (round(float(sheet.ratio), 3) if sheet else None)


@pytest.mark.parametrize("held, more, ratio", [
    ("240 bars of 400 oz each", "", 106.667), ("240 bars of 400 oz each", "Ten bars are held for another customer.", 102.222),
    ("240 bars of 400 oz each, none of which are pledged", "", 106.667), ("240 bars of 400 oz each, but 30 bars are pledged", "", 93.333)])
def test_bars_are_weighed_and_those_of_others_taken_off(held, more, ratio):
    assert bullion(held, more) == ratio


@pytest.mark.parametrize("held, more", [
    ("240 bars of 400 oz each", "20 bars are in transit."), ("240 bars of 400 oz each", "10 of them belong to the issuer's own bars."),
    ("200 bars of 400 oz each and 90 bars of 100 ounces each", ""),
    ("240 bars of 400 oz each at 99.5% purity", ""), ("240 bars of 400 oz each and $500,000 in cash", "")])
def test_bars_that_are_not_placed_give_no_ratio(held, more):
    assert bullion(held, more) is None


def test_gold_and_money_are_not_added():
    assert rizab.read("Each token is worth 1 ounce. 90,000 tokens circulate. Reserves: 96,000 ounces of gold and $500,000 in cash.") is None


# --- mail-auth: DMARC told in words ---

def dmarc(rest, record="p=reject", home="corp.example", at="corp.example"):
    return kepalasurat.read(f"From header: a@{home}. Record at _dmarc.{at}: \"v=DMARC1; {record}\". {rest} Does DMARC pass, and which policy applies?")


@pytest.mark.parametrize("rest, record, passed, words", [
    ("SPF: pass for envelope-from corp.example. DKIM: fail with d=corp.example.", "p=reject", True, "is not applied"),
    ("SPF: pass for envelope-from news.corp.example. DKIM: pass with d=list.example.", "p=reject; aspf=s", False, "The policy reject applies"),
    ("SPF: pass for envelope-from news.corp.example. DKIM: pass with d=list.example.", "p=reject", True, "is not applied"),
    ("SPF: softfail for MAIL FROM corp.example. DKIM: pass with d=mail.corp.example.", "p=none", True, "is not applied"),
    ("SPF: fail for MAIL FROM corp.example. DKIM: fail with d=corp.example.", "p=quarantine; pct=40", False, "to 40 % of such mail"),
    ("SPF: pass. DKIM: pass with d=list.example.", "p=reject", None, "could be placed with its domain"),
    ("SPF: pass for envelope-from corp.example, but it was forwarded and SPF now fails. DKIM: fail with d=corp.example.", "p=reject", None, "Cannot tell"),
    ("SPF did not pass. DKIM: pass with d=mail.corp.example.", "p=reject", True, "is not applied"),
    ("SPF result: pass for envelope-from news.corp.example. DKIM result: none.", "p=reject; aspf=s", False, "The policy reject applies"),
    ("SPF: fail for MAIL FROM corp.example. DKIM: pass with d=corp.example and DKIM: fail with d=list.example.", "p=reject", None, "Cannot tell")])
def test_dmarc_in_words_is_judged_by_alignment(rest, record, passed, words):
    told = dmarc(rest, record)
    assert told.passed is passed and words in told.text, told.text


def test_the_subdomain_policy_of_a_parent_record():
    bad = "SPF: fail for MAIL FROM list.example. DKIM: fail with d=list.example."
    assert dmarc(bad, "p=none; sp=reject", "shop.corp.example").policy == "reject"
    assert dmarc(bad, "p=none; sp=reject").policy == "none"
    assert dmarc(bad, "p=none; sp=reject", "shop.corp.example", "shop.corp.example").policy == "none"


def test_a_header_in_its_own_form_is_not_reworded():
    told = kepalasurat.read("From: pay@quarry.example; Authentication-Results: spf=pass smtp.mailfrom=quarry.example; dkim=none; dmarc=pass. Is it spoofed?")
    assert told.passed is True and told.text.startswith("No sign of spoofing")


def test_a_pass_for_an_unnamed_domain_is_a_doubt():
    body = said("mail-auth", "From header: a@corp.example. Record: \"v=DMARC1; p=reject\". SPF: pass. DKIM: pass with d=list.example. Does DMARC pass?")
    assert body["verdict"] == "unknown" and body["confidence"] < 0.5


# --- vessel-position: a log under one date ---

LOG = "AIS messages from SEA FOX (MMSI 235111222) on 2026-12-20 UTC: 10:02:00 at 50.098 S, 70.204 W, 7.9 kn, course 300; 10:00:00 at 50.100 S, 70.200 W, 7.5 kn, course 301. "


def test_the_line_asked_is_read_from_the_log():
    _, newest, _ = laporanais.read(LOG + "Newest speed, course and position?", "SEA FOX")
    assert (newest["speed_knots"], newest["course_deg"], newest["latitude"], newest["longitude"]) == (7.9, 300, -50.098, -70.204)
    assert laporanais.read(LOG + "What was its speed at 10:00:00?", "SEA FOX")[1]["speed_knots"] == 7.5
    assert laporanais.read(LOG + "What was the speed in the first report?", "SEA FOX")[1]["speed_knots"] == 7.5
    for other in ("Where was it at 09:55:00?", "Average speed between the two reports?", "Did it speed up, and by how much?", "What was its highest speed?"):
        assert laporanais.read(LOG + other, "SEA FOX") is None


@pytest.mark.parametrize("question", [LOG.replace("7.5 kn, course 301. ", "7.5 kn. Then 50.090 S, 70.220 W. ") + "Speed?", LOG + "Another ship is MMSI 235111333. Speed?",
                                      LOG + "On 2026-12-21 it was in port. Speed?"])
def test_a_log_that_is_not_read_whole_is_left_alone(question):
    assert laporanais.from_log(question) == []


def test_speed_between_two_positions_counts_seconds_and_order():
    forth = "On 2026-12-11 a ship was at 51.120 N, 1.402 E at 06:10:00 and at 51.085 N, 1.370 E at 06:24:30. Speed?"
    back = "On 2026-12-11 a ship was at 51.085 N, 1.370 E at 06:24:30 and at 51.120 N, 1.402 E at 06:10:00. Speed?"
    assert kapal.worked_out(forth)[0] == kapal.worked_out(back)[0] and "14.5 minutes" in kapal.worked_out(back)[1]
    assert kapal.worked_out(LOG) is None   # each position has a speed of its own


# --- storm-alert, dns-records, filing-watch, tvl, payment-id, test-regression ---

@pytest.mark.parametrize("text, hours, label", [
    ("We erect the marquee this week. Any storm risk over the coming three days?", None, "over the next 72 hours"),
    ("The regatta is this week. Is a storm likely in the following 2 days?", 48, "over the next 48 hours"),
    ("Any storm risk this week?", 48, "for the rest of this week"),
    ("We set sail tomorrow. Any gale over the next three days?", None, "over the next 72 hours"),
    ("Any gale tomorrow or in the next three days?", None, "on Saturday 2 January")])
def test_a_period_in_days_decides_over_this_week(text, hours, label):
    assert cuaca.window(text, hours, dt.datetime(2027, 1, 1, 9)).label == label


@pytest.mark.parametrize("question, expected", [
    ("Our query of example.org went to Cloudflare (1.1.1.1). Which A records came back?", []),
    ("Ask Google at 8.8.8.8 for the A record of example.org.", []), ("Using resolver Quad9 (9.9.9.9), what is the A record of example.org?", []),
    ("Query example.org: is its A record 1.1.1.1?", ["1.1.1.1"]),
    ("I asked Cloudflare to point example.org to 1.1.1.1. Is that its A record?", ["1.1.1.1"])])
def test_the_resolver_asked_is_no_expected_value(question, expected):
    assert dns_records.understand(Ask(question, {"name": "example.org", "record_type": "A"}), 3)[2] == expected


def test_companies_house_is_not_counted_from_edgar():
    body = said("filing-watch", "Count the director filings Tesco PLC made at Companies House in 2025.", entity="Tesco PLC")
    assert body["verdict"] == "not_covered" and body["filing_count"] is None and body["confidence"] == 0


def test_a_named_solana_pool_is_not_answered_with_its_protocol():
    body = said("tvl", "How much sits in pool 7qbRF6YsyGuLUVs6Y1q64bdVrfe4ZcUUz1JRdoVNUJnm of Orca?", protocol="Orca")
    assert body["verdict"] == "not_covered" and body["tvl_usd"] is None


def test_a_test_card_has_the_outcome_that_is_listed():
    body = said("payment-id", "Stripe sandbox: does a payment with 4000 0000 0000 9987 go through?", bin="400000")
    assert body["answer"].startswith("No, the charge is declined") and body["decline_code"] == "lost_card" and body["valid"] is True
    assert said("payment-id", "Stripe sandbox: is a payment with 4242 4242 4242 4242 accepted?")["verdict"] == "succeeds"
    assert said("payment-id", "PayPal sandbox: does a payment by 4000 0000 0000 0002 succeed?")["verdict"] == "valid"
    assert said("payment-id", "In Stripe test mode, is 4000 0000 0000 9987 Luhn valid?")["verdict"] == "valid"
    live = said("payment-id", "Will a live payment with 4000 0000 0000 0002 be declined?")
    assert live["answer"].startswith("Cannot tell whether a charge goes through")


@pytest.mark.parametrize("question", [
    "Execute the tests of `example/repo` at its newest commit. Did anything break since the last successful run?",
    "Run the test suite of example/repo at main. Last week everything passed. Any regression?"])
def test_tests_that_should_be_run_here_are_not_called_a_first_run(question):
    body = said("test-regression", question)
    assert body["verdict"] == "inconclusive" and "no test result is given" in body["answer"]


# --- macro-print: months of US agencies ---

class Agency:
    """Answers with fixed figures: a rate for every month of 2025 and 2026 up to November, but no index for October 2025."""
    def __init__(self):
        self.asked = []

    async def fetch(self, source, params=None, payload=None, path=""):
        self.asked.append((source, params, payload, path))
        if source == "treasury-debt":
            body = {"data": [{"record_date": "2025-03-14", "tot_pub_debt_out_amt": "36000000000000.50",
                              "debt_held_public_amt": "29000000000000", "intragov_hold_amt": "null"}]}
        else:
            rows = [{"year": str(year), "period": f"M{month:02d}", "value": "-" if (year, month) == (2025, 10) else f"{100 * (year - 2024) + month}.0"}
                    for year in (2025, 2026) for month in range(1, 13) if (year, month) != (2026, 12)]
            body = {"Results": {"series": [{"data": [*rows, {"year": "2026", "period": "M13", "value": "999.0"}]}]}}
        return Reading(source, source, "https://agency.example", json.dumps(body).encode(), "2027-01-01T06:30:00Z")


def agency(question, country="United States", indicator=""):
    found = asyncio.run(statistikas.read(Agency(), country, indicator, question, RULE, dt.date(2027, 1, 1)))
    return found and found[0]


@pytest.mark.parametrize("question, value", [
    ("US unemployment rate in 2026-M09?", 209), ("US unemployment rate, September 2026?", 209),
    ("The latest BLS unemployment rate?", 211), ("US unemployment rate in 2026-10?", 210),
    ("US CPI inflation in May 2026?", 95.2), ("What was the US national debt on 15 March 2025?", 36000000000000.5)])
def test_a_month_or_a_day_is_read_at_the_agency(question, value):
    assert agency(question).value == value


def test_two_months_are_compared_and_a_gap_is_said():
    told = agency("Did US unemployment rise from June 2026 to October 2026?")
    assert "rose by 4.0 percentage points, from 206.0% in June 2026 to 210.0% in October 2026" in told.text
    assert agency("US unemployment rate in December 2026?").value is None
    assert "no figure for October 2025" in agency("US unemployment rate October 2026 vs October 2025?").text
    assert "fell by" in agency("Was US inflation in September 2026 lower than in August 2026?").text
    told = agency("US CPI inflation in October 2026?")
    assert told.value is None and "no index for October 2025" in told.text


@pytest.mark.parametrize("question, country", [
    ("US unemployment rate in 2024?", "United States"), ("Unemployment rate in June 2026?", "Germany"), ("US core inflation in June 2026?", "United States"),
    ("Unemployment rate in Texas in June 2026?", "United States"), ("US youth unemployment rate in June 2026?", "United States"),
    ("US national debt as a percentage of GDP in 2024?", "United States"), ("US total public debt in fiscal year 2024?", "United States"),
    ("US national debt on 1 March 2027?", "United States"), ("How many people were unemployed in the US in June 2026?", "United States")])
def test_another_question_is_left_to_the_yearly_source(question, country):
    assert agency(question, country) is None


def test_an_old_month_is_asked_with_ten_years():
    client = Agency()
    asyncio.run(statistikas.read(client, "US", "", "US unemployment rate in June 2019?", RULE, dt.date(2027, 1, 1)))
    assert client.asked[0][2] == {"seriesid": ["LNS14000000"], "startyear": "2018", "endyear": "2027"}


# --- time of long questions ---

@pytest.mark.parametrize("work, start, part", [
    (kreditsla.read, "Credit? ", "below 99% "), (kreditsla.read, "Credit? ", "10% credit "),
    (kreditsla.read, "Credit? below 9%", " is a credit"), (bar.weighed, "", "7 bars of "),
    (bar.weighed, "9 bars of 4 oz ", "7 bars belong to "),
    (laporanais.from_log, "", "10:00 at 50.1 N, 1.2 E, "), (kepalasurat.read, "From: a@b.example ", "SPF: pass for "),
    (kepalasurat.read, "From: a@b.example spf=fail ", "is DMARC "), (kepalasurat.read, "From: a@b.example ", "DKIM signature by a.b "),
    (kepalasurat.read, "will ", "SPF passed for the "), (statistikas.months_of, "", "2026 June "), (kapal.worked_out, "", "10:00:00 50.1 N 1.2 E ")])
def test_long_questions_are_read_quickly(work, start, part):
    within(1.5, work, start + filled(part))


@pytest.mark.parametrize("bars", ["20 bars, each 5 kg", "20 bars, each weighing 5 kg", "20 bars of 5 kg each", "20 bars at 5 kg"])
def test_the_size_of_a_bar_may_come_before_or_after_each(bars):
    assert bar.weighed(f"The vault has {bars}.") == "The vault has 100.00 kg."


def test_bars_that_are_left_over_are_not_ignored():
    assert bar.weighed("The vault has 20 bars of 5 kg, and 3 damaged bars went out.") is None


def test_a_day_ahead_has_no_debt_figure():
    today = dt.date(2027, 1, 1)
    assert statistikas.day_of("the debt on 30 June 2027", today) is None and statistikas.day_of("the debt on 30 June 2026", today) == dt.date(2026, 6, 30)


@pytest.mark.parametrize("newest, known", [("2026-06-29", True), ("2026-05-29", False)])
def test_a_debt_row_far_from_the_day_is_not_given_for_it(newest, known):
    class Treasury:
        async def fetch(self, source, params=None, payload=None, path=""):
            body = {"data": [{"record_date": newest, "tot_pub_debt_out_amt": "36000000000000.00"}]}
            return Reading(source, source, "https://agency.example", json.dumps(body).encode(), "2027-01-01T06:30:00Z")
    found = asyncio.run(statistikas.read(Treasury(), "US", "", "US national debt on 30 June 2026?", RULE, dt.date(2027, 1, 1)))
    assert bool(found) is known


def test_tests_that_are_run_by_the_asker_are_read():
    assert said("test-regression", "We run the test suite nightly. After the change all tests pass. Any regression?")["verdict"] == "pass"


MAIL = "From: orders@harbour.example. "


@pytest.mark.parametrize("question, passed, says", [
    (MAIL + "SPF passed for bounce.sender.example. DKIM signature by sender.example verified. Policy p=reject. What happens to the mail?", False, "refuse"),
    (MAIL + "SPF fails. DKIM passes with d=news.harbour.example. Policy p=quarantine, adkim=r. Will it be delivered?", True, "matches"),
    (MAIL + "SPF fails. DKIM passes with d=news.harbour.example. Policy p=quarantine, adkim=s. Will it be delivered?", False, "spam folder"),
    ("Does a message pass DMARC if SPF fails, DKIM passes with d=news.harbour.example and the From domain is harbour.example with adkim=r?", True, "matches"),
    (MAIL + "SPF failed and there is no DKIM signature. Policy p=none. Will it be rejected?", False, "can still be delivered"),
    (MAIL + "SPF failed and there is no DKIM signature. Policy p=none. Will it be rejected?", False, "there is no DKIM signature"),
    (MAIL + "SPF passed for harbour.example, no DKIM signature, p=reject. Is the mail refused?", True, "not applied"),
    ("Will a mail from a@harbour.example be rejected if SPF passes for harbour.example and p=reject?", True, "not applied"),
    (MAIL + "SPF fails on forwarding but DKIM survives with d=harbour.example. Does DMARC pass?", None, "Cannot tell")])
def test_results_told_with_verbs_are_judged(question, passed, says):
    judged = kepalasurat.read(question)
    assert judged.passed is passed and says in judged.text


@pytest.mark.parametrize("question", ["Does DMARC pass if SPF fails?", "Will mail from harbour.example be rejected?", "Does harbour.example have p=reject?"])
def test_a_domain_without_a_message_is_looked_up(question):
    assert kepalasurat.read(question) is None


@pytest.mark.parametrize("pool", ["SOL/USDT pool of Orca on Solana", "stETH/ETH pool on Curve"])
def test_a_pool_that_is_not_read_is_not_given_the_value_of_its_protocol(pool):
    body = said("tvl", f"How much is locked in the {pool}?")
    assert body["verdict"] == "not_covered" and body["tvl_usd"] is None
