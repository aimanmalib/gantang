"""The six services of wave 2, part 3: rules that the golden cases do not show, and faults found while building them."""

import asyncio
import json
from urllib.parse import unquote

import pytest

from app import run
from teras import cvss, makalah, pakej
from teras.katalog import live
from teras.klien import SourceDown
from ukur.rakaman import Replay


def ask(name, question, client=None, **params):
    params |= {"question": question} if question else {}
    return asyncio.run(run(live()[name], params, client or Replay(name)))


class Source(Replay):
    """Replies written in the test: {part of the address or of the body sent: JSON, text or a status}."""

    def __init__(self, replies, files=None):
        super().__init__()
        self.replies, self.files, self.asked = replies, files or {}, []

    async def _http(self, method, url, headers, body):
        self.asked.append(url + (body or b"").decode())
        for part, reply in self.replies.items():
            if part in url or (body and part in body.decode()):
                if isinstance(reply, int):
                    return reply, b"{}"
                return 200, reply.encode() if isinstance(reply, str) else json.dumps(reply).encode()
        raise OSError("no reply written")

    async def local(self, kind, key, read):
        if kind not in self.files:
            raise SourceDown(f"the {kind} file is not mounted")
        return self.files[kind]


# --- cvss -----------------------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("vector", "score"),
    [
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:C/C:H/I:H/A:H", 10.0),
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N", 7.5),
        ("CVSS:3.1/AV:N/AC:L/PR:L/UI:N/S:U/C:H/I:H/A:H", 8.8),
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:L", 5.3),
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:R/S:C/C:L/I:L/A:N", 6.1),
        ("CVSS:3.1/AV:L/AC:L/PR:L/UI:N/S:U/C:H/I:H/A:H", 7.8),
        ("CVSS:3.1/AV:N/AC:L/PR:H/UI:N/S:C/C:H/I:H/A:H", 9.1),
        ("CVSS:3.1/AV:P/AC:H/PR:H/UI:R/S:U/C:L/I:N/A:N", 1.6),
        ("CVSS:3.0/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H", 9.8),
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:N", 0.0),
    ],
)
def test_base_score_from_the_vector(vector, score):
    assert cvss.base_score(vector) == score


def test_versions_round_up_differently():
    assert cvss.roundup(4.000001, "3.1") == 4.0 and cvss.roundup(4.000001, "3.0") == 4.1
    assert cvss.roundup(4.02, "3.1") == 4.1


@pytest.mark.parametrize("vector", ["", "CVSS:2.0/AV:N", "CVSS:3.1/AV:N/AC:L", "CVSS:3.1/AV:X/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H", "AV:N/AC:L/Au:N/C:P/I:P/A:P"])
def test_an_unreadable_vector_gives_no_score(vector):
    assert cvss.base_score(vector) is None


# --- cve-score ------------------------------------------------------------------------------------------------------------------------------
def nvd_entry(*rows):
    return {
        "vulnerabilities": [
            {
                "cve": {
                    "id": "CVE-2020-0001",
                    "descriptions": [{"lang": "en", "value": "A flaw."}],
                    "metrics": {
                        "cvssMetricV31": [
                            {"source": source, "type": "Primary" if source == "nvd@nist.gov" else "Secondary", "cvssData": {"baseScore": score, "vectorString": vector}}
                            for source, score, vector in rows
                        ]
                    },
                }
            }
        ]
    }


def record(score, vector, who="vendor"):
    return {"containers": {"cna": {"providerMetadata": {"shortName": who}, "metrics": [{"cvssV3_1": {"baseScore": score, "vectorString": vector}}]}}}


HIGH, MEDIUM = "CVSS:3.1/AV:N/AC:L/PR:L/UI:N/S:U/C:H/I:H/A:H", "CVSS:3.1/AV:N/AC:L/PR:N/UI:R/S:C/C:L/I:L/A:N"


