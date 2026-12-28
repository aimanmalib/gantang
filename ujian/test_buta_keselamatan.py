"""Faults that independent reviewers found in the security services and in test-regression: the first sentence has to give the fact that was asked, and a thing that was not
checked is neither yes nor no. Other names and figures than theirs; every key, file and list is made here. No network."""
import base64
import json
import time

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from test_gelombang_2b import advisory
from test_gelombang_2c import HIGH, MEDIUM, Source, nvd_entry, record
from test_gelombang_2c import ask as ask_source
from test_jawapan_3c import CLEAN, IP
from test_jawapan_3c import Typed as Lists
from test_jawapan_3c import ask as ask_with
from test_rizab import MD5, SHA, TOKEN, ask, deployed, dns_txt

from teras import meterai, pakej, solidity
from teras.katalog import live
from teras.pagar import Blocked

SAID = "It cannot be told whether "


def first(body):
    return body["answer"].split(". ")[0]


# --- test-regression ---

@pytest.mark.parametrize(("question", "found", "start"), [
    ("On the old release the smoke suite had 640 passed and 4 failed. With the new release it has 635 passed and 9 failed. Is there a regression?", True,
     "Yes: failures went from 4 before the change to 9 after it."),
    ("The suite had 5 failures. After the upgrade it has 7 failures. Did we break something?", True, "Yes: failures went from 5 before the change to 7 after it."),
    ("After the cache change the suite shows 6 failed and 90 passed. We kept no results from before. Did the change cause a regression?", None,
     f"{SAID}there is a regression: the run given has 6 failures, but no earlier run"),
    ("Monday's run: 400 passed, 2 failed. Tuesday's run: 397 passed, 5 failed. Is this a regression?", None, f"{SAID}there is a regression: results of more than one run"),
    ("After the merge test_upload fails. Did the merge cause a regression?", None, f"{SAID}there is a regression: test_upload fails after the change"),
    ("Before the change all tests passed. Is there a regression?", None, f"{SAID}there is a regression: only the run before"),
    ("Before the upgrade 220 tests passed. After the upgrade 214 tests passed. Is there a regression?", False, "Inconclusive"),
    ("On main 3 tests fail: test_a, test_b, test_c. On the PR test_a, test_b, test_c and test_d fail. Any regression?", True, "Yes: test_d fails after the change"),
    ("Does the new parser cause a regression? On main: test_iso passed, test_leap failed. On the parser branch: test_iso passed, test_leap passed.", False,
     "No regression was found."),
    ("On main 2 tests fail. On the PR test_a and test_b fail. Any regression?", None, f"{SAID}there is a regression: test_a, test_b fail after the change"),
    ("Baseline: 120 passed, 4 failed. With the change: 122 passed, 2 failed. Is there a regression?", False, "No regression was found."),   # unchanged
    ("After the merge all 95 tests pass. Is there a regression?", False, "No regression was found.")])   # unchanged
def test_a_regression_is_told_from_two_runs_only(question, found, start):
    body = ask("test-regression", question, {})
    assert body["regression_found"] is found and body["answer"].startswith(start)
    assert (body["verdict"] == "inconclusive") is start.startswith(("It cannot",
     "Inconclusive")) and (found or body["confidence"] <= 0.5 or "Fixed by the change" in body["answer"])


# --- malware-hash ---

NOT_HELD = {"hashlookup": {"message": "Non existing"}, "doh-cloudflare": dns_txt(None)}
FLAGGED = {"hashlookup": {"KnownMalicious": "malshare.com", "MD5": MD5}, "doh-cloudflare": dns_txt("1700000000 90")}


@pytest.mark.parametrize("value", [SHA, MD5])
def test_a_file_that_no_registry_holds_is_not_cleared(value):
    body = ask("malware-hash", {"question": "Our scanner stopped a file with this hash. Is it known malware?", "indicator": value}, NOT_HELD)
    assert body["answer"].startswith(f"{SAID}the file with ") and body["verdict"] == "unknown" and body["confidence"] == 0.5
    assert "Unknown does not mean safe." in body["answer"]


def test_a_sha256_that_only_the_antivirus_registry_holds():
    asked = []

    def dns(params, path, payload):
        asked.append(params["name"])
        return dns_txt("1700000000 34" if params["name"] == f"{SHA[:32]}.{SHA[32:]}.hash.cymru.com" else None)
    body = ask("malware-hash", f"Is the file with SHA-256 {SHA} known malware?", NOT_HELD | {"doh-cloudflare": dns})
    assert body["answer"].startswith("Yes, ") and body["detection_rate_pct"] == 34 and body["confidence"] == 0.85 and len(asked) == 1


