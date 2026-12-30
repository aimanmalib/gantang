"""Faults that a blind check found in the services that look a name up (and in three small ones): the questions reworded, their neighbours, and one that stays as it was.

The people, companies and papers are invented, or stand in the recordings; nothing is read from the network."""

import asyncio
import datetime as dt
import json

import pytest

from app import run
from skrip import sekatan_sqlite
from teras import sebutan, sekatan, tapisan
from teras.katalog import live
from teras.klien import Client, SourceDown
from ujian import pantas
from ukur.rakaman import Replay

EU_HEAD = ("fileGenerationDate;Entity_LogicalId;Entity_EU_ReferenceNumber;Entity_SubjectType_ClassificationCode;Entity_Regulation_Programme;Entity_DesignationDate;"
           "NameAlias_WholeName;NameAlias_Remark;BirthDate_BirthDate;BirthDate_Year\n")
UK_HEAD = ("Unique ID,UN Reference Number,Name 1,Name 2,Name 3,Name 4,Name 5,Name 6,Name type,Alias strength,Name non-latin script,Regime Name,Designation Type,"
           "Designation source,Date Designated,D.O.B\n")
LISTS = {
    "sdn.csv": '7001,"JOINT STOCK COMPANY VANTABOR",-0- ,"TEST",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- \n'
               '7002,"ZORBLAX, Quentin","individual","TEST",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,"DOB 04 May 1961."\n'
               '7003,"STATE CORPORATION QUILLTEC",-0- ,"TEST",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- \n',
    "sdn-alias.csv": "", "sdn-comments.csv": "", "consolidated-comments.csv": "", "consolidated-alias.csv": "",
    "consolidated.csv": '8001,"MERIDIAN QUILL BANK",-0- ,"TEST",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- \n',
    "eu.csv": EU_HEAD + "24/12/2026;1;EU.1.1;person;TEST;2019-02-03;Quentin Zorblax;;;\n24/12/2026;2;EU.2.2;person;TEST;2020-05-06;Dread Falconer;;;\n",
    "uk.csv": "Report Date: 23-Dec-2026\n" + UK_HEAD + "TST0001,,Quilltec,,,,,,Primary Name,,,Test regime,Entity,UK,01/02/2020,\n",
}


class Written(Replay):
    """Replies written in the test: {part of the address: JSON, or a list of them given one after another, or a status}."""

    def __init__(self, replies, day="2026-12-28T09:00:00Z"):
        super().__init__()
        self.replies, self.asked, self.data = replies, [], self.data | {"recorded_at": day}

    async def _http(self, method, url, headers, body):
        self.asked.append(url)
        for part, reply in self.replies.items():
            if part in url:
                reply = reply.pop(0) if isinstance(reply, list) and len(reply) > 1 else reply[0] if isinstance(reply, list) else reply
                return (reply, b"{}") if isinstance(reply, int) else (200, reply.encode() if isinstance(reply, str) else json.dumps(reply).encode())
        raise OSError("no reply written")

    async def local(self, kind, key, read):
        raise SourceDown("the list file is not mounted")


def ask(name, question, client=None, **params):
    return asyncio.run(run(live()[name], params | ({"question": question} if question else {}), client or Replay(name)))


# --- sanctions-screen: the name -------------------------------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def summary(tmp_path_factory):
    folder = tmp_path_factory.mktemp("lists")
    for name, text in LISTS.items():
        (folder / name).write_text(text, encoding="utf-8")
    now = dt.datetime.now(dt.UTC)
    seen = {name: {"read_at": f"{now:%Y-%m-%dT%H:%M:%SZ}", "modified": f"{now:%Y-%m-%d}"} for name in sekatan_sqlite.SETTINGS["files"]}
    (folder / "read.json").write_text(json.dumps(seen), encoding="utf-8")
    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(sekatan_sqlite.SETTINGS, "lists", {key: row | {"entries_min": 1, "wallets_min": 0, "ships_min": 0}
             for key, row in sekatan_sqlite.SETTINGS["lists"].items()})
        sekatan_sqlite.build(folder, folder / "lists.sqlite")
    return folder / "lists.sqlite"