def test_the_nvd_score_is_reported_and_a_different_cna_score_is_named():
    body = ask(
        "cve-score", "CVSS of CVE-2020-0001", Source({"nvd.nist.gov": nvd_entry(("nvd@nist.gov", 8.8, HIGH), ("psirt@vendor", 6.1, MEDIUM)), "cveawg": record(6.1, MEDIUM)})
    )
    assert body["cvss_score"] == 8.8 and body["confidence_rule"] == "differs"
    assert "vendor (CNA) gives 6.1" in body["answer"]
    assert [row["publisher"] for row in body["scores"]] == ["NVD", "vendor (CNA)"]  # the NVD's copy of the CNA score is not counted twice


def test_without_an_nvd_score_the_cna_score_is_reported():
    body = ask("cve-score", "CVE-2020-0001", Source({"nvd.nist.gov": nvd_entry(), "cveawg": record(6.1, MEDIUM)}))
    assert body["cvss_score"] == 6.1 and body["scored_by"] == "vendor (CNA)"


def test_a_score_that_its_vector_does_not_give_is_named():
    body = ask("cve-score", "CVE-2020-0001", Source({"nvd.nist.gov": nvd_entry(("nvd@nist.gov", 9.9, HIGH)), "cveawg": 404}))
    assert body["cvss_score"] == 9.9 and body["confidence_rule"] == "partial"
    assert "does not give the published score for NVD (9.9 published, 8.8 computed)" in body["answer"]


def test_a_published_temporal_score_is_recognised():
    """Fortinet's record of CVE-2024-21762 gives 9.6 for a vector whose base score is 9.8 and whose temporal score is 9.6 (seen 25 Dec 2026)."""
    temporal = "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H/E:H/RL:W/RC:C"
    assert cvss.temporal_score(temporal) == 9.6 and cvss.temporal_score(HIGH) is None
    body = ask("cve-score", "CVE-2020-0001", Source({"nvd.nist.gov": nvd_entry(("nvd@nist.gov", 9.8, temporal[:44])), "cveawg": record(9.6, temporal, "fortinet")}))
    assert body["cvss_score"] == 9.8 and body["confidence_rule"] == "agreed"
    assert "Fortinet (CNA) publishes 9.6, the temporal score of its vector; its base score is 9.8" in body["answer"]


def test_only_v4_and_v2_scores_give_no_v3_score():
    v4 = {"containers": {"cna": {"providerMetadata": {"shortName": "vendor"}, "metrics": [{"cvssV4_0": {"baseScore": 8.7, "vectorString": "CVSS:4.0/AV:N"}}]}}}
    body = ask("cve-score", "CVE-2020-0001", Source({"nvd.nist.gov": nvd_entry(), "cveawg": v4}))
    assert body["verdict"] == "no_v3_score" and body["cvss_score"] is None and "CVSS v4.0 8.7 from vendor" in body["answer"]


def test_one_register_down_still_answers_and_says_so():
    body = ask("cve-score", "CVE-2020-0001", Source({"nvd.nist.gov": 503, "cveawg": record(6.1, MEDIUM)}))
    assert body["cvss_score"] == 6.1 and body["confidence_rule"] == "partial" and "did not answer: the NVD" in body["answer"]
    assert ask("cve-score", "CVE-2020-0001", Source({"nvd.nist.gov": 503, "cveawg": 503}))["verdict"] == "source_unavailable"


# --- dependency-cve -------------------------------------------------------------------------------------------------------------------------
RULE = live()["dependency-cve"].entry["options"]


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("lodash@4.17.15", [("lodash", "4.17.15", "npm")]),
        ("requests==2.19.0", [("requests", "2.19.0", "PyPI")]),
        ("org.apache.logging.log4j:log4j-core:2.14.1", [("org.apache.logging.log4j:log4j-core", "2.14.1", "Maven")]),
        ("github.com/gin-gonic/gin v1.6.0", [("github.com/gin-gonic/gin", "v1.6.0", "Go")]),
        ('{"axios": "^0.21.0"}', [("axios", "0.21.0", "npm")]),
        ("@angular/core@11.0.0", [("@angular/core", "11.0.0", "npm")]),
        ("Check urllib3 1.24.1", [("urllib3", "1.24.1", None)]),
        ("We use rails 5.2.0 in our Gemfile", [("rails", "5.2.0", "RubyGems")]),
        ("upgrade from version 2.0 to 3.1", []),
        ("Python 3.11 with numpy 1.21.0", [("numpy", "1.21.0", "PyPI")]),
    ],
)
def test_package_forms(text, found):
    wanted, _ = pakej.packages(text, RULE)
    assert [(item.name, item.version, item.ecosystem) for item in wanted] == found


