"""The gate before registration: each check stops what it is there to stop. Nothing here touches the network."""
import copy
import json
from types import SimpleNamespace

import dns.message
import dns.rcode
import httpx
import pytest
import yaml

from teras import katalog
from teras.kitar import queued
from teras.tetapan import ROOT, intent_specs, sources
from ukur import gerbang, helaian, rujukan, sijil_openssl
from ukur.gerbang import Failed

CONF = gerbang.settings()
OURS = [f"answer {n}" for n in range(10)]
BELOW_THE_MARK = {"hashprice", "token-supply"}  # D89: registered, and the judge of the node changed afterwards; a second name needs a reason too
# token-supply, D94: the judge of this intent marks right and wrong reference answers nearly alike; the shorter sentence is the better one of those tried


def judge_run(passed=10, **more):
    rows = [{"case": str(n), "ours": 5 if n < passed else 1, "good": 6, "bad": 0} for n in range(10)]
    return {"service": "a", "judge": "foundation", "answers_sha256": helaian.answers_sha256(OURS), "seconds_per_text": 1, "rows": rows, **more}


def records(folder, **days):
    for day, runs in days.items():
        (folder / f"{day}.json").write_text(json.dumps({"runs": runs}))
    return folder


def test_the_judge_must_have_scored_the_answers_of_today(tmp_path):
    folder = records(tmp_path, d1=[judge_run()])
    assert gerbang.judged("a", folder, OURS)["runs"] == [{"judge": "foundation", "cases": 10, "passed": 10}]
    with pytest.raises(Failed, match="other answers"):
        gerbang.judged("a", folder, [*OURS[:-1], "changed"])
    with pytest.raises(Failed, match="not scored"):
        gerbang.judged("b", folder, OURS)


def test_the_newest_judge_record_counts_and_every_judge_in_it(tmp_path):
    with pytest.raises(Failed, match="passes 7 of 10"):
        gerbang.judged("a", records(tmp_path, d1=[judge_run()], d2=[judge_run(), judge_run(7)]), OURS)


def test_a_run_below_the_mark_is_kept_only_when_asked_and_says_so(tmp_path):
    folder = records(tmp_path, d1=[judge_run(7), judge_run()])
    short, good = gerbang.judged("a", folder, OURS, keep_short=True)["runs"]
    assert short == {"judge": "foundation", "cases": 10, "passed": 7, "short": True} and "short" not in good
    with pytest.raises(Failed, match="other answers"):
        gerbang.judged("a", folder, [*OURS[:-1], "changed"], keep_short=True)
    lines, output = [], tmp_path / "out"
    assert gerbang.gate(["a"], CONF, "c", output, lambda *_: {"service": "a", "passed": False}, lines.append) == []
    assert (output / "a.json").is_file() and lines == ["a: below the mark of the judge; the record says so"]


def test_a_judge_record_without_a_fingerprint_does_not_count(tmp_path):
    with pytest.raises(Failed, match="other answers"):
        gerbang.judged("a", records(tmp_path, d1=[judge_run(answers_sha256=None)]), OURS)


def test_a_source_needs_its_key_and_all_its_addresses_in_the_document():
    text = "`ethereum` ethereum-rpc.publicnode.com eth.drpc.org"
    assert gerbang.documented(["ethereum"], text) == ["ethereum"]
    for gone in ("`ethereum`", "ethereum-rpc.publicnode.com", "eth.drpc.org"):
        with pytest.raises(Failed, match="not in the source document"):
            gerbang.documented(["ethereum"], text.replace(gone, "x"))


@pytest.mark.parametrize("name", sorted(katalog.live()))
def test_every_live_service_passes_the_checks_that_need_no_network(name):
    correct, used = gerbang.golden(name, CONF)
    assert correct["cases"] == correct["correct"] >= 10 and correct["edge"] >= 3
    gerbang.documented(used, (ROOT / CONF["sources_doc"]).read_text(encoding="utf-8"))


