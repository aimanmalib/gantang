"""Shapes of question the node asks in its epochs, in our own words: a signature that is not needed, periods given in hours, goods weighed with their packing, serials beside a
revoked list, transfers with one amount for all, jobs that can start again, tags that sign each tap, web weaknesses told in words. No network."""
import asyncio
import datetime as dt
from decimal import Decimal
from types import SimpleNamespace

import pytest

from servis import company_enrich, filing_watch, gas_fee, return_window, storm_alert
from teras import (
    failan,
    invoisberat,
    jamtempoh,
    janjihantar,
    keadaankontrak,
    lemahweb,
    nisbah,
    parafrasa,
    pasangannama,
    profil,
    rawak,
    samarata,
    sirisijil,
    tagdinamik,
    tandatangan,
)
from teras.katalog import Ask
from ujian.pantas import filled, within
from ujian.test_soalan_nod_7 import said

WINDOW = "Collected 2026-12-04 at 09:30, cut-off 15:00, 2 to 4 business days, "


# --- delivery-window: the signature ---

@pytest.mark.parametrize("told, needed", [
    ("no signature required", False), ("signature not required", False), ("a signature isn't required", False), ("signature on delivery: no", False),
    ("does not need a signature", False), ("left without a signature", False), ("signature waived", False),
    ("signature required", True), ("signature on delivery: yes", True), ("requires an adult signature", True), ("a signature is needed on delivery", True),
    ("signature on delivery", None), ("no signature required, signature required", None)])
def test_the_signature_rule_is_told_as_the_question_has_it(told, needed):
    body = said("delivery-window", f"{WINDOW}{told}. Earliest and latest delivery date?")
    assert "First delivery date Tuesday 8 December 2026, last Thursday 10 December 2026" in body["answer"]
    assert ("No signature is required." in body["answer"], "A signature is required" in body["answer"]) == (needed is False, needed is True)
    assert body["signature_required"] is needed


def test_a_question_about_the_signature_says_nothing():
    assert tandatangan.read("Is a signature required? Earliest and latest day?") is None


# --- sla-math: a period in hours ---

@pytest.mark.parametrize("question, uptime, met", [
    ("Over 720 April hours, 3 hours were offline and 6 further hours were below the agreed level. The minimum is 98.8%. Met?", 98.75, False),
    ("In a 672-hour month the pump was down for 90 minutes. SLA 99.7%. Met?", 99.776786, True)])
def test_a_period_in_hours_is_the_whole(question, uptime, met):
    body = said("sla-math", question, period="720 April hours")
    assert (body["uptime_pct"], body["compliant"]) == (uptime, met) and "hours down out of" in body["answer"]


@pytest.mark.parametrize("question", [
    "During 744 July hours 8 hours were down, of which 3 were planned. SLA 99%. Met?",          # a part of a part
    "During 744 July hours 8 hours were down and 4 hours were below flow. SLA 99%. Met?",       # they may be the same hours
    "During 744 July hours 8 hours were down. 5 tickets came. SLA 99%. Met?",                   # a figure without a place
    "During 744 July hours 8 hours were down for planned maintenance. SLA 99%. Met?",
    "During 744 July hours 8 hours were sunny. SLA 99%. Met?",
    "During 745 July hours 8 hours were down. SLA 99%. Met?",                                   # no whole number of days
    "During 744 July hours 8 hours were down. SLA 99%, target 98%. Met?",
    "A 720-hour month, 99.9% SLA. How many minutes are allowed?"])
def test_hours_that_cannot_be_placed_are_left(question):
    assert jamtempoh.read(question) is None


# --- invoice-match: packing billed as goods ---

BY_WEIGHT = ("PO-5: 200 kg tea @ USD 9.00/kg = USD 1,800.00, freight USD 50.00. Receipt: gross 215 kg, tare 15 kg, net {net} kg. "
             "Invoice bills {n} kg @ USD {p}/kg + freight USD {f}.")


@pytest.mark.parametrize("n, p, f, good, gap", [
    ("215", "9.00", "50.00", False, "135"), ("200", "9.00", "50.00", True, "0"), ("200", "9.50", "50.00", False, "100"), ("200", "9.00", "70.00", False, "20")])
def test_only_the_net_weight_is_owed(n, p, f, good, gap):
    told = invoisberat.read(BY_WEIGHT.format(net=200, n=n, p=p, f=f))
    assert (told.good, told.gap) == (good, Decimal(gap))