@pytest.mark.parametrize("mark", [".", "...", "!", "?", ",", ";", ")", ".\n", ". Thanks"])
@pytest.mark.parametrize(
    "written",
    [
        "lodash@4.17.15",
        "@angular/core@11.0.0",
        "requests==2.19.0",
        "Python django 3.2.1",
        "Python django 4.2",
        "org.apache.logging.log4j:log4j-core:2.14.1",
        "github.com/gin-gonic/gin v1.6.0",
        "npm lodash version 4.17.15",
        "numpy==1.21.0rc1",
        "npm next 14.0.0-canary.1",
    ],
)
def test_the_end_of_a_sentence_is_not_part_of_the_version(written, mark):
    """"django 3.2.1." was looked up as version "3.2.1." and got 58 advisories instead of 43 (25 Dec 2026)."""
    plain, _ = pakej.packages(f"Security check for {written}", RULE)
    assert len(plain) == 1 and pakej.packages(f"Security check for {written}{mark}", RULE)[0] == plain


def test_a_question_with_and_without_a_full_stop_asks_osv_the_same():
    client = Source({'"version": "3.2.1"}': {"vulns": [advisory("PYSEC-1", package="django")]}, "osv": {"vulns": []}})
    counts = [ask("dependency-cve", f"Security check for Python django 3.2.1{mark}", client)["vulnerability_count"] for mark in ("", ".")]
    assert counts == [1, 1] and len(set(client.asked)) == 1


def secret(*parts):
    """Built here at run time, so that no secret-shaped string is stored in the repository."""
    return "".join(parts)


@pytest.mark.parametrize(
    ("written", "parts", "kind"),
    [
        ("aws_access_key_id = {}", ("AKIA", "Q7ZX3MPL", "W2RT5YVN"), "AWS access key id"),
        ("gh = {}", ("ghp", "_", "a1B2c3D4e5F6g7H8i9J0", "k1L2m3N4o5P6q7R8"), "GitHub token"),
        ("{}\nMIIEowIBAAKCAQEA", ("-----BEGIN ", "RSA PRIVATE KEY-----"), "private key"),
        ("const password = '{}';", ("hunter", "2-zebra"), "password or secret"),
        ('db_password = "{}"', ("hunter", "2-zebra"), "password or secret"),
        ('{{"DB_PASSWORD": "{}"}}', ("hunter", "2-zebra"), "password or secret"),
        ('app.secret_key = "{}"', ("hunter", "2-zebra"), "password or secret"),
        # Regression (D55): a secret whose name runs on past "secret" was not seen.
        ('AWS_SECRET_ACCESS_KEY = "{}"', ("wJalr", "XUtnFEMI/K7MDENG"), "password or secret"),
        ("stripe_api_key: '{}'", ("hunter", "2-zebra"), "password or secret"),
    ],
)
def test_a_leaked_secret_is_insecure_and_never_repeated(written, parts, kind):
    text = written.format(secret(*parts))
    body = ask("dependency-cve", None, Source({}), target=text)
    assert body["verdict"] == "Insecure" and body["issues"] == [f"{kind} (CWE-798)"] and body["vulnerability_count"] == 1
    assert secret(*parts)[4:] not in json.dumps(body) and "MIIEowIB" not in json.dumps(body)


