"""Faults that a second blind check found in paper-search and company-register: the questions reworded, their neighbours, and ones that stay as they were.

The papers and companies are invented; nothing is read from the network."""

import asyncio
import datetime as dt
import time
from urllib.parse import unquote_plus

import pytest

from teras import carian, makalah
from teras.katalog import live
from ujian.test_buta_daftar import Written, ask

TODAY = dt.date(2026, 12, 28)
NONE = "Of the papers read in Crossref, Europe PMC and arXiv, none holds every word of "
TITLE = "Lead capture on the device in tin solar cells"


def work(doi, title, venue=None, year=2020, family="Tamsin", kind="journal-article", abstract="", cited=3):
    return {"DOI": doi, "title": [title], "container-title": [venue] if venue else [], "issued": {"date-parts": [[year]]}, "author": [{"family": family, "given": "Orla"}],
            "type": kind, "abstract": abstract, "is-referenced-by-count": cited}


def indexes(*works, epmc=(), hits=None):
    return Written({"crossref": {"message": {"total-results": len(works), "items": list(works)}}, "arxiv": "<feed/>",
                    "europepmc": {"hitCount": len(epmc) if hits is None else hits, "resultList": {"result": list(epmc)}}})


def two_records():
    return indexes(work("10.1000/talk", TITLE, "Autumn meeting", family="Quill", kind="proceedings-article"), work("10.1000/nature", TITLE, "Nature"),
                   work("10.1000/lancet", TITLE, "The Lancet", year=2018, family="Orme"))


def sent(client):
    return " ".join(map(unquote_plus, client.asked))


# --- paper-search: records of one title -----------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(("question", "doi"), [
    (f'What is the DOI of the Nature paper "{TITLE}"?', "10.1000/nature"),
    (f'What is the DOI of the Lancet paper "{TITLE}"?', "10.1000/lancet"),
    (f'What is the DOI of the 2018 paper "{TITLE}"?', "10.1000/lancet"),
    (f'What is the DOI of the paper "{TITLE}" by Quill?', "10.1000/talk"),
    (f'What is the DOI of the paper "{TITLE}"?', "10.1000/nature"),
])
def test_the_record_that_fits_the_question_stands_for_the_title(question, doi):
    body = ask("paper-search", question, two_records())
    assert body["answer"].startswith(f'The DOI of "{TITLE}" (') and f") is {doi}. " in body["answer"] and body["dois"] == [doi]
    assert {row["doi"] for row in body["papers"][0]["other_records"]} == {"10.1000/nature", "10.1000/lancet", "10.1000/talk"} - {doi}


def test_a_journal_that_no_record_has_is_said_first():
    body = ask("paper-search", f'What is the DOI of the Science paper "{TITLE}"?', two_records())
    assert body["answer"].startswith('No record of this title fits "Science"') and body["confidence"] <= 0.5


def test_titles_in_another_script_are_not_one_paper():
    assert makalah.title_key("深度学习") != makalah.title_key("图像识别")


@pytest.mark.parametrize(("question", "start"), [
    (f'Who wrote "{TITLE}"?', f'"{TITLE}" was written by Orla Tamsin.'),
    (f'Which journal published "{TITLE}"?', f'"{TITLE}" was published in Nature in 2020.'),
    (f'How many times has "{TITLE}" been cited?', f'"{TITLE}": Crossref counts 3 citations.'),
])
def test_the_one_fact_asked_of_a_paper_comes_first(question, start):
    assert ask("paper-search", question, two_records())["answer"].startswith(start)


# --- paper-search: what no index holds ------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(("question", "start"), [
    (f'According to Scopus, how many times has "{TITLE}" been cited?', "Cannot tell here how many citations Scopus counts: it is not read. Crossref counts 3 citations"),
    (f'How many citations does "{TITLE}" have on Google Scholar?', "Cannot tell here how many citations Google Scholar counts"),
    (f'Is the paper "{TITLE}" peer-reviewed?', "Cannot tell here whether it was peer reviewed. What is held: it is listed as a journal article in Nature."),
    (f'Please send the full text of "{TITLE}".', "Cannot tell here what the full text says"),
    ("What are the most cited papers on tin solar cells?", "Cannot tell here which papers are the most cited"),
])
def test_what_is_not_held_is_said_first(question, start):
    body = ask("paper-search", question, two_records())
    assert body["answer"].startswith(start) and body["confidence"] <= 0.5


