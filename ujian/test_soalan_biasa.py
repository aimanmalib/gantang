"""Everyday wordings that the services once failed to read, found with a blind set of questions before the release."""

import asyncio

import pytest

from app import run
from servis import ip_location, paper_search, sanctions_screen, vendor_check
from teras import arah, katalog, kerentanan, pakej
from teras.katalog import Ask, live
from ukur.rakaman import Replay


def ask(name, question, client=None, **params):
    return asyncio.run(run(live()[name], params | {"question": question}, client or Replay(name)))


QUOTE = "It was the best of times, it was the worst of times."


@pytest.mark.parametrize(
    "question, verdict, share",
    [
        ("Check originality: a student's essay matches 82% with a published article.", "plagiarism_likely", 82),
        ("The essay overlaps 8% with older work. Is that plagiarism?", "no_significant_overlap", 8),
        ("How much is copied? 1) The cat sat on the mat by the door. 2) The cat sat on the mat and slept.", "plagiarism_likely", 75),
        ("Reference: The quick brown fox jumps over the lazy dog. Candidate: A slow red fox walked past a sleeping dog. Plagiarized?", "no_significant_overlap", 0),
        ("Post A: Coffee is the most traded commodity after oil today. Post B: After oil coffee is the most traded commodity.", "plagiarism_likely", 75),
        (f'Original source: "{QUOTE}" Student essay: "{QUOTE[:-1]}, wrote Dickens in 1859." The student cites Dickens. Is this plagiarism?', "cited_overlap", 75),
        (f'Original source: "{QUOTE}" Student essay: "{QUOTE[:-1]}, wrote Dickens in 1859." The student never cites Dickens.', "plagiarism_likely", 75),
    ],
    ids=["matches", "overlaps", "numbered", "reference", "posts", "cited", "not-cited"],
)
def test_text_overlap(question, verdict, share):
    body = ask("text-overlap", question)
    assert (body["verdict"], body["overlap_pct"]) == (verdict, share)


@pytest.mark.parametrize(
    "question, refund, fee",
    [
        ("CANCELLATIONS ANY TIME CHARGE EUR 150 FOR CANCEL/REFUND. Is the ticket refundable and at what cost?", None, 150),
        ("Fare GBP 320. Rules: changes permitted for GBP 60 plus fare difference; cancellation before departure 50% of the fare. What do I get back?", 160, 160),
        ("Ticket valid 12 months, changes allowed free of charge, refund allowed less EUR 80. Ticket price EUR 400. What is refunded?", 320, 80),
        ("Rules: no-show fee USD 200, refundable before departure with USD 100 penalty. Ticket price USD 750. What do I get back?", 650, 100),
        ("Passenger is a no-show. Rules: no-show fee USD 200, refundable before departure with USD 100 penalty. Ticket price USD 750. What is the refund?", 550, 200),
    ],
    ids=["charge-for-cancel", "half-the-fare", "refund-less", "before-departure", "no-show"],
)
def test_fare_rules(question, refund, fee):
    body = ask("fare-rules", question)
    assert body["refundable"] is True
    assert (body["refund_amount"], body["cancellation_fee"]) == (refund, fee)


def test_stock_with_underscores():
    body = ask("bin-stock", "Inventory record: SKU=TX-9, location=B-04-2, on_hand=18, reserved=20, incoming=50 (ETA Friday). Can we ship an order of 15 today?")
    assert (body["sku"], body["quantity"]) == ("TX-9", 18)
    assert "cannot be supplied" in body["answer"]


def test_an_opening_count():
    assert ask("bin-stock", "Started with 80 pallets, received 20, shipped 35. How many pallets remain?")["quantity"] == 65


