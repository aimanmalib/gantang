"""More shapes of question the node asks in its epochs, in words of our own: wallet addresses, Solidity functions, patch verdicts in the question's own words. No network."""
import asyncio
import datetime as dt
import json
import re
import sqlite3

import pytest

from app import run
from skrip import sekatan_sqlite
from teras import dompetsaring, jadualfi, katalog, keputusan, sekatan, soliditilanjut, syarikat, tambangkata, telemetriip
from teras.klien import SourceDown
from teras.tapisan import Asked
from ujian import pantas
from ukur.rakaman import Replay

LIVE = katalog.live()


class Silent(Replay):
    """No source answers: a reply that needs none is the same without them."""

    async def _http(self, method, url, headers, body):
        raise SourceDown("not asked")

    async def local(self, kind, key, read):
        return read()


def said(service, question, **params):
    return asyncio.run(run(LIVE[service], {"question": question, **params}, Silent(service)))


# --- sanctions-screen: wallet addresses ---

ETH, BTC = "0x" + "Ab12" * 10, "3" + "Qa7Zk" * 6 + "Bc"
CASH, BECH, LETTERS, ODD = "q" + "z7m4" * 10 + "x", "bc1q" + "x7k2" * 9 + "ab", "T" + "KdRmWbX" * 4 + "GhJkV", "7f" * 32
TRON = "T" + "Wx9Lm" * 6 + "Bcd"
MORE = "; ".join(f"Digital Currency Address - {code} {address}" for code, address in {"XBT": BTC, "BCH": CASH, "LTC": BECH, "TRX": LETTERS, "XMR": ODD}.items())
SDN = f'''7101,"QUORNE, Isaura","individual","TEST",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,"Digital Currency Address - ETH {ETH}; alt. {MORE}."
7102,"VELDMARK EXCHANGE",-0- ,"TEST",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,"Digital Currency Address - ETH {ETH};"
'''
UK_HEAD = ["Unique ID", "UN Reference Number", "Name 1", "Name 2", "Name 3", "Name 4", "Name 5", "Name 6", "Name type", "Alias strength", "Name non-latin script",
           "Regime Name", "Designation Type", "Designation source", "Date Designated", "D.O.B", "Other Information"]
UK = "Report Date: 23-Dec-2026\n" + ",".join(UK_HEAD) + f"\nTST0009,,Tolvane,,,,,Grist,Primary Name,,,Test regime,Entity,UK,01/02/2020,,Known wallets: {TRON}; and others\n"
EU = ("fileGenerationDate;Entity_LogicalId;Entity_EU_ReferenceNumber;Entity_SubjectType_ClassificationCode;Entity_Regulation_Programme;Entity_DesignationDate;"
      "NameAlias_WholeName;NameAlias_Remark;BirthDate_BirthDate;BirthDate_Year\n24/12/2026;1;EU.1.1;entity;TEST;;Pellmarch;;;\n")


@pytest.fixture(scope="module")
def summary(tmp_path_factory):
    folder = tmp_path_factory.mktemp("lists")
    files = {"sdn.csv": SDN, "eu.csv": EU, "uk.csv": UK} | dict.fromkeys(
        ("sdn-alias.csv", "sdn-comments.csv", "consolidated.csv", "consolidated-alias.csv", "consolidated-comments.csv"), "")
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")
    now = dt.datetime.now(dt.UTC)
    (folder / "read.json").write_text(json.dumps({name: {"read_at": f"{now:%Y-%m-%dT%H:%M:%SZ}", "modified": f"{now:%Y-%m-%d}"} for name in files}))
    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(sekatan_sqlite.SETTINGS, "lists", {key: row | {"entries_min": 0, "wallets_min": 0, "ships_min": 0}
             for key, row in sekatan_sqlite.SETTINGS["lists"].items()})
        sekatan_sqlite.build(folder, folder / "lists.sqlite")
    return folder / "lists.sqlite"


@pytest.fixture
def screen(summary, monkeypatch):
    monkeypatch.setenv(sekatan.DB_ENV, str(summary))
    return lambda question, **params: said("sanctions-screen", question, **params)