def test_peer_reviewed_papers_on_a_topic_are_a_plain_search():
    assert ask("paper-search", "Find peer-reviewed papers on tin solar cells", two_records())["answer"].startswith('1 paper on "tin solar cells" from')


# --- paper-search: the topic and its limits -------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(("question", "topic", "first", "last"), [
    ("Which papers published in 2019 looked at hay fever in toddlers?", "hay fever in toddlers", 2019, 2019),
    ("Which papers on hay fever in toddlers were published in 2019?", "hay fever in toddlers", 2019, 2019),
    ("What was published between 2017 and 2019 on hay fever in toddlers?", "hay fever in toddlers", 2017, 2019),
    ("Give me studies about hay fever in toddlers from the last 3 years", "hay fever in toddlers", 2023, 2026),
    ("2019 articles on hay fever in toddlers", "hay fever in toddlers", 2019, 2019),
    ("Find studies on hay fever in toddlers after 2019", "hay fever in toddlers", 2020, None),
    ("What research was there before 2000 on hay fever in toddlers?", "hay fever in toddlers", None, 1999),
    ("Are there studies from 2019 on hay fever in toddlers?", "hay fever in toddlers", 2019, 2019),
    ("How many papers on hay fever in toddlers came out in 2019?", "hay fever in toddlers", 2019, 2019),
    ("Is there a published study on the effect of hay fever in toddlers from 2019?", "hay fever in toddlers", 2019, 2019),
    ("Are there any studies on whether hay fever in toddlers lowers sleep?", "hay fever in toddlers lowers sleep", None, None),
    ("Find papers on the 2008 financial crisis", "the 2008 financial crisis", None, None),
    ("Find papers on climate targets for 2050", "climate targets for 2050", None, None),
])
def test_years_limit_the_search_and_leave_the_topic(question, topic, first, last):
    client = indexes()
    body = ask("paper-search", question, client)
    assert body["query"] == topic
    asked = sent(client)
    assert (f"from-pub-date:{first}" in asked) == bool(first) and (f"until-pub-date:{last}" in asked) == bool(last)
    assert ("PUB_YEAR:[" in asked) == ("submittedDate:[" in asked) == bool(first or last)
    if first == last == 2019:
        assert f'No paper on "{topic}" published in 2019 was found' in body["answer"]


def test_a_verb_of_the_question_need_not_stand_in_the_paper():
    client = indexes(work("10.1000/1", "Hay fever and the sleep of toddlers", year=2019))
    assert ask("paper-search", "Are there any studies on whether hay fever lowers sleep in toddlers?", client)["dois"] == ["10.1000/1"]


@pytest.mark.parametrize("question", [f'What is the DOI of the paper "{TITLE}"?', f'Has a paper titled "{TITLE}" been published?',
                                      "Which papers looked at hay fever in toddlers?"])
def test_nothing_found_is_no_denial_while_an_index_did_not_answer(question):
    client = Written({"arxiv": "<feed/>"})
    body = ask("paper-search", question, client)
    assert body["answer"].startswith("It cannot be told whether there is a paper ") and "Crossref and Europe PMC did not answer. No paper " in body["answer"]
    assert (body["verdict"], body["confidence"]) == ("none_found", 0.5)
    assert "cannot be told" not in ask("paper-search", question, indexes())["answer"]


def test_a_paper_of_another_year_is_not_given():
    client = indexes(work("10.1000/1", "Hay fever in toddlers", year=2019), work("10.1000/2", "Hay fever in toddlers: a survey", year=2022))
    assert ask("paper-search", "Which papers published in 2019 looked at hay fever in toddlers?", client)["dois"] == ["10.1000/1"]