def test_an_order_against_stock():
    several = ask("bin-stock", "Warehouse A has 100 units and Warehouse B has 40 units of SKU X1. Can we fulfil an order of 120 units from a single warehouse?")
    assert "can be supplied" in several["answer"] and "Warehouse A alone has 100, not enough" in several["answer"]
    orders = ask("bin-stock", "Is there enough stock of item Z9 for 3 orders of 25 units if we hold 70?")
    assert orders["quantity"] == 70 and "75 units needed cannot be supplied in full: 5 short" in orders["answer"]
    moved = ask("bin-stock", "SKU 9001: beginning inventory 1,000; receipts 250; shipments 600; damaged 15. What is the ending inventory?")
    assert (moved["quantity"], moved["available"]) == (650, 635)


@pytest.mark.parametrize("written, confidence", [("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H", 0.99), ("AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H", 0.5)])
def test_a_vector_without_a_cve_is_scored(written, confidence):
    body = ask("cve-score", f"What is the CVSS base score for the vector {written}?")
    assert (body["cvss_score"], body["verdict"], body["confidence"]) == (9.8, "critical", confidence)


def test_half_a_vector_is_not_scored():
    assert ask("cve-score", "What is the CVSS base score for the vector CVSS:3.1/AV:N/AC:L/PR:N?")["verdict"] == "insufficient_input"


@pytest.mark.parametrize(
    "question, priority",
    [
        ("CVSS 9.8, EPSS 0.02, internal server with no internet exposure, no known exploit. What priority should this vulnerability get?", "P3"),
        ("CVSS 9.8, EPSS 0.02, no known exploit. What priority should this vulnerability get?", "P2"),
        ("A flaw has a CVSS score of 7.5 and EPSS of 64%. How urgent is it?", "P1"),
        ("A flaw with CVSS 5.4 is actively exploited. How urgent is it?", "P1"),
        ("A flaw with CVSS 5.4 is not actively exploited. How urgent is it?", "P4"),
        ("A flaw with CVSS 6.5 on a public web server with a public exploit available. Priority?", "P2"),
        ("A flaw with CVSS 6.5 and no public exploit. Priority?", "P4"),
        ("A flaw has CVSS v3.1 base score 7.2 and EPSS 0.3%. How urgent is it?", "P3"),
    ],
)
def test_triage_from_the_figures_given(question, priority):
    body = ask("vuln-triage", question)
    assert body["verdict"] == priority
    assert "as given in the question" in body["answer"]


def test_counts_of_findings_are_no_score():
    assert ask("vuln-triage", "A scanner reports 3 critical, 12 high and 40 medium findings. Which one first?")["verdict"] == "insufficient_input"


UNSAFE = [
    ('query = "SELECT * FROM users WHERE id = " + request.args["id"]', "CWE-89"),
    ('cursor.execute(f"SELECT * FROM users WHERE name = \'{name}\'")', "CWE-89"),
    ('def run(cmd): os.system("ping " + cmd)', "CWE-78"),
    ("subprocess.run(cmd, shell=True)", "CWE-78"),
    ('function withdraw() { msg.sender.call{value: balances[msg.sender]}(""); balances[msg.sender] = 0; }', "CWE-841"),
    ("data = pickle.loads(body)", "CWE-502"),
    ("eval(request.body.code)", "CWE-95"),
    ("require(tx.origin == owner);", "CWE-477"),
    ("el.innerHTML = params.name;", "CWE-79"),
    ("requests.get(url, verify=False)", "CWE-295"),
    ("app.get('/u', (req, res) => res.send('<h1>' + req.query.name + '</h1>'))", "CWE-79"),
    ("function kill() public { selfdestruct(msg.sender); }", "CWE-284"),
    ("char buf[10]; strcpy(buf, argv[1]);", "CWE-120"),
]
SAFE = [
    'cursor.execute("SELECT * FROM users WHERE id = %s", (user_id,))',
    'subprocess.run(["ping", host])',
    'function withdraw() { uint a = balances[msg.sender]; balances[msg.sender] = 0; msg.sender.call{value: a}(""); }',
    "config = yaml.load(text, Loader=yaml.SafeLoader)",
    'el.innerHTML = "";',
    "function kill() public { require(msg.sender == owner); selfdestruct(owner); }",
    "Please select a package from the list and update it",
]