def test_a_wrong_figure_fails_the_golden_cases(monkeypatch):
    held = copy.deepcopy(gerbang.cases("fx-midrate"))
    plain = [{**case, "edge": False} for case in gerbang.cases("fx-midrate")]
    held[0]["expected"]["rate"] *= 1.00001
    monkeypatch.setattr(gerbang, "cases", lambda name: held)
    with pytest.raises(Failed, match="golden cases.*'eur'"):
        gerbang.golden("fx-midrate", CONF)
    monkeypatch.setattr(gerbang, "cases", lambda name: plain)
    with pytest.raises(Failed, match="0 edge cases"):
        gerbang.golden("fx-midrate", CONF)


@pytest.mark.parametrize(("got", "wanted", "evaluator", "same"), [
    (1.0049, 1, {"code": 2, "tolerance_bps": 50}, True), (1.0051, 1, {"code": 2, "tolerance_bps": 50}, False),
    (12.0, 10, {"code": 1, "tolerance_bps": 20, "scale": 10}, True), (12.1, 10, {"code": 1, "tolerance_bps": 20, "scale": 10}, False),
    (True, True, {"code": 3}, True), (False, True, {"code": 3}, False), (None, True, {"code": 3}, False),
    (None, 1, {"code": 2, "tolerance_bps": 50}, False), (True, 1, {"code": 2, "tolerance_bps": 50}, False),
])
def test_the_comparison_of_the_network(got, wanted, evaluator, same):
    assert gerbang.close(got, wanted, evaluator) is same


def test_every_key_of_every_intent_is_asked_and_the_inverse_is_caught(monkeypatch):
    monkeypatch.setattr(rujukan, "norges_bank", lambda url: {"EUR": 0.9, "CAD": 1.4, "SEK": 9.5, "GBP": 0.8, "JPY": 160.0})
    asked = []

    def service(params, turn=lambda rate: rate):
        asked.append(params)
        key = params.get("currency") or next(code for code in ("EUR", "CAD", "SEK", "GBP", "JPY") if code in params["question"])
        rate = turn(rujukan.norges_bank("")[key])
        return {"rate": rate, "converted_amount": 100 * rate}

    intents = ["FX_NOW_EUR", "FX_NOW_CAD", "FX_NOW_SEK", "CURRENCY_EXCHANGE_CONVERT"]
    found = gerbang.scored_fields(intents, service, CONF)
    assert len(found) == len(asked) == 9 and {"currency": "SEK"} in asked
    assert {row["asked"]["question"] for row in found if row["intent"] == "CURRENCY_EXCHANGE_CONVERT"} == {
        f"How much is 100 US dollars in {key} right now?" for key in ("EUR", "GBP", "JPY")}
    with pytest.raises(Failed, match="the reference says"):
        gerbang.scored_fields(["FX_NOW_EUR"], lambda params: service(params, lambda rate: 1 / rate), CONF)


def test_a_field_without_a_reference_cannot_pass(monkeypatch):
    monkeypatch.delitem(rujukan.REFERENCES, "FX_NOW_EUR")
    with pytest.raises(Failed, match="no reference"):
        gerbang.scored_fields(["FX_NOW_EUR"], lambda params: {}, CONF)


def resolver(codes):
    def ask(query, where, timeout):
        reply = dns.message.make_response(query)
        reply.set_rcode(codes.get(str(query.question[0].name).rstrip("."), dns.rcode.NOERROR))
        return reply
    return ask


def test_links_and_indicators_are_checked_with_other_publishers(monkeypatch):
    monkeypatch.setattr(rujukan.dns.query, "udp", resolver({"malware.wicar.org": dns.rcode.NXDOMAIN}))
    rows = [{"value": "8.8.8.8", "appears": 0}, {"value": "185.220.101.4", "appears": 1}, {"value": "1.1.1.1", "appears": 0}]
    asked = []

    def get(url, params, **more):
        asked.append(httpx.Request("GET", url, params=params))
        return httpx.Response(200, json={"ip": rows}, request=asked[-1])

    monkeypatch.setattr(rujukan.httpx, "get", get)
    assert rujukan.safe_links(CONF["reference"]) == {"https://www.google.com/": True, "https://example.com/": True, "http://malware.wicar.org/data/eicar.com": False}
    assert rujukan.reported(CONF["reference"]) == {"8.8.8.8": False, "1.1.1.1": False, "185.220.101.4": True, "malware.wicar.org": True}
    assert str(asked[0].url).endswith("/api?json=&ip=8.8.8.8&ip=1.1.1.1&ip=185.220.101.4")
    monkeypatch.setattr(rujukan.dns.query, "udp", resolver({"example.com": dns.rcode.SERVFAIL}))
    with pytest.raises(ValueError, match="SERVFAIL"):
        rujukan.safe_links(CONF["reference"])


