"""Shapes of question the node asks in its epochs, in words of our own: what the question sets or names wins over the usual reading. No network."""
import asyncio
import json

import pytest
from test_buta_daftar import Written
from test_gelombang_2b import Source

from app import run
from teras import bayaran, ekonomi, katalog, namadomain, rekodnama, susunan
from ukur.rakaman import Replay

LIVE = katalog.live()
MACRO = LIVE["macro-print"].entry["options"]


def said(service, question, client=None, **params):
    return asyncio.run(run(LIVE[service], {"question": question, **params}, client or Replay(service)))


# --- vuln-triage: the order the question sets, and the asset beside each id ---

def flaws(**scores):
    """Every CVE-2026-<number> with (score, EPSS, on the CISA list); None = published nowhere."""
    held = {f"CVE-2026-{key[1:]}": value for key, value in scores.items()}

    class Flaws(Source):
        async def _http(self, method, url, headers, body):
            cve = next((cve for cve in held if cve in url.replace("%2C", ",") and "epss" not in url), None)
            if "known_exploited" in url:
                rows = [{"cveID": cve, "dateAdded": "2026-01-01", "dueDate": "2026-01-22"} for cve, row in held.items() if row and row[2]]
                return 200, json.dumps({"vulnerabilities": rows}).encode()
            if "epss" in url:
                return 200, json.dumps({"data": [{"cve": cve, "epss": str(row[1]), "percentile": "0.5", "date": "2026-12-24"} for cve, row in held.items() if row]}).encode()
            if not held.get(cve):
                return (200, b'{"vulnerabilities": []}') if "nvd" in url else (404, b"{}")
            metric = {"source": "nvd@nist.gov", "type": "Primary", "cvssData": {"baseScore": held[cve][0], "vectorString": "x"}}
            return 200, json.dumps({"vulnerabilities": [{"cve": {"metrics": {"cvssMetricV31": [metric]}, "descriptions": []}}]}).encode()
    return Flaws({})


THREE = {"n1001": (9.8, 0.9, True), "n1002": (6.1, 0.2, False), "n1003": (8.2, 0.01, False)}


@pytest.mark.parametrize(("question", "order"), [
    ("Triage CVE-2026-1001 in a mail relay (internal only); CVE-2026-1002 in a shop (internet-facing); CVE-2026-1003 in a wiki (internal only). "
     "Internet-facing systems come first, then CVSS v3.1 base score.", "213"),
    ("Sort CVE-2026-1002, CVE-2026-1003 and CVE-2026-1001 by CVSS base score.", "132"),
    ("Rank by EPSS, then by CVSS: CVE-2026-1003, CVE-2026-1002, CVE-2026-1001.", "123"),
    ("Order CVE-2026-1001, CVE-2026-1002, CVE-2026-1003 by CVSS score, lowest first.", "231"),
    ("Known exploited ones go first, then severity: CVE-2026-1002, CVE-2026-1003, CVE-2026-1001.", "132"),
])
def test_the_order_a_question_sets_is_kept(question, order):
    body = said("vuln-triage", question, flaws(**THREE), cve_id="CVE-2026-1001")
    assert [row["cve_id"][-1] for row in body["ranking"]] == list(order)
    assert "The order is the one you set" in body["answer"]


@pytest.mark.parametrize("question", [
    "Which should be fixed first, CVE-2026-1001 with CVSS 9.8, CVE-2026-1002 or CVE-2026-1003?",
    "Rank CVE-2026-1001, CVE-2026-1002 and CVE-2026-1003 by urgency and say why.",
    "Rank by urgency, not by CVSS: CVE-2026-1001, CVE-2026-1002, CVE-2026-1003.",
])
def test_without_a_rule_the_usual_order_stands(question):
    body = said("vuln-triage", question, flaws(**THREE))
    assert body["order_asked"] == [] and [row["cve_id"][-1] for row in body["ranking"]] == ["1", "2", "3"]