def test_a_place_of_the_topic_is_not_dropped_without_a_word():
    works = (work("10.1000/1", "Peat carbon stocks of the world"), work("10.1000/2", "Peat carbon stocks of a northern bog", abstract="We cored six sites in Estonia."),
             work("10.1000/3", "Peat carbon stocks in Chile", abstract="Cores from Chile."))
    body = ask("paper-search", "Which papers report measured carbon stocks of peat in Estonia?", indexes(*works))
    match, further = body["answer"].split("Further off: ")
    assert body["query"] == "carbon stocks of peat in Estonia" and match.startswith("1 paper on") and "10.1000/2" in match
    assert "no abstract to check, and the title does not hold: estonia" in further and "title and abstract do not hold: estonia" in further
    body = ask("paper-search", "Which papers report measured carbon stocks of peat in Estonia?", indexes(works[0], works[2]))
    assert body["verdict"] == "nearest_only" and body["answer"].startswith(f'{NONE}"carbon stocks of peat in Estonia"')


def test_words_that_belong_together_are_looked_for_together():
    works = (work("10.1000/1", "Children, robots and Covid", abstract="A long study."), work("10.1000/2", "Long Covid in children"))
    assert ask("paper-search", "Find papers on long Covid in children", indexes(*works))["dois"] == ["10.1000/2"]


def test_a_word_for_children_finds_the_other_words_for_them():
    client = indexes(work("10.1000/1", "Hay fever in children of Chile"), work("10.1000/2", "Hay fever in the elderly of Chile"))
    body = ask("paper-search", "Find papers on childhood hay fever in Chile", client)
    assert body["answer"].startswith("1 paper on") and body["dois"][0] == "10.1000/1" and "OR pediatric" in sent(client)


def test_journal_author_and_number_limit_the_search():
    client = indexes(work("10.1000/1", "Tin cells", "Nature"), work("10.1000/2", "Tin cells again", "Nature Energy"))
    body = ask("paper-search", "Which papers in Nature by Orla Tamsin are about tin cells?", client)
    assert body["dois"] == ["10.1000/1"] and "container-title:Nature" in sent(client) and "arxiv" not in sent(client)
    limits, topic = carian.limits_of("Give me two papers by Orla Tamsin on tin cells", TODAY, live()["paper-search"].entry["options"])
    assert (limits.count, limits.author, topic) == (2, "Orla Tamsin", "Give me papers on tin cells")


def test_how_many_papers_there_are():
    body = ask("paper-search", "How many papers on tin cells were published in 2020?", indexes(work("10.1000/1", "Tin cells"), hits=1204))
    assert body["answer"].startswith('Europe PMC counts 1,204 papers on "tin cells" published in 2020')


@pytest.mark.parametrize("text", ["published in 2021 " * 440, "the Nature " * 720, " " * 7990 + "x", "how many times has A " * 380, "between 2001 " * 600,
                                  "A" * 8000, "by A " * 1600])
def test_long_questions_are_read_quickly(text):
    start = time.process_time()
    carian.limits_of(text, TODAY, live()["paper-search"].entry["options"])
    carian.named_title(text), carian.facts_of(text), carian.untold(text, live()["paper-search"].entry["options"]), carian.unmet([], text)
    assert time.process_time() - start < 1


# --- company-register -----------------------------------------------------------------------------------------------------------------------------
def company(name="Zorblax Oy", country="FI", created="1978-03-13T22:00:00Z", ended=None, reason=None):
    entity = {"legalName": {"name": name}, "otherNames": [], "legalAddress": {"addressLines": ["Main street 1"], "city": "Town", "country": country}, "jurisdiction": country,
              "registeredAs": "0000001-1", "status": "INACTIVE" if ended else "ACTIVE", "creationDate": created, "expiration": {"date": ended, "reason": reason}}
    row = {"id": "74370053IOY42B9YJ350", "attributes": {"entity": entity, "registration": {"status": "ISSUED", "lastUpdateDate": "2026-01-01T00:00:00Z"}}}
    return Written({"gleif": {"data": [row]}})