def test_the_reference_publishers_are_read_by_no_service():
    read = json.dumps(sources()) + (ROOT / "config" / "servis.yaml").read_text(encoding="utf-8")
    assert not [name for name in ("185.228.168.9", "stopforumspam") if name in read]


def test_rates_cross_through_the_krone():
    text = "BASE_CUR;UNIT_MULT;OBS_VALUE\nUSD;0;10\nEUR;0;12.5\nJPY;2;5\n"
    assert rujukan.crossed(text) == pytest.approx({"USD": 1, "EUR": 0.8, "JPY": 200})


def test_an_inside_address_must_be_refused_at_the_public_address(monkeypatch):
    done = SimpleNamespace(returncode=0, stdout="37 passed in 1.0s")
    monkeypatch.setattr(gerbang.subprocess, "run", lambda *args, **more: done)
    assert gerbang.guarded("dns-records", lambda params: {"verdict": "refused"}, CONF) == {"tests_passed": 37, "inside_address": "refused"}
    assert gerbang.guarded("fx-midrate", None, CONF) is None
    with pytest.raises(Failed, match="inside address"):
        gerbang.guarded("dns-records", lambda params: {"verdict": "record_found"}, CONF)
    done.returncode = 1
    with pytest.raises(Failed, match="test_pagar"):
        gerbang.guarded("dns-records", lambda params: {"verdict": "refused"}, CONF)


def test_the_slow_tail_counts_against_the_limit_of_its_kind(monkeypatch):
    async def slow(name, conf):
        return [0.1] * 28 + [4.0, 5.0]

    monkeypatch.setattr(gerbang, "timed", slow)
    assert gerbang.timing("a", True, CONF) == {"requests": 30, "p95_s": 4.0, "max_s": 5.0, "limit_s": 8}
    with pytest.raises(Failed, match="p95 is 4.00 s, the limit is 3 s"):
        gerbang.timing("a", False, CONF)


def test_a_service_that_fails_loses_its_record_and_the_next_one_is_checked(tmp_path):
    def look(name, conf, commit):
        if name == "bad":
            raise Failed("no")
        if name == "lost":
            raise OSError("the network")
        return {"service": name}

    for name in ("bad", "lost"):
        (tmp_path / f"{name}.json").write_text("{}")
    lines = []
    assert gerbang.gate(["bad", "lost", "good"], CONF, "c", tmp_path, look, lines.append) == ["good"]
    assert [path.name for path in tmp_path.iterdir()] == ["good.json"] and "bad: failed: no" in lines


def test_the_queue_keeps_what_was_waiting_and_names_nothing_twice(tmp_path):
    path = tmp_path / "queue.json"
    gerbang.enqueue(path, ["a"])
    gerbang.enqueue(path, ["b", "a"])
    assert queued(path) == ["a", "b"] and list(tmp_path.iterdir()) == [path]


def test_a_release_with_other_code_is_refused(monkeypatch):
    reply = SimpleNamespace(raise_for_status=lambda: SimpleNamespace(json=lambda: {"commit": "abc"}))
    monkeypatch.setattr(gerbang.httpx, "get", lambda *args, **more: reply)
    assert gerbang.released(CONF, git=lambda *args, **more: SimpleNamespace(returncode=0)) == "abc"
    with pytest.raises(Failed, match="deploy first"):
        gerbang.released(CONF, git=lambda *args, **more: SimpleNamespace(returncode=1))


def test_the_code_that_answers_is_listed_and_exists():
    assert all((ROOT / path).exists() for path in CONF["answering_code"])
    assert {"servis", "teras", "config/sumber.yaml"} <= set(CONF["answering_code"])