@pytest.mark.parametrize(("question", "matched", "words"), [
    (f"Screen this name: {ETH}", True, "Yes. The wallet address"),
    (f"Screen {ETH.lower()} for us.", True, "of QUORNE, Isaura"), (f"Is {BTC} sanctioned?", True, "OFAC SDN List"),
    (f"Is {TRON} on a sanctions list?", True, "UK Sanctions List names it as an address of Tolvane "
                                              "Grist"), (f"Is {BTC.replace('Q', 'R')} sanctioned?", False, "No. The wallet address"),
    (f"Is {BTC} on the EU sanctions list?", False, "is not on the EU list, but the OFAC SDN List names it"), (f"Is {BTC} on the OFAC list?", True, "Yes."),
    (f"Screen Marchbank bridge theft, address 0x{'9' * 40}", False, "does not match any entry"),
    (f"Screen Isaura Quorne and the wallet 0x{'9' * 40}", True, "Yes, by the name: Isaura Quorne matches")])
def test_a_wallet_address_is_compared_with_the_addresses_on_the_lists(screen, question, matched, words):
    body = screen(question)
    assert (body["matched"], body["verdict"]) == (matched, "match" if matched else "no_match") and words in body["answer"], body["answer"]


@pytest.mark.parametrize("written", [f"0X{ETH[2:].upper()}", CASH, f"bitcoincash:{CASH}", CASH.upper(), BECH, BECH.upper(), LETTERS, ODD])
def test_a_listed_address_is_found_in_every_way_of_writing_it(screen, written):
    body = screen(f"Is {written} sanctioned?")
    assert body["matched"] is True and "The wallet address" in body["answer"], body["answer"]


@pytest.mark.parametrize("question", [
    f"Is {ETH[:-1]} sanctioned?", "Is 0x098b…2f96 on the OFAC list?", "Is 0X12345678 sanctioned?", "Is vell-mark.eth on a sanctions list?", f"Is 0x{'cd' * 32} sanctioned?",
    f"please screen 0x{'cd' * 32} for us", "Is Orvane Relief sanctioned? It sent to 0x12345678.",
    f"Is Orvane Relief sanctioned? Its wallet is {ETH[:-3]}.", "Does OFAC list the wallet of Orvane Relief, 7w3kq9x2m5p8r4t6y1u0a2s3d4f?"])
def test_what_is_no_complete_address_is_never_cleared(screen, question):
    body = screen(question)
    assert body["verdict"] == "insufficient_input" and "complete wallet address" in body["answer"], body["answer"]


@pytest.mark.parametrize("written", [f"0X{'9A' * 20}", CASH[:-1] + "w", CASH[:-1].upper() + "W", BECH[:-2] + "cd", BECH[:-2].upper() + "CD", LETTERS[:-1] + "W"])
def test_a_complete_address_that_no_list_names_is_answered(screen, written):
    body = screen(f"Is {written} sanctioned?")
    assert body["verdict"] == "no_match" and f"The wallet address {written} does not match" in body["answer"], body["answer"]


def test_a_hash_without_any_name_is_what_the_question_is_about():
    tx = f"0x{'cd' * 32}"
    assert dompetsaring.blocking([tx], [], "listed?") == tx and dompetsaring.blocking([tx], ["Orvane Relief"], "listed?") == ""


def test_a_hash_or_an_account_number_beside_a_name_does_not_stop_the_screening(screen):
    assert screen(f"Is Isaura Quorne sanctioned? Seen in transaction 0x{'cd' * 32}.")["verdict"] == "match"
    assert screen("Screen Orvane Relief, IBAN GB29NWBK601613319268190011")["verdict"] == "no_match"


def test_an_unreadable_address_beside_a_readable_one_is_named(screen):
    body = screen(f"Screen 0x{'9' * 40} and 0x12345678.")
    assert "Not screened: 0x12345678" in body["answer"] and body["confidence"] < screen(f"Screen 0x{'9' * 40}.")["confidence"]


def test_an_address_in_two_entries_names_both_in_the_fields(screen):
    body = screen(f"Screen {ETH}", name=ETH)
    assert [row["matched_name"] for row in body["matches"]] == ["QUORNE, Isaura", "VELDMARK EXCHANGE"] and body["name"] == ETH


def test_a_summary_without_wallets_gives_no_all_clear(tmp_path, monkeypatch):
    path = tmp_path / "old.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE lists (key, name, url, dated, read_at, entries)")
    monkeypatch.setenv(sekatan.DB_ENV, str(path))
    assert said("sanctions-screen", f"Screen {ETH}")["verdict"] == "source_unavailable"


