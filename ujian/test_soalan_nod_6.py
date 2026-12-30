"""Shapes of question the node asks in its epochs, in words of our own: past validator states, ship numbers, retracted papers, networks that are not read. No network."""
import asyncio
import datetime as dt
import json
import re
import time
from decimal import Decimal
from types import SimpleNamespace

import pytest
import yaml

from app import run
from servis import gas_fee, ip_location, paper_search, token_supply
from skrip import sekatan_sqlite
from teras import dompetsaring, evm, katalog, lalu, makalah, makalahrekod, sekatan, validatorlampau
from teras.klien import SourceDown
from teras.tapisan import Asked
from teras.tetapan import ROOT, services
from ujian import pantas
from ukur.rakaman import Replay

LIVE = katalog.live()
NOW = dt.datetime(2026, 12, 30, 12, tzinfo=dt.UTC)


class Told(Replay):
    """A source answers with the body of the first key that stands in its address; everything else is down."""

    def __init__(self, bodies):
        super().__init__()
        self.bodies, self.asked = bodies, []

    def now(self):
        return NOW

    async def _http(self, method, url, headers, body):
        self.asked.append(url)
        held = next((held for key, held in self.bodies.items() if key in url), None)
        if held is None:
            raise SourceDown("not asked")
        return 200, held if isinstance(held, bytes) else json.dumps(held).encode()


def said(service, question, bodies=None, **params):
    return asyncio.run(run(LIVE[service], {"question": question, **params}, Told(bodies or {})))


# --- networks that are not read ---

@pytest.mark.parametrize("text, chains, away", [
    ("USDC on OP Mainnet", [], "OP Mainnet"), ("USDC on Ethereum Sepolia", [], "Ethereum Sepolia"), ("USDC on Base Sepolia", [], "Base Sepolia"),
    ("USDC on Solana mainnet", [], "Solana mainnet"), ("USDC on Ethereum mainnet", ["ethereum"], None), ("USDC on Base", ["base"], None)])
def test_the_chain_inside_another_network_does_not_count(text, chains, away):
    assert evm.chains_in(text) == chains
    assert away is None or evm.other_chain(text) == away


@pytest.mark.parametrize("text, chain", [("gas on Linea mainnet", "linea"), ("gas on BNB mainnet", "bsc"), ("gas on OP Mainnet", "optimism"), ("gas on Base Sepolia", None),
                                         ("gas on Solana mainnet", None), ("gas on Ethereum Sepolia", "sepolia"), ("gas on Ethereum mainnet", "ethereum")])
def test_the_longer_name_of_a_network_decides(text, chain):
    assert lalu.chain_in(text) == chain and lalu.chain_in("", text.split(" on ")[1]) == chain
    assert lalu.chains_in(text) == ([chain] if chain else [])


@pytest.mark.parametrize("network", ["OP Mainnet", "Ethereum Sepolia"])
def test_a_supply_on_a_network_not_read_is_not_that_of_ethereum(network):
    body = said("token-supply", f"What is the total supply of USDC on {network}?")
    assert body["verdict"] == "insufficient_input" and network in body["answer"]


# --- token-supply: burn addresses and balances that move ---

BURNS = [5, 7]


@pytest.mark.parametrize("question, start", [
    ("How much ABC sat at the 0x...dEaD burn address, and is it in totalSupply?",
     "7 ABC sat at the burn address 0x000000000000000000000000000000000000dEaD at block 9. totalSupply() included"),
    ("How many ABC tokens were burned?", "12 ABC sat at the burn addresses (zero and 0x...dEaD) at block 9."),
    ("What was the supply of ABC?", ""), ("Why does my ABC balance grow?", "")])
def test_the_burned_amount_comes_first_when_it_is_asked(question, start):
    told = token_supply.lead_of(question, "ABC", "at block 9", 12, BURNS, True)
    assert told.startswith(start) and bool(told) == bool(start)