@pytest.fixture
def screen(summary, monkeypatch):
    monkeypatch.setenv(sekatan.DB_ENV, str(summary))
    return lambda question, **params: ask("sanctions-screen", question, Client(), **params)


@pytest.mark.parametrize("question", [
    "Is the Danish shipping company Vantabor on any sanctions list of the United States or the European Union?",
    "Is the Iranian lender Vantabor sanctioned?",
    "Is the South Korean lender Vantabor sanctioned?",
    "Please screen the Russian shipping company Vantabor for us",
    "Is a company called Vantabor on the OFAC list?",
    "Is Vantabor still on the SDN list?",
])
def test_words_that_describe_a_name_are_not_part_of_it(screen, question):
    body = screen(question)
    assert body["matched"] is True and body["name"] == "Vantabor" and body["answer"].startswith("Yes. Vantabor is sanctioned")


def test_an_adjective_is_not_screened_as_a_second_name(screen):
    body = screen("We pay the Danish trader Vantabor weekly. Any sanctions?")
    assert body["name"] == "Vantabor" and body["matched"] is True and "Danish" not in body["answer"]


def test_a_title_before_a_name_is_not_part_of_it(screen):
    assert screen("Is Mr. Quentin Zorblax sanctioned?")["name"] == "Quentin Zorblax"
    assert screen("Is General Hydraulics sanctioned?")["answer"].startswith("No. General Hydraulics does not match")


@pytest.mark.parametrize("question", [
    "is the danish shipping company vantabor sanctioned?",             # no capital letter shows where the name begins
    "Is Harbour Magnate Baron Quentin Zorblax on a sanctions list?",   # a listed name stands inside the words
    "Is Norway's Vantabor sanctioned?",
    "Is Lisbon trader Vantabor sanctioned?",                           # Lisbon may be a name of its own
])
def test_an_unclear_name_is_neither_cleared_nor_matched(screen, question):
    body = screen(question)
    assert body["matched"] is None and body["verdict"] == "cannot_tell" and body["answer"].startswith("Cannot tell") and body["confidence"] <= 0.5


def test_one_word_of_a_longer_listed_name_is_not_cleared(screen):
    body = screen("Is Quilltec blacklisted by OFAC?")
    assert body["matched"] is None and "STATE CORPORATION QUILLTEC" in body["answer"]
    body = screen("Is Meridian sanctioned?")
    assert body["matched"] is False and "stands in 1 longer listed name, such as MERIDIAN QUILL BANK" in body["answer"] and body["confidence"] < 0.85


def test_a_listed_name_one_letter_away_is_neither_cleared_nor_matched(screen):
    body = screen("Is Dreat Falconer on a sanctions list?")
    assert body["matched"] is None and body["answer"].startswith("Cannot tell") and "one letter only" in body["answer"] and body["confidence"] <= 0.5
    assert screen("Is Dreat Falmouth on a sanctions list?")["matched"] is False   # two words differ
    assert screen("Is Bread Falmouth on a sanctions list?")["matched"] is False


@pytest.mark.parametrize("question", ["Are there sanctions against Vantabor?", "Are there any US sanctions in force against Vantabor?",
                                      "Is there currently a sanction on Vantabor?"])
def test_the_name_follows_when_a_question_asks_whether_there_are_sanctions(screen, question):
    body = screen(question)
    assert body["name"] == "Vantabor" and body["matched"] is True


def test_a_name_that_is_on_no_list_is_still_cleared(screen):
    for question in ("Is Hortensia Quibble on a sanctions list?", "Is the German car maker Hortensia Motors on the OFAC list?"):
        body = screen(question)
        assert body["matched"] is False and body["confidence"] == 0.85
        assert body["answer"] == f"No. {body['name']} does not match any entry on the sanctions lists checked."


