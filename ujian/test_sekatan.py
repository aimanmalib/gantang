"""sanctions-screen: reading a name, comparing names, and the summary made from the published files. The people and companies here are invented."""
import asyncio
import datetime as dt
import json
import sqlite3
from contextlib import closing

import pytest

from app import run
from servis import sanctions_screen
from skrip import sekatan_sqlite
from teras import katalog, sekatan
from teras.klien import Client
from teras.tetapan import services

RULE = next(s for s in services() if s["name"] == "sanctions-screen")["options"]
DROP = set(RULE["not_names"])
SDN = '''7001,"ZORBLAX, Quentin Obadiah","individual","TEST",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,"DOB 04 May 1961; POB Nowhere."
7002,"JOINT STOCK COMPANY VANTABOR TRADING",-0- ,"TEST",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,"a.k.a. 'VANTABOR'."
7003,"KIM, Se Un","individual","TEST",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,"DOB circa 1970."
'''
ALIASES = '7001,1,"aka","ZORBLACKS, Quentin","-0-"\n'
OTHER = '8001,"MERIDIAN QUILL BANK",-0- ,"TEST2",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- \n'
EU = ("fileGenerationDate;Entity_LogicalId;Entity_EU_ReferenceNumber;Entity_SubjectType_ClassificationCode;Entity_Regulation_Programme;Entity_DesignationDate;"
      "NameAlias_WholeName;NameAlias_Remark;BirthDate_BirthDate;BirthDate_Year\n"
      "24/12/2026;1;EU.1.1;person;TEST;;Квентин Зорблакс;;;\n24/12/2026;1;EU.1.1;person;TEST;;Quentin Zorblax;;;\n24/12/2026;1;EU.1.1;person;TEST;;;;1961-05-04;\n"
      "24/12/2026;2;EU.2.2;person;TEST;;Dread Falcon;Low quality alias;;\n")
UK_HEAD = ["Unique ID", "UN Reference Number", "Name 1", "Name 2", "Name 3", "Name 4", "Name 5", "Name 6", "Name type", "Alias strength", "Name non-latin script",
           "Regime Name", "Designation Type", "Designation source", "Date Designated", "D.O.B"]
UK = ("Report Date: 23-Dec-2026\n" + ",".join(UK_HEAD) + "\nTST0001,XXi.001,Orvane,,,,,Pellucid,Primary Name,,,Test regime,Individual,UN,01/02/2020,dd/mm/1955\n")


@pytest.fixture
def files(tmp_path, monkeypatch):
    """A folder of small list files, with the size limits lowered to one entry."""
    for name, text in ({"sdn.csv": SDN, "sdn-alias.csv": ALIASES, "consolidated.csv": OTHER, "eu.csv": EU, "uk.csv": UK}
                       | dict.fromkeys(("consolidated-alias.csv", "sdn-comments.csv", "consolidated-comments.csv"), "")).items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    dated(tmp_path, dt.datetime.now(dt.UTC))
    lists = {key: entry | {"entries_min": 1, "wallets_min": 0, "ships_min": 0} for key, entry in sekatan_sqlite.SETTINGS["lists"].items()}
    monkeypatch.setitem(sekatan_sqlite.SETTINGS, "lists", lists)
    return tmp_path


def dated(folder, moment):
    seen = {name: {"read_at": f"{moment:%Y-%m-%dT%H:%M:%SZ}", "modified": f"{moment:%Y-%m-%d}"} for name in sekatan_sqlite.SETTINGS["files"]}
    (folder / "read.json").write_text(json.dumps(seen), encoding="utf-8")


@pytest.fixture
def screen(files, monkeypatch):
    target = files / "sanctions.sqlite"
    monkeypatch.setenv(sekatan.DB_ENV, str(target))

    def asked(question, rebuild=True):
        if rebuild:
            sekatan_sqlite.build(files, target)
        return asyncio.run(run(katalog.live()["sanctions-screen"], {"question": question} if isinstance(question, str) else question, Client()))
    return asked


# --- the summary --------------------------------------------------------------------------------------------------------------------------

