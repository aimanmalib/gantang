"""Faults of the second blind check in company-enrich and malware-hash: what cannot be told is said first, no count is given for another year, place or company than the one
asked for, and one flagged file is never hidden behind a clean one. Other names and figures than the reviewers'. No network."""
import datetime as dt
import time

import pytest
from test_buta_daftar import Written, entity, points
from test_buta_daftar import ask as ask_wikidata
from test_rizab import MD5, SHA, ask, dns_txt

from servis import company_enrich, malware_hash
from teras import profil

TODAY = dt.date(2026, 12, 28)


# --- company-enrich ---

def staff(*rows):
    """(count, day or year, rank) as statements of Wikidata."""
    return [{"rank": rank, "mainsnak": {"datavalue": {"value": {"amount": f"+{count}"}}},
             "qualifiers": {"P585": [{"datavalue": {"value": {"time": f"+{when if '-' in when else when + '-00-00'}T00:00:00Z", "precision": 11 if "-" in when else 9}}}]}}
            for count, when, rank in rows]


ROWS = {row["id"]: row for row in (
    entity("Q1", "Hollerith", P1128=staff((9000, "2019-09-30", "normal"), (12000, "2024", "preferred"), ("10.500", "2016", "normal")), P159=points("Q8"), P452=points("Q9")),
    entity("Q2", "Tabulon", P1128=staff((15000, "2024", "normal")), P159=points("Q8")),
    entity("Q3", "Quarnlift", P159=points("Q8"), P452=points("Q9")),
    entity("Q4", "Østvind", P1128=staff((700, "2023", "normal"))),
    entity("Q5", "ZBB", P1128=staff((300, "2019", "normal")), P159=points("Q8")),
    entity("Q6", "ZBB Group", P1128=staff((110000, "2024", "normal")), P159=points("Q8")),
    entity("Q7", "Marl and Spence", P1128=staff((800, "2024", "normal"))),
    entity("Q10", "Vossen Records", P159=points("Q8")), entity("Q11", "Royal Vossen", P1128=staff((67000, "2024", "normal")), P159=points("Q8"), P452=points("Q9")),
    entity("Q8", "Millbrook"), entity("Q9", "sensors"))}
FOUND = {"Hollerith": "Q1", "Tabulon": "Q2", "Quarnlift": "Q3", "%C3%98stvind": "Q4", "ZBB": "Q6 Q5", "Marl+and+Spence": "Q7", "Vossen": "Q10 Q11", "Hollerith+Works": "Q1"}


def wikidata(down=()):
    held = {f"search={name}&": {"search": [{"id": qid, "match": {"type": "alias" if "+Works" in name else "label", "text": name.replace("+", " ")}} for qid in qids.split()]}
            for name, qids in FOUND.items()}
    return Written(held | {"wbsearchentities": 503 if down else {"search": []}, "wbgetentities": {"entities": ROWS}})