def test_what_is_a_wallet_address():
    text = f"{ETH} {ETH.lower()} {TRON}; GB29NWBK60161331926819ABCDEFGH1 InternationalCommitteeOfTheRedCross 0x{'ab' * 32} bc1q{'x7' * 19}"
    assert sekatan.wallets_in(text) == [ETH, TRON, f"bc1q{'x7' * 19}"]


@pytest.mark.parametrize(("name", "verdict"), [("Pellmarch / Tolvane Grist (TG)", "match"), ("Orvane Relief / Doctors of Orvane "
    "(DO)", "no_match"), ("Orvane / Pellmarch (OR)", "cannot_tell")])
def test_names_joined_by_a_stroke_are_screened_one_by_one(screen, name, verdict):
    body = screen("Match status?", name=name)
    assert body["verdict"] == verdict and name in body["answer"]


def test_two_lists_take_the_plural():
    hits = [{"list": "A list", "name": "X"}, {"list": "B list", "name": "X"}]
    assert "the A list and the B list name it" in dompetsaring.judged("w", {"hits": hits}, Asked())[0]
    assert "but the A list names it" in dompetsaring.judged("w", {"hits": hits[:1]}, Asked(frozenset({"C"}), ("the C list",)))[0]


# --- contract-audit: one function, written on one line ---

SOURCES = [
    ("function payAll() external { for (uint i = 0; i < staff.length; i++) { send(staff[i]); } }", "loop_payments", "Medium"),
    ("function age() external { for (uint i = 0; i < staff.length; i++) { total += years[i]; } }", "unbounded_loop", "Medium"),
    ("function claim(uint a, bytes calldata s) external { require(recover(hash(a), s) == signer); paid += a; }", "replay", "High"),
    ("function swap(uint a) external { router.swapExactTokensForTokens(a, 0, path, msg.sender, deadline); }", "slippage", "High"),
    ("function swap(uint a) external { router.exactInput(Params({amountIn: a, amountOutMinimum: 0})); }", "slippage", "High"),
    ("function take(address from, uint a) external { token.safeTransferFrom(from, address(this), a); credit[msg.sender] += a; }", "arbitrary_from", "High"),
    ("function pay(address to, uint a) external onlyOwner { token.transfer(to, a); }", "unchecked_transfer", "Medium"),
    ("function getPrice() public view returns (uint) { (uint112 a, uint112 b,) = pair.getReserves(); return a * 1e18 / b; }", "oracle", "High"),
    ("function price() public view returns (int) { return feed.latestAnswer(); }", "stale_price", "Medium"),
    ("function cashOut() public { payable(msg.sender).transfer(address(this).balance); }", "open_payment", "Critical"),
    ("function give(uint a) public { payable(msg.sender).transfer(a); }", "open_payment", "Critical"),
    ("function claimIt() public { owner = msg.sender; }", "open_owner", "Critical"),
    ("function burn(uint a) external { unchecked { balances[msg.sender] -= a; } }", "unchecked_math", "High"),
    ("function fee(uint a) external { paid = a / 1000 * rate; }", "precision", "Medium"),
    ("function open() external { require(address(this).balance == 7 ether); started = true; }", "strict_balance", "Medium"),
    ("function key(string memory a, string memory b) external { id = keccak256(abi.encodePacked(a, b)); }", "packed_collision", "Medium"),
    ("function buy(uint n) external payable { for (uint i = 0; i < n; i++) { credit[msg.sender] += msg.value; } }", "value_in_loop", "High"),
    ('function redeem() external { require(!done); (bool s,) = msg.sender.call{value: prize}(""); require(s); done = true; }', "reentrancy", "High"),
    ("function take() external { _safeMint(msg.sender, next); next++; }", "callback", "Medium"),
]


@pytest.mark.parametrize(("source", "rule", "severity"), SOURCES)
def test_a_weak_function_is_named_with_severity_and_repair(source, rule, severity):
    body = said("contract-audit", f"State the vulnerability, its severity and the fix: {source}")
    head = f"Vulnerability: {soliditilanjut.named(rule)} ({severity.lower()} severity). "
    assert body["rules"][0] == rule and body["answer"].startswith(head) and " Fix: " in body["answer"], body["answer"]