@pytest.mark.parametrize("question", [
    BY_WEIGHT.format(net=201, n=215, p="9.00", f="50.00"),                                        # gross, tare and net do not agree
    BY_WEIGHT.format(net=200, n=208, p="9.00", f="50.00"),                                        # neither weight is billed
    BY_WEIGHT.format(net=200, n=215, p="9.00", f="50.00") + " VAT 5%.",
    BY_WEIGHT.format(net=200, n=215, p="9.00", f="50.00") + " Total USD 1,900.00.",               # the stated total is another
    BY_WEIGHT.format(net=200, n=215, p="9.00", f="50.00").replace("USD 1,800.00", "USD 1,801.00")])
def test_weights_that_do_not_agree_are_left(question):
    assert invoisberat.read(question) is None


# --- document-seal: serials ---

@pytest.mark.parametrize("own, listed", [("0A:33:91", False), ("0A:33:85", True), ("0a3385", True)])
def test_a_serial_is_looked_up_in_the_revoked_ones(own, listed):
    text = f"Signed (serial {own}); the CRL of 2026-11-01 lists revoked serials [0A:33:80, 0A:33:85]; the digest matches. Authentic?"
    assert ("is revoked" in sirisijil.told(text)) is listed
    assert said("document-seal", text)["authentic"] is not listed


def test_without_its_own_serial_nothing_is_said():
    text = "Signed by the chamber; the CRL lists revoked serials [0A:33:80, 0A:33:85]."
    assert sirisijil.told(text) == text


# --- wash-trading: one amount for all ---

def test_one_amount_is_given_to_every_transfer():
    assert samarata.written("A=0xaa11...bb22 -> B at 10:00, B -> A at 10:01, each exactly 40 TOKEN") == "A sold 40 to B. B sold 40 to A."
    assert samarata.written("A -> B: 50 and B -> A: 60, each 40 TOKEN") is None
    assert samarata.written("A -> B at 10:00, B -> A at 10:01") is None
    assert samarata.written("A -> B, B -> A, each 40 TOKEN, then each 50 TOKEN") is None


# --- contract-audit: states ---

SHOP = "contract S{{enum P{{Open,Paid,Done}}P p;function pay()external{{{pay}}}function done()external{{require(p==P.Paid);p=P.Done;}}}}"


@pytest.mark.parametrize("pay, found", [
    ("require(p!=P.Paid);p=P.Paid;", True), ('require(p != P.Paid, "busy"); p = P.Paid;', True), ("require(p==P.Open);p=P.Paid;", False),
    ("require(p!=P.Paid);require(p!=P.Done);p=P.Paid;", False), ("if(p==P.Done)revert();require(p!=P.Paid);p=P.Paid;", False),
    ("if(msg.value==0)revert();require(p!=P.Paid);p=P.Paid;", True)])
def test_a_finished_job_starts_again_only_when_the_guard_lets_it(pay, found):
    source = SHOP.format(pay=pay)
    assert bool(keadaankontrak.reopened(source)) is found
    assert keadaankontrak.one_way(source) is (pay.startswith("require(p==") or "P.Done);p" in pay)
    assert ("state_loop" in said("contract-audit", f"Can a done order be paid again? {source}")["rules"]) is found


def test_a_step_from_two_states_is_not_called_one_way():
    source = SHOP.format(pay="require(p==P.Open);p=P.Paid;").replace("require(p==P.Paid)", "require(p!=P.Done)")
    assert keadaankontrak.machine(source) and not keadaankontrak.one_way(source) and not keadaankontrak.reopened(source)


# --- product-code: tags ---

@pytest.mark.parametrize("question, verdict", [
    ("The chip signs a new code at every tap. Can a clone copy it?", "copy_fails"),
    ("The label is a fixed QR code. Can a forger copy it?", "copy_works"),
    ("The chip has a new code at every tap, but it is not signed. Can a clone copy it?", None),
    ("The chip signs a new code at every tap beside a printed serial number. Can a clone copy it?", None),
    ("The chip signs a new code at every tap. Is the watch real?", None),
    ("The box has a red ribbon. Can a forger copy it?", None)])
def test_a_tag_is_judged_only_when_its_kind_is_told(question, verdict):
    assert (tagdinamik.read(question) or [None])[0] == verdict


# --- dependency-cve: random values and weaknesses in words ---

@pytest.mark.parametrize("code, good", [
    ("t = secrets.token_hex(16)  # session token", True), ("t = secrets.token_hex(15)  # session token", False), ("t = secrets.token_urlsafe()  # reset token", True),
    ("t = secrets.token_hex(16); console.log(t)  # session token", None), ("t = os.urandom(32)  # colour of the chart", None),
    ("t = secrets.token_hex(16); u = os.urandom(16)  # tokens", None)])
def test_a_random_value_is_judged_by_its_bits(code, good):
    held = rawak.read(code)
    assert (held[0] if held else None) is good