def advisory(name, *aliases, severity="LOW", vector=None, fixed="2.0.0", package="pkg"):
    return {
        "id": name,
        "aliases": list(aliases),
        "database_specific": {"severity": severity},
        "severity": [{"type": "CVSS_V3", "score": vector}] if vector else [],
        "affected": [{"package": {"name": package}, "ranges": [{"events": [{"introduced": "0"}, {"fixed": fixed}]}]}],
        "summary": name,
    }


def test_aliases_count_once_and_the_highest_fix_is_advised():
    vulns = [advisory("GHSA-1", "CVE-1", fixed="1.5.0"), advisory("PYSEC-1", "CVE-1", fixed="1.5.0"), advisory("GHSA-2", "CVE-2", fixed="1.9.0")]
    body = ask("dependency-cve", "pkg==1.0.0", Source({"pkg": {"vulns": vulns}}))
    assert body["vulnerability_count"] == 2 and body["verdict"] == "Needs changes"
    assert "upgrade to 1.9.0 or later" in body["answer"]
    assert sorted(body["vulnerabilities"][0]["advisories"] + body["vulnerabilities"][1]["advisories"]) == ["GHSA-1", "GHSA-2", "PYSEC-1"]


def test_severity_comes_from_the_vector_before_the_label():
    body = ask("dependency-cve", "pkg==1.0.0", Source({"pkg": {"vulns": [advisory("GHSA-1", severity="LOW", vector="CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H")]}}))
    assert body["verdict"] == "Insecure" and body["vulnerabilities"][0]["cvss_v3"] == 9.8


def test_withdrawn_advisories_do_not_count():
    body = ask("dependency-cve", "pkg==1.0.0", Source({"pkg": {"vulns": [advisory("GHSA-1") | {"withdrawn": "2024-01-01T00:00:00Z"}]}}))
    assert body["verdict"] == "Secure" and body["vulnerability_count"] == 0


def test_an_unnamed_ecosystem_is_guessed_and_said():
    client = Source({'"PyPI"': {"vulns": [advisory("PYSEC-1", package="pkg")]}, '"npm"': {}})
    body = ask("dependency-cve", "pkg 1.0.0", client)
    assert body["packages"][0]["ecosystem"] == "PyPI" and body["confidence_rule"] == "partial"
    assert "ecosystem guessed" not in body["answer"] and any("npm and PyPI were asked" in note for note in body["limits"])  # D55: doubts stand in limits
    assert len(client.asked) == 2


def test_the_answer_opens_with_the_count_and_holds_nothing_else():
    """D55: the network's judge scores every claim of the answer against a short reference, so the answer is the count, the ids and the fix."""
    client = Source({"osv": {"vulns": [advisory("GHSA-b", "CVE-2021-23337", severity="HIGH", package="lodash"), advisory("CVE-2020-28500", package="lodash"),
                                       advisory("CVE-2020-8203", fixed="1.5.0", package="lodash")]}})
    body = ask("dependency-cve", "Review lodash@1.0.0", client)
    assert body["answer"] == "3 known vulnerabilities in lodash 1.0.0 (CVE-2020-8203, CVE-2020-28500 and CVE-2021-23337); upgrade to 2.0.0 or later."
    assert body["vulnerability_count"] == 3 and any(note.startswith("Most serious: CVE-2021-23337") for note in body["limits"])
    code = ask("dependency-cve", None, Source({}), target="echo $_GET['name'];")
    assert code["answer"] == "1 weakness in the code: cross-site scripting (CWE-79). Write it as text or escape it."


def test_osv_down_is_no_answer():
    assert ask("dependency-cve", "pkg==1.0.0", Source({"osv": 503}))["verdict"] == "source_unavailable"


# --- vendor-check ---------------------------------------------------------------------------------------------------------------------------
def vies(valid, name="---", state=None):
    return {"isValid": valid, "userError": state or ("VALID" if valid else "INVALID"), "name": name, "address": "1 MAIN ST\n1000 TOWN", "requestDate": "2026-12-25T00:00:00Z"}