@pytest.mark.parametrize(("question", "start"), [
    ("Who sits on the board of Zorblax Oy in Finland?", "Cannot tell here who its directors or officers are"),
    ("Who owns Zorblax Oy in Finland?", "Cannot tell here who owns or controls it"),
    ("What was the turnover of Zorblax Oy in Finland?", "Cannot tell here its accounts"),
    ("Is Zorblax Oy in Finland an active company?", "Yes. Zorblax Oy (FI, registration 0000001-1) is active."),
    ("When was Zorblax Oy in Finland incorporated?", "Zorblax Oy was incorporated on 1978-03-14."),
])
def test_what_the_registers_do_not_hold_is_said_first(question, start):
    assert ask("company-register", question, company())["answer"].startswith(start)


@pytest.mark.parametrize(("country", "code", "created", "day"), [
    ("Finland", "FI", "2007-09-13T21:00:00Z", "2007-09-14"), ("Germany", "DE", "1996-08-27T22:00:00Z", "1996-08-28"), ("Japan", "JP", "1937-08-26T15:00:00Z", "1937-08-27"),
    ("United States", "US", "1965-10-20T05:00:00Z", "1965-10-20"), ("United Kingdom", "GB", "1999-12-31T00:00:00Z", "1999-12-31"),
    ("United States", "US", "1965-10-20T23:00:00Z", "1965-10-20"),
])
def test_the_day_of_incorporation_is_the_day_in_the_country(country, code, created, day):
    assert ask("company-register", None, company("Zorblax", code, created), company="Zorblax", jurisdiction=country)["incorporated"] == day


def test_when_a_company_was_dissolved():
    question = "When was Zorblax Oy in Finland dissolved?"
    assert ask("company-register", question, company(ended="2021-05-30T21:00:00Z", reason="DISSOLVED"))["answer"].startswith("Zorblax Oy was dissolved on 2021-05-31.")
    assert ask("company-register", question, company())["answer"].startswith("Zorblax Oy has no end date: the record has it as active.")


def test_a_short_title_is_searched_with_the_words_around_it():
    client = indexes(work("10.1000/other", "Tin cells", "Cell", 2021), work("10.1000/nature", "Tin cells", "Nature", 2015))
    body = ask("paper-search", 'What is the DOI of the 2015 Nature review "Tin cells" by Tamsin and Orme?', client)
    assert body["answer"].startswith('The DOI of "Tin cells" (Tamsin, Nature, 2015) is 10.1000/nature.')
    assert all(part in sent(client) for part in ("container-title:Nature", "from-pub-date:2015", "query.author=Tamsin"))


def test_a_reprint_does_not_stand_for_the_first_paper():
    rows = [makalah.Paper("Tin", "10.1/a", "2025", "Reader", "Bee", kind="book chapter"), makalah.Paper("Tin", "10.48550/arxiv.1", "2017", "arXiv", "Ash", kind="preprint")]
    assert makalah.merged({"crossref": rows}, 60)[0].doi == "10.48550/arxiv.1"


def test_an_index_that_is_too_slow_does_not_hold_up_the_answer(monkeypatch):
    class Slow(Written):
        async def _http(self, method, url, headers, body):
            if "crossref" in url:
                await asyncio.sleep(5)
            return await super()._http(method, url, headers, body)

    monkeypatch.setitem(live()["paper-search"].entry["options"], "index_wait_s", 0.2)
    row = {"title": "Tin cells", "doi": "10.1000/1", "pubYear": "2020", "source": "MED", "id": "1"}
    body = ask("paper-search", "Find papers on tin cells", Slow(indexes(epmc=[row]).replies))
    assert body["dois"] == ["10.1000/1"] and "did not answer: Crossref" in body["answer"]


# --- paper-search: what a third check found --------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(("question", "start"), [
    (f'Was the paper "{TITLE}" published in Science?', f'No, "{TITLE}" was published in Nature, 2020, not in Science. '),
    (f'Was the paper "{TITLE}" published in the journal Nature?', f'Yes, "{TITLE}" was published in Nature, 2020. '),
    (f'Did "{TITLE}" appear in 2018?', f'Yes, "{TITLE}" was published in The Lancet, 2018. '),
    (f'Did "{TITLE}" appear in 2016?', f'No, "{TITLE}" was published in '),
])
def test_the_journal_that_is_asked_about_is_compared(question, start):
    body = ask("paper-search", question, two_records())
    assert body["answer"].startswith(start) and "Yes. " not in body["answer"]