def test_every_list_name_alias_and_birth_is_kept(files):
    counts = sekatan_sqlite.build(files, files / "out.sqlite")
    assert (counts["ofac-sdn"], counts["ofac-other"], counts["eu"], counts["uk"]) == (3, 1, 2, 1)
    with closing(sqlite3.connect(files / "out.sqlite")) as db:
        entries = {row[0]: row[1:] for row in db.execute("SELECT id, name, births, reference FROM entries")}
        names = {row[0] for row in db.execute("SELECT name FROM names")}
    assert entries["sdn:7001"][:2] == ("ZORBLAX, Quentin Obadiah", "04 May 1961")
    assert entries["eu:1"][:2] == ("Quentin Zorblax", "1961-05-04")   # the name in Latin letters stands for the entry
    assert entries["uk:TST0001"] == ("Orvane Pellucid", "dd/mm/1955", "TST0001, UN XXi.001")
    assert {"ZORBLACKS, Quentin", "VANTABOR", "Квентин Зорблакс"} <= names


def test_a_truncated_file_keeps_the_old_summary(files, monkeypatch):
    target = files / "out.sqlite"
    sekatan_sqlite.build(files, target)
    before = target.read_bytes()
    monkeypatch.setitem(sekatan_sqlite.SETTINGS["lists"], "uk", sekatan_sqlite.SETTINGS["lists"]["uk"] | {"entries_min": 2})
    with pytest.raises(SystemExit, match="uk: only 1"):
        sekatan_sqlite.build(files, target)
    assert target.read_bytes() == before


CUT = 1000   # letters after which OFAC goes on in the comments file


def long_remark(files, monkeypatch, first, rest, cut=CUT):
    """The SDN file with one entry whose remark is `first`, filled up in front to the length where OFAC cuts, and the comments file with `rest`."""
    monkeypatch.setitem(sekatan_sqlite.SETTINGS, "remark_cut", CUT)
    remark = "Known for; " * 200
    with (files / "sdn.csv").open("a", encoding="utf-8") as out:
        out.write(f'7009,"QUARTZ, Imre","individual","TEST",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,"{remark[:cut - len(first)]}{first}"\n')
    (files / "sdn-comments.csv").write_text(f'7009,"{rest}"\n' if rest else "", encoding="utf-8")


def held(path, query):
    with closing(sqlite3.connect(path)) as db:
        return [row[0] for row in db.execute(query)]


def test_a_remark_that_ofac_continues_in_a_second_file_is_read_whole(files, monkeypatch, screen):
    whole, later = "0x" + "c4D5" * 10, "0x" + "e6F7" * 10
    long_remark(files, monkeypatch, f"Digital Currency Address - ETH {whole[:17]}",
                f"{whole[17:]}; Digital Currency Address - ETH {later}; DOB 05 Jun 1971; a.k.a. 'QUARTZITE'.")
    assert screen(f"Is {whole} sanctioned?")["matched"] is True and screen(f"Is {later} sanctioned?", rebuild=False)["matched"] is True
    target = files / "sanctions.sqlite"
    assert sorted(held(target, "SELECT address FROM wallets")) == [whole.lower(), later.lower()]
    assert "QUARTZITE" in held(target, "SELECT name FROM names") and held(target, "SELECT births FROM entries WHERE id = 'sdn:7009'") == ["05 Jun 1971"]


@pytest.mark.parametrize(("rest", "cut"), [("", CUT), ("the rest", CUT - 1)])
def test_a_cut_remark_and_its_rest_must_come_together(files, monkeypatch, rest, cut):
    target = files / "out.sqlite"
    sekatan_sqlite.build(files, target)
    before = target.read_bytes()
    long_remark(files, monkeypatch, "Digital Currency Address - ETH 0x12", rest, cut)
    with pytest.raises(SystemExit, match="do not belong together"):
        sekatan_sqlite.build(files, target)
    assert target.read_bytes() == before


def test_too_few_wallet_addresses_keep_the_old_summary(files, monkeypatch):
    target = files / "out.sqlite"
    long_remark(files, monkeypatch, "Digital Currency Address - ETH 0x", f"{'ab12' * 10}.")
    assert sekatan_sqlite.build(files, target)["wallets"] == {"ofac-sdn": 1, "ofac-other": 0, "eu": 0, "uk": 0}
    before = target.read_bytes()
    monkeypatch.setitem(sekatan_sqlite.SETTINGS["lists"], "ofac-sdn", sekatan_sqlite.SETTINGS["lists"]["ofac-sdn"] | {"wallets_min": 2})
    with pytest.raises(SystemExit, match="ofac-sdn: only 1 wallet addresses"):
        sekatan_sqlite.build(files, target)
    assert target.read_bytes() == before