def test_a_body_without_its_closing_brace_ends_at_the_next_function():
    cut = "function a() external onlyOwner { paid = 1; function b() public { payable(msg.sender).transfer(address(this).balance); "
    assert [hit.where for hit in soliditilanjut.findings(cut)] == ["b"]


@pytest.mark.parametrize("part", ["function f(uint a) external { ", "for (uint i = 0; i < a.length; i++) { ", "token.transfer(a, b); ", "Test: a -> PASS, ", '"', "fixed, ",
                                  "Bug: a ", "Conclusion under review: a ", "5 failed ", "aB1"])
def test_a_long_repetitive_text_does_not_hold_the_new_readers(part):
    def work(text):
        soliditilanjut.findings(text)
        keputusan.offered(text)
        keputusan.tests(keputusan.without_defect(text))
        telemetriip.by_telemetry(text, "8.8.8.8")
        telemetriip.by_publication(text, "8.8.8.8")
        sekatan.wallets_in(text)

    pantas.within(1.5, work, pantas.filled(part))


def test_every_rule_has_a_name():
    read = "".join((soliditilanjut.ROOT / "teras" / f"{name}.py").read_text(encoding="utf-8") for name in ("solidity", "soliditilanjut"))
    rules = {first or second for first, second in re.findall(r'(?:Finding|_said)\(\s*(?:"(\w+)"|\w+, "(\w+)")', read)}
    assert len(rules) > 20 and all(soliditilanjut.named(rule) for rule in rules)


@pytest.mark.parametrize("source", [
    "function claim(uint a, uint n, bytes calldata s) external { require(!usedNonces[n]); usedNonces[n] = true; require(recover(hash(a, n), s) == signer); paid += a; }",
    "function swap(uint a, uint least) external { router.swapExactTokensForTokens(a, least, path, msg.sender, deadline); }",
    "function take(address from, uint a) external { require(from == msg.sender); token.safeTransferFrom(from, address(this), a); }",
    "function take(address from, uint a) external onlyKeeper { token.safeTransferFrom(from, address(this), a); }",
    "function take(uint a) external { token.safeTransferFrom(msg.sender, address(this), a); }",
    "function pay(address to, uint a) external onlyOwner { require(token.transfer(to, a)); }",
    "function price() public view returns (int) { (, int p,, uint updatedAt,) = feed.latestRoundData(); require(block.timestamp - updatedAt < 3600); return p; }",
    "function cashOut() public onlyOwner { payable(msg.sender).transfer(address(this).balance); }",
    "function burn(uint a) external { require(balances[msg.sender] >= a); unchecked { balances[msg.sender] -= a; } }",
    "function fee(uint a) external { paid = a * rate / 1000; }",
    "function key(string memory a, uint b) external { id = keccak256(abi.encodePacked(a, b)); }",
    "function sum(uint[] calldata list) external pure returns (uint t) { for (uint i; i < list.length; i++) { t += list[i]; } }",
    'function redeem() external nonReentrant { (bool s,) = msg.sender.call{value: prize}(""); require(s); done = true; }',
    'function redeem() external { uint a = due[msg.sender]; due[msg.sender] = 0; (bool s,) = msg.sender.call{value: a}(""); require(s); }',
    "function take() external nonReentrant { _safeMint(msg.sender, next); next++; }",
    "function setOwner(address o) external onlyOwner { require(o != address(0)); owner = o; }",
    "function take(uint a) external { token.safeTransferFrom(vault, address(this), a); }",
    'function pay() external onlyOwner returns (bool ok) { (bool s,) = msg.sender.call{value: 5}(""); require(s); ok = s; }'])
def test_the_repaired_function_has_no_finding(source):
    assert soliditilanjut.findings(source) == []


def test_the_most_severe_finding_leads():
    source = 'function redeem() external { paid = share / 10 * rate; (bool s,) = msg.sender.call{value: prize}(""); require(s); done = true; }'
    assert [hit.rule for hit in soliditilanjut.findings(source)] == ["reentrancy", "precision"]


def test_a_sound_function_says_what_protects_it():
    body = said("contract-audit", "Name the main risk, or say there is none: function setFee(uint f) external onlyOwner { fee = f; }")
    assert body["answer"] == "No vulnerability was found: setFee() is guarded by onlyOwner." and body["verdict"] == "no_findings"
    held = 'function out(uint a) external { require(bal[msg.sender] >= a); bal[msg.sender] -= a; (bool ok,) = msg.sender.call{value: a}(""); require(ok); }'
    assert soliditilanjut.guards(held) == ["out() updates its state before it sends ether", "the result of the call is checked", "the balance of the caller is checked"]