def test_a_prefix_inside_a_word_is_not_a_number():
    client = Source({"/IE/vat/6388047V": vies(True, "GOOGLE IRELAND LIMITED")})
    assert ask("vendor-check", "IS IE6388047V A VALID NUMBER?", client)["vat_number"] == "IE6388047V"


@pytest.mark.parametrize(
    "question",
    [
        "Verify vendor Google Ireland Limited, VAT IE6388047V.",
        "Check company Google Ireland Limited IE6388047V",
        "Is the VAT number of IE6388047V right for Google Ireland Limited?",
        "Vendor check: supplier Google Ireland Limited, EU VAT number IE 6388047V",
    ],
)
def test_a_name_beside_the_number_is_compared(question):
    """The name was dropped when the VAT number followed it (25 Dec 2026)."""
    body = ask("vendor-check", question, Source({"/IE/vat/6388047V": vies(True, "GOOGLE IRELAND LIMITED")}))
    assert body["vendor"] == "Google Ireland Limited" and body["name_check"] == "same"


def test_a_number_alone_names_no_vendor():
    body = ask("vendor-check", "Check the vendor VAT IE6388047V.", Source({"/IE/vat/6388047V": vies(True, "GOOGLE IRELAND LIMITED")}))
    assert "No vendor name was given" in body["answer"]


@pytest.mark.parametrize("written", ["NL 8590.48.313.B01", "NL859048313 B01", "NL.8590.48.313.B.01", "NL859048313B01"])
def test_a_dutch_number_is_asked_whole(written):
    """Regression: a dot or a space before the B cut the number to 859048313."""
    client = Source({"/NL/vat/859048313B01": vies(True, "ACME BV")})
    body = ask("vendor-check", f"Is {written} a valid VAT number?", client)
    assert body["vat_number"] == "NL859048313B01" and body["evidence"][0]["url"].endswith("/NL/vat/859048313B01")


def test_greek_numbers_are_asked_as_el():
    client = Source({"/EL/vat/094014201": vies(True, "ACME AE")})
    assert ask("vendor-check", None, client, vendor="Acme", vat_number="GR094014201")["valid"] is True


def test_a_malformed_number_is_invalid_and_a_busy_state_is_no_answer():
    assert ask("vendor-check", "DE123", Source({"/DE/vat/123": vies(False, state="INVALID_INPUT")}))["valid"] is False
    assert ask("vendor-check", "SE556703748501", Source({"/SE/vat/": vies(False, state="MS_MAX_CONCURRENT_REQ")}))["verdict"] == "source_unavailable"


def test_a_sanctions_match_does_not_make_the_number_invalid():
    hit = {"score": 0.97, "matched_name": "ROSOBORONEXPORT", "name": "ROSOBORONEXPORT", "list": "UK", "reference": "RUS0001"}
    client = Source({"/CY/vat/": vies(True, "ROSOBORONEXPORT LTD")}, files={"sanctions": {"hits": [hit], "lists": [{"key": "uk"}]}})
    body = ask("vendor-check", None, client, vendor="Rosoboronexport", vat_number="CY10000000X")
    assert body["valid"] is True and body["verdict"] == "sanctions_match" and "RUS0001" in body["answer"]


def test_a_clean_screen_and_the_same_name_is_verified():
    client = Source({"/AT/vat/": vies(True, "Red Bull GmbH")}, files={"sanctions": {"hits": [], "lists": [{"key": "uk"}, {"key": "eu"}]}})
    body = ask("vendor-check", None, client, vendor="RED BULL", vat_number="ATU33864707")
    assert body["verdict"] == "verified" and body["name_check"] == "same" and "not on the 2 sanctions lists" in body["answer"]