def test_a_title_is_searched_among_papers_and_a_short_one_with_its_journal():
    client = two_records()
    ask("paper-search", f'What is the DOI of the paper "{TITLE}"?', client)
    assert "type:journal-article" in sent(client) and "rows=100" in sent(client)
    client = two_records()   # a long title is found by itself; the name of a journal it is not in would only push it back
    ask("paper-search", f'Was the paper "{TITLE}" published in Science?', client)
    assert "query.container-title" not in sent(client)
    client = indexes(work("10.1000/1", "Tin cells", "Nature"))
    assert ask("paper-search", 'Was the paper "Tin cells" published in Nature?', client)["answer"].startswith('Yes, "Tin cells" was published in Nature')
    assert "query.container-title=Nature" in sent(client)


def test_no_is_not_said_of_a_short_title_while_an_index_is_not_read():
    record = {"title": "Tin cells.", "doi": "10.1000/2", "pubYear": "2019", "journalInfo": {"journal": {"title": "The Lancet"}}, "authorString": "Orme A"}
    client = Written({"arxiv": "<feed/>", "europepmc": {"hitCount": 1, "resultList": {"result": [record]}}})
    body = ask("paper-search", 'Was the paper "Tin cells" published in Nature?', client)
    assert body["answer"].startswith("It cannot be told whether Nature has a paper of this title.") and body["confidence"] <= 0.5


def test_a_long_topic_may_lack_a_general_word_which_is_named():
    near = work("10.1000/near", "Decline of tin mussels in the Orla estuary", abstract="Tin mussels of the Orla estuary fell in number.")
    body = ask("paper-search", "Find papers on the loss of tin mussels in the Orla estuary after dredging", indexes(near))
    assert body["verdict"] == "nearest_only" and body["brief"].startswith("Nearest: Decline of tin mussels") and body["dois"] == ["10.1000/near"]
    assert body["answer"].startswith(NONE) and "; the nearest are: 1. Decline of tin mussels" in body["answer"]
    body = ask("paper-search", "Find papers on the loss of tin mussels in the Orla estuary", indexes(near))
    assert body["verdict"] == "found" and body["dois"] == ["10.1000/near"] and "do not hold: loss]" in body["answer"]


def test_a_word_that_names_the_subject_is_never_left_out():
    other = work("10.1000/other", "Copper mussels in the Orla estuary", abstract="Copper mussels of the Orla estuary.")
    body = ask("paper-search", "Find papers on tin mussels in the Orla estuary", indexes(other))
    assert body["verdict"] == "nearest_only" and "do not hold: tin]" in body["answer"]


def test_few_matches_are_asked_once_more_in_both_forms_of_each_word():
    client = indexes()
    ask("paper-search", "Find papers on bumblebee colonies and the effect of tin pesticides", client)
    assert '(bumblebee OR bumblebees OR "bumble bee" OR "bumble bees")' in sent(client)
    assert "(colonies OR colony)" in sent(client) and "(pesticides OR pesticide)" in sent(client)
    client = indexes(hits=40)
    ask("paper-search", "Find papers on bumblebee colonies and the effect of tin pesticides", client)
    assert "colony" not in sent(client)


@pytest.mark.parametrize(("question", "params", "first", "last"), [
    ("Which papers from 2016 to 2018 looked at tin mussels in the Orla estuary?", {"query": "tin mussels Orla estuary 2016-2018"}, 2016, 2018),
    ("Papers please", {"query": "tin mussels Orla estuary (2015 to 2017)"}, 2015, 2017)])
def test_a_range_of_years_at_the_end_of_the_query_is_no_topic(question, params, first, last):
    client = indexes(work("10.1000/tin", "Tin mussels in the Orla estuary", year=first + 1))
    body = ask("paper-search", question, client, **params)
    assert body["verdict"] == "found" and body["query"] == "tin mussels Orla estuary" and f"from-pub-date:{first},until-pub-date:{last}" in sent(client)