@pytest.mark.parametrize(("question", "start", "malicious"), [
    (f"Was {MD5} flagged as malware on 3 May 2016?", f"{SAID}the file with MD5 {MD5} was flagged on 3 May 2016", None),
    (f"Is {MD5} on VirusTotal?", "It cannot be told what VirusTotal holds", True),
    (f"What malware family is {MD5}?", "The malware family of the file", True),
    (f"How many antivirus engines detect {MD5}?", "90 % of antivirus engines detect", True),
    (f"We found {MD5} on 3 May 2026. Is it malware?", "Yes, the file with MD5", True)])   # the date is only told: unchanged
def test_a_question_about_a_known_sample(question, start, malicious):
    body = ask("malware-hash", question, FLAGGED)
    assert body["answer"].startswith(start) and body["malicious"] is malicious


# --- threat-ip ---

EXIT = {"tor-exits": f"{IP}\n", "ipsum": f"{IP}\t3\n"}


@pytest.mark.parametrize(("question", "change", "start", "malicious"), [
    (f"Is {IP} a Tor exit node?", EXIT, f"Yes, {IP} is a Tor exit node", True),
    (f"Is {IP} a Tor exit node?", {}, f"No, {IP} is not on the Tor exit list now.", False),
    (f"Is {IP} a Tor exit node?", {"tor-exits": None}, f"{SAID}{IP} is a Tor exit node", False),
    (f"Was {IP} on the blocklist.de list on 9 February 2025?", EXIT, f"{SAID}{IP} was listed on 9 February 2025", None),
    (f"Was {IP} reported as malicious last year?", {}, f"{SAID}{IP} was listed last year", None),
    (f"Was {IP} ever listed as malicious?", {}, f"{SAID}{IP} was listed at an earlier time", None),
    (f"Is {IP} on Spamhaus DROP?", EXIT, f"No, {IP} is not listed by Spamhaus DROP now.", True),
    (f"Is {IP} on the IPsum list?", EXIT, f"Yes, {IP} is listed by IPsum", True),
    (f"Is {IP} on AbuseIPDB?", {}, f"{SAID}{IP} is on AbuseIPDB", False),
    (f"How many blocklists carry {IP}?", EXIT, f"1 of the 4 threat lists read holds {IP}.", True),
    (f"On 9 February 2025 we saw logins from {IP}. Is it malicious?", EXIT, f"Yes, {IP} is reported as malicious", True),   # unchanged
    (f"Is {IP} malicious?", EXIT, f"Yes, {IP} is reported as malicious", True)])   # unchanged
def test_the_first_sentence_is_about_the_list_or_the_day_asked(question, change, start, malicious):
    body = ask_with("threat-ip", question, Lists(CLEAN | change))
    assert body["answer"].startswith(start) and body["malicious"] is malicious
    assert "cannot be told" not in start and not start.startswith(SAID) or body["confidence"] == 0.5


# --- document-seal ---

KEY = rsa.generate_private_key(65537, 2048)
PUBLIC = KEY.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
ORDER = "Release USD 2,300.00 to the account ending 4401 on 9 March 2027."


def signed(text, how=hashes.SHA256):
    return base64.b64encode(KEY.sign(text.encode(), padding.PKCS1v15(), how())).decode()


def lines(text, width=64):
    return "\n".join(text[at:at + width] for at in range(0, len(text), width))


@pytest.mark.parametrize(("told", "signature", "authentic"), [
    (ORDER, signed(ORDER), True), (ORDER.replace("4401", "4407"), signed(ORDER), False), (ORDER, lines(signed(ORDER)), True), (ORDER, lines(signed(ORDER), 76), True),
    (ORDER, signed(ORDER, hashes.SHA512), True), (ORDER, signed(ORDER)[:200], None)])
def test_text_signature_and_key_inside_the_question(told, signature, authentic):
    body = ask("document-seal", f'We got this payment instruction: "{told}" It came with an RSA signature (PKCS#1 v1.5), base64: {signature}\n\n'
               f"The sender's public key is:\n{PUBLIC}\nIs the instruction authentic?", {})
    assert body["authentic"] is authentic and body["answer"].startswith({True: "Yes, the quoted text", False: "No, the quoted text", None: "Inconclusive"}[authentic])