# --- company-enrich -------------------------------------------------------------------------------------------------------------------------
def item(qid, label, site=None, staff=()):
    claims = {"P856": [{"rank": "normal", "mainsnak": {"datavalue": {"value": site}}}]} if site else {}
    if staff:
        claims["P1128"] = [
            {
                "rank": rank,
                "mainsnak": {"datavalue": {"value": {"amount": f"+{count}"}}},
                "qualifiers": {"P585": [{"datavalue": {"value": {"time": f"+{year}-00-00T00:00:00Z", "precision": 9}}}]} if year else {},
            }
            for count, year, rank in staff
        ]
    return {"id": qid, "labels": {"en": {"value": label}}, "claims": claims}


def wikidata(*items):
    return {"wbsearchentities": {"search": [{"id": entry["id"]} for entry in items]}, "wbgetentities": {"entities": {entry["id"]: entry for entry in items}}}


def test_a_domain_must_be_the_official_website():
    client = Source(wikidata(item("Q1", "Acme Toys", "https://acme-toys.com"), item("Q2", "Acme Corporation", "https://www.acme.com/")))
    body = ask("company-enrich", None, client, company="acme.com")
    assert body["company"] == "Acme Corporation" and body["domain"] == "acme.com"
    assert ask("company-enrich", None, Source(wikidata(item("Q1", "Acme Toys", "https://acme-toys.com"))), company="acme.com")["verdict"] == "not_found"


def test_a_product_with_the_same_website_is_not_the_company():
    """openai.com found the item of the product Sora first, which lists the same website (25 Dec 2026)."""
    product = item("Q1", "Sora", "https://openai.com/")
    company = item("Q2", "OpenAI", "https://openai.com/", staff=[(3000, 2025, "normal")])
    assert ask("company-enrich", None, Source(wikidata(product, company)), company="openai.com")["company"] == "OpenAI"
    service = item("Q3", "Spotify", "https://spotify.com/")
    firm = item("Q4", "Spotify Technology", "https://spotify.com/", staff=[(7000, 2024, "normal")])
    body = ask("company-enrich", "How many people work at Spotify?", Source(wikidata(service, firm)))
    assert body["company"] == "Spotify Technology" and body["verdict"] == "closest_match"


def test_the_newest_count_wins_unless_one_is_preferred():
    client = Source(wikidata(item("Q1", "Acme", "https://acme.com", staff=[(100, 2019, "normal"), (300, 2023, "normal"), (200, None, "normal")])))
    body = ask("company-enrich", None, client, company="Acme")
    assert body["employee_count"] == 300 and body["employee_count_date"] == "2023"
    client = Source(wikidata(item("Q1", "Acme", "https://acme.com", staff=[(100, 2019, "preferred"), (300, 2023, "normal")])))
    assert ask("company-enrich", None, client, company="Acme")["employee_count"] == 100


def test_a_refused_request_is_no_answer_not_a_missing_company():
    body = ask("company-enrich", None, Source({"wbsearchentities": {"error": {"code": "maxlag"}}}), company="Acme")
    assert body["verdict"] == "source_unavailable"


@pytest.mark.parametrize("question", ["How many employees does it have?", "how big is this company?", "headcount?"])
def test_no_company_named(question):
    assert ask("company-enrich", question, Source({}))["verdict"] == "insufficient_input"


# --- paper-search ---------------------------------------------------------------------------------------------------------------------------
def test_the_same_paper_from_two_indexes_is_one_and_keeps_the_journal_doi():
    lists = {
        "crossref": [makalah.Paper("Deep Nets", "10.1/journal", "2020", "J", "Lee")],
        "arxiv": [makalah.Paper("Deep nets.", "10.48550/arxiv.2001.1", "2019", "arXiv", "Lee"), makalah.Paper("Other", "10.48550/arxiv.2001.2", "2020", "arXiv", "Kim")],
    }
    papers = makalah.merged(lists, 60)
    assert [paper.doi for paper in papers] == ["10.1/journal", "10.48550/arxiv.2001.2"] and papers[0].found_in == {"crossref": 1, "arxiv": 1}