@pytest.mark.parametrize(("question", "start", "confidence"), [
    ("How many people does the Finnish hoist maker Quarnlift employ?", "Cannot tell how many employees Quarnlift has: Wikidata holds no employee count for it.", 0.5),
    ("Does Quarnlift have more than 500 employees?", "Cannot tell how many employees Quarnlift has", 0.5),
    ("What industry is Tabulon in?", "Cannot tell the industry: Wikidata lists none for Tabulon.", 0.5),
    ("What was Hollerith's headcount as of 30 September 2019?", "Hollerith: 9,000 employees on 30 September 2019", 0.85),
    ("We need the figure for 2019. How many employees did Hollerith have?", "Hollerith: 9,000 employees on 30 September 2019", 0.85),
    ("How many employees did Hollerith have two years ago?", "Hollerith: 12,000 employees in 2024", 0.85),
    ("How many employees did Hollerith have in 2016?", "Cannot tell for 2016: Wikidata holds no usable count of that year for Hollerith (it has 2019, 2024).", 0.5),
    ("Did Hollerith employ more people in 2024 than in 2019?",
     "Hollerith: 12,000 employees in 2024; 9,000 employees on 30 September 2019 (3,000 more at the later date)", 0.85),
    ("How has the workforce of Hollerith changed since 2019?", "Hollerith: 9,000 employees on 30 September 2019; 12,000 employees in 2024 (3,000 more", 0.85),
    ("How many people does Hollerith employ in Berlin?", "Cannot tell for Berlin alone: Wikidata counts the whole company. Hollerith: 12,000", 0.5),
    ("What is the average salary at Hollerith?", "Cannot be told here: this service gives employees, industry, headquarters and website only, not salary.", 0.5),
    ("What is Hollerith's share price today?", "Cannot be told here", 0.5),
    ("Does Hollerith sell printers?", "Cannot be told here", 0.5),
    ("How many employees does Hollerith have and who is its CEO?", "Hollerith: 12,000 employees in 2024", 0.5),
    ("How large is the workforce of Østvind, the Danish energy company?", "Østvind: 700 employees in 2023", 0.85),
    ("Which has more staff, Hollerith or Tabulon?", "Tabulon has the most employees of the 2: Hollerith: 12,000 employees in 2024; Tabulon: 15,000", 0.85),
    ("Does Hollerith have more employees than Østvind?", "Hollerith has the most employees of the 2 by the counts held, which are of different years", 0.5),
    ("Compare the headcount of Hollerith and Tabulon.", "Tabulon has the most employees of the 2", 0.85),
    ("How many employees do Hollerith and Tabulon have?", "Tabulon has the most employees of the 2", 0.85),
    ("Which is larger by staff, Hollerith or Quarnlift?", "Cannot tell how many employees Quarnlift has", 0.5),
    ("Which is larger by staff, Hollerith or Nowhereco?", "Not found: no organisation named Nowhereco", 0.5),
    ("How many people work at Marl and Spence?", "Marl and Spence: 800 employees in 2024", 0.85),
    ("How many employees does ZBB have?", "Two organisations fit the name ZBB. ZBB: 300 employees in 2019", 0.5),
    ("How many employees does Vossen have?", "Two organisations fit the name Vossen. Cannot tell how many employees Vossen Records has", 0.5),
    ("How many people does Quarnlift employ in Berlin?", "Cannot tell how many employees Quarnlift has", 0.5),
    ("What is the phone number of Hollerith's head office?", "Cannot be told here", 0.5),
    ("Is Hollerith Works bigger than 5,000 people?", "Hollerith: 12,000 employees in 2024", 0.85),
    ("How many employees does Hollerith have?", "Hollerith: 12,000 employees in 2024; industry sensors; headquarters Millbrook, by Wikidata (Q1).", 0.85),   # unchanged
    ("Does Hollerith have more than 10,000 employees?", "Yes. Hollerith: 12,000 employees in 2024", 0.85),   # unchanged
])
def test_what_is_asked_about_a_company_stands_first(question, start, confidence):
    body = ask_wikidata("company-enrich", question, wikidata())
    assert body["answer"].startswith(start) and body["confidence"] == confidence


def test_a_count_that_is_not_held_leaves_the_field_empty():
    body = ask_wikidata("company-enrich", "How many people work at Quarnlift?", wikidata())
    assert body["employee_count"] is None and body["industry"] == "sensors" and {row["source"] for row in body["evidence"]} == {"Wikidata (Wikimedia Foundation)"}
    two = ask_wikidata("company-enrich", "Which has more staff, Hollerith or Tabulon?", wikidata())
    assert two["employee_count"] == 15000 and [row["employee_count"] for row in two["companies"]] == [12000, 15000]


def test_a_question_outside_the_scope_is_answered_when_wikidata_is_down():
    outside = ask_wikidata("company-enrich", "What is the average salary at Nowhereco?", wikidata(down=True))
    assert outside["answer"].startswith("Cannot be told here") and outside["verdict"] == "not_covered"
    assert ask_wikidata("company-enrich", "How many people work at Nowhereco?", wikidata(down=True))["verdict"] == "source_unavailable"


@pytest.mark.parametrize(("question", "years"), [
    ("How many employees does Hollerith, founded in 1911, have?", []), ("We met in 2019. How many employees does Hollerith have?", []),
    ("Does Hollerith have more than 2000 employees?", []), ("How many employees did Hollerith have last year?", ["2025"]), ("Where was Hollerith based in 2019?", [])])
def test_a_year_told_in_passing_is_not_asked_for(question, years):
    assert profil.years(question, TODAY)[0] == years