@pytest.mark.parametrize("code, cwe", UNSAFE, ids=[f"{cwe}-{n}" for n, (_, cwe) in enumerate(UNSAFE)])
def test_a_weakness_in_pasted_code(code, cwe):
    body = ask("dependency-cve", f"Review this code for security issues: {code}")
    assert [row["cwe"] for row in body["weaknesses"]] == [cwe]
    assert body["vulnerability_count"] == 1 and cwe in body["issues"][0]
    assert body["verdict"] == ("Needs changes" if cwe in ("CWE-79", "CWE-295") else "Insecure") and body["confidence"] <= 0.5


@pytest.mark.parametrize("code", SAFE, ids=range(len(SAFE)))
def test_code_without_a_known_weakness_is_not_called_secure(code):
    assert ask("dependency-cve", f"Review this code for security issues: {code}")["verdict"] == "insufficient_input"


@pytest.mark.parametrize(
    "question, authentic",
    [
        ("A bank statement shows a font change in the balance column and the running total does not add up. Is it forged?", False),
        ("Is the notarized deed genuine if the notary's commission expired on 2024-01-31 and the deed is dated 2024-03-15?", False),
        ("Is the notarized deed genuine if the notary's commission expired on 2024-04-30 and the deed is dated 2024-03-15?", None),
        ("The signer's certificate expired in 2022 but the contract was signed in 2023. Is it valid?", False),
        ("The signer's certificate expired in 2024 and the contract was signed in 2023. Is it valid?", None),
        ("Is this diploma authentic? The registrar has no record of the graduate.", False),
        ("Was this bank statement edited in Photoshop?", None),
        ("Is the invoice genuine? Its metadata says it was edited in Photoshop.", False),
        ("Is the invoice genuine if it was edited in Photoshop?", False),
    ],
)
def test_reported_signs_on_a_document(question, authentic):
    assert ask("document-seal", question)["authentic"] is authentic


def test_a_hash_that_is_no_transaction_is_not_denied():
    class Empty(Replay):
        async def _http(self, method, url, headers, body):
            return 200, b'{"jsonrpc":"2.0","id":1,"result":null}'

    value = "0x3202beb1d4287c5cfe6d05c6cce263e09f1b4fde1153ae5a82ffc28fbf67f360"
    unclear = ask("chain-proof", f"Was a bridge message with root {value} on Ethereum relayed to Arbitrum?", Empty())
    assert unclear["consistent"] is None and unclear["confidence"] <= 0.5
    assert ask("chain-proof", f"Did the bridge transfer {value} from Ethereum to Arbitrum complete?", Empty())["consistent"] is False


@pytest.mark.parametrize(
    "question, query",
    [
        ('Who wrote "Attention Is All You Need" and when was it published?', "Attention Is All You Need"),
        ("Find peer-reviewed studies on the effect of mindfulness on anxiety published since 2020.", "the effect of mindfulness on anxiety"),
        ("Is there evidence that vitamin D reduces COVID-19 severity?", "vitamin D reduces COVID-19 severity"),
        ("What are the most cited papers on graphene?", "graphene"),
        ("Is there a systematic review of intermittent fasting for weight loss?", "intermittent fasting for weight loss"),
        ("Give me 3 peer reviewed articles about microplastics in human blood", "microplastics in human blood"),
        ("Papers by Geoffrey Hinton on capsule networks", "Geoffrey Hinton on capsule networks"),
    ],
)
def test_the_query_is_the_topic(question, query):
    rule = live()["paper-search"].entry["options"]
    assert paper_search.query_of(Ask(question, {}, rule), rule) == query