def test_a_paper_found_twice_ranks_above_a_first_place_found_once():
    lists = {
        "crossref": [makalah.Paper("A", "10.1/a", None, None, None), makalah.Paper("B", "10.1/b", None, None, None)],
        "europepmc": [makalah.Paper("C", "10.1/c", None, None, None), makalah.Paper("B", "10.1/b", None, None, None)],
    }
    assert [paper.title for paper in makalah.merged(lists, 60)] == ["B", "A", "C"]


def test_the_brief_fits_eighty_characters():
    for case in json.loads((pytest.importorskip("pathlib").Path(__file__).parent / "emas" / "paper-search.json").read_text()):
        params = dict(case["params"])
        body = ask("paper-search", params.pop("question", None), **params)
        assert len(body.get("brief") or "") <= 80


def test_one_index_down_still_answers_and_says_so():
    atom = (
        '<feed xmlns="http://www.w3.org/2005/Atom" xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/"><opensearch:totalResults>1</opensearch:totalResults>'
        "<entry><id>http://arxiv.org/abs/2001.00001v2</id><title>Coral reef heat</title><published>2020-01-01T00:00:00Z</published></entry></feed>"
    )
    epmc = {"hitCount": 7, "resultList": {"result": [{"title": "Coral reefs.", "doi": "10.1000/x", "pubYear": "2021", "source": "MED", "id": "1"}]}}
    body = ask("paper-search", None, Source({"crossref": 503, "europepmc": epmc, "arxiv": atom}), query="coral reef heat")
    assert body["dois"] == ["10.48550/arxiv.2001.00001", "10.1000/x"] and body["total_matches"] == 7
    assert body["confidence_rule"] == "partial" and "did not answer: Crossref" in body["answer"]


def test_a_doi_is_looked_up_directly_and_supplementary_files_are_not_papers():
    """A DOI as the query found unrelated titles; a supplementary file with its own DOI came first (25 Dec 2026)."""
    one = {
        "message": {
            "DOI": "10.1038/nature14539",
            "title": ["Deep learning"],
            "issued": {"date-parts": [[2015]]},
            "type": "journal-article",
            "container-title": ["Nature"],
            "author": [{"family": "LeCun"}],
        }
    }
    client = Source({"/works/10.1038/nature14539": one, "europepmc": {"hitCount": 0, "resultList": {"result": []}}})
    body = ask("paper-search", None, client, query="10.1038/nature14539")
    assert body["dois"] == ["10.1038/nature14539"] and body["brief"] == "1 paper; top: Deep learning." and not any("arxiv" in url for url in client.asked)
    rows = {
        "message": {
            "total-results": 2,
            "items": [
                {"DOI": "10.1/x.s003", "title": ["Fish &amp; plastic"], "type": "component"},
                {"DOI": "10.1000/y", "title": ["Fish &amp; plastic"], "type": "journal-article"},
            ],
        }
    }
    papers, _ = makalah.crossref(rows, ["component"])
    assert [(paper.doi, paper.title) for paper in papers] == [("10.1000/y", "Fish & plastic")]


NOTHING = {"hitCount": 0, "resultList": {"result": []}}


@pytest.mark.parametrize(
    "doi",
    [
        "10.1038/s41586-021-03819-2",
        "10.1038/171737a0",
        "10.1007/s00134-020-05991-x",
        "10.3390/e28111173",
        "10.1016/s0140-6736(20)30183-5",
        "10.1002/(sici)1097-0258(19980815/30)17:15/16<1661::aid-sim968>3.0.co;2-2",
    ],
)
@pytest.mark.parametrize("written", ["{}", "{}.", "({})", "https://doi.org/{}", "What is {}?", 'doi:"{}"'])
def test_a_doi_alone_is_a_query_whatever_letters_it_has(doi, written):
    """10.1038/s41586-021-03819-2 has no word of three letters, so the topic was called missing (25 Dec 2026)."""
    one = {"message": {"DOI": doi, "title": ["A paper"], "type": "journal-article"}}
    client = Source({"/works/10.": one, "europepmc": NOTHING})
    body = ask("paper-search", None, client, query=written.format(doi))
    assert body["verdict"] == "found" and body["dois"] == [doi]
    assert [unquote(url).split("/works/")[1] for url in client.asked if "/works/" in url] == [doi]
    assert any(f'DOI:"{doi}"' in unquote(url) for url in client.asked) and not any("arxiv" in url for url in client.asked)


