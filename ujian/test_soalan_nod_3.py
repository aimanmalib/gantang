"""More shapes of question the node asks in its epochs, in words of our own: products, documents, shipments and purchase orders. No network."""
import asyncio
import base64
import datetime as dt
import hashlib

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from app import run
from teras import aturankod, eksport, katalog, patahbaris, petunjuk, tarikbalik
from teras.klien import SourceDown
from teras.tetapan import product_codes
from ukur.rakaman import Replay

LIVE = katalog.live()
RULE = product_codes()["evidence"]
SEAL = LIVE["document-seal"].entry["options"]["evidence"]
TODAY = dt.date(2026, 12, 30)


class Silent(Replay):
    """No source answers: a reply that needs none is the same without them."""

    async def _http(self, method, url, headers, body):
        raise SourceDown("not asked")


def said(service, question, **params):
    return asyncio.run(run(LIVE[service], {"question": question, **params}, Silent(service)))


# --- line breaks ---

TEXT = "RELEASE ORDER RO-88\nIssuer: Marlow Freight\nContainer: MSKU 771\nRelease to: Dunmore Haulage"
FLAT = TEXT.replace("\n", " ")


@pytest.mark.parametrize("text", [TEXT, TEXT + "\n", "one\nTwo", "no break at all"])
def test_lost_line_breaks_are_put_back(text):
    flat = text.rstrip("\n").replace("\n", " ")
    assert patahbaris.restored(flat, lambda raw: raw == text.encode(), 4096) == text


def test_a_long_text_gets_the_breaks_of_its_labels_first():
    lines = [f"Field {chr(65 + n)}: Value {n} Of Many Capital Words" for n in range(8)]
    tried = []
    assert patahbaris.restored(" ".join(lines), lambda raw: tried.append(raw) or raw == "\n".join(lines).encode(), 64)
    assert len(tried) < 6


def test_the_number_of_versions_is_limited_and_a_text_with_breaks_stays_as_it_is():
    assert len(list(patahbaris.versions("A " * 60 + "A", 512))) <= 512
    assert len(list(patahbaris.versions("Label One: Two " * 60, 512))) <= 512
    assert list(patahbaris.versions("A B\nC D", 512)) == ["A B\nC D"]


# --- document-seal ---

def certificate(name, key, issuer, by, ca=False):
    def named(text):
        return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, text)])
    return (x509.CertificateBuilder().subject_name(named(name)).issuer_name(named(issuer)).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(dt.datetime(2025, 1, 1, tzinfo=dt.UTC)).not_valid_after(dt.datetime(2026, 10, 1, tzinfo=dt.UTC))
            .add_extension(x509.BasicConstraints(ca, None), True).sign(by, hashes.SHA256()))


ROOT_KEY, KEY = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
ROOT, LEAF = certificate("Quay Root", ROOT_KEY, "Quay Root", ROOT_KEY, True), certificate("Marlow Freight", KEY, "Quay Root", ROOT_KEY)
SIGNATURE = base64.b64encode(KEY.sign(TEXT.encode(), ec.ECDSA(hashes.SHA256()))).decode()


def signed(text, when, more="", root="Trusted root"):
    pem = [" ".join(c.public_bytes(serialization.Encoding.PEM).decode().split()) for c in (LEAF, ROOT)]
    return (f"This release order is said to be signed on {when}. Document (between the markers): <<< {text} >>> "
            f"Signature (ECDSA P-256 with SHA-256, DER, base64): {SIGNATURE} "
            f"Signer certificate (PEM): {pem[0]} {root} (PEM): {pem[1]} {more} Can we act on it?")