def test_the_real_settings_ask_for_wallets_and_for_the_continued_remarks():
    rule = sekatan.settings()
    assert rule["lists"]["ofac-sdn"]["wallets_min"] > 600 and {"sdn-comments.csv", "consolidated-comments.csv"} <= set(rule["files"]) and rule["remark_cut"] == CUT


def test_real_limits_are_near_the_size_of_the_lists():
    assert {key: entry["entries_min"] > 400 for key, entry in sekatan.settings()["lists"].items()} == dict.fromkeys(("ofac-sdn", "ofac-other", "eu", "uk"), True)


# --- comparing ----------------------------------------------------------------------------------------------------------------------------

def test_words_of_a_name():
    assert sekatan.words("Müller-Łódź & Co. GmbH", company=True)[:2] == ["muller", "łodz"]
    assert sekatan.words("Joint Stock Company VANTABOR", company=True) == ["vantabor"] == sekatan.words("Vantabor PJSC", company=True)
    assert sekatan.words("KIM, Se Un") == ["kim", "se", "un"] and sekatan.words("Un Se") == ["un", "se"]   # "Se" is also a legal form


@pytest.mark.parametrize(("a", "b", "most", "far"), [("zorblax", "zorblax", 2, 0), ("zorblax", "zorbalx", 2, 1), ("zorblax", "zorbla", 2, 1), ("abc", "xyz", 1, 2)])
def test_letters_apart(a, b, most, far):
    assert sekatan.distance(a, b, most) == far == sekatan.distance(b, a, most)


@pytest.mark.parametrize(("asked", "listed", "least", "most"), [
    ("quentin zorblax", "zorblax quentin", 1, 1),              # order does not matter
    ("quentin zorblax", "zorblax quentin obadiah", 0.92, 0.94),
    ("quentin zorblac", "quentin zorblax", 0.9, 0.99),
    ("kim un", "kim se un", 0.92, 0.94),
    ("john smith", "jane smith", 0, 0),                        # one shared word
    ("john smith", "john smyth", 0, 0),                        # a letter in a short word makes another name
])
def test_scores(asked, listed, least, most):
    assert least <= sekatan.score(asked.split(), listed.split(), RULE["unmatched_cost"], set(RULE["particles"])) <= most


# --- reading the question -----------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("text", "names"), [
    ("Is Quentin Zorblax on the OFAC list?", ["Quentin Zorblax"]),
    ("Is quentin zorblax sanctioned?", ["quentin zorblax"]),
    ("Is my supplier Acme Widgets Ltd sanctioned?", ["Acme Widgets Ltd"]),   # regression: "my supplier Acme Widgets Ltd" was screened
    ('Screen "Banco de la Luna" against EU sanctions', ["Banco de la Luna"]),
    ("Sanctions check: Quentin Zorblax", ["Quentin Zorblax"]),
    ("Is Quentin Zorblax, born 4 May 1961, on any sanctions list?", ["Quentin Zorblax"]),
    ("Is Acme Trading (Panama) sanctioned?", ["Acme Trading"]),
    # Regression: a name ran on into the next sentence ("Zorblax. Are they"), which matched nothing.
    ("We are about to pay Zorblax. Are they sanctioned?", ["Zorblax"]),
    ("Can we ship to Acme Widgets Ltd. Is the company sanctioned?", ["Acme Widgets Ltd"]),
    ("Payment due Friday to Vantabor. Is it okay to pay them?", ["Vantabor"]),
    ("I got an invoice from Acme Widgets Co., Ltd. Are they on a sanctions list?", ["Acme Widgets Co. Ltd"]),
    ("Is St. Petersburg Oil Terminal sanctioned?", ["St. Petersburg Oil Terminal"]),
    ("Is Quentin Zorblax sanctioned? What about Vantabor?", ["Quentin Zorblax", "Vantabor"]),
])
def test_the_name_in_a_question(text, names):
    assert sanctions_screen.names_in(text, DROP, set(RULE["no_one"])) == names