def test_the_text_in_the_parameter_and_the_key_in_the_question():
    question = f"Is this order authentic? Signature: {signed(ORDER)}\n{PUBLIC}"
    assert ask("document-seal", {"document": ORDER, "question": question}, {})["authentic"] is True


def test_a_quoted_word_is_not_taken_for_the_document():
    assert meterai.passage_of('The invoice: "genuine"? SHA-256 ' + "ab" * 32) is None
    assert meterai.passage_of(f'First: "one two three". Second: "four five six". SHA-256 {"ab" * 32}') is None
    assert meterai.passage_of('The notice: "pay this sum now"') is None   # nothing to check it with


def test_a_linked_file_over_the_limit_is_not_compared():
    class Large(Lists):
        async def named(self, url):
            raise Blocked("the body is larger than 1048576 bytes")

    class Inside(Lists):
        async def named(self, url):
            raise Blocked("files.example points to an address that is not public")

    digest = "c" * 40
    question = f"Is https://files.example/tool-2.1.tar.gz the genuine release? The publisher lists the SHA-1 {digest}."
    body = ask_with("document-seal", question, Large())
    assert body["answer"].startswith(f"{SAID}the linked file is authentic: it is larger than the limit of 1 MB") and digest in body["answer"]
    assert (body["authentic"], body["verdict"], body["confidence"]) == (None, "Inconclusive", 0.5)
    assert ask_with("document-seal", question, Inside())["verdict"] == "refused"   # unchanged


# --- contract-audit ---

HEAD = "contract Fund { address owner; uint total; "


@pytest.mark.parametrize(("body", "rules"), [
    ("function sweep(address payable to) external { require(tx.origin == owner); to.transfer(1); }", {"tx_origin"}),
    ("function mint(uint n) external { require(isMinter(msg.sender)); total += n; }", set()),
    ("function pause() external { require(_msgSender() == owner); total = 0; }", set()),
    ("function setFee(uint n) external { require(tx.origin == msg.sender); total = n; }", {"access_control"}),   # keeps contracts out, lets everybody else in
    ("function mint(uint n) external { total += n; }", {"access_control"})])   # unchanged
def test_a_check_through_tx_origin_is_weak_but_not_missing(body, rules):
    assert {hit.rule for hit in solidity.findings(HEAD + body + " }")} == rules


def test_a_question_for_one_weakness_is_answered_for_that_one():
    code = HEAD + "function pay(address payable t) external { require(tx.origin == owner); t.transfer(1); } }"
    assert ask("contract-audit", f"Is there a reentrancy bug in this contract? {code}", {})["answer"].startswith("No reentrancy pattern was found")
    assert ask("contract-audit", f"Does this contract misuse tx.origin? {code}", {})["answer"].startswith("Yes: (1) High")


@pytest.mark.parametrize(("question", "owner", "start"), [
    ("Has the ownership of {} on Ethereum been renounced?", 0, "Yes, its ownership is renounced: owner() is the zero address."),
    ("Has the ownership of {} on Ethereum been renounced?", 0xDEAD, "Yes, its ownership is renounced: owner() is the burn address."),
    ("Has the ownership of {} on Ethereum been renounced?", 0xABCDEF, "No, its ownership is not renounced: owner() is 0x"),
    ("Who is the owner of {} on Ethereum?", 0, "Nobody owns it"), ("Who is the owner of {} on Ethereum?", 0xABCDEF, "Its owner is 0x"),
    ("Which compiler built {} on Ethereum?", 0xABCDEF, "It was compiled with Solidity 0.8.20.")])
def test_who_owns_a_deployed_contract(question, owner, start):
    body = ask("contract-audit", question.format(TOKEN), deployed("match", owner=owner, abi=["pause"]))
    assert body["answer"].startswith(start) and body["ownership_renounced"] is (owner in (0, 0xDEAD))


def test_a_function_behind_a_proxy_is_looked_for_in_the_code_behind_it():
    held = deployed("match", proxy=True, abi=["upgradeTo"])
    own, behind = held["sourcify"] | {"proxyResolution": {"isProxy": True, "implementations": [{"name": "V2", "address": "0x" + "9" * 40}]}}, {"abi": [
        {"type": "function", "name": "blacklist"}]}
    for second, start in ((behind, "Yes, it has blacklist()"), (None, "It cannot be told")):
        client = held | {"sourcify": lambda params, path, payload, second=second: second if path.endswith("9" * 40) else own}
        assert ask("contract-audit", f"Does {TOKEN} on Ethereum have a blacklist function?", client)["answer"].startswith(start)