def test_a_domain_with_two_endings_is_looked_up_by_its_name():
    client = wikidata()
    ask_wikidata("company-enrich", "Which company uses hollerith.co.uk?", client)
    assert "search=hollerith&" in client.asked[0]


# --- malware-hash ---

OTHER = "ab" * 32
RELEASED = "cd" * 20
FILES = {MD5: {"KnownMalicious": "malshare.com", "MD5": MD5}, SHA: {"KnownMalicious": "malshare.com", "MD5": MD5},
         RELEASED: {"hashlookup:trust": 80, "FileName": "./lib/tool.jar"}}


def held(rate="1700000000 90"):
    return {"hashlookup": lambda params, path, payload: FILES.get(path.rsplit("/", 1)[-1].lower(), {"message": "Non existing"}),
            "doh-cloudflare": lambda params, path, payload: dns_txt(rate if params["name"].startswith(MD5) else None)}


@pytest.mark.parametrize(("question", "start", "malicious", "confidence"), [
    (f"Is either {RELEASED} or {SHA} malware?", "Yes, 1 of the 2 hashes is flagged as malicious: SHA-1 cdcd", True, 0.85),
    (f"Are {RELEASED} and {OTHER} both clean?", "It cannot be told for 1 of the 2 hashes whether it belongs to malware", False, 0.5),
    (f"Are {MD5} and {SHA} malware?", "Yes, both hashes are flagged", True, 0.85),
    (f"Were {MD5} and {RELEASED} flagged on 3 May 2016?", "It cannot be told whether the files with these hashes were flagged on 3 May 2016", None, 0.5),
    (f"Does Microsoft Defender detect {MD5}?", "It cannot be told what Microsoft Defender holds on the file", True, 0.5),
    (f"Which hacker group is behind {MD5}?", "It cannot be told who is behind the file", True, 0.5),
    (f"Is {MD5} ransomware?", "It is flagged as malware, but whether the file with MD5", True, 0.5),
    (f"What does {MD5} do?", "It cannot be told what the file with MD5", True, 0.5),
    (f"When did the registry last see {MD5}?", "The Malware Hash Registry last saw the file with MD5", True, 0.97),
    (f"When was {MD5} first seen?", "It cannot be told when the file with MD5", True, 0.5),
    (f"Is the installer with SHA-256 {OTHER} genuine?", "It cannot be told whether the file with SHA-256 " + OTHER + " is the genuine one", False, 0.5),
    (f"Is {OTHER} malware?", "It cannot be told whether the file with SHA-256 " + OTHER + " is malware: neither registry read holds it. Unknown does not mean safe. To",
     False, 0.5),
    (f"Our scanner spoke up when we copied {RELEASED}. Is it malware?", "No, the file with SHA-1", False, 0.85),   # unchanged
    (f"Is {MD5} malicious?", "Yes, the file with MD5", True, 0.97)])   # unchanged
def test_what_is_asked_about_a_file_stands_first(question, start, malicious, confidence):
    body = ask("malware-hash", question, held())
    assert body["answer"].startswith(start) and (body["malicious"], body["confidence"]) == (malicious, confidence)


def test_more_hashes_than_are_looked_up_are_named():
    many = [f"{number:064x}" for number in range(1, 7)]
    body = ask("malware-hash", f"Is any of these malware: {', '.join(many)}?", held())
    assert body["confidence"] == 0.5 and all(value in body["answer"] for value in many) and len(body["files"]) == 4
    assert body["answer"].startswith("It cannot be told for 6 of the 6 hashes")


def test_two_hashes_when_every_registry_is_down():
    assert ask("malware-hash", f"Are {MD5} and {SHA} malware?", {})["verdict"] == "source_unavailable"


# --- both ---

def test_the_registered_method_still_holds():
    assert "a field Wikidata does not hold is left empty" in company_enrich.METHOD and "malicious = one of the two flags it" in malware_hash.METHOD


@pytest.mark.parametrize("piece", ["Acme or ", "A, ", "in 2019 than ", "what does ", "how many ", "who when ", "Is Acme and Beta "])
def test_a_long_question_is_read_in_time(piece):
    question = (piece * 8000)[:8000]
    started = time.monotonic()
    ask_wikidata("company-enrich", question, wikidata())
    ask("malware-hash", f"{question[:7900]} {MD5}?", held())
    assert time.monotonic() - started < 2