@pytest.mark.parametrize("given", [{}, {"document": FLAT}])
def test_a_signature_made_over_several_lines_verifies_after_they_were_run_together(given):
    body = said("document-seal", signed(FLAT, "2026-08-14"), **given)   # the certificate has expired since; it held on the day of signing
    assert (body["authentic"], body["verdict"]) == (True, "Authentic") and "3 lost line breaks put back" in body["answer"]
    assert "the root that the question gives as trusted" in body["answer"]
    assert said("document-seal", signed(FLAT.replace("771", "777"), "2026-08-14"), **given)["verdict"] == "Forged"


def test_a_day_of_signing_outside_the_certificate_is_a_failed_check():
    body = said("document-seal", signed(FLAT, "2026-11-14"))
    assert body["authentic"] is False and "does not include the day of signing (2026-11-14)" in body["answer"]


def test_a_root_that_the_question_does_not_call_trusted_is_not_called_so():
    assert "not tied to a root in the Mozilla store" in said("document-seal", signed(FLAT, "2026-08-14", root="Last certificate"))["answer"]


def test_a_withdrawn_certificate_outweighs_a_good_signature():
    serial = f"Verified OCSP result for serial {LEAF.serial_number:040x}: revoked on 2026-08-02, reason keyCompromise."
    body = said("document-seal", signed(FLAT, "2026-08-14 with no trusted timestamp", serial))
    assert body["authentic"] is False and body["answer"].startswith("No, do not rely on the quoted text")
    assert "revoked on 2026-08-02 (keyCompromise), before the claimed signing on 2026-08-14" in body["answer"] and "signature itself does verify" in body["answer"]
    assert "SHA-1" not in body["answer"], "the serial number of a certificate is no hash"


@pytest.mark.parametrize(("text", "ok"), [
    ("Signed on 2026-08-14 with a trusted timestamp. The certificate was revoked on 2026-09-02.", True),
    ("Signed on 2026-08-14. The certificate was revoked on 2026-09-02.", False),
    ("Signed on 2026-08-14 with a trusted timestamp. The certificate was revoked on 2026-08-02.", False), ("The certificate was revoked.", False),
    ("Signed on 2026-08-14 without a trusted timestamp. The certificate was revoked on 2026-09-02.", False), ("The OCSP response is good.", True),
    ("The certificate has not been revoked. OCSP status: good", True), ("Was the certificate revoked?", None), ("Signed on 2026-08-14.", None)])
def test_what_a_revocation_means_for_the_signing(text, ok):
    checks = tarikbalik.read(text, TODAY).checks
    assert [check.ok for check in checks] == ([] if ok is None else [ok])


@pytest.mark.parametrize(("question", "authentic"), [
    ("The signature panel of this lease reads 'not valid', the file was edited two days after the signing time, and page 3 has another font. Genuine and unaltered?", False),
    ("Contract scan: the hash on file differs from the hash of the copy. Authentic?", False),
    ("This birth certificate has an intact seal, the registry confirms the number, and there are no signs of tampering. Genuine?", True),
    ("Is this birth certificate genuine?", None), ("Was the lease altered after signing?", None)])
def test_findings_a_question_describes_are_weighed(question, authentic):
    assert said("document-seal", question)["authentic"] is authentic


# --- product-code ---

GUIDE = "Halden guide: the {} of a batch code names the plant (L = Lisbon, P = Porto). A pack of tea lights shows batch {} and says made in {}. Genuine?"


@pytest.mark.parametrize(("place", "code", "town", "fits"), [
    ("first letter", "P2207", "Porto", True), ("first letter", "L2207", "Porto", False), ("last letter", "2207P", "Porto", True), ("last letter", "P207L", "Porto", False),
    ("second letter", "2P207", "Porto", True), ("first letter", "K2207", "Porto", False)])
def test_a_code_is_read_by_the_rule_that_the_question_states(place, code, town, fits):
    assert [found[0] for found in aturankod.judged(GUIDE.format(place, code, town))] == [fits]
    assert said("product-code", GUIDE.format(place, code, town), product="tea lights")["authentic"] is fits