@pytest.mark.parametrize(
    "question, vendor",
    [
        ("Vendor verification: SAP SE, Germany, VAT DE143454214. Is it registered?", "SAP SE"),
        ("Can we onboard Booking.com B.V., VAT NL805734958B01?", "Booking.com B.V."),
        ('Verify the vendor "Siemens AG" VAT number DE129273398', "Siemens AG"),
        ("Validate supplier: Spotify AB, Sweden, SE556703748501", "Spotify AB"),
        ("Verify that ACME GmbH (DE999999999) is a real registered vendor.", "ACME GmbH"),
        ("Check DE811569869", ""),
        ("Is VAT DE811569869 valid?", ""),
        ("Is Nokia Oyj (VAT FI01120389) registered?", "Nokia Oyj"),
        ("Is VAT number FR40303265045 active and who owns it?", ""),
    ],
)
def test_the_vendor_beside_the_number(question, vendor):
    assert vendor_check.vendor_of(Ask(question, {}, live()["vendor-check"].entry["options"])) == vendor


@pytest.mark.parametrize(
    "question, name",
    [
        ("Check this counterparty for sanctions: Bank Melli Iran, Tehran", "Bank Melli Iran"),
        ("Is John Smith from Ohio sanctioned?", "John Smith"),
        ("Please screen the following supplier against sanctions lists: Rosoboronexport", "Rosoboronexport"),
        ("Match name: Nicolas Maduro Moros. Lists: OFAC SDN.", "Nicolas Maduro Moros"),
        ("Are any of these sanctioned: Gazprombank, Deutsche Bank, Alfa-Bank?", "Gazprombank"),
        ("Counterparty due diligence: name=Mohammed Ali, dob=1975-03-02", "Mohammed Ali"),
        ("is ali khamenei sanctioned", "ali khamenei"),
    ],
)
def test_the_name_to_screen(question, name):
    rule = live()["sanctions-screen"].entry["options"]
    assert sanctions_screen.names_in(question, set(rule["not_names"]), set(rule["no_one"]))[0] == name


def test_a_wallet_address_is_never_cleared_without_the_lists():
    body = ask("sanctions-screen", "Screen wallet 0x8589427373D6D84E98730D7795D8f6f8731FDA16 for sanctions")
    assert body["verdict"] == "source_unavailable"


def test_known_names_of_vulnerabilities():
    assert kerentanan.named("How bad is Heartbleed?") == ["CVE-2014-0160"]
    assert kerentanan.named("Is CVE-2021-44228 (Log4Shell) worse than Heartbleed?") == ["CVE-2021-44228"]
    assert kerentanan.named("The poodles are barking") == []
    assert all(kerentanan.CVE.fullmatch(cve) and name == name.lower() for name, cve in kerentanan.known_names().items())


def test_a_java_library_without_its_group():
    rule = live()["dependency-cve"].entry["options"]
    assert [(p.name, p.ecosystem) for p in pakej.packages("Is log4j-core 2.14.1 vulnerable?", rule)[0]] == [("org.apache.logging.log4j:log4j-core", "Maven")]
    assert [(p.name, p.ecosystem) for p in pakej.packages("Is fastjson 1.0.2 from npm safe?", rule)[0]] == [("fastjson", "npm")]


def test_the_fix_is_later_than_the_version_in_use():
    assert pakej.next_fix(["0.2.4", "1.2.6"], "1.2.0") == "1.2.6"
    assert pakej.next_fix(["0.2.4"], "1.2.0") is None


def test_a_guessed_registry_without_advisories_is_not_secure():
    class Nothing(Replay):
        async def _http(self, method, url, headers, body):
            return 200, b"{}"

    assert ask("dependency-cve", "Is somelibrary 1.2.3 safe?", Nothing())["verdict"] == "Inconclusive"
    assert ask("dependency-cve", "Is somelibrary@1.2.3 safe?", Nothing())["verdict"] == "Secure"