# --- sanctions-screen: the date of birth, the lists and the day -------------------------------------------------------------------------------
@pytest.mark.parametrize("born", ["born on 7 June 1994", "date of birth 07.06.1994", "born in Porto on the 7th of June 1994", "aged 32", "birth year 1994"])
def test_a_birth_year_that_differs_is_no_match_even_beside_an_undated_entry(screen, born):
    body = screen(f"We are hiring a nurse named Quentin Zorblax, {born}. Is this applicant the person on the sanctions lists?")
    assert body["matched"] is False and body["answer"].startswith("No.") and "1961" in body["answer"] and "EU.1.1" in body["answer"] and body["confidence"] <= 0.5


def test_a_birth_year_against_an_undated_entry_alone_cannot_be_compared(screen):
    body = screen("Is Dread Falconer, born 1970, sanctioned?")
    assert body["matched"] is None and body["answer"].startswith("Cannot tell") and "1970" in body["answer"]
    assert screen("Is Dread Falconer sanctioned?")["matched"] is True
    assert screen("Is Quentin Zorblax, born 4 May 1961, sanctioned?")["matched"] is True


@pytest.mark.parametrize(("question", "unread"), [
    ("Is Meridian Quill Bank on the World Bank's list of debarred firms?", "the World Bank's debarment list"),
    ("Has Meridian Quill Bank been debarred by the World Bank?", "the World Bank's debarment list"),
    ("Is Meridian Quill Bank on the US Entity List?", "the US Entity List"),
    ("Is Hortensia Quibble under Swiss or Canadian sanctions?", "the Swiss list and the Canadian list"),
    ("Is Hortensia Quibble a politically exposed person?", "a list of politically exposed persons"),
])
def test_a_list_that_is_not_read_is_named_in_the_first_sentence(screen, question, unread):
    body = screen(question)
    assert body["matched"] is None and body["confidence"] <= 0.5
    assert body["answer"].startswith("Cannot tell whether") and unread in body["answer"].split(". ")[0]


def test_a_match_on_another_list_is_no_yes_for_the_list_asked(screen):
    body = screen("Is Meridian Quill Bank on the EU sanctions list?")
    assert body["matched"] is False and body["answer"].startswith("No. Meridian Quill Bank does not match any entry on the EU list, but it matches")
    assert screen("Is Meridian Quill Bank on the US sanctions list?")["matched"] is True
    mixed = screen("Is Meridian Quill Bank on the OFAC list or Canada's list?")
    assert mixed["matched"] is True and "Not read by this service: the Canadian list" in mixed["answer"]


def test_past_days_owners_dates_and_the_lists_themselves(screen):
    past = screen("Was Vantabor on the OFAC list in 2015?")
    assert past["matched"] is None and past["answer"].startswith("Cannot tell for 2015")
    assert screen("Is Hortensia Motors owned by a sanctioned person?")["matched"] is None
    assert screen("Which sanctions lists is Vantabor on?")["answer"] == "Vantabor matches an entry on the OFAC SDN List."
    assert screen("When was Dread Falconer sanctioned?")["answer"].startswith("Dread Falconer was listed on 2020-05-06")


def test_a_place_in_a_question_limits_nothing():
    for question in ("Is Acme Ltd from the UK sanctioned?", "Is the World Bank sanctioned?", "Is US supplier Acme on a sanctions list?"):
        asked = tapisan.asked_of(question, 2026)
        assert not asked.lists and not asked.unread, question


# --- vendor-check ---------------------------------------------------------------------------------------------------------------------------
def vies(state, name="ACME WIDGETS GMBH"):
    return {"isValid": state == "VALID", "userError": state, "name": name, "address": "RING 5\n1010 WIEN", "requestDate": "2026-12-28T00:00:00Z"}


def test_a_busy_vies_is_asked_again_and_a_kept_refusal_is_not_the_answer():
    client = Written({"/AT/vat/": [vies("MS_MAX_CONCURRENT_REQ"), vies("VALID")]})
    body = ask("vendor-check", "Our supplier Acme Widgets GmbH from Austria quotes the VAT number ATU12345675. Is that number valid?", client)
    assert body["valid"] is True and body["answer"].startswith("ATU12345675 is a valid VAT number") and len(client.asked) == 2
    client = Written({"/AT/vat/": vies("MS_MAX_CONCURRENT_REQ")})
    assert ask("vendor-check", "Is ATU12345675 valid?", client)["verdict"] == "source_unavailable" and len(client.asked) == 3
    client = Written({"/AT/vat/": vies("INVALID")})
    assert ask("vendor-check", "Is ATU12345675 valid?", client)["valid"] is False and len(client.asked) == 1