def test_the_wider_finding_replaces_the_narrow_one_and_others_follow():
    body = said("contract-audit", "Any issue? function claim(uint a, bytes calldata s) external { require(ecrecover(h, v, r, s) == signer); token.transfer(msg.sender, a); }")
    assert body["rules"] == ["replay", "unchecked_transfer"] and " Also: ignores the result" in body["answer"]


# --- patch-check: the verdict in the words the question offers ---

WORDS = "Mechanical check (FIXED / INCOMPLETE / FAILED): "


@pytest.mark.parametrize(("question", "start", "passed"), [
    (WORDS + "Bug: the report skips the last row. Patch: - for i in range(n-1): + for i in range(n): Test: count([7,8])==2 -> PASS.", "FIXED. ", True),
    (WORDS + "Bug: crash on an empty list. Patch: + if not xs: return 0. Tests: mean([]) -> PASS, mean([2,4])==3 -> FAIL.", "INCOMPLETE. ", False),
    (WORDS + "Bug: a wrong total. Patch: - a + b. Test: total([4])==4 -> FAIL.", "FAILED. ", False),
    (WORDS + "Bug: injection. Patch binds the values in one of the two queries. Test: injection in the first query -> PASS.", "INCOMPLETE. ", True),
    (WORDS + "Bug: a wrong maximum. Patch: - m = 0 + m = xs[0]. Test: biggest([-3])==-3 -> not run.", "INCOMPLETE. ", False),
    ("The patch refuses port 70000. Build: success. Test suite: 58 passed, 0 failed. Give verdict pass or fail for merging this patch.", "Pass. ", True),
    ("The patch refuses port 70000. Build: success. Test suite: 58 passed, 1 failed. Give verdict pass or fail for merging this patch.", "Fail. ", False),
    ("Build ok, lint ok, unit tests failed. Should we APPROVE or REJECT it?", "REJECT. ", False),
    ("Tests: 12 passed, 0 failed. Did the patch pass or fail?", "Pass. ", True)])
def test_the_verdict_stands_in_the_words_of_the_question(question, start, passed):
    for params in ({}, {"patch": question}):
        body = said("patch-check", question, **params)
        assert body["answer"].startswith(start) and body["passed"] is passed, body["answer"]


def test_the_counts_and_the_covered_defect_are_told():
    body = said("patch-check", "Build: success. Test suite: 58 passed, 0 failed. The named defect (port 70000 accepted) is covered by a new passing test. Give "
                               "verdict pass or fail.")
    assert "58 tests passed and 0 failed" in body["answer"] and "the defect is covered by a passing test" in body["answer"]
    assert "its test passes (count([7,8])==2)" in said("patch-check", WORDS + "Bug: a wrong count. Test: count([7,8])==2 -> PASS.")["answer"]
    left = said("patch-check", WORDS + "Bug: injection. Patch binds the values in one of the two queries. Test: injection in the first query -> PASS.")
    assert "The change leaves a part of the defect (one of the two queries)" in left["answer"], left["answer"]
    assert "58 tests passed and 1 failed" in said("patch-check", "Test suite: 58 passed, 1 failed. Verdict pass or fail?")["answer"]


def test_results_and_plain_questions_are_no_offer():
    for text in ("58 passed, 1 failed", "lint passed, unit failed", "Did the checks pass?", "FIXED or RESOLVED", "went green, no code changes "
        "since", "| 2 | passed | failed |",
                 "passed | failed | total", "total | passed | failed", "suite,total,passed,failed\napi,9,9,0", "passed/failed: 58/0"):
        assert keputusan.offered(text) is None, text


def test_the_words_offered_decide_what_a_mixed_result_is_called():
    offer = keputusan.offered("approve or reject")
    assert keputusan.verdict(offer, "failure", [("a", True), ("b", False)], None) == "reject" and offer.part is None
    assert keputusan.verdict(offer, "pending", [], None) == "reject"


# --- fare-rules: a share of the fare beside its days ---