@pytest.mark.parametrize(("text", "fits"), [
    ("The serial starts with 'QT'. The maker only issues 'MB' and 'MC' prefixes.", [False]),
    ("The serial starts with 'MC'. The maker only issues 'MB' and 'MC' prefixes.", [True]),
    ("The maker only uses MB or MC prefixes and mine has serial MB20771.", [True]), ("Serial numbers have 8 digits and my speaker has serial 12345.", [False]),
    ("Serial numbers have eight digits and my speaker has serial 12345678.", [True]), ("The serial is 12345678.", []),
    ("L = Lisbon, P = Porto. The batch code is L2207.", []),
    ("L = Lisbon, P = Porto. The batch code is K2207.", [False])])
def test_prefixes_and_lengths_of_a_maker(text, fits):
    assert [found[0] for found in aturankod.judged(text)] == fits


@pytest.mark.parametrize(("question", "authentic"), [
    ("the 'bose' headphones — the ear cushions are not the same size, and the serial on the case matches the box, but the bose app doesn't recognise them — evaluate.", False),
    ("A luxury watch has its movement number confirmed at an authorised service centre, accompanied by the original dealer invoice and matching engraving. Verdict?", True),
    ("There are no spelling mistakes on this perfume, the batch code matches the box and the seal is intact. Genuine?", True),
    ("A handbag's date code reads 2019 and matches the card, but the brand says it never made this model. Real?", False),
    ("The bag has crooked seams but came with the original receipt. Real?", None), ("Is my Garmin watch genuine?", None), ("Does the serial match the box?", None)])
def test_signs_are_weighed_clause_by_clause(question, authentic):
    assert said("product-code", question).get("authentic") is authentic


def test_a_valid_barcode_does_not_outweigh_a_wrong_serial_and_notices_are_left_out():
    body = said("product-code", "The serial starts with 'QT' and the maker only issues 'MB' prefixes. The UPC on the box is valid. Fake?", product="samsung")
    assert body["authentic"] is False and "a valid number can be copied" in body["answer"]
    assert "ecall" not in body["answer"] and not body["evidence"]


def test_a_clause_is_quoted_and_a_question_reports_nothing():
    signs = petunjuk.read("The logo is crooked, and the seal is intact. Is the label wrong?", RULE)
    assert [(s.good, s.text) for s in signs] == [(False, "The logo is crooked"), (True, "the seal is intact")]
    assert petunjuk.weighed(signs) is None and petunjuk.weighed([]) is None
    assert petunjuk.weighed([petunjuk.Sign(True, "a", False), petunjuk.Sign(True, "b", False), petunjuk.Sign(False, "c", True)]) is False
    assert petunjuk.read("The hash differs", SEAL)[0].firm


# --- shipment-delay ---

@pytest.mark.parametrize(("question", "level", "start"), [
    ("Assess delay risk for crated parts by feeder vessel with normal 0.8m sea state, pre-filed customs papers, and a 4-day arrival window.", "low", "Low delay risk"),
    ("A tank barge moves up the Danube when water levels drop and a drought restriction halves the load. Delay risk?", "severe", "Severe delay risk"),
    ("Our lab reagents are due tomorrow, but the courier told us about some transport problems. Should we be worried?", "high", "Yes, high delay risk"),
    ("Air cargo of vaccines by direct flight, clear weather, documents complete. Should we be worried?", "low", "Not much, low delay risk"),
    ("Truck load, the border closed this morning. Delay risk?", "severe", "Severe delay risk")])
def test_a_shipment_is_graded_from_what_is_described(question, level, start):
    body = said("shipment-delay", question)
    assert body["risk_level"] == level and body["answer"].startswith(start), body["answer"]


def test_a_parcel_without_a_port_is_not_taken_for_an_ocean_container():
    body = said("shipment-delay", "Our reagents are due tomorrow and there are some transport issues. Risk?")
    assert body["mode"] == "general" and "due tomorrow, so there is no time to make up a delay" in body["answer"]