# --- cve-score ---

NVD_DOWN = {"nvd.nist.gov": 503, "cveawg": record(6.1, MEDIUM)}


def test_the_nvd_score_is_not_replaced_by_another_one():
    asked = "What CVSS v3.1 base score does the NVD give CVE-2020-0001?"
    body = ask_source("cve-score", asked, Source(NVD_DOWN))
    assert first(body).startswith("The NVD's score of CVE-2020-0001 cannot be told now") and body["cvss_score"] is None and body["confidence"] == 0.5
    none = ask_source("cve-score", asked, Source(NVD_DOWN | {"nvd.nist.gov": nvd_entry()}))
    assert first(none).startswith("The NVD gives no CVSS v3 score of its own") and none["cvss_score"] is None
    plain = ask_source("cve-score", "What is the CVSS score of CVE-2020-0001?", Source(NVD_DOWN))   # unchanged
    assert plain["cvss_score"] == 6.1 and plain["answer"].startswith("The CVSS v3.1 base score of CVE-2020-0001 is 6.1")


def test_the_nvd_is_asked_a_second_time():
    class Late(Source):
        async def _http(self, method, url, headers, body):
            if "nvd.nist.gov" in url and not any("nvd.nist.gov" in one for one in self.asked):
                self.asked.append(url)
                raise OSError("no answer")
            return await super()._http(method, url, headers, body)

    body = ask_source("cve-score", "CVE-2020-0001", Late({"nvd.nist.gov": nvd_entry(("nvd@nist.gov", 8.8, HIGH)), "cveawg": record(6.1, MEDIUM)}))
    assert body["cvss_score"] == 8.8 and body["scored_by"] == "NVD"


def test_a_question_for_a_grade_gets_a_yes_or_a_no():
    held = {"nvd.nist.gov": nvd_entry(("nvd@nist.gov", 8.8, HIGH)), "cveawg": 404}
    no = ask_source("cve-score", "Is CVE-2020-0001 critical?", Source(held))["answer"]
    assert no.startswith("No, not critical: the CVSS v3.1 base score of CVE-2020-0001 is 8.8 (high)")
    assert ask_source("cve-score", "Is CVE-2020-0001 rated high by the NVD?", Source(held))["answer"].startswith("Yes: the CVSS v3.1 base score")


def test_another_publisher_or_another_version_asked_by_name():
    both = {"nvd.nist.gov": nvd_entry(("nvd@nist.gov", 8.8, HIGH)), "cveawg": record(6.1, MEDIUM)}
    assert ask_source("cve-score", "What score does the CNA give CVE-2020-0001?", Source(both))["cvss_score"] == 6.1
    assert ask_source("cve-score", "What is the CVSS v3 score of CVE-2020-0001 in a vendor product?", Source(both))["cvss_score"] == 8.8   # unchanged
    assert first(ask_source("cve-score", "What is the CVSS v4 score of CVE-2020-0001?", Source(both))).startswith("No CVSS v4.0 base score")


# --- dependency-cve ---

RULE = live()["dependency-cve"].entry["options"]


@pytest.mark.parametrize(("text", "found"), [
    ("How many known vulnerabilities affect the npm package semver at version 7.3.4, and which version fixes them?", [("semver", "7.3.4", "npm")]),
    ("Does version 1.26.4 of the Python library urllib3 have known vulnerabilities?", [("urllib3", "1.26.4", "PyPI")]),
    ("Is `tar` 6.1.0 on npm safe?", [("tar", "6.1.0", "npm")]), ("Is axios (version 0.21.0) on npm safe?", [("axios", "0.21.0", "npm")]),
    ("Is the crate time in version 0.1.43 vulnerable?", [("time", "0.1.43", "crates.io")]),
    ("Our server is at version 8.16.0. Is it safe?", []), ("We are on version 2.3.1 of our app", []), ("Our build (1.2.3) is out", []),
    ("Is express 4.17.1 safe in our node app?", [("express", "4.17.1", "npm")])])   # unchanged
def test_words_between_a_package_and_its_version(text, found):
    assert [(item.name, item.version, item.ecosystem) for item in pakej.packages(text, RULE)[0]] == found


# --- vuln-triage ---