def test_why_a_balance_moves_without_a_transfer():
    told = token_supply.lead_of("Why does a holder's stETH balance grow without inbound transfers?", "stETH", "at block 9", 0, [0, 0], False)
    assert told.startswith("stETH is a rebasing token") and "total pooled ether / total shares" in told
    assert token_supply.lead_of("What is the supply of stETH?", "stETH", "at block 9", 0, [0, 0], False) == ""


# --- validator-duty: an epoch of the past ---

def validator(balance, effective, status="active_ongoing", slashed=False, began=100, left=validatorlampau.FAR, free=validatorlampau.FAR):
    return {"index": "77", "balance": str(balance), "status": status, "validator": {
        "pubkey": "0x" + "ab" * 48, "effective_balance": str(effective), "slashed": slashed,
        "activation_epoch": str(began), "exit_epoch": str(left), "withdrawable_epoch": str(free)}}


HEAD = {"head/validators": {"data": [validator(33_100_000_000, 33_000_000_000)]}}
THEN = HEAD | {f"/states/{490000 * 32}/validators/77": {"data": validator(32_400_000_000, 32_000_000_000)}}


def test_the_balance_of_a_past_epoch_is_read_from_its_own_state():
    body = said("validator-duty", "What was the effective balance of validator 77 at epoch 490,000, in gwei, and had it been slashed?", THEN)
    assert body["effective_balance"] == 32_000_000_000 and body["epoch"] == 490000 and body["balance_gwei"] == 32_400_000_000
    assert body["answer"].startswith("The effective balance of validator 77 was 32,000,000,000 gwei (32 ETH) at the start of epoch 490,000 (2026-11-18 ")
    assert "had not been slashed" in body["answer"] and "33" not in body["answer"]


def test_the_balance_of_now_is_never_given_for_a_past_epoch():
    body = said("validator-duty", "What was the effective balance of validator 77 at epoch 490,000, in gwei?", HEAD)
    assert body["effective_balance"] is None and body["answer"].startswith("Cannot tell the balance at the start of epoch 490,000") and body["confidence"] <= 0.5
    assert "was active, and it had not been slashed" in body["answer"] and "Now its effective balance is 33,000,000,000 gwei" in body["answer"]


@pytest.mark.parametrize("question, bodies, start", [
    ("Was validator 77 slashed at epoch 490000?", HEAD, "No: validator 77 had not been slashed by epoch 490,000"),
    ("Was validator 77 slashed at epoch 490000?", THEN, "No: validator 77 had not been slashed at the start of epoch 490,000"),
    ("Was the effective balance of validator 77 above 32.5 ETH at epoch 490000?", THEN, "No: the effective balance of validator 77 was 32 ETH"),
    ("What is the effective balance of validator 77 at epoch 9,999,999?", THEN, "Not enough input: an epoch that has begun")])
def test_the_first_sentence_about_a_past_epoch(question, bodies, start):
    assert said("validator-duty", question, bodies)["answer"].startswith(start)


def test_a_withdrawn_stake_is_zero_long_after_it_was_free_and_unknown_just_after():
    gone = validator(0, 0, "withdrawal_done", left=400000, free=400256)
    late, effective = validatorlampau.without_state("effective balance?", 77, 400256 + validatorlampau.SWEEP, gone["validator"])
    assert effective == 0 and "was 0 gwei (0 ETH)" in late and "it left at epoch 400,000" in late
    soon, effective = validatorlampau.without_state("effective balance?", 77, 400257, gone["validator"])
    assert effective is None and soon.startswith("Cannot tell the balance")


@pytest.mark.parametrize("text, epoch", [("at epoch 497,664?", 497664), ("epoch #12", 12), ("at slot 15,725,248?", 491414),
                                         ("on 18 November 2026?", 489938), ("on 18 November 2026 at 00:00 UTC?", 489937), ("now?", None),
                                         ("in May 2025?", None)])
def test_the_epoch_a_question_names(text, epoch):
    assert validatorlampau.named(text, NOW) == epoch


# --- sanctions-screen: IMO numbers ---