SHARES = "Schedule reliability: Maersk: 71.2 %, Evergreen: 54.0 %, MSC: 58.1 %. "


@pytest.mark.parametrize(("scenario", "late"), [
    ("", 0.46), ("A berth strike adds 12 percentage points to the late share.", 0.58), ("In the scenario the late share rises by 10 %.", 0.506)])
def test_the_carrier_asked_for_and_the_scenario_are_read_from_figures_in_the_question(scenario, late):
    body = said("shipment-delay", f"Compute the late-arrival risk for a vessel box with Evergreen. {SHARES}{scenario}")
    assert body["on_time_rate"] == pytest.approx(0.54) and body["delay_probability"] == pytest.approx(late)


def test_figures_that_did_not_arrive_are_named_and_not_assumed():
    body = said("shipment-delay", "Compute the late-arrival risk for a box with Evergreen from the reliability figure and the scenario in the snapshot.")
    assert body["verdict"] == "insufficient_input" and body["delay_probability"] is None and "snapshot" in body["answer"]


# --- po-check ---

EXPORT = ("Does order GH-5521 of $1,250.00 to Orrin Tools Inc for PRJ-7-X pass? "
          "PO_HDR;GH-5521;Orrin Tools Inc;PRJ-7-X;sub=1200.00;ship=60.00;disc=10.00;tot=1250.00 LN;SKU;ITEM;QTY;RATE;EXT "
          "1;T-1;Hammer drill;4;250.00;1000.00 2;T-2;Bit set;8;25.00;200.00 MATRIX;Approved;Buyer;cap=5000.00 BUDGET;PRJ-7-X;alloc=9000.00;encumbered=2000.00")
ORDER = {"po_number": "GH-5521", "vendor": "Orrin Tools Inc"}


def test_an_export_in_order_passes_every_part():
    body = said("po-check", EXPORT, **ORDER)
    assert body["verified"] is True and body["amount"] == 1250
    assert body["compared"] == ["header", "line items", "subtotal", "total", "approval limit", "budget headroom"]


@pytest.mark.parametrize(("old", "new", "failed", "told"), [
    ("cap=5000.00", "cap=1000.00", ["approval limit"], "over the 1,000.00 limit of the approver (Buyer) by 250.00"),
    ("encumbered=2000.00", "encumbered=8000.00", ["budget headroom"], "250.00 less"),
    ("8;25.00;200.00", "8;30.00;200.00", ["line items"], "8 × 30.00 is 240.00, not 200.00"), ("8;25.00;200.00", "8;30.00;240.00", ["subtotal"], "not the stated 1,200.00"),
    ("ship=60.00", "ship=80.00", ["total"], "1,270.00, not the stated 1,250.00"), ("of $1,250.00", "of $1,350.00", ["header"], "1,350.00 is claimed"),
    ("PO_HDR;GH-5521;Orrin Tools", "PO_HDR;GH-5521;Orion Tools", ["header"], "does not name Orrin Tools Inc"),
    ("PO_HDR;GH-5521", "PO_HDR;GH-5512", ["header"], "GH-5521 is not in the export"),
    ("BUDGET;PRJ-7-X", "BUDGET;PRJ-7-Y", [], ""), ("for PRJ-7-X", "for PRJ-9-Z", ["header"], "PRJ-9-Z is not in the export")])
def test_each_part_of_an_export_can_fail(old, new, failed, told):
    assert old in EXPORT
    body = said("po-check", EXPORT.replace(old, new, 1), **ORDER)
    assert [check["check"] for check in body["checks"] if not check["passed"]] == failed and told in body["answer"]
    assert body["verified"] is not bool(failed)