@pytest.mark.parametrize("text, cwe", [
    ("A public S3 bucket holds all invoices.", "CWE-732"), ("The bucket is public but only for the logo.", None), ("We keep the JWT in localStorage.", "CWE-922"),
    ("The JWT was moved out of localStorage.", None), ("CSRF is only stopped by a Content-Type check.", "CWE-352"), ("CSRF: double-submit cookie, Content-Type check.", None),
    ("Passwords are saved as plain SHA1.", "CWE-916"), ("Passwords are hashed with bcrypt, not MD5, in the database.", None),
    ("The API takes the account id from another user's URL without an owner check.", "CWE-639"), ("The login has no rate limit.", "CWE-307"),
    ("The login allows unlimited password tries.", "CWE-307"),
    ("Our logs contain full API keys.", "CWE-532"), ("API keys are masked in the logs.", None), ("Redirect to any address in the next parameter.", "CWE-601"),
    ("Redirect to the next parameter without a check, but only from an allow-list.", None), ("requests.get(user_url)", "CWE-918"), ("requests.get(API)", None)])
def test_a_weakness_in_words_is_named(text, cwe):
    assert (lemahweb.read(text) or {}).get("cwe") == cwe
    if cwe:
        assert cwe in said("dependency-cve", f"Finding? {text}")["answer"]


@pytest.mark.parametrize("code, weak", [("otp = random.randint(0, 999999)", True), ("session = Math.random()", True), ("jitter = Math.random() * 5", False)])
def test_a_predictable_secret_is_a_weakness(code, weak):
    assert ("CWE-338" in said("dependency-cve", f"Review: {code}")["answer"]) is weak


# --- reserve-ratio, text-overlap, sanctions-screen, bin-stock ---

def test_a_holding_is_set_against_the_shares():
    held = nisbah.stated("Token T: $51.0M face value held at a custodian vs 50M shares minted.")
    assert (held.reserve, held.supply) == (51_000_000, 50_000_000)
    for text in ("Token T: $51.0M face value vs 50M shares minted.", "Token T: $51.0M held vs 50M people", "Token T: $51.0M held, 3 vaults vs 50M shares minted"):
        assert nisbah.against(text.lower()) is None


PAIR = ('Copying? Source: "A desert is a dry place where very little rain falls in a year." {told} "{second}"')
CLOSE = "A desert is an arid region where hardly any rain comes down in a year."


@pytest.mark.parametrize("told, second, verdict", [
    ("Essay, no source given:", CLOSE, "paraphrase_plagiarism"), ("Essay:", CLOSE, "no_significant_overlap"),
    ("Essay, no source given:", "Camels store fat in their humps and can walk for days without a drink.", "no_significant_overlap")])
def test_a_rewording_without_a_source_is_a_copy(told, second, verdict):
    assert said("text-overlap", PAIR.format(told=told, second=second))["verdict"] == verdict


def test_the_order_of_the_words_is_measured():
    assert parafrasa.in_order("a b c d".split(), "a x c d y".split()) == 0.75
    assert parafrasa.in_order("a b c d".split(), "d c b a".split()) == 0.25


@pytest.mark.parametrize("question, match, words", [
    ("Compare 'Delta Marine Ltd', registered in Malta, against list entry 'Delta Marine LLC', registered in Syria.", None, "Possible match"),
    ("Compare 'Delta Marine Ltd' against list entry 'Delta Marine LLC'.", True, "has the same name"),
    ("Is 'Delta Marine Ltd', based in Malta, the same as list entry 'Delta Marine LLC', based in Syria?", None, "Possible match"),
    ("Is 'Delta Marine Ltd' the same party as the SDN entry 'Delta Foods Ltd'?", False, 'share only "delta"'),
    ("Compare 'Delta Marine Ltd' against list entry 'Delta Foods LLC'.", False, 'share only "delta"'),
    ("Compare 'Delta Trading Ltd' against list entry 'Omega Trading LLC'.", False, "no distinctive part")])
def test_two_names_are_set_side_by_side(question, match, words):
    told = pasangannama.read(question)
    assert told.match is match and words in told.text


def test_the_lists_are_searched_beside_the_pair():
    asked = []

    async def answer(ask, client):
        asked.append(ask.get("name"))
        return {"answer": "No. Delta Foods Ltd does not match."}
    told = pasangannama.read("Compare 'Delta Foods Ltd' against list entry 'Delta Marine LLC'.")
    body = asyncio.run(told.through(answer, Ask("x"), None))
    assert asked == ["Delta Foods Ltd"] and "does not match" in body["answer"] and body["pair_match"] is False