SDN = '''7101,"QUORNE STAR",vessel,"TEST",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,"Vessel Registration Identification IMO  9123456; MMSI 123456789."
'''
UK_HEAD = ["Unique ID", "UN Reference Number", "Name 1", "Name 2", "Name 3", "Name 4", "Name 5", "Name 6", "Name type", "Alias strength", "Name non-latin script",
           "Regime Name", "Designation Type", "Designation source", "Date Designated", "D.O.B", "IMO number"]
UK = "Report Date: 23-Dec-2026\n" + ",".join(UK_HEAD) + "\nTST0009,,,,,,,Tolvane,Primary Name,,,Test regime,Ship,UK,01/02/2020,,IMO9654321\n"
EU = ("fileGenerationDate;Entity_LogicalId;Entity_EU_ReferenceNumber;Entity_SubjectType_ClassificationCode;Entity_Regulation_Programme;Entity_DesignationDate;"
      "NameAlias_WholeName;NameAlias_Remark;BirthDate_BirthDate;BirthDate_Year\n24/12/2026;1;EU.1.1;entity;TEST;;Pellmarch;;;\n")


@pytest.fixture(scope="module")
def ships(tmp_path_factory):
    folder = tmp_path_factory.mktemp("lists")
    files = {"sdn.csv": SDN, "eu.csv": EU, "uk.csv": UK} | dict.fromkeys(
        ("sdn-alias.csv", "sdn-comments.csv", "consolidated.csv", "consolidated-alias.csv", "consolidated-comments.csv"), "")
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")
    now = dt.datetime.now(dt.UTC)
    (folder / "read.json").write_text(json.dumps({name: {"read_at": f"{now:%Y-%m-%dT%H:%M:%SZ}", "modified": f"{now:%Y-%m-%d}"} for name in files}))
    with pytest.MonkeyPatch.context() as patch:
        lists = {key: entry | {"entries_min": 0, "wallets_min": 0, "ships_min": 0} for key, entry in sekatan_sqlite.SETTINGS["lists"].items()}
        patch.setitem(sekatan_sqlite.SETTINGS, "lists", lists)
        sekatan_sqlite.build(folder, folder / "out.sqlite")
        patch.setitem(sekatan_sqlite.SETTINGS, "lists", lists | {"uk": lists["uk"] | {"ships_min": 2}})
        with pytest.raises(SystemExit, match="uk: only 1 IMO numbers"):
            sekatan_sqlite.build(folder, folder / "other.sqlite")
        patch.setenv(sekatan.DB_ENV, str(folder / "out.sqlite"))
        yield folder


class Files(Told):
    async def local(self, kind, key, read):
        return read()


def screened(question):
    return asyncio.run(run(LIVE["sanctions-screen"], {"question": question}, Files({})))


@pytest.mark.parametrize("question, matched, start", [
    ("Is the vessel with IMO 9123456 sanctioned?", True, "Yes. The ship or company with IMO number 9123456 is sanctioned: the OFAC SDN List names it as QUORNE STAR."),
    ("Is the tanker Tolvane (IMO number: 9654321) sanctioned?", True,
     "Yes. The ship or company with IMO number 9654321 is sanctioned: the UK Sanctions List names it as Tolvane."),
    ("Is the vessel IMO 9000001 sanctioned?", False, "No. The ship or company with IMO number 9000001 does not match any entry on the OFAC and UK sanctions lists."),
    ("Is the vessel IMO 9123456 on the EU sanctions list?", None, "Cannot tell for the EU list")])
def test_a_ship_is_screened_by_its_imo_number(ships, question, matched, start):
    body = screened(question)
    assert body["matched"] is matched and body["answer"].startswith(start)
    assert body["verdict"] == {True: "match", False: "no_match", None: "cannot_tell"}[matched]


def test_an_imo_number_with_a_figure_missing_is_not_cleared(ships):
    assert screened("Is IMO 912345 sanctioned?")["verdict"] == "insufficient_input"
    assert screened("Are IMO 912345 and IMO 9000001 sanctioned?")["confidence"] <= 0.5


def test_what_is_left_beside_an_imo_number_holds_the_name_alone():
    assert dompetsaring.without("Is the tanker Tolvane (IMO number: 9654321) sanctioned?", []).split() == "Is the tanker Tolvane ( ) sanctioned?".split()