def test_the_order_asked_for_is_taken_from_a_register_of_several():
    other = "PO_HDR;GH-5520;Vale Ltd;sub=90.00;ship=0.00;tot=95.00 1;T-9;Hand saw;2;40.00;90.00 "
    text = EXPORT.replace("PO_HDR;GH-5521", other + "PO_HDR;GH-5521").replace("LN;SKU", "LN;SKU", 1)
    assert said("po-check", text, **ORDER)["verified"] is True
    first = text.replace(other, "").replace("MATRIX", other + "MATRIX")
    body = said("po-check", first, **ORDER)
    assert body["verified"] is True and "approval limit" in body["compared"]


def test_amounts_under_headings_and_in_json_are_read():
    assert eksport.columns("PO|VENDOR|SUB|SHIP|TOTAL KX-1|Tilde|100.00|5.00|105.00 more") == {"subtotal": 100, "shipping": 5, "total": 105}
    text = ('Is it consistent? {"po_number":"KX-88","vendor":"Tilde Foods","lines":[{"qty":10,"unit_price":12.50,"amount":125.00},'
            '{"qty":4,"unit_price":20.00,"amount":90.00}],'
            '"subtotal":215.00,"tax":21.50,"total":236.50}')
    body = said("po-check", text, po_number="KX-88", vendor="Tilde Foods")
    assert [check["check"] for check in body["checks"] if not check["passed"]] == ["line items"] and "4 × 20.00 is 80.00" in body["answer"]
    assert eksport.items("QTY;RATE;EXT 1;A;4;25.00;100.00") == [(4, 25, 100)] and eksport.items("RATE;QTY;EXT 1;A;25.00;4;100.00") == [(4, 25, 100)]


@pytest.mark.parametrize(("total", "fine"), [("105.00", True), ("106.00", False)])
def test_an_export_with_its_amounts_under_headings_is_added_up(total, fine):
    body = said("po-check", f"Does it add up? PO|VENDOR|SUB|SHIP|TOTAL KX-1|Tilde Foods|100.00|5.00|{total}", po_number="KX-1", vendor="Tilde Foods")
    assert body["verified"] is fine and body["compared"] == ["header", "total"]


def test_an_ordinary_sentence_is_no_export():
    assert eksport.checked("PO-1 from Acme, total $500, budget $900.", "PO-1", "Acme", lambda *_: True, 0) is None


BARE = "PO check. Claimed: W912-20-0007, NORTHERN DREDGE, INC., USD 48,300.00. On file: {}, {}, USD 48,300.00."


@pytest.mark.parametrize(("number", "vendor", "fine"), [
    ("W912-20-0007", "NORTHERN DREDGE, INC.", True), ("W912-20-0070", "NORTHERN DREDGE, INC.", False), ("W912-20-0007", "SOUTHERN DREDGE, INC.", False)])
def test_a_record_written_as_a_bare_list_is_compared_in_every_part(number, vendor, fine):
    body = said("po-check", BARE.format(number, vendor), po_number="W912-20-0007", vendor="NORTHERN DREDGE, INC.")
    assert body["verified"] is fine and body["compared"] == ["PO number", "vendor", "total"] and not body["not_compared"]


def test_a_table_whose_rows_were_run_together_is_read_row_by_row():
    text = "Is PO-77 valid? | PO | Vendor | Total | Status | |---|---|---|---| | PO-76 | Brill Ltd | $400.00 | open | | PO-77 | Casson Ltd | $900.00 | closed |"
    body = said("po-check", text, po_number="PO-77", vendor="Casson Ltd")
    assert body["verified"] is False and "status is closed" in body["answer"]
    assert said("po-check", text, po_number="PO-76", vendor="Brill Ltd")["verified"] is True
    assert patahbaris.tables("a | b | | c") == "a | b | | c"


def test_a_hash_in_the_question_is_still_compared():
    digest = hashlib.sha256(TEXT.encode()).hexdigest()
    assert said("document-seal", f"The sealed SHA-256 is {digest}. Unaltered?", document=FLAT)["authentic"] is True
    assert said("document-seal", f"The sealed SHA-256 is {digest}. Unaltered?", document=FLAT.replace("771", "772"))["authentic"] is False