def test_another_entry_that_fits_the_name_is_told_first():
    async def answer(ask, client):
        return {"answer": "Yes. Delta Foods Ltd is on a list.", "matched": True}
    told = pasangannama.read("Compare 'Delta Foods Ltd' against list entry 'Delta Marine LLC'.")
    body = asyncio.run(told.through(answer, Ask("x"), None))
    assert body["answer"].startswith("Yes. Delta Foods Ltd is on a list. Beside the entry") and body["pair_match"] is False


def test_no_count_is_guessed():
    text = said("bin-stock", "Live count of AB-7 in Turin? No export is attached.", sku="AB-7")["answer"]
    assert "none should be guessed" in text and "WMS export" in text


# --- return-window, filing-watch, gas-fee, storm-alert, company-enrich ---

def test_a_last_day_needs_a_first_day():
    text = said("return-window", "14-day returns. Can this lamp be returned, and what is the refund?")["answer"]
    assert "no purchase or delivery date" in text and "no price is given" in text
    assert "no price" not in said("return-window", "14-day returns. Can this $30 lamp be returned, and what is the refund?")["answer"]
    assert "no purchase" not in said("return-window", "14-day returns, delivered 2026-12-01. Can this lamp be returned until when?")["answer"]
    assert "no price is given" in said("return-window", "14-day returns. Until when can I return it and how much do I get back?")["answer"]
    assert return_window.OUTCOME.search("the cutoff date, please?")


def test_the_weekday_is_asked_by_name():
    assert failan.WEEKDAY.search("the weekday of the 8-K?") and failan.WEEKDAY.search("which day of the week?") and not failan.WEEKDAY.search("which day was it filed?")
    assert filing_watch.failan is failan


@pytest.mark.parametrize("question, said_in_coin", [
    ("cost of a transfer in AVAX and USD", True), ("what does it cost in AVAX?", True), ("cost of an AVAX transfer", False), ("cost of an AVAX transfer in USD", False)])
def test_the_cost_is_given_in_the_coin_when_asked(question, said_in_coin):
    assert gas_fee.in_coin(question, "AVAX", Decimal(25), 21000) == (" 0.000525 AVAX," if said_in_coin else "")


def test_figures_asked_for_are_known():
    assert storm_alert.FIGURES.search("strongest: peak gust, and how much rain?") and not storm_alert.FIGURES.search("is a storm coming, with rain?")


def test_the_exchange_is_told_when_asked():
    row = {"company": "Volt AG", "domain": None, "counts": [], "industry": "rail", "headquarters": "Bern", "exchange": "SIX Swiss Exchange"}
    assert profil.one_company(row, "On which stock exchange is Volt AG listed?", [], dt.date(2026, 1, 1))[0].endswith("listed on SIX Swiss Exchange")
    assert "exchange" not in profil.one_company(row, "Where is Volt AG based?", [], dt.date(2026, 1, 1))[0].lower()
    assert profil.one_company(row | {"exchange": None}, "On which stock exchange is it?", [], dt.date(2026, 1, 1))[0].endswith("no stock exchange listed")
    held = company_enrich.facts({"id": "Q1", "claims": {"P414": [{"rank": "normal", "mainsnak": {"snaktype": "value", "datavalue": {"value": {"id": "Q9"}}}}]}}, None,
                                {"Q9": "SIX Swiss Exchange"}, {}, {"max_industries": 3})
    assert held["exchange"] == "SIX Swiss Exchange"


# --- time ---

@pytest.mark.parametrize("part", ["5 hours down ", "signature is not ", "PO 5 kg a @ USD 5/kg ", "gross 5 kg ", "serial 0A:33:80, ", "0A:", "A -> B ", "A=0xaa..",
                                  "each 5 TOKEN ", "enum P{A,B}P p;", "require(p!=P.A);p=P.A;", "'Delta' against entry ", "new code every tap ", "can copy ", "vs 5m held ",
                                  "token reset ", "redirect next no ", "without a "])
def test_long_rows_do_not_hold_the_new_readers(part):
    def work(text):
        for module in (jamtempoh, invoisberat, tagdinamik, rawak, lemahweb, pasangannama, tandatangan):
            module.read(text)
        sirisijil.told(text)
        samarata.written(text)
        nisbah.against(text)
        keadaankontrak.reopened(text)
        janjihantar.read(text, (2, 4, True), [dt.date(2026, 11, 13)])
        parafrasa.NO_SOURCE.search(text)
        gas_fee.in_coin(text, "ETH", Decimal(1), 21000)
        return SimpleNamespace(done=True)
    within(1.0, work, filled(part, 8000))