def test_the_address_the_owner_and_the_day_asked_about():
    client = Written({"/AT/vat/": vies("VALID")})
    assert "Registered address: RING 5, 1010 WIEN" in ask("vendor-check", "What address goes with VAT ATU12345675?", client)["answer"]
    assert "address" not in ask("vendor-check", "Is ATU12345675 valid?", client)["answer"]
    assert ask("vendor-check", "Does the VAT number ATU12345675 belong to Birch Foods?", client)["name_check"] == "different"
    past = ask("vendor-check", "Was VAT number ATU12345675 valid in 2020?", client)
    assert past["answer"].startswith("Cannot tell for 2020") and past["confidence"] <= 0.5


# --- company-enrich -------------------------------------------------------------------------------------------------------------------------
def entity(qid, label, **claims):
    return {"id": qid, "labels": {"en": {"value": label}}, "claims": claims}


def points(*qids):
    return [{"rank": "normal", "mainsnak": {"datavalue": {"value": {"id": qid}}}} for qid in qids]


def wikidata():
    staff = [{"rank": "normal", "mainsnak": {"datavalue": {"value": {"amount": f"+{count}"}}},
              "qualifiers": {"P585": [{"datavalue": {"value": {"time": f"+{year}-00-00T00:00:00Z", "precision": 9}}}]}} for count, year in ((9000, 2019), (12000, 2024))]
    site = [{"rank": "normal", "mainsnak": {"datavalue": {"value": "https://hollerith.com"}}}]
    rows = [entity("Q1", "Hollerith Group", P1128=staff, P159=points("Q2"), P452=points("Q5"), P856=site),
            entity("Q2", "Millbrook Quarter", P31=points("Q9"), P131=points("Q3"), P17=points("Q4")), entity("Q3", "Millbrook"),
            entity("Q4", "Finland"), entity("Q5", "sensors")]
    return Written({"wbsearchentities": {"search": [{"id": "Q1"}]}, "wbgetentities": {"entities": {row["id"]: row for row in rows}}})


def test_the_name_ends_at_the_comma_and_begins_after_the_description():
    client = wikidata()
    ask("company-enrich", "We are calling on Hollerith Group, the Danish maker of sensors. How many employees does it have?", client)
    assert "search=Hollerith+Group&" in client.asked[0]
    for question, name in (("Does the Norwegian sensor maker Hollerith have a website?", "Hollerith"), ("How many employees does Hollerith have in Germany?", "Hollerith"),
                           ("How many people work at Bank of Hollerith?", "Bank+of+Hollerith")):
        client = wikidata()
        ask("company-enrich", question, client)
        assert f"search={name}&" in client.asked[0], question


def test_the_city_and_the_country_of_the_head_office():
    body = ask("company-enrich", "Which company uses hollerith.com, and in which city and country is its head office?", wikidata(), company="hollerith.com")
    assert body["headquarters"] == "Millbrook Quarter, Millbrook, Finland"
    assert body["answer"].startswith("Hollerith Group (hollerith.com): headquarters Millbrook Quarter, Millbrook, Finland")
    client = wikidata()
    assert ask("company-enrich", "How many employees does Hollerith Group have?", client)["headquarters"] == "Millbrook Quarter" and len(client.asked) == 3