@pytest.mark.parametrize(
    ("written", "doi"),
    [("10.1000/j(95)", "10.1000/j(95)"), ("(see 10.1000/j(95)).", "10.1000/j(95)"), ("[10.1000/x]", "10.1000/x"), ("<10.1000/x>;", "10.1000/x"), ("no doi 1.2/3", None)],
)
def test_a_closing_bracket_stays_only_when_the_doi_opens_it(written, doi):
    assert makalah.doi_of(written) == doi


def test_a_doi_that_arxiv_gave_is_read_from_arxiv_by_its_number():
    atom = (
        '<feed xmlns="http://www.w3.org/2005/Atom" xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/"><opensearch:totalResults>1</opensearch:totalResults>'
        "<entry><id>http://arxiv.org/abs/1706.03762v7</id><title>Attention Is All You Need</title><published>2017-06-12T00:00:00Z</published></entry></feed>"
    )
    client = Source({"arxiv.org/api": atom, "crossref": {}, "europepmc": NOTHING})
    body = ask("paper-search", None, client, query="10.48550/arXiv.1706.03762")
    assert body["dois"] == ["10.48550/arxiv.1706.03762"] and any("id_list=1706.03762&" in url for url in client.asked)


@pytest.mark.parametrize(
    ("question", "topic"),
    [
        ("I need academic articles on coral bleaching", "coral bleaching"),
        ("Is there any research on microplastics in fish?", "microplastics in fish"),
        ("Could you please find me some recent papers about sleep?", "sleep"),
        ("research methods in psychology", "research methods in psychology"),
        ("the literature of ancient Rome", "the literature of ancient Rome"),
    ],
)
def test_the_request_is_taken_off_the_topic(question, topic):
    client = Source({"crossref": {}, "europepmc": NOTHING, "arxiv": "<feed/>"})
    assert ask("paper-search", question, client)["query"] == topic


# --- macro-print ----------------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("question", "params"),
    [("Can you tell us the jobless rate in Malaysia?", {}), (None, {"indicator": "unemployment rate", "country": "my"})],
)
def test_short_codes_count_only_in_capitals_in_a_question(question, params):
    body = ask("macro-print", question, **params)
    assert body["country"] == "MYS"
    assert ask("macro-print", "Can you tell us the unemployment rate?")["verdict"] == "insufficient_input"  # "us" is not the United States


def test_parameters_alone_get_the_intents_indicator_but_a_question_does_not():
    assert ask("macro-print", None, country="Malaysia", year="2023")["indicator"] == "SL.UEM.TOTL.ZS"
    assert ask("macro-print", "What is the trade balance of Malaysia?")["verdict"] == "insufficient_input"


# --- the reference for CVE_LOOKUP_CVSS ------------------------------------------------------------------------------------------------------
def test_the_cvss_reference_scores_vectors_and_falls_back_for_cves_osv_lacks(monkeypatch):
    import httpx

    from ukur import rujukan

    def reply(request):
        url = str(request.url)
        if "osv" in url and "CVE-2017-0144" in url:
            return httpx.Response(404, json={"code": 5})
        if "osv" in url:
            return httpx.Response(200, json={"severity": [{"type": "CVSS_V3", "score": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N"}]})
        return httpx.Response(200, text='{"vectorString": "CVSS:3.1/AV:N/AC:L/PR:L/UI:N/S:U/C:H/I:H/A:H"}')

    real = httpx.Client
    monkeypatch.setattr(rujukan.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(reply), **kw))
    scores = rujukan.vector_scores({"osv-vulns": "https://osv.test/{key}", "circl-vulns": "https://circl.test/{key}"})
    assert scores["CVE-2017-0144"] == 8.8 and scores["CVE-2014-0160"] == 7.5
