"""Everyday wordings that the services once failed to read, found with a blind set of questions before the release."""

import asyncio

import pytest

from app import run
from servis import paper_search, vendor_check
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
        (f'Original source: "{QUOTE}" Student essay: "{QUOTE[:-1]}, wrote Dickens in 1859." The student cites Dickens. Is this plagiarism?', "cited_overlap", 75),
        (f'Original source: "{QUOTE}" Student essay: "{QUOTE[:-1]}, wrote Dickens in 1859." The student never cites Dickens.', "plagiarism_likely", 75),
    ],
    ids=["matches", "overlaps", "numbered", "cited", "not-cited"],
)
def test_text_overlap(question, verdict, share):
    body = ask("text-overlap", question)
    assert (body["verdict"], body["overlap_pct"]) == (verdict, share)


@pytest.mark.parametrize(
    "question, refund, fee",
    [
        ("CANCELLATIONS ANY TIME CHARGE EUR 150 FOR CANCEL/REFUND. Is the ticket refundable and at what cost?", None, 150),
        ("Fare GBP 320. Rules: changes permitted for GBP 60 plus fare difference; cancellation before departure 50% of the fare. What do I get back?", 160, 160),
        ("Rules: no-show fee USD 200, refundable before departure with USD 100 penalty. Ticket price USD 750. What do I get back?", 650, 100),
        ("Passenger is a no-show. Rules: no-show fee USD 200, refundable before departure with USD 100 penalty. Ticket price USD 750. What is the refund?", 550, 200),
    ],
    ids=["charge-for-cancel", "half-the-fare", "before-departure", "no-show"],
)
def test_fare_rules(question, refund, fee):
    body = ask("fare-rules", question)
    assert body["refundable"] is True
    assert (body["refund_amount"], body["cancellation_fee"]) == (refund, fee)


def test_stock_with_underscores():
    body = ask("bin-stock", "Inventory record: SKU=TX-9, location=B-04-2, on_hand=18, reserved=20, incoming=50 (ETA Friday). Can we ship an order of 15 today?")
    assert (body["sku"], body["quantity"]) == ("TX-9", 18)
    assert "cannot be supplied" in body["answer"]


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
]
SAFE = [
    'cursor.execute("SELECT * FROM users WHERE id = %s", (user_id,))',
    'subprocess.run(["ping", host])',
    'function withdraw() { uint a = balances[msg.sender]; balances[msg.sender] = 0; msg.sender.call{value: a}(""); }',
    "config = yaml.load(text, Loader=yaml.SafeLoader)",
    'el.innerHTML = "";',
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
        ("Papers by Geoffrey Hinton on capsule networks", "Geoffrey Hinton on capsule networks"),
    ],
)
def test_the_query_is_the_topic(question, query):
    rule = live()["paper-search"].entry["options"]
    assert paper_search.query_of(Ask(question, {}, rule), rule) == query


def test_vendor_before_the_country():
    asked = Ask("Vendor verification: SAP SE, Germany, VAT DE143454214. Is it registered?", {}, live()["vendor-check"].entry["options"])
    assert vendor_check.vendor_of(asked) == "SAP SE"


@pytest.mark.parametrize("sign", ["with glue stains on the sole", "and the box has spelling errors", "and the label is crooked"])
def test_signs_on_a_product(sign):
    body = ask("product-code", f"Is a pair of Air Jordan 1 sneakers {sign} authentic?")
    assert body["authentic"] is not True and body["verdict"] != "Inconclusive"