@pytest.mark.parametrize(("question", "start"), [
    ("Does Hollerith Group have more than 100,000 employees?", "No. Hollerith Group (hollerith.com): 12,000 employees in 2024"),
    ("Does Hollerith Group have at least 10k employees?", "Yes. Hollerith Group"),
    ("How many employees did Hollerith Group have in 2019?", "Hollerith Group (hollerith.com): 9,000 employees in 2019"),
    ("How many employees did Hollerith Group have in 2015?", "Cannot tell for 2015"),
    ("How many employees does Hollerith Group have?",
     "Hollerith Group (hollerith.com): 12,000 employees in 2024; industry sensors; headquarters Millbrook Quarter, by Wikidata (Q1)."),
])
def test_the_employees_asked_about(question, start):
    assert ask("company-enrich", question, wikidata())["answer"].startswith(start)


# --- company-register -----------------------------------------------------------------------------------------------------------------------
def test_an_lei_in_the_question_is_looked_up_and_its_holder_named():
    body = ask("company-register", "Which company holds the LEI HWUPKR0MPOU8FGXBT394, and in which country is it registered?", Lei())
    assert body["lei"] == "HWUPKR0MPOU8FGXBT394" and body["answer"].startswith("Apple Inc. is registered in California, United States.")


class Lei(Replay):
    """The recorded record of an LEI, whatever else the request says."""

    def __init__(self):
        super().__init__("company-register")
        self.held = next(row for key, row in self.data["http"].items() if "HWUPKR0MPOU8FGXBT394" in key)

    async def _http(self, method, url, headers, body):
        assert "HWUPKR0MPOU8FGXBT394" in url, url
        return 200, self.held["body"].encode()


@pytest.mark.parametrize(("question", "start"), [
    ("On what date was BP p.l.c. incorporated, and what is its company number?", "BP P.L.C. was incorporated on 1909-04-14 and has the company number 00102498."),
    ("What is the LEI of BP p.l.c.?", "BP P.L.C. has the LEI 213800LH1BZH3DI6G760."),
    ("Is BP p.l.c. still active?", "Yes. BP P.L.C. (GB, registration 00102498) is active."),
    (None, "Yes. BP P.L.C. (GB, registration 00102498) is active."),
])
def test_the_register_answers_the_fact_that_is_asked(question, start):
    assert ask("company-register", question, company="BP p.l.c.", jurisdiction="United Kingdom")["answer"].startswith(start)


# --- filing-watch ---------------------------------------------------------------------------------------------------------------------------
def found(*rows):
    return {"hits": {"hits": [{"_id": cik, "_source": {"entity": name, "tickers": tickers}} for cik, name, tickers in rows]}}


def edgar(**searches):
    dates = {"form": ["8-K", "10-K", "10-K", "10-K/A"], "filingDate": ["2026-02-01", "2025-10-27", "2024-10-25", "2024-11-20"],
             "accessionNumber": ["1-1"] * 4, "primaryDocument": ["a"] * 4}
    return Written({**{f"keysTyped={name.replace('_', '+')}": rows for name, rows in searches.items()}, "keysTyped": found(),
                    "submissions": {"name": "HOLLERITH 40 CO", "filings": {"recent": dates, "files": []}}})


@pytest.mark.parametrize("question", ["How many 8-K filings did The Hollerith Company make in 2026?", "How many 8-Ks did Hollerith Company file in 2026?"])
def test_edgar_is_asked_with_the_short_legal_form(question):
    client = edgar(Hollerith_Co=found(("9", "HOLLERITH CORP (HOLL)", "HOLL"), ("7", "HOLLERITH CO (HLC)", "HLC")))
    body = ask("filing-watch", question, client)
    assert body["filing_count"] == 1 and body["cik"] == 7


def test_a_number_in_a_name_stays_and_an_amended_form_is_its_own_form():
    client = edgar(**{"HD-40_Co": found(("7", "HD 40 CO (HDFC)", "HDFC"))})
    body = ask("filing-watch", "Did HD-40 Company file an amended annual report, Form 10-K/A, with the SEC during 2025?", client)
    assert body["filing_count"] == 0 and body["answer"].startswith("No. 0 10-K/A filings")
    assert ask("filing-watch", "Did HD-40 Company file a 10-K/A in 2024?", client)["answer"].startswith("Yes. 1 10-K/A filing")
    assert ask("filing-watch", "How many 10-K filings did HD-40 Company make in 2024?", client)["filing_count"] == 2   # the form with its amendments, as before