def test_the_real_settings_ask_for_ships():
    lists = yaml.safe_load((ROOT / "config" / "sekatan.yaml").read_text(encoding="utf-8"))["lists"]
    assert lists["ofac-sdn"]["ships_min"] > 1000 and lists["uk"]["ships_min"] > 300


# --- paper-search ---

NOTICES = [{"DOI": "10.5555/concern", "type": "expression_of_concern", "updated": {"date-parts": [[2020, 6, 2]]}},
           {"DOI": "10.5555/notice", "type": "retraction", "updated": {"date-parts": [[2020, 6, 4]]}}]


def work(title, **more):
    return {"DOI": "10.5555/abc.1", "title": [title], "type": "journal-article", "container-title": ["Quill Journal"], "issued": {"date-parts": [[2019]]},
            "author": [{"family": "Orvane", "given": "P."}], "is-referenced-by-count": 1234} | more


def held(row, **more):
    core = {"doi": "10.5555/abc.1", "title": row["title"][0], "pubYear": "2019",
            "pmid": "777", "isOpenAccess": "Y", "citedByCount": 99, "source": "MED", "id": "777"} | more
    return {"api.crossref.org": {"message": row}, "europepmc": {"hitCount": 1, "resultList": {"result": [core]}}}


def test_a_retracted_paper_is_led_by_its_retraction():
    body = said("paper-search", "Check the reliability of the study \"Zeolite dust and sleep in mice\" (https://doi.org/10.5555/abc.1) before citing it.",
                held(work("RETRACTED: Zeolite dust and sleep in mice", **{"updated-by": NOTICES})), query="Zeolite dust and sleep in mice")
    assert body["answer"].startswith("\"Zeolite dust and sleep in mice\" (Orvane, Quill Journal, 2019) was retracted on 2020-06-04 "
                                     "(notice: doi:10.5555/notice), so it is not reliable")
    assert body["papers"][0]["retracted"] is True


@pytest.mark.parametrize("row, more, start", [
    (work("Zeolite dust and sleep in mice"), {}, "No: no retraction of"),
    (work("Zeolite dust and sleep in mice", **{"updated-by": NOTICES[:1]}), {}, "No: no retraction of"),
    (work("Zeolite dust and sleep in mice"), {"pubTypeList": {"pubType": ["Retracted Publication"]}},
     "Yes: \"Zeolite dust and sleep in mice\" (Orvane, Quill Journal, 2019) has been"),
    (work("Zeolite dust and sleep in mice", **{"updated-by": NOTICES[1:]}), {"pubTypeList": {"pubType": ["Retracted Publication"]}},
     "Yes: \"Zeolite dust and sleep in mice\" (Orvane, Quill Journal, 2019) was retracted on 2020-06-04"),
    (work("Retracted article: Zeolite dust and sleep in mice"), {}, "Yes: ")])
def test_whether_a_paper_was_retracted(row, more, start):
    told = said("paper-search", "Was the paper 10.5555/abc.1 retracted?", held(row, **more))["answer"]
    assert told.startswith(start) and ("expression of concern is recorded" in told) == (row.get("updated-by") == NOTICES[:1])



# a paper and a letter about it that carries the same title, as Crossref lists them
TITLE = "Zeolite dust and sleep in mice"
LETTER = work(TITLE, DOI="10.5555/letter", author=[{"family": "Sabline", "given": "A."}])
GONE = work(f"RETRACTED: {TITLE}", DOI="10.5555/paper", **{"updated-by": NOTICES[1:]})


def two_records(question, *rows, **more):
    return said("paper-search", question, {"api.crossref.org": {"message": {"items": list(rows), "total-results": len(rows)}}} | more)