TODAY = dt.date(2026, 12, 30)
PENALTY = "Cancellation penalty: 25% of the fare up to 21 days before departure, 60% from 20 to 8 days, 100% within 7 days. " \
          "Fare USD 500, departure 30 August 2026, cancelled {}."


@pytest.mark.parametrize(("day", "back"), [("1 August 2026", 375), ("9 August 2026", 375), ("10 August 2026", 200),
                                           ("18 August 2026", 200), ("22 August 2026", 200),
                                           ("23 August 2026", 0), ("29 August 2026", 0)])
def test_a_number_of_days_is_not_the_fare(day, back):
    assert tambangkata.by_schedule(PENALTY.format(day), TODAY)["back"] == back


def test_the_edge_belongs_to_the_condition_that_names_it_first():
    _, tiers = jadualfi.schedule("Change fee: free 7 days or more before departure, USD 90 within 7 days.")
    assert [jadualfi.applies(tiers, hours).money for hours in (24, 168, 192)] == [90, 0, 0]
    _, both = jadualfi.schedule("Change fee: free 7 days or more before departure, USD 90 within 10 days.")
    assert jadualfi.applies(both, 192) is None and jadualfi.FARE.search("The fare difference is USD 35.") is None


@pytest.mark.parametrize("bug", ["the export failed on empty rows", "tests are skipped on Sundays", "the build is broken for long paths"])
def test_the_description_of_the_defect_is_no_result(bug):
    body = said("patch-check", f"Bug: {bug}. Build: success. Unit tests: success. Did the patch pass its checks?")
    assert body["conclusion"] == "success" and keputusan.without_defect(f"Bug: {bug}. Build: success.").split() == [".", "Build:", "success."], body["answer"]


def test_a_failed_check_keeps_its_figures():
    body = said("patch-check", '<testsuite name="shop" tests="30" failures="2" errors="0" skipped="1"> Pass or fail?')
    assert body["answer"] == "Fail. The patch does not pass its checks: test suite failed (2 failures, 0 errors, 1 skipped, 27 of 30 passed)."


# --- threat-ip: evidence that the question brings ---

IP, WORDS_IP = "45.142.193.77", "Verdict: BENIGN, HIGH_RISK, INTERNAL_PRIVATE or RESERVED_BOGON."


@pytest.mark.parametrize(("question", "start", "bad"), [
    (f"Rate {IP}: telemetry shows 91% AbuseIPDB confidence, 312 SSH login attempts. {WORDS_IP}", f"HIGH_RISK. {IP} has a bad reputation by the figures given: 91% abuse "
     "confidence and 312 SSH login attempts.", True),
    (f"Rate {IP}: abuse confidence score of 50%. {WORDS_IP}", "HIGH_RISK. ", True), (f"Rate {IP}: abuse confidence score of 49%. {WORDS_IP}", "BENIGN. ", False),
    (f"Rate {IP}: 0% abuse confidence, no reports. Is it malicious?", f"No, {IP} shows no sign of abuse", False),
    (f"Rate {IP}: 1,204 failed logins. {WORDS_IP}", "HIGH_RISK. ", True), (f"Rate {IP}: zero reports. {WORDS_IP}", "BENIGN. ", False),
    (f"Rate 10.20.30.40: 40 failed logins. {WORDS_IP}", "INTERNAL_PRIVATE. 10.20.30.40 is a private address", None),
    (f"Rate 192.0.2.7: 40 failed logins. {WORDS_IP}", "RESERVED_BOGON. 192.0.2.7 is a reserved address", None)])
def test_telemetry_is_judged_in_the_words_offered(question, start, bad):
    body = said("threat-ip", question)
    assert body["answer"].startswith(start) and body["malicious"] is bad and body["verdict"] == "telemetry", body["answer"]


def test_telemetry_needs_figures():
    for question in (f"Is {IP} malicious?", f"Rate {IP}. {WORDS_IP}", f"Is {IP} malicious? We saw 12 attempts."):
        assert telemetriip.by_telemetry(question, IP) is None, question
    assert telemetriip.by_telemetry("Rate 192.168.1.10: 91% abuse confidence.", "192.168.1.10") is None
    assert telemetriip.offered("Is it MALICIOUS?") == {} and telemetriip.offered("Is it bad or good?") == {}