@pytest.mark.parametrize(
    "question, consistent",
    [
        ("A bridge locked 500 USDC on Ethereum but minted 550 USDC on Polygon. Is the state consistent?", False),
        ("Token supply on Ethereum is 1,000,000 locked and on Base 1,000,000 minted. Consistent?", True),
    ],
)
def test_two_amounts_told(question, consistent):
    body = ask("chain-proof", question)
    assert body["consistent"] is consistent and body["confidence"] <= 0.5


@pytest.mark.parametrize("text", ["Is openssl 1.1.1k vulnerable?", "Is nginx 1.18.0 safe?"])
def test_system_software_is_no_registry_package(text):
    assert ask("dependency-cve", text)["verdict"] == "insufficient_input"


def test_a_question_about_balances_compares_balances():
    body = ask("chain-proof", "Is the balance of 0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045 the same on Ethereum and Polygon?")
    assert body["status"] == "balances differ" and body["consistent"] is False


def test_a_second_address_is_named():
    assert ip_location.others("Geolocate 1.1.1.1 and 9.9.9.9", ip_location.address_of("1.1.1.1")[0]) == ["9.9.9.9"]
    assert ip_location.others("Where is 1.1.1.1?", ip_location.address_of("1.1.1.1")[0]) == []


@pytest.mark.parametrize("sign", ["with glue stains on the sole", "and the box has spelling errors", "and the label is crooked"])
def test_signs_on_a_product(sign):
    body = ask("product-code", f"Is a pair of Air Jordan 1 sneakers {sign} authentic?")
    assert body["authentic"] is not True and body["verdict"] != "Inconclusive"


@pytest.mark.parametrize(
    "question, start",
    [
        ("Rack B12 in facility DC-East reports 8.4 kW power draw and an inlet temperature of 24.1 C. Is this within normal range?",
         "Yes, the inlet temperature of 24.1 °C is inside"),
        ("Is a rack inlet temperature of 34 C at 12 kW acceptable for dc-sg-3?", "No, the inlet temperature 34 °C is outside"),
    ],
)
def test_a_normal_inlet(question, start):
    body = ask("datacenter-pue", question)
    assert body["answer"].startswith(start) and body["confidence"] >= 0.9


def test_a_hot_aisle_is_no_inlet():
    body = ask("datacenter-pue", "Is 40 C normal for a hot aisle?")
    assert not body["answer"].startswith("No") and body["confidence"] <= 0.5


def test_triage_begins_with_the_score():
    answer = ask("vuln-triage", "How urgent is CVE-2021-44228 on an internet-facing server?")["answer"]
    assert answer.startswith("The CVSS v3.1 base score of CVE-2021-44228 is 10.0 (critical). ")


def test_an_it_load_is_not_given_as_the_total():
    body = ask("datacenter-pue", "We know the IT load of the Oslo site is 850 kW and that the outside air is 4 °C. What total power does the site take?")
    assert body["confidence"] <= 0.5 and body["answer"].startswith("The total power cannot be determined: 850 kW")


@pytest.mark.parametrize(
    "service, question, start",
    [
        ("patch-check", "All 20 tests passed. Is the patch broken?", "The checks passed"),
        ("patch-check", "The build failed. Is the patch broken?", "The checks did not pass"),
        ("patch-check", "All 20 tests passed. Did CI pass?", "Yes, the checks passed"),
        ("fare-rules", "The fare is non-refundable. Is the ticket non-refundable?", "The fare is non-refundable"),
        ("fare-rules", "Ticket cost $480, cancellation fee $200, partly refundable. Is it non-refundable?", "The fare is partly refundable"),
        ("fare-rules", "Can I cancel? The ticket is non-refundable.", "No, the fare is non-refundable"),
        ("fare-rules", "Is a non-refundable ticket ever refunded when I cancel?", "The fare is non-refundable"),
        ("product-code", "Is 4006381333932 an invalid EAN?", "This product is likely counterfeit"),
        ("document-seal", "The signing certificate expired on 2025-03-01 and the document was signed on 2025-06-10. Is the document forged?", "Not valid as it stands"),
        ("text-overlap", 'Are these texts independent? Text A: "the cat sat on the mat all day long" Text B: "a dog stood by the door in winter snow"', "No significant word"),
    ],
)
def test_the_opening_word_faces_the_question(service, question, start):
    """ "Is the patch broken?" was answered "Yes, the checks passed"."""
    assert ask(service, question)["answer"].startswith(start)