@pytest.mark.parametrize("rows", [(LETTER, GONE), (GONE, LETTER)])
@pytest.mark.parametrize("title", [TITLE, f"RETRACTED: {TITLE}"])
def test_the_retracted_one_of_two_records_with_one_title_leads(rows, title):
    body = two_records(f'Was the paper "{title}" retracted?', *rows)
    assert body["answer"].startswith(f'Yes: "{TITLE}" (Orvane, Quill Journal, 2019) was retracted on 2020-06-04')
    assert "Other records of the same title, with a DOI of their own: journal article (Sabline, Quill Journal, 2019), doi:10.5555/letter." in body["answer"]
    assert body["dois"] == ["10.5555/paper"] and "Other works" not in body["answer"]
    assert body["query"] == TITLE   # Europe PMC lists the paper without the mark: the indexes are asked for the title itself


def test_a_retracted_preprint_leads_only_when_the_question_is_about_that():
    draft = GONE | {"type": "posted-content"}
    assert two_records(f'Was the paper "{TITLE}" retracted?', LETTER, draft)["dois"] == ["10.5555/paper"]
    body = two_records(f'Who wrote the paper "{TITLE}"?', LETTER, draft)
    assert body["dois"] == ["10.5555/letter"] and "doi:10.5555/paper, retracted on 2020-06-04." in body["answer"]
    assert two_records(f'Who wrote the paper "{TITLE}"?', LETTER, GONE)["dois"] == ["10.5555/paper"]


def test_the_author_in_the_question_chooses_before_the_retraction():
    body = two_records(f'Was the paper "{TITLE}" by Sabline retracted?', LETTER, GONE)
    assert body["answer"].startswith(f'No: no retraction of "{TITLE}" (Sabline,') and "doi:10.5555/paper, retracted on 2020-06-04." in body["answer"]



@pytest.mark.parametrize("title", ["Zeolite dust", "Zeolite dust is all we breathe"])
def test_quoted_words_are_a_title_when_the_question_is_about_a_retraction(title):
    body = two_records(f'Was "{title}" retracted?', work(title))
    assert body["answer"].startswith(f'No: no retraction of "{title}" (Orvane, ') and "Yes" not in body["answer"] and body["dois"] == ["10.5555/abc.1"]


def test_a_title_that_speaks_of_retractions_asks_for_none():
    title = "Why retracted papers are still cited"
    assert not makalahrekod.asked(f'Who wrote "{title}"?') and makalahrekod.asked(f'Was "{title}" retracted?')


def test_of_two_longer_titles_the_retracted_one_leads():
    rows = [row | {"title": [row["title"][0] + end]} for row, end in ((LETTER, ": a comment"), (GONE, ": a cohort"))]
    assert two_records(f'Was the paper "{TITLE}" retracted?', *rows)["answer"].startswith(f'Yes: "{TITLE}: a cohort" (Orvane')


def test_a_reading_without_a_doi_goes_to_the_record_of_its_author():
    core = {"title": TITLE, "pubYear": "2019", "authorList": {"author": [{"lastName": "Orvane"}]}, "source": "MED", "id": "7",
            "pubTypeList": {"pubType": ["Retracted Publication"]}}
    paper, letter = two_records(f'Was the paper "{TITLE}" retracted?', LETTER, work(TITLE, DOI="10.5555/paper"),
                                europepmc={"hitCount": 1, "resultList": {"result": [core]}})["papers"][0], "10.5555/letter"
    assert paper["doi"] == "10.5555/paper" and paper["retracted"] is True and [row["doi"] for row in paper["other_records"]] == [letter]


def test_the_retracted_paper_of_1998_and_the_letter_of_the_same_title():
    case = next(case for case in json.loads((ROOT / "ujian/emas/paper-search.json").read_text(encoding="utf-8")) if case["id"].startswith("retracted-beside"))
    body = asyncio.run(run(LIVE["paper-search"], case["params"], Replay("paper-search")))
    assert body["answer"].startswith("Yes: ") and "(Wakefield, " in body["answer"] and "was retracted on 2010-02-06" in body["answer"] and "(Sabra, " in body["answer"]
    assert body["dois"][0] == "10.1016/s0140-6736(97)11096-0"


def test_a_paper_about_retractions_is_not_retracted():
    assert makalahrekod.retraction(makalah.Paper("Retracted papers and how they are cited", None, "2020", None, None)) is None