@pytest.mark.parametrize(("code", "words", "bad"), [("127.0.0.2", "Spamhaus Block List (SBL), a bad "
    "reputation", True), ("127.0.0.4", "Exploits Block List (XBL), a bad", True),
                                                    ("127.0.0.10", "Policy Block List (PBL), kept by the internet provider, no bad reputation", False),
                                                    ("127.255.255.254", "is an error code and no listing", None)])
def test_a_return_code_says_which_list_it_stands_for(code, words, bad):
    body = said("threat-ip", f"zen.spamhaus.org returned {code} for {IP}. What does it mean for its reputation?")
    assert words in body["answer"] and body["malicious"] is bad and body["verdict"] == "return_code" and body["indicator"] == IP


def test_a_loopback_address_without_a_blocklist_is_no_code():
    assert telemetriip.by_code("Is 127.0.0.2 malicious?") is None and telemetriip.by_code("Spamhaus returned 127.0.0.77") is None


BULLETIN = f"The bulletin CERTFR-2024-CTI-003 of 4 March 2024 lists the ip-dst indicator {IP}. Conclusion under review: "


@pytest.mark.parametrize(("claim", "holds"), [
    ("the address was historically associated with the campaign.", True), ("a match may warrant an investigation.", True),
    ("a match in our logs is conclusive proof of an intrusion.", False), ("the address is still run by the same group today.", False),
    ("the host may be blocked without further confirmation.", False)])
def test_a_conclusion_is_weighed_by_how_far_it_goes(claim, holds):
    body = said("threat-ip", BULLETIN + claim)
    assert body["supported"] is holds and body["answer"].startswith("Yes, " if holds else "No, ") and "(CERTFR-2024-CTI-003, 4 March 2024)" in body["answer"]
    assert body["malicious"] is None


def test_a_denied_or_unread_conclusion_is_not_weighed():
    for claim in ("the address is not proof of anything.", "the address belongs to a bakery in Lyon."):
        assert telemetriip.by_publication(BULLETIN + claim, IP) is None, claim
    assert telemetriip.by_publication(f"Is {IP} malicious? Claim: it may be a scanner.", IP) is None


# --- company-register: the country as a code, an LEI beside a name, an address abroad ---


def firm(name, lei, jurisdiction, country, status="ACTIVE"):
    entity = {"legalName": {"name": name}, "otherNames": [], "transliteratedOtherNames": [], "jurisdiction": jurisdiction, "status": status, "registeredAs": "4411",
              "legalAddress": {"addressLines": ["Quay 1"], "city": "Port", "country": country}, "creationDate": "2011-02-03T00:00:00Z", "expiration": {}}
    return {"id": lei, "attributes": {"lei": lei, "entity": entity, "registration": {"status": "ISSUED"}}}


class Register(Silent):
    """GLEIF with a few records; a query with a country finds only the companies whose legal address is there."""
    ROWS = (firm("Ostravel N.V.", "HWUPKR0MPOU8FGXBT394", "NL", "IT"), firm("Ostravel N.V.", "549300RIVY5EX8RCON76", "BE", "BE"))

    async def _http(self, method, url, headers, body):
        there = [row for row in self.ROWS if "country" not in url.lower() or f"={row['attributes']['entity']['legalAddress']['country']}" in url]
        rows = [row for row in self.ROWS if row["id"] in url] or there
        return 200, json.dumps({"data": rows, "meta": {"goldenCopy": {"publishDate": "2026-12-30T00:00:00Z"}}}).encode()


def registered(question=None, **params):
    params |= {"question": question} if question else {}
    return asyncio.run(run(LIVE["company-register"], params, Register("company-register")))


def test_a_company_with_its_address_abroad_is_found_by_its_jurisdiction():
    body = registered(company="Ostravel N.V.", jurisdiction="NL")
    assert body["lei"] == "HWUPKR0MPOU8FGXBT394" and body["active"] is True, body["answer"]


def test_a_country_code_is_read_only_in_capitals_and_alone():
    assert syarikat.place("NL") == ("NL", "NL", "NL")
    assert syarikat.place("ZQ")[0] is None and syarikat.place("in")[0] is None