def test_a_paper_asked_by_its_number_is_told_with_every_author():
    paper = work("10.1000/xyz", "Tin cells at sea", "Nature") | {"author": [{"family": "Tamsin", "given": "Orla"}, {"family": "Quill", "given": "Ida"}]}
    body = ask("paper-search", "What is the title of the paper with DOI 10.1000/xyz, and who wrote it?", Written({"crossref": {"message": paper}, "arxiv": "<feed/>"}))
    assert body["answer"].startswith('The paper with DOI 10.1000/xyz is "Tin cells at sea" (Nature, 2020), written by Orla Tamsin and Ida Quill.')


def test_two_facts_of_one_title_are_both_told():
    body = ask("paper-search", f'Who wrote "{TITLE}" and in which year was it published?', indexes(work("10.1000/nature", TITLE, "Nature")))
    assert body["answer"].startswith(f'"{TITLE}" was written by Orla Tamsin. "{TITLE}" was published in 2020, in Nature.')


def test_the_kind_of_study_that_is_asked_for_comes_first():
    papers = [work("10.1000/note", "Tin tablets for hay fever: comment on a randomised trial"), work("10.1000/plain", "Tin tablets for hay fever at school"),
              work("10.1000/trial", "Tin tablets for hay fever", abstract="Toddlers were randomly assigned to tin tablets or placebo for hay fever.")]
    body = ask("paper-search", "Is there a randomised controlled trial of tin tablets for hay fever, and what is the paper called?", indexes(*papers))
    assert body["dois"] == ["10.1000/trial", "10.1000/plain", "10.1000/note"] and body["answer"].startswith('1 paper on "tin tablets for hay fever"')
    body = ask("paper-search", "Find papers on tin tablets for hay fever", indexes(*papers))
    assert body["dois"][0] == "10.1000/note"


def test_a_plural_in_ies_is_the_word_in_y():
    assert carian.lacking("Tin in paddy soil and a colony of moths", ["paddies", "colonies"]) == [] and carian.lacking("Tin in a pad", ["paddies"]) == ["paddies"]


# --- paper-search: what a fifth check found ---------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(("question", "topic"), [
    ("I am looking for research on tin mussels in the Orla estuary. Which papers should I read?", "tin mussels in the Orla estuary"),
    ("Can you recommend a few papers about tin mussels in the Orla estuary? I need them for a review.", "tin mussels in the Orla estuary"),
    ("Find papers on tin mussels. Thank you", "tin mussels"),
    ("When was the study that described tin mussels in the Orla estuary published?", "tin mussels in the Orla estuary"),
])
def test_what_only_asks_for_papers_is_no_topic(question, topic):
    client = indexes(work("10.1000/tin", "Tin mussels in the Orla estuary"))
    body = ask("paper-search", question, client)
    assert body["query"].removeprefix("on ") == topic and body["verdict"] == "found"


def described_papers():
    first, second = work("10.1000/first", "First evidence of tin in moths", "Nature", 2019), work("10.1000/later", "Tin inside the wings of moths", year=2021)
    return first, second | {"abstract": "More evidence of tin in moths, after the first report."}


@pytest.mark.parametrize(("question", "start"), [
    ("What is the DOI of the study by Tamsin and colleagues that reported the first evidence of tin in moths?",
     'The DOI of "First evidence of tin in moths" (Tamsin, Nature, 2019) is'),
    ("When was the paper by Tamsin et al. on the first evidence of tin in moths published?", '"First evidence of tin in moths" was published in 2019, in Nature.'),
    ("Which journal published the 2019 study on the first evidence of tin in moths?", '"First evidence of tin in moths" was published in Nature in 2019.')])
def test_a_paper_described_by_what_it_reported_is_told_first(question, start):
    client = indexes(*reversed(described_papers()))
    body = ask("paper-search", question, client)
    assert body["answer"].startswith(start) and body["dois"][0] == "10.1000/first"
    assert ("query.author=Tamsin" in sent(client)) == ("Tamsin" in question) and body["query"].removeprefix("on ") == "the first evidence of tin in moths"
    assert ("from-pub-date:2019" in sent(client)) == ("2019" in question)