def test_the_nearest_name_is_not_the_company():
    client = edgar(Aldmarkt=found(("5", "NEW ALDMARKT FUND INC (NAF)", "NAF")))
    body = ask("filing-watch", "How many filings did the German supermarket chain Aldmarkt make with the SEC in the last 12 months?", client)
    assert body["filing_count"] is None and body["answer"].startswith("None found: SEC EDGAR's company search holds no company named Aldmarkt")
    client = edgar(Bank_of_Aldmarkt=found(("4", "BANK OF ALDMARKT CORP /DE/ (BAM)", "BAM")))
    assert ask("filing-watch", "How many filings did Bank of Aldmarkt make in 2025?", client)["cik"] == 4


def test_when_a_form_was_filed():
    client = edgar(Hollerith=found(("7", "HOLLERITH CO (HLC)", "HLC")))
    assert ask("filing-watch", "When did Hollerith file its latest 10-K?", client)["answer"].startswith("HOLLERITH 40 CO filed its latest 10-K on 2025-10-27 (accession ")


# --- paper-search ---------------------------------------------------------------------------------------------------------------------------
def crossref(*titles):
    rows = [{"DOI": f"10.1000/{at}", "title": [title], "type": "journal-article"} for at, title in enumerate(titles, 1)]
    return Written({"crossref": {"message": {"total-results": len(rows), "items": rows}}, "europepmc": {"hitCount": 0, "resultList": {"result": []}}, "arxiv": "<feed/>"})


def test_a_paper_off_the_topic_is_not_given_as_an_answer():
    client = crossref("Nitrate retention in restored peatlands", "Mercury retention in restored peatlands: a field study", "Phosphorus and restored peatlands")
    body = ask("paper-search", "Which studies have measured mercury retention in restored peatlands?", client)
    assert body["query"] == "mercury retention in restored peatlands" and body["answer"].startswith('1 paper on "mercury retention in restored peatlands"')
    assert "1. Mercury retention" in body["answer"].split("Further off")[0] and "Nitrate" in body["answer"].split("Further off")[1]


@pytest.mark.parametrize("quoted", ["'Monthly Drift of Ferry Fares in Bergen and Oslo, 1991-1996'", '"Monthly Drift of Ferry Fares in Bergen and Oslo, 1991-1996"'])
def test_a_title_that_was_not_found_is_said_to_be_missing(quoted):
    question = f"Does a paper titled {quoted} exist? It was cited in a report."
    body = ask("paper-search", question, crossref("Does the Sentence Exist?", "Ferry traffic in Bergen"))
    assert body["verdict"] == "none_found" and body["dois"] == [] and body["answer"].startswith("No. No paper titled \"Monthly Drift")
    body = ask("paper-search", question, crossref("Ferry traffic in Bergen", "Monthly drift of ferry fares in Bergen and Oslo, 1991-1996"))
    assert body["verdict"] == "found" and body["dois"] == ["10.1000/2"] and body["answer"].startswith("Yes. 1 paper titled")


def test_papers_on_the_topic_keep_their_sentence():
    body = ask("paper-search", "Find papers on coral bleaching", crossref("Coral bleaching in Fiji", "Bleaching of corals"))
    assert body["answer"].startswith('2 papers on "coral bleaching" from Crossref') and "Further off" not in body["answer"]


# --- payment-id, macro-print, text-overlap ----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(("question", "start"), [
    ("Which bank issued the cards that start with BIN 45717360, and are they prepaid cards?", "Cannot tell which bank it belongs to or whether it is a prepaid"),
    ("Is BIN 535522 a debit card?", "Cannot tell whether it is a prepaid, debit or credit card"),
    ("Is the card 4111 1111 1111 1111 stolen?", "Cannot tell whether it is active, funded or stolen"),
    ("Is BIN 457173 a valid card prefix, and which network is it?", "Yes, BIN 457173 is a valid Visa prefix"),
    ("Is GB82 WEST 1234 5698 7654 32 a valid IBAN, and which bank is it?", "Yes, the IBAN"),
])
def test_a_check_is_no_yes_to_what_it_cannot_read(question, start):
    body = ask("payment-id", question)
    assert body["answer"].startswith(start) and (body["confidence"] <= 0.5) is ("bank" in question or start.startswith("Cannot"))