@pytest.mark.parametrize(("question", "exploited", "start"), [
    ("Is CVE-2026-11111, a flaw in a mail server, in the CISA catalogue of known exploited vulnerabilities?", False, "No, CVE-2026-11111 is not in the CISA catalogue"),
    ("Is CVE-2026-11111 on the KEV list?", True, "Yes, CVE-2026-11111 is in the CISA catalogue of known exploited vulnerabilities, added on 2026-01-01."),
    ("Was CVE-2026-11111 on the CISA KEV list on 5 December 2025?", True, "No, CVE-2026-11111 was not yet in the CISA catalogue"),
    ("Is CVE-2026-11111 exploited in the wild?", False, "No exploitation of CVE-2026-11111 is on record"),
    ("What is the EPSS score of CVE-2026-11111?", False, "The EPSS chance that CVE-2026-11111 is exploited in the next 30 days is 12.00%"),
    ("What was the EPSS score of CVE-2026-11111 on 3 March 2025?", False, "The EPSS figure of CVE-2026-11111 on 2025-03-03 cannot be told"),
    ("By what date did CISA want CVE-2026-11111 fixed?", True, "2026-01-22 is CISA's due date"),
    ("How urgent is CVE-2026-11111?", True, "The CVSS v3.1 base score of CVE-2026-11111 is 7.8 (high)."),   # unchanged
    ("Is CVE-2026-11111 exploited, and what is its base score?", True, "The CVSS v3.1 base score of CVE-2026-11111 is 7.8 (high).")])   # unchanged
def test_a_question_about_one_register_is_answered_first(question, exploited, start):
    body = ask_source("vuln-triage", question, client=advisory(7.8, 0.12, exploited))
    assert body["answer"].startswith(start) and body["cvss_base_score"] == 7.8


def test_a_catalogue_that_did_not_answer_is_not_a_no():
    client = advisory(7.8, 0.12)
    client.replies["known_exploited"] = 503
    assert ask_source("vuln-triage", "Is CVE-2026-11111 in the CISA KEV catalogue?", client=client)["answer"].startswith("It cannot be told now whether")


# --- long questions ---

@pytest.mark.parametrize(("name", "part", "tail"), [
    ("test-regression", "3 failed, ", ""), ("test-regression", "with the old release 2 failed. ", " regress?"), ("test-regression", "cause ", ""),
    ("malware-hash", "last year ", MD5 + "?"), ("malware-hash", "how many ", MD5), ("threat-ip", "in January 20", IP), ("threat-ip", "how many list ", IP + "?"),
    ("threat-ip", "Tor was on 3 ", IP + "?"), ("document-seal", "signature ", "A" * 90), ("document-seal", 'order: "a b c" ', "ab" * 32),
    ("document-seal", "signature " + "Ab1/" * 20 + "\n", ""), ("cve-score", "is it high-risk ", "CVE-2020-0001?"), ("test-regression", "3 tests fail: a_", ""),
    ("document-seal", "signature " + "A" * 64 + " ", ""), ("contract-audit", "owner renounce ", TOKEN), ("contract-audit", "function a() { is(msg.sender); ", ""),
    ("cve-score", "CNA according to the ", "CVE-2020-0001"), ("cve-score", "CVSS 4", " CVE-2020-0001"), ("dependency-cve", "version 1.2 of the npm package ", ""),
    ("dependency-cve", "a at version ", "1.2.3"), ("dependency-cve", "package a in version ", ""), ("vuln-triage", "how likely ", "CVE-2026-11111?")])
def test_a_long_question_stays_quick(name, part, tail):
    question = (part * 8000)[:7990 - len(tail)] + " " + tail
    held = NOT_HELD | {"ethereum": deployed("match")["ethereum"], "sourcify": deployed("match")["sourcify"]}
    started = time.process_time()
    if name in ("cve-score", "dependency-cve", "vuln-triage"):
        body = ask_source(name, question, Source({"nvd.nist.gov": nvd_entry(("nvd@nist.gov", 8.8, HIGH)), "cveawg": record(6.1, MEDIUM), "osv": {"vulns": []},
                                                  "epss": {"data": []}, "known_exploited": {"vulnerabilities": []}}))
    else:
        body = ask_with(name, question, Lists(CLEAN)) if name == "threat-ip" else ask(name, question, held)
    assert time.process_time() - started < 2 and body["verdict"] != "error", json.dumps(body)[:200]