def test_an_author_with_et_al_before_the_word_study_limits_the_search():
    client = indexes(described_papers()[0])
    body = ask("paper-search", "When did the Tamsin et al. study of tin in moths come out?", client)
    assert "query.author=Tamsin" in sent(client) and "Tamsin" not in body["query"]


def test_two_papers_that_fit_as_well_are_listed_and_none_is_said_to_be_the_one():
    both = indexes(work("10.1000/1", "Tin moths at sea"), work("10.1000/2", "Tin moths at home", family="Orme"))
    body = ask("paper-search", "Who wrote the study on tin moths?", both)
    assert body["answer"].startswith('2 papers on "tin moths"')
    body = ask("paper-search", "Who wrote the paper that introduced tin moths?", indexes(work("10.1000/1", "Tin moths at sea")))
    assert body["answer"].startswith("Cannot tell here which paper was the first") and body["confidence"] <= 0.5


def test_a_paper_that_is_no_meta_analysis_is_not_counted_as_one():
    papers = [work("10.1000/pot", "Tin and moths in a greenhouse", abstract="A pot experiment with tin and moths in a greenhouse."),
              work("10.1000/meta", "Tin and moths in the greenhouse: a meta-analysis", abstract="A meta-analysis of tin and moths in the greenhouse.")]
    body = ask("paper-search", "Find meta-analyses on tin and moths in the greenhouse", indexes(*papers))
    assert body["answer"].startswith('1 paper on "tin and moths in the greenhouse"')
    assert body["dois"] == ["10.1000/meta", "10.1000/pot"] and "do not hold: meta-analysis or systematic review]" in body["answer"]


def test_words_that_stand_apart_still_hold_a_long_topic():
    near = work("10.1000/1", "Tin moth wings in warm rain", abstract="Moth wings hold tin; rain is warm.")
    apart = work("10.1000/2", "Warm wings: tin found in a moth after the rain", abstract="Rain and wings.")
    body = ask("paper-search", "Find papers on tin moth wings in warm rain", indexes(apart, near))
    assert body["dois"] == ["10.1000/1", "10.1000/2"] and body["answer"].startswith("2 papers")


def test_the_journal_and_year_before_the_word_paper_limit_the_search():
    client = indexes(work("10.1000/tin", "Mending tin in moth embryos", "Nature", 2017), work("10.1000/news", "Mending tin in moth embryos: the news", "The Lancet", 2017))
    body = ask("paper-search", "Who are the authors of the 2017 Nature paper on mending tin in moth embryos?", client)
    assert body["answer"].startswith('"Mending tin in moth embryos" was written by Orla Tamsin.') and body["dois"] == ["10.1000/tin"]
    assert "container-title:Nature,from-pub-date:2017" in sent(client)


@pytest.mark.parametrize(("question", "params", "topic"), [
    ("Papers by Orla Tamsin on tin moths", {"query": "Tamsin tin moths"}, "tin moths"),
    ("I need literature about tin moths, preferably from 2018 onwards.", {}, "tin moths"),
    ("Is there research showing that tin moths sleep?", {}, "tin moths sleep"),
    ("Is there any academic evidence on how tin moths sleep?", {}, "tin moths sleep")])
def test_names_and_wishes_are_no_topic(question, params, topic):
    body = ask("paper-search", question, indexes(work("10.1000/1", "Tin moths and their sleep")), **params)
    assert body["verdict"] == "found" and body["query"] == topic


def test_a_title_that_is_the_whole_topic_is_the_paper_described():
    papers = indexes(work("10.1000/long", "Moth borders: exploring a safe space for tin"), work("10.1000/exact", "A safe space for tin"))
    body = ask("paper-search", "What is the DOI of the paper by Tamsin et al. about a safe space for tin?", papers)
    assert body["answer"].startswith('The DOI of "A safe space for tin" (') and "is 10.1000/exact." in body["answer"]