def test_the_fields_a_question_lists_for_one_doi():
    told = said("paper-search", "Find the metadata for DOI 10.5555/abc.1: title, journal, publication year, PMID, open-access flag and citation count.",
                held(work("Zeolite dust and sleep in mice")))["answer"]
    assert told.startswith("\"Zeolite dust and sleep in mice\"; journal: Quill Journal; publication year: 2019; PMID: 777; open access: yes; "
                           "citation count: 99 (Europe PMC), 1,234 (Crossref)")
    assert "as read on 30 December 2026" in told


@pytest.mark.parametrize("question, topic", [
    ("Identify peer-reviewed literature on zeolite membranes from 2022 to 2024 and list the first results.", "zeolite membranes"),
    ("Search peer-reviewed literature published since 2021 on \"zeolite membranes for carbon capture at scale\": provide verified titles, years, venues, DOIs.",
     "zeolite membranes for carbon capture at scale"),
    ("Find papers on show jumping and give titles", "show jumping"),
    ("Papers on programs that give patients a list of drugs", "programs that give patients a list of drugs")])
def test_the_topic_without_what_the_reply_should_hold(question, topic):
    body = said("paper-search", question, {"api.crossref.org": {"message": {"items": [work("Another thing")], "total-results": 1}}})
    assert body["query"] == topic and "titled" not in body["answer"]


@pytest.mark.parametrize("ago, told, hidden, most", [(5, ", as read on 30 December 2026.", "cannot be read", 1), (200, "cannot be read", ", as read on", 0.5)])
def test_records_of_now_for_a_past_day_carry_their_date(ago, told, hidden, most):
    day = NOW - dt.timedelta(days=ago)
    body = said("dns-records", f"Resolver snapshot ({day:%Y-%m-%d}): quill.example type A responses.", {
        "dns": {"Status": 0, "AD": False, "Answer": [{"name": "quill.example", "type": 1, "TTL": 60, "data": "93.184.216.34"}]}}, name="quill.example", record_type="A")
    assert told in body["answer"] and hidden not in body["answer"] and body["confidence"] <= most
    assert any(f"{day.day} {day:%B %Y}" in text for text in [*body["limits"], body["answer"]])


# --- ip-location, dns-records, gas-fee ---

SPOT = {"country": "United States", "country_code": "US", "city": "Newark", "region": "New Jersey"}
NET = {"asn": 64500, "prefix": "198.51.100.0/24", "country": "NL", "registry": "ripencc", "allocated": "2001-02-03", "operator": "Pellmarch BV"}


@pytest.mark.parametrize("question, spot, start", [
    ("What does the allocation record say about 198.51.100.7?", SPOT,
     "The registry (RIPE NCC) lists the block 198.51.100.0/24 of 198.51.100.7 under NL (Netherlands), announced by Pellmarch BV"),
    ("In which country is 198.51.100.7?", SPOT, "198.51.100.7 is located in the United States, in Newark, New Jersey"),
    ("Where is 198.51.100.7?", SPOT, "198.51.100.7 is located in PLACE"),
    ("Where is 198.51.100.7?", {}, "The registry (RIPE NCC) lists the block")])
def test_the_first_sentence_about_an_address(question, spot, start):
    told = ip_location.opened_with(question, "198.51.100.7", spot, NET, "PLACE" if spot else "")
    assert told.startswith(start) and "not known;" not in told


@pytest.mark.parametrize("question, coordinates, network", [
    ("Where is 8.8.8.8?", False, True), ("Latitude and longitude of 8.8.8.8?", True, True), ("Which country is 8.8.8.8 in?", False, False),
    ("Which country is 8.8.8.8 in and who owns it?", False, True)])
def test_an_address_is_told_with_what_was_asked(question, coordinates, network):
    body = asyncio.run(run(LIVE["ip-location"], {"question": question}, Replay("ip-location")))
    assert body["latitude"] is not None and body["asn"] == 15169
    assert ("latitude" in body["answer"]) == coordinates and ("AS15169" in body["answer"]) == network