def worldbank():
    rows = [{"id": code, "iso2Code": code[:2], "name": name} for code, name in
            (("WLD", "World"), ("CHN", "China"), ("GBR", "United Kingdom"), ("IRL", "Ireland"), ("ESP", "Spain"))]
    series = [{"lastupdated": "2026-12-16"}, [{"date": "2020", "value": 6.5, "indicator": {"value": "Unemployment, total (%)"}}]]
    return Written({"/indicator/": [series], "worldbank": [[{}, rows]]})


@pytest.mark.parametrize(("question", "place"), [
    ("What unemployment rate does the World Bank give for Taiwan for 2020?", "Taiwan"),
    ("What unemployment rate does the World Bank publish for Ruritania for 2020?", "Ruritania"),
    ("What was unemployment in Northern Ireland in 2020?", "Northern Ireland"),
    ("Unemployment in Taiwan, China in 2020?", "Taiwan"),
])
def test_a_place_without_an_entry_gets_no_other_figure(question, place):
    body = ask("macro-print", question, worldbank())
    assert body["rate_pct"] is None and body["answer"].startswith(f"Cannot tell: the World Bank's country list has no entry for {place}")


def test_the_world_a_threshold_and_a_second_country():
    assert ask("macro-print", "What was unemployment in the world in 2020, by the World Bank?", worldbank())["country"] == "WLD"
    assert ask("macro-print", "Was unemployment in Spain above 5% in 2020?", worldbank())["answer"].startswith("Yes. Unemployment rate in Spain was 6.5 %")
    both = ask("macro-print", "How did unemployment in Spain compare with Ireland in 2020?", worldbank())
    assert [figure["country"] for figure in both["figures"]] == ["ESP", "IRL"] and "Not looked up" not in both["answer"]


NEW = "Our boat guide starts with the hull, because rot begins there. Rinse the ropes in fresh water, then dry them in the shade for a day. Oil the winches and pump too."
OLD = "Good ropes last for years. Rinse the ropes in fresh water, then dry them in the shade for a day."


@pytest.mark.parametrize("question", [
    f'A freelancer sent us this article: "{NEW}" Compare it with this older article: "{OLD}" How much of the freelancer\'s article was taken from the older one?',
    f'How much of text A was copied from text B? Text A: "{NEW}" Text B: "{OLD}"',
    f'How much of the first text comes from the second? "{NEW}" and "{OLD}"',
    f'How much of the second text comes from the first? "{OLD}" and "{NEW}"',
    f'How much of text B was copied from text A? Text A: "{OLD}" Text B: "{NEW}"',
])
def test_the_share_is_of_the_text_that_may_be_copied(question):
    body = ask("text-overlap", question)
    assert body["checked_words"] == len(NEW.split()) and body["copied_words"] == 15 and body["answer"].startswith(f"{body['overlap_pct']:g} % of the checked text (15 of ")


def test_a_yes_or_no_question_keeps_its_opening():
    assert ask("text-overlap", f'Is text B copied from text A? Text A: "{OLD}" Text B: "{NEW}"')["answer"].startswith("Partly: some passages are copied: ")


# --- time -----------------------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("part", [
    "the EU ", "US, ", "list of the ", "born ", "was in ", "Russian bank ", "text A in ", "World Bank for ", "Bank of ", "'a ", "aged 5 ", "is Acme "])
def test_long_questions_are_read_quickly(part):
    def work(text):
        tapisan.asked_of(tapisan.birth_of(text, 2026)[1], 2026)
        sebutan.readings(text)
        for name in ("company-enrich", "company-register", "filing-watch", "paper-search", "payment-id", "macro-print", "text-overlap", "vendor-check", "sanctions-screen"):
            ask(name, text)
    pantas.within(6, work, pantas.filled(part, 7900))