# --- answers ------------------------------------------------------------------------------------------------------------------------------

def test_match_on_two_lists_and_no_match(screen):
    body = screen("Is Quentin Zorblax on a sanctions list?")
    assert body["matched"] is True and body["match_score"] == 1 and {"OFAC SDN List", "EU financial sanctions"} <= set(body["lists"])
    # D55: the answer states the finding only; the date of birth stands in the limits and the fields.
    assert body["answer"] == "Yes. Quentin Zorblax is sanctioned: the name matches entries on the sanctions lists."
    assert any("1961" in note for note in body["limits"]) and body["confidence_rule"] == "agreed"
    body = screen("Is Hortensia Quibble on a sanctions list?", rebuild=False)
    assert body["matched"] is False and body["answer"].startswith("No.") and len(body["evidence"]) == 4


@pytest.mark.parametrize(("born", "matched"), [("4 May 1961", True), ("1962", True), ("1975", False)])
def test_year_of_birth_decides_between_namesakes(screen, born, matched):
    body = screen(f"Is Quentin Obadiah Zorblax, born {born}, sanctioned?")
    assert body["matched"] is matched
    assert matched or ("another date of birth" in body["answer"] and any("The same name is listed" in note for note in body["limits"]) and body["confidence"] < 0.85)


def test_two_names_joined_by_and_are_both_screened(screen):
    """Regression: "Are X and Y sanctioned?" was screened as one long name, which matched nothing."""
    for text in ("Are Vantabor and Meridian Quill Bank sanctioned?", "Are Hortensia Quibble and Vantabor sanctioned?"):
        body = screen(text)
        assert body["matched"] is True and "Vantabor is sanctioned" in body["answer"] and ";" in body["name"]
    assert "No. Hortensia Quibble does not match" in body["answer"]


@pytest.mark.parametrize(("text", "names"), [
    ("Rosneft and Lukoil", ["Rosneft", "Lukoil"]), ("Acme Ltd, Birch Bank and Cedar", ["Acme Ltd", "Birch Bank", "Cedar"]), ("Zorblax, Quentin", []), ("Quentin Zorblax", []),
    ("Acme Trading Ltd, Birch Bank", ["Acme Trading Ltd", "Birch Bank"]),
])
def test_one_name_or_several(text, names):
    assert sanctions_screen.several(text, RULE, True) == names


def test_a_company_name_with_and_is_not_taken_apart(screen):
    """Regression: "Is Smith and Wesson sanctioned?" matched a listed company called "Smith"."""
    body = screen("Is Vantabor and Wesson sanctioned?")
    assert body["matched"] is False and body["name"] == "Vantabor and Wesson"


def test_names_past_the_limit_are_named_not_dropped(screen):
    body = screen("Are Alpha Onerous, Beta Twofold, Gamma Threefold and Vantabor sanctioned?")
    assert "Not screened: Vantabor" in body["answer"] and body["confidence_rule"] == "partial"


def test_a_low_quality_alias_alone_lowers_the_confidence(screen):
    body = screen("Is Dread Falcon sanctioned?")
    assert body["matched"] is True and body["confidence_rule"] == "partial"
    assert "low-quality alias" not in body["answer"] and any("low-quality alias" in note for note in body["limits"])


def test_an_old_copy_says_so(screen, files):
    dated(files, dt.datetime.now(dt.UTC) - dt.timedelta(days=RULE["file_max_age_days"] + 2))
    body = screen("Is Hortensia Quibble sanctioned?")
    assert any("days old" in note for note in body["limits"]) and body["confidence_rule"] == "partial"


def test_a_question_without_a_name_and_a_missing_file(screen, monkeypatch):
    assert screen("Is this person sanctioned?")["verdict"] == "insufficient_input"
    monkeypatch.setenv(sekatan.DB_ENV, "/nonexistent/sanctions.sqlite")
    body = screen("Is Quentin Zorblax sanctioned?", rebuild=False)
    assert body["verdict"] == "source_unavailable" and "matched" not in body   # never "no match" when nothing was read