def test_each_asset_moves_its_own_cve():
    body = said("vuln-triage", "Prioritise:\n- CVE-2026-1003 on an internet-facing portal\n- CVE-2026-1001 in an isolated lab", flaws(**THREE))
    assert {row["cve_id"][-1]: (row["priority"], row["asset"]) for row in body["ranking"]} == {"3": ("P2", "internet-facing"), "1": ("P2", "isolated")}
    both = said("vuln-triage", "Prioritise CVE-2026-1002 and CVE-2026-1003 on an internet-facing portal.", flaws(**THREE))
    assert {row["asset"] for row in both["ranking"]} == {"internet-facing"} and "Every priority was moved up" in both["answer"]


def test_figures_of_the_question_count_where_the_registers_have_none():
    body = said("vuln-triage", "Which goes first? CVE-2026-2001 (CVSS 5.3, EPSS 0.01), CVE-2026-2002 (CVSS 9.8, EPSS 0.92), CVE-2026-1003 (CVSS 1.0)?",
                flaws(n2001=None, n2002=None, n1003=THREE["n1003"]))
    assert [(row["cve_id"][-4:], row["priority"], row["cvss_base_score"]) for row in body["ranking"]] == [("2002", "P1", 9.8), ("1003", "P3", 8.2), ("2001", "P4", 5.3)]
    assert "Figures as given in the question, not looked up: CVE-2026-2001, CVE-2026-2002" in body["answer"] and body["confidence"] <= 0.5


def test_a_rule_inside_a_question_needs_by_or_then():
    assert susunan.wanted("Which internet-facing one should go first?") == []
    assert susunan.wanted("Tell us what to fix first on our internet-facing server: CVE-2026-1001 or CVE-2026-1002.") == []
    assert susunan.wanted("Two findings, rated by CVSS 9.8 and by EPSS 0.4: CVE-2026-1001 and CVE-2026-1002.") == []
    assert susunan.wanted("Fix these by Friday on our internet-facing server: CVE-2026-1001 and CVE-2026-1002.") == []
    assert susunan.wanted("Which goes first, by severity and then EPSS?") == [("cvss", False), ("epss", False)]


# --- macro-print: the indicator named, its unit, and more than one figure ---

@pytest.mark.parametrize(("text", "codes"), [
    ("nominal GDP (current US$) of Peru", ["NY.GDP.MKTP.CD"]), ("What was the GDP of Peru in 2020?", ["NY.GDP.MKTP.CD"]),
    ("GDP growth in Peru", ["NY.GDP.MKTP.KD.ZG"]), ("How much did the GDP of Peru grow in 2021?", ["NY.GDP.MKTP.KD.ZG"]),
    ("How fast did the economy of Peru grow?", ["NY.GDP.MKTP.KD.ZG"]), ("GDP per capita of Peru", ["NY.GDP.PCAP.CD"]),
    ("GDP per capita growth in Peru", ["NY.GDP.PCAP.KD.ZG"]), ("GDP per capita, PPP", ["NY.GDP.PCAP.PP.CD"]), ("government debt as a share of GDP", ["GC.DOD.TOTL.GD.ZS"]),
    ("female unemployment", ["SL.UEM.TOTL.FE.ZS"]), ("inflation and unemployment in Peru", ["FP.CPI.TOTL.ZG", "SL.UEM.TOTL.ZS"]),
    ("inflation by the GDP deflator", ["NY.GDP.DEFL.KD.ZG"]), ("population growth", ["SP.POP.GROW"]),
    ("real GDP per capita growth", ["NY.GDP.PCAP.KD.ZG"]), ("SP.POP.TOTL for Peru", ["SP.POP.TOTL"]), ("trade balance", [])])
def test_the_longest_words_name_the_indicator(text, codes):
    assert [code for code, _ in ekonomi.indicators(text, MACRO)] == codes


@pytest.mark.parametrize(("given", "text", "years"), [
    ("2020", "GDP in 2020, by data released in 2024", ["2020"]), ("", "real GDP (constant 2015 US$) in 2019", ["2019"]), ("", "unemployment as of 2021", ["2021"]),
    ("2022", "between 2020 and 2022", ["2020", "2022"]), ("", "on 2026-12-16", []), ("", "a GDP of $2020", [])])
def test_only_the_years_asked_count(given, text, years):
    assert ekonomi.years(given, text) == years