def test_the_lei_in_the_question_decides_and_the_answer_leads_with_what_is_asked():
    body = registered("What is the legal entity identifier (LEI) of Ostravel N.V. in the Netherlands, and is it active?", company="Ostravel N.V.", jurisdiction="Netherlands")
    assert body["answer"].startswith("Ostravel N.V. has the LEI HWUPKR0MPOU8FGXBT394 and is active."), body["answer"]
    body = registered("For Ostravel N.V., what is its LEI and is it active?", company="Ostravel N.V.", jurisdiction="Netherlands")
    assert body["answer"].startswith("Ostravel N.V. has the LEI HWUPKR0MPOU8FGXBT394 and is active."), body["answer"]
    other = registered("Is the holder of LEI 549300RIVY5EX8RCON76 active?", company="Ostravel N.V.", jurisdiction="Netherlands")
    assert other["lei"] == "549300RIVY5EX8RCON76"


def test_a_company_of_another_jurisdiction_is_not_taken():
    assert registered(company="Ostravel N.V.", jurisdiction="Luxembourg")["verdict"] == "not_found"


# --- fare-rules, company-register, patch-check: found by a second reading of the release ---

DAYS = "Ticket GBP 260, departure 12 July 2027, cancelled 1 June 2027. What comes back?"


@pytest.mark.parametrize(("schedule", "back"), [
    ("Penalty: 20% of the ticket price more than 30 days before departure, 50% from 30 to 10 days, no refund less than 10 days.", 208),
    ("Penalty: 20% more than 30 days before departure, 50% from 30 to 10 days, 100% less than 10 days.", 208),
    ("Cancellation: 20% of the ticket price more than 30 days before departure, 50% from 30 to 10 days, no refund less than 10 days.", 208),
    ("If you cancel you get 80% more than 30 days before departure, 50% from 30 to 10 days, no refund less than 10 days.", 208),
    ("Refund: 80% of the ticket price more than 30 days before departure, 50% from 30 to 10 days, nothing less than 10 days.", 208),
    ("Refund of 70% more than 30 days before departure, 40% from 30 to 10 days, no refund less than 10 days.", 182),
    ("Refund: 40% more than 30 days before departure, 40% from 30 to 10 days, nothing less than 10 days.", 104),
    ("Refund: 40% more than 30 days before departure, 40% from 30 to 10 days, 40% less than 10 days.", 104),
    ("Cancelling is free more than 30 days before departure, costs 50% from 30 to 10 days, no refund less than 10 days.", 260)])
def test_a_schedule_of_shares_is_a_penalty_or_a_refund_by_its_words_then_by_its_order(schedule, back):
    body = said("fare-rules", f"{schedule} {DAYS}")
    assert body["refund_amount"] == back, body["answer"]


@pytest.mark.parametrize("row", ["10% of fare 30+ days before departure", "10% of the fare 30 or more days before departure"])
@pytest.mark.parametrize("fare", ["Fare USD 400", "The ticket was 400 USD", "Fare 400"])
def test_days_after_the_word_fare_are_no_fare(row, fare):
    body = said("fare-rules", f"Cancellation fee schedule: {row}, 30% from 29 to 15 days, 75% less than 15 days. {fare}, departure 30 March 2027, cancelled 10 March 2027. "
                              "How much do I get back?")
    assert (body["fare_amount"], body["refund_amount"]) == (400, 280), body["answer"]


def test_what_changing_costs_with_an_old_and_a_new_fare():
    body = said("fare-rules", "Changing the ticket costs EUR 60 plus the fare difference. Old fare EUR 180, new fare EUR 230. What do I pay?")
    assert body["change_cost"] == 110 and "EUR 110.00" in body["answer"], body["answer"]


def test_a_comma_after_a_company_name_does_not_reach_the_register():
    class Asked(Silent):
        names = []

        async def fetch(self, source, params=None, **rest):
            self.names.append(params["filter[entity.names]"])
            raise SourceDown("not asked")

    asyncio.run(run(LIVE["company-register"], {"question": "Is Pellmarch SE, incorporated in the Netherlands, still active?"}, Asked("company-register")))
    assert Asked.names == ["Pellmarch SE"]


def test_a_count_of_failures_is_said_once():
    body = said("patch-check", "Verdict FIXED / INCOMPLETE / FAILED: the patch was run, 12 passed, 3 failed.")
    assert "failed failed" not in body["answer"] and body["answer"].count("3 failed") == 1, body["answer"]
    late = said("patch-check", "Verdict FIXED / FAILED: build success, 12 passed, 2 timed out.")["answer"]
    assert "2 timed out" in late and "2 timed out failed" not in late, late