def test_committed_records_point_at_committed_descriptors():
    for path in (ROOT / CONF["output"]).glob("*.json"):
        record = json.loads(path.read_text(encoding="utf-8"))
        descriptor = ROOT / "rekod" / "yaml" / record["yaml"]["url"].rsplit("/", 1)[1]
        short = any(run.get("short") for run in record["judge"]["runs"])
        assert record["service"] == path.stem and record["passed"] is not short and short == (path.stem in BELOW_THE_MARK)
        assert gerbang.yaml_jana.sha256(descriptor.read_bytes()) == record["yaml"]["sha256"]
        assert yaml.safe_load(descriptor.read_text(encoding="utf-8"))["semantics"]["supported_intents"][0] == record["register"]


def test_scores_are_kept_once_per_service_and_judge(tmp_path):
    sheet, scores = tmp_path / "sheet.json", tmp_path / "scores.json"
    sheet.write_text(json.dumps({"services": {"a": {"rows": [{"ours": text} for text in OURS]}}}))
    held = judge_run() | {"adapter_hash": None}
    scores.write_text(json.dumps({"load_s": 1, "sheet_sha256": gerbang.helaian.hashlib.sha256(sheet.read_bytes()).hexdigest(), "services": {"a": held}}))
    for _ in range(2):
        helaian.keep(sheet, scores, tmp_path / "out", helaian.config())
    (path,) = (tmp_path / "out").iterdir()
    assert len(json.loads(path.read_text())["runs"]) == 1
    assert gerbang.judged("a", tmp_path / "out", OURS)["runs"][0]["passed"] == 10


def test_the_count_is_read_from_a_real_run():
    conf = CONF | {"guard_tests": ["ujian/test_uji_sumber.py"]}
    assert gerbang.guarded("dns-records", lambda params: {"verdict": "refused"}, conf)["tests_passed"] > 5


def test_the_guard_tests_are_every_guard_file():
    assert [ROOT / name for name in CONF["guard_tests"]] == sorted((ROOT / "ujian").glob("test_pagar*.py"), key=lambda path: path.stem)


@pytest.mark.parametrize(("said", "valid"), [
    ("Verify return code: 0 (ok)\nsubject=CN = a\ncrl: not revoked (u, serial 1)", True),
    ("Verify return code: 0 (ok)\nsubject=CN = a\ncrl: none", True),
    ("Verify return code: 0 (ok)\nsubject=CN = a\ncrl: revoked (u, serial 1)", False),
    ("Verify return code: 10 (certificate has expired)\nsubject=CN = a\ncrl: none", False),
])
def test_the_certificate_reference_reads_openssl(monkeypatch, said, valid):
    monkeypatch.setattr(sijil_openssl, "openssl", lambda host: said)
    assert sijil_openssl.valid("a.example") is valid
    monkeypatch.setitem(rujukan.REFERENCES, "SSL_VERIFICATION_CERT", lambda _: dict.fromkeys(intent_specs()["SSL_VERIFICATION_CERT"]["penilai"]["question_keys"], valid))
    found = gerbang.scored_fields(["SSL_VERIFICATION_CERT"], lambda params: {"certificate_valid": valid}, CONF)
    assert found and all(row["reference"] is valid for row in found)
    with pytest.raises(gerbang.Failed):
        gerbang.scored_fields(["SSL_VERIFICATION_CERT"], lambda params: {"certificate_valid": not valid}, CONF)


def test_a_service_that_waits_for_the_named_host_has_the_limit_of_a_sourced_one():
    assert gerbang.sourced("tls-cert", [], CONF) and gerbang.sourced("fx-midrate", ["ecb"], CONF)
    assert not gerbang.sourced("po-check", [], CONF)


def test_the_reference_for_file_hashes_is_computed_from_the_files(monkeypatch):
    keys = intent_specs()["MALWARE_DETECTION_HASH"]["penilai"]["question_keys"]
    assert rujukan.known_files({}) == dict(zip(keys, (True, False), strict=True))
    monkeypatch.setitem(intent_specs()["MALWARE_DETECTION_HASH"]["penilai"], "question_keys", ["ab" * 32])
    with pytest.raises(KeyError):   # a key we hold no file for has no reference
        rujukan.known_files({})