def test_every_indicator_with_words_has_a_code():
    assert set(MACRO["indicator_words"]) == set(MACRO["indicators"]) and len(set(MACRO["indicators"].values())) == len(MACRO["indicators"])


def bank(title, **values):
    """The World Bank with two countries; `values` are {country: {year: value}}."""
    rows = [{"id": "PER", "iso2Code": "PE", "name": "Peru"}, {"id": "CHL", "iso2Code": "CL", "name": "Chile"}]
    series = {f"/{place}/indicator/": [[{"lastupdated": "2026-12-16"}, [{"date": year, "value": value, "indicator": {"value": title}}
                                                                       for year, value in held.items()]]] for place, held in values.items()}
    return Written({**series, "worldbank": [[{}, rows]]})


def test_a_level_stands_in_value_with_its_unit_and_not_in_the_rate():
    body = said("macro-print", "Nominal GDP (current US$) of Peru in 2020?", bank("GDP (current US$)", PER={"2020": 201947000000.0}), country="Peru", year="2020")
    assert (body["value"], body["unit"], body["rate_pct"]) == (201947000000.0, "US dollars", None)
    assert body["answer"].startswith("Nominal GDP in Peru was 201.9 billion US dollars (201,947,000,000) in 2020")


def test_a_share_of_gdp_is_written_as_one():
    body = said("macro-print", "Government debt of Peru in 2020?", bank("Central government debt, total (% of GDP)", PER={"2020": 34.5}), country="Peru", year="2020")
    assert "was 34.5 % of GDP in 2020" in body["answer"] and (body["rate_pct"], body["unit"]) == (34.5, "percent")


def test_two_years_and_two_countries_are_compared():
    rate = "Unemployment, total (% of total labor force)"
    fell = said("macro-print", "How did unemployment in Peru change between 2020 and 2022?", bank(rate, PER={"2022": 4.0, "2020": 7.5}), country="Peru", year="2022")
    assert fell["answer"].startswith("The unemployment rate in Peru fell by 3.5 percentage points between 2020 and 2022.") and len(fell["figures"]) == 2
    two = said("macro-print", "Was unemployment higher in Peru or Chile in 2020?", bank(rate, PER={"2020": 7.5}, CHL={"2020": 10.8}), country="Peru", year="2020")
    assert two["answer"].startswith("The unemployment rate was higher in Chile than in Peru by 3.3 percentage points.")
    gap = said("macro-print", "Unemployment in Peru in 2020 and 2021?", bank(rate, PER={"2020": 7.5}))
    assert "no value of the unemployment rate in Peru in 2021 is published" in gap["answer"] and gap["confidence"] <= 0.5


# --- dns-records: the name below, the kind of text record, more types, a past day ---

ZONE = {("shop.example", "TXT"): ["v=spf1 include:a.example include:b.example ~all", "site-check=1"], ("_dmarc.shop.example", "TXT"): ["v=DMARC1; p=none; sp=reject"],
        ("shop.example", "A"): ["93.184.216.34"], ("shop.example", "AAAA"): ["2606:2800::1"], ("www.shop.example", "A"): ["93.184.216.35"],
        ("shop.example", "MX"): ["5 b.example", "5 c.example", "20 a.example"], ("k1._domainkey.shop.example", "TXT"): ["v=DKIM1; p=MIGf"]}


@pytest.fixture
def zone(monkeypatch):
    async def look_up(client, name, kind, asked, labels_max):
        view = namadomain.View("Cloudflare", "NOERROR", list(ZONE.get((name, kind), [])), evidence={"source": "s", "url": "u", "retrieved_at": "t"})
        return "shop.example", [], [view], "none asked", False
    monkeypatch.setattr(namadomain, "look_up", look_up)