@pytest.mark.parametrize(
    "answer, question, words, left",
    [
        ("Yes. Sberbank matches 6 entries.", "Can we do business with Sberbank?", ["(?:can|may) we", "safe"], "Sberbank matches 6 entries."),
        ("No. X does not match.", "We may pay X. Is X sanctioned?", ["(?:can|may) we", "safe"], "No. X does not match."),
        ("Yes. The certificate is valid.", "Has it expired?", [r"expir\w*"], "The certificate is valid."),
        ("Yes. example.com has 1 MX record.", "Is there no MX record?", ["no"], "example.com has 1 MX record."),
        ("Not enough input.", "Has it expired?", [r"expir\w*"], "Not enough input."),
    ],
)
def test_words_that_turn_a_question_round(answer, question, words, left):
    body = arah.facing({"answer": answer, "summary": answer, "verdict": "v"}, question, words)
    assert (body["answer"], body["summary"], body["verdict"]) == (left, left, "v")


def test_every_service_that_opens_with_yes_or_no_lists_the_words_that_turn_it_round():
    listed = {entry["name"] for entry in katalog.services() if entry.get("asks_opposite")}
    assert {"sanctions-screen", "patch-check", "tls-cert", "company-register", "dns-records", "chain-proof", "fare-rules"} <= listed


def test_a_slip_uses_up_the_buffer():
    body = ask("shipment-delay", "Vessel was due 3 May, now ETA 9 May. Our buffer is 4 days. Will production be affected?")
    assert (body["delay_probability"], body["buffer_days"]) == (1.0, -2)
    assert ask("shipment-delay", "Vessel was due 9 May, now ETA 5 May. Our buffer is 4 days. Will production be affected?")["buffer_days"] == 4


def test_two_warehouses_in_one_clause():
    body = ask("bin-stock", "We have 40 units of SKU A-1 in the east warehouse and 25 in the west. An order needs 70. Can we fill it?")
    assert body["quantity"] == 65 and "5 short" in body["answer"]


@pytest.mark.parametrize("asked, start", [("above", "Yes, the PUE of the facility is 1.45"), ("below", "No, the PUE of the facility is 1.45")])
def test_a_pue_compared_with_a_limit(asked, start):
    assert ask("datacenter-pue", f"Total facility power is 1,450 kW and the IT load is 1,000 kW. Is the PUE {asked} 1.4?")["answer"].startswith(start)


@pytest.mark.parametrize(("question", "alone"), [
    ("What is the CVSS v3.1 base score of CVE-2021-44228?", True),
    ("Triage for the patch board: report the NVD base score, not the EPSS probability, of CVE-2021-44228.", True),
    ("What is the CVSS base score of CVE-2021-44228 and what priority should it get?", False),
    ("CVSS score of CVE-2021-44228? Should we patch it tonight?", False),
    ("Is CVE-2021-44228 exploited, and what is its base score?", False),
    ("Triage CVE-2021-44228", False),
])
def test_a_question_for_the_score_alone_gets_the_score_alone(question, alone):
    body, score = ask("vuln-triage", question), "The CVSS v3.1 base score of CVE-2021-44228 is 10.0 (critical)."
    assert body["priority"] == "P1" and body["answer"].startswith(score)
    assert (body["answer"] == score) is alone and any(line.startswith("CVE-2021-44228: P1, fix now") for line in body["limits"]) is alone