@pytest.mark.parametrize("question, given, past", [("base fee plus the p50 tip at block 100", (3, 1), ": a base fee of 3 gwei plus a median priority fee of 1 gwei"),
                                                   ("gas price?", (3, 1), ""),
                                                   ("base fee and tip?", (3, None), "")])
def test_a_sum_of_two_fees_shows_both(question, given, past):
    assert gas_fee.parts(question, *(None if one is None else Decimal(one) for one in given)) == past
    assert gas_fee.HEIGHT.search("current gas and latest block height") and not gas_fee.HEIGHT.search("gas at block 100")


# --- no pattern may take long on a repeated text ---

PAPERS = LIVE["paper-search"].entry["options"]
READERS = {
    "networks": evm.elsewhere, "ships": dompetsaring.IMO.findall, "burned": token_supply.BURNED.search,
    "moves": token_supply.WHY_MOVES.search, "record": ip_location.RECORD.search,
    "topic": makalahrekod.SPOKEN_TOPIC.search, "marked": makalahrekod.MARKED.match,
    "retraction": makalahrekod.RETRACTION.search, "slashed": validatorlampau.SLASHED_ONLY.search,
    "status": lambda text: makalahrekod.status(makalah.Paper("a", None, None, None, None), text, ["Crossref"]),
    "output": re.compile(PAPERS["output_words"], re.I).search,
    "query": lambda text: paper_search.query_of(type("Ask", (), {"question": text, "get": lambda self, _: ""})(), PAPERS)}


@pytest.mark.parametrize("part", ["how balance ", "retracted ", "was ", "literature on ", "IMO number is ", "Sepolia ", "how many burned ", "slashed was ",
                                  ", and list the ", "RETRACTED "])
def test_the_new_patterns_stay_fast_on_a_repeated_text(part):
    for name, read in READERS.items():
        pantas.within(0.6 if name == "query" else 0.3, read, pantas.filled(part))


def test_the_answer_about_one_ship_names_only_what_was_asked():
    assert dompetsaring.judged("IMO 9000001", {"hits": [], "lists": []}, Asked())[1] is False


def test_a_long_run_of_blanks_costs_no_time():
    rule = next(entry for entry in services() if entry["name"] == "paper-search")["options"]
    begun = time.process_time()
    assert paper_search.query_of(SimpleNamespace(question="graphene" + " " * 800 + "membranes", get=lambda name: None), rule) == "graphene membranes"
    assert time.process_time() - begun < 0.5


def test_the_supply_stands_alone_in_the_sentence():
    body = asyncio.run(run(LIVE["token-supply"], {"question": "What is the total supply of SHIB?"}, Replay("token-supply")))
    assert re.fullmatch(r"The total supply of SHIB on Ethereum is [\d,.]+ tokens at block [\d,]+, read from contract 0x\w{40}\.", body["answer"])
    assert body["at_burn_addresses"] > 0 and any("sit at burn addresses" in text for text in body["limits"]) and any("No chain was named" in text for text in body["limits"])


@pytest.mark.parametrize("question, holders", [("How many SHIB tokens sit at the dead address on Ethereum?", [f"{0xdead:064x}"]),
                                               ("How many SHIB were burned on Ethereum?", [f"{0:064x}", f"{0xdead:064x}"])])
def test_the_amount_at_a_burn_address_is_the_recorded_balance(question, holders):
    """The balances as the contract gave them, divided by hand: SHIB has 18 decimals."""
    raw = [int(json.loads(held["body"])["result"], 16) for holder in holders for key, held in Replay("token-supply").data["http"].items()
           if "0x70a08231" + holder in key and "0x95aD61b0a150d79219dCF64E1E6Cc01f0B64C4cE" in key]
    assert len(raw) == len(holders) and sum(raw) > 10**18
    body = asyncio.run(run(LIVE["token-supply"], {"question": question}, Replay("token-supply")))
    whole, part = divmod(sum(raw), 10**18)
    told = re.match(r"([\d,]+)(?:\.(\d+))? SHIB sit at the burn address", body["answer"])
    assert int(told[1].replace(",", "")) == whole and abs(int((told[2] or "0").ljust(6, "0")) - part / 10**12) <= 1