@pytest.mark.parametrize(("question", "kind", "start"), [
    ("Does shop.example publish a DMARC record, and what is its policy?", "TXT", "Yes. _dmarc.shop.example has this DMARC record: v=DMARC1; p=none; sp=reject. "
     "Its policy is p=none."),
    ("What does the record at _dmarc.shop.example say?", "TXT", "_dmarc.shop.example has this DMARC record"),
    ("What is the SPF record of shop.example, and how many includes has it?", "TXT",
     "shop.example has this SPF record: v=spf1 include:a.example include:b.example ~all. It has 2 include mechanisms."),
    ("Do SPF and DMARC records exist for shop.example?", "TXT", "Yes. shop.example has this SPF record: v=spf1 include:a.example include:b.example ~all. "
     "_dmarc.shop.example has"),
    ("Is there a DKIM key for shop.example under the selector k1?", "TXT", "Yes. k1._domainkey.shop.example has this DKIM record"),
    ("List the TXT records of shop.example.", "TXT", "shop.example has 2 TXT records"),
    ("What are the A records of www.shop.example?", "A", "www.shop.example has 1 A record: 93.184.216.35"),
    ("Look up the A and AAAA records of shop.example.", "A", "shop.example has 1 A record: 93.184.216.34. shop.example has 1 AAAA record: 2606:2800::1."),
    ("Which mail server of shop.example has the highest priority?", "MX", "shop.example has 3 MX records: 5 b.example; 5 c.example; 20 a.example. "
     "Tried first: b.example and c.example (preference 5"),
])
def test_what_the_question_names_is_looked_up(zone, question, kind, start):
    assert said("dns-records", question, name="shop.example", record_type=kind)["answer"].startswith(start)


def test_a_text_record_of_another_kind_is_no_spf_record():
    assert rekodnama.picked("SPF", "a.example", ["site-check=1"], "") == (False, "a.example has no SPF record: none of its 1 TXT records is one")


def test_a_past_day_is_never_answered_as_if_it_were_read(zone):
    old = said("dns-records", "Did shop.example have an MX record on 14 March 2024?", name="shop.example", record_type="MX")["answer"]
    assert old.startswith("shop.example has 3 MX records") and "those of 14 March 2024 cannot be read" in old
    assert "cannot be read" not in said("dns-records", "Does shop.example have an MX record?", name="shop.example", record_type="MX")["answer"]


# --- payment-id: what an IBAN needs, several identifiers, another network ---

def test_the_check_digits_an_iban_needs():
    for good in ("DE89370400440532013000", "GB82WEST12345698765432", "NO9386011117947", "FR1420041010050500013M02606"):
        held = bayaran.iban(good[:2] + "00" + good[4:])
        assert held.check_digits == good[2:4] and not held.checksum_ok and bayaran.iban(good).remainder == 1
    assert bayaran.iban("IT60X0542811101000000123456").bank_code == "05428" and bayaran.iban("DE8937040044").bank_code is None


def test_every_country_with_a_bank_code_has_a_length():
    held = bayaran.settings()
    assert set(held["iban_bank"]) <= set(held["iban_lengths"]) and all(isinstance(country, str) for country in held["iban_lengths"])


def test_the_length_of_a_card_and_the_district_of_a_routing_number():
    assert "Discover card numbers have 16, 17, 18 or 19 digits." in said("payment-id", "How many digits do cards with BIN 601100 have?")["answer"]
    assert "Federal Reserve district 1 (Boston)" in said("payment-id", "Which Federal Reserve district is routing number 011000015 in?")["answer"]
    assert [bayaran.district(head) for head in ("12", "21", "32", "61", "72", "80", "00")] == [
        (12, "San Francisco"), (1, "Boston"), (12, "San Francisco"), (1, "Boston"), (12, "San Francisco"), None, None]


@pytest.mark.parametrize(("question", "start", "valid"), [
    ("Is BIN 510510 a Mastercard, and is routing number 021000022 valid?", "Yes, BIN 510510 is a valid Mastercard prefix", False),
    ("Are NL91ABNA0417164300 and DE89370400440532013000 valid IBANs?", "Yes, the IBAN NL91ABNA0417164300", True),
    ("Is BIN 371449 a Visa prefix?", "No, BIN 371449 is not Visa: it is American Express.", True),
    ("Is BIN 371449 an Amex prefix?", "Yes, BIN 371449 is a valid American Express prefix", True)])
def test_each_identifier_and_the_network_named(question, start, valid):
    body = said("payment-id", question)
    assert body["answer"].startswith(start) and body["valid"] is valid
    assert len(body.get("identifiers", [0])) == (2 if " and " in question else 1)
