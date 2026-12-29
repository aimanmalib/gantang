"""The inventory of registrations. No network: the node is a dictionary of recorded shapes."""
import datetime as dt
import json

import httpx
import pytest

from teras import inventori
from teras.tetapan import ROOT

CFG = inventori.settings() | {"readers": 2}
WALLET = CFG["wallet"]
READ_AT = "2026-12-27T19:49:41+00:00"


def checked(intent, state, asked=5, passed=0):
    return {"intent_id": intent, "state": state, "basis": "graded", "asked": asked, "answered": asked, "graded": asked, "passed": passed}


def miner(number, slug, status, *tests, wallet=WALLET):
    return {"registration_id": number, "slug": slug, "miner_address": wallet.lower(), "activation_status": status,
            "supported_intents": [row["intent_id"] for row in tests], "validation": list(tests)}


def score(intent, epoch, value, why=""):
    return {"intent_id": intent, "epoch_id": epoch, "score": value, "failure_reason": why, "scored_at": f"epoch {epoch}"}


NODE = {
    "invoice-match": (miner(1, "a", "active", checked("INVOICE", "approved", 5, 4)), [score("INVOICE", 289, 0.2), score("INVOICE", 291, 0.9), score("INVOICE", 290, 0.4)]),
    "tls-cert": (miner(2, "b", "active", checked("CERT", "inconclusive", 0)), []),
    "tx-receipt": (miner(3, "c", "active", checked("TX", "queued", 0), checked("TRANSFER", "rejected", 5, 1)), [score("TX", 291, 0, "timeout")]),
    "url-lists": (miner(4, "d", "rejected", checked("URL", "rejected", 5, 2)), []),
    "route-eta": (miner(5, "e", "pending", checked("ROUTE", "queued", 0)), []),
}


def node(changes=None, listed=(1, 2, 3)):
    held = {**NODE, **(changes or {})}

    def get(path):
        if path == CFG["list"]:
            others = [{"id": "9", "wallet_address": "0x" + "1" * 40, "activation_status": "active"}]
            return others + [{"id": str(n), "wallet_address": WALLET.lower(), "activation_status": "active"} for n in listed]
        for row, scores in held.values():
            if path == CFG["miner"].format(id=row["registration_id"]):
                return {"miner": row}
            if path == CFG["scores"].format(slug=row["slug"]):
                return {"scores": scores}
        raise AssertionError(path)
    return get


def both(**more):
    return inventori.build({name: row["registration_id"] for name, (row, _) in NODE.items()}, node(**more), CFG, READ_AT)


def build(**more):
    return both(**more)[0]


def units(found):
    return {one["nama"]: one for one in found["units"]}


def test_an_undecided_pair_is_claimed_in_the_words_of_the_node():
    one = units(build())["tls-cert"]
    assert (one["dituntut"], one["intent"]) == (True, ["CERT"])
    row = one["pasangan"][0]
    assert (row["ujian_nod"], row["ditanya"], row["dinilai"], row["skor_epoch"]) == ("inconclusive", 0, 0, None)


def test_a_test_under_way_counts_as_queued_and_keeps_the_word_of_the_node():
    found = build(changes={"tls-cert": (miner(2, "b", "active", checked("CERT", "running", 0)), [])})
    one = units(found)["tls-cert"]
    assert (one["dituntut"], one["intent"]) == (True, ["CERT"])
    assert (one["pasangan"][0]["ujian_nod"], one["pasangan"][0]["kata_nod"]) == ("queued", "running")
    assert found["counts"]["pairs_by_test"] == {"approved": 1, "queued": 2, "rejected": 1}
    assert all("kata_nod" not in row for name, other in units(found).items() if name != "tls-cert" for row in other["pasangan"])


@pytest.mark.parametrize("word", ["paused", "", None])
def test_a_word_nobody_knows_stops_the_run(word):
    with pytest.raises(inventori.Refused, match="CERT for tls-cert"):
        build(changes={"tls-cert": (miner(2, "b", "active", checked("CERT", word, 0)), [])})


def test_the_inventory_in_the_repository_uses_the_four_states():
    held = json.loads((ROOT / CFG["file"]).read_text(encoding="utf-8"))
    assert {row["ujian_nod"] for one in held["units"] for row in one["pasangan"]} <= {"approved", "inconclusive", "queued", "rejected"}


def test_a_refused_registration_is_listed_and_not_claimed():
    found = build()
    one = units(found)["url-lists"]
    assert (one["keadaan"], one["dituntut"], one["pasangan"][0]["ujian_nod"]) == ("rejected", False, "rejected")
    assert found["counts"]["active"] == 3 and found["counts"]["refused"] == 1


def test_a_service_below_the_limit_of_the_blind_check_is_active_and_not_claimed():
    held = {name: row["registration_id"] for name, (row, _) in NODE.items()}
    found = inventori.build(held, node(), CFG | {"short": ["invoice-match", "url-lists"]}, READ_AT)[0]
    one, plain = units(found)["invoice-match"], build()["counts"]
    assert (one["keadaan"], one["dituntut"], one["intent"]) == ("active", False, ["INVOICE"]) and one["sebab_tidak_dituntut"] == CFG["short_why"]
    assert "sebab_tidak_dituntut" not in units(found)["url-lists"]
    assert found["counts"] == plain | {"claimed": plain["claimed"] - 1, "claimed_pairs": plain["claimed_pairs"] - 1}


def test_a_refused_intent_of_an_active_service_is_not_claimed():
    one = units(build())["tx-receipt"]
    assert one["intent"] == ["TX"] and [row["intent"] for row in one["pasangan"]] == ["TX", "TRANSFER"]


def test_a_waiting_registration_is_named_and_is_no_unit():
    found = build()
    assert found["waiting"] == {"route-eta": "5 pending"} and "route-eta" not in units(found)


def test_the_counts_add_up():
    assert build()["counts"] == {"registered": 5, "active": 3, "waiting": 1, "refused": 1, "claimed": 3, "claimed_pairs": 3,
                                 "pairs_by_test": {"approved": 1, "inconclusive": 1, "queued": 1, "rejected": 1}}


def test_the_score_of_a_pair_is_the_mean_of_its_epochs_and_the_record_holds_each_one():
    found, scores = both()
    first = units(found)["invoice-match"]["pasangan"][0]
    assert (first["lulus"], first["dinilai"]) == (4, 5)
    assert first["skor_epoch"] == {"purata": 0.5, "bilangan": 3, "epoch_pertama": 289, "epoch_terakhir": 291, "masa_terakhir": "epoch 291"}
    assert scores["services"]["invoice-match"]["INVOICE"] == first["skor_epoch"] | {"skor": {"289": 0.2, "290": 0.4, "291": 0.9}}
    assert [row["skor_epoch"] and row["skor_epoch"]["purata"] for row in units(found)["tx-receipt"]["pasangan"]] == [0, None]
    assert scores["read_at"] == found["read_at"] == READ_AT and scores["services"]["route-eta"] == {"ROUTE": None}


def test_our_own_check_stands_beside_every_pair():
    held = json.loads((ROOT / "rekod" / "gerbang" / "tls-cert.json").read_text(encoding="utf-8"))
    ours = units(build())["tls-cert"]["pasangan"][0]["rekod_gerbang"]
    assert ours["fail"] == "rekod/gerbang/tls-cert.json" and ours["golden_cases"] == held["golden"]["cases"]
    assert ours["judges"] == [{"judge": run["judge"], "passed": run["passed"], "total": run["cases"]} for run in held["judge"]["runs"]]
    assert inventori.gate_record("no-such-service") is None


@pytest.mark.parametrize("listed", [(1, 2), (1, 2, 3, 7)])
def test_a_count_that_differs_from_the_list_of_the_node_is_refused(listed):
    with pytest.raises(inventori.Refused, match="different: [37]$"):
        build(listed=listed)


def test_a_registration_of_another_wallet_is_refused():
    stranger = miner(2, "b", "active", checked("CERT", "approved"), wallet="0x" + "2" * 40)
    with pytest.raises(inventori.Refused, match="another wallet.*tls-cert"):
        build(changes={"tls-cert": (stranger, [])})


def patient(*codes):
    left, waits = list(codes), []
    client = httpx.Client(base_url="https://node.example", transport=httpx.MockTransport(lambda _: httpx.Response(left.pop(0), json={"ok": 1})))
    return inventori.reader(CFG | {"tries": 3, "pause_s": 5}, client, waits.append), waits


def test_a_busy_node_is_asked_again_and_a_silent_one_stops_the_inventory():
    get, waits = patient(429, 503, 200)
    assert get("/x") == {"ok": 1} and waits == [5, 10]
    get, _ = patient(429, 429, 429)
    with pytest.raises(inventori.Refused, match="HTTP 429"):
        get("/x")


def test_only_the_marker_asked_for_is_written(tmp_path):
    inventori.write(*both(), CFG, tmp_path)
    draft, final = (tmp_path / CFG["markers"][kind] for kind in ("draft", "final"))
    assert json.loads(draft.read_text(encoding="utf-8"))["active"] == 3 and not final.exists()
    inventori.write(*both(), CFG, tmp_path, final=True)
    assert final.exists() and json.loads((tmp_path / CFG["score_file"]).read_text(encoding="utf-8")) == both()[1]


def test_the_final_marker_waits_for_its_hour():
    hour = dt.datetime.fromisoformat(CFG["final_from"])
    assert inventori.too_early(CFG, hour - dt.timedelta(seconds=1)) and not inventori.too_early(CFG, hour)


def test_the_committed_inventory_agrees_with_itself():
    found = json.loads((ROOT / CFG["file"]).read_text(encoding="utf-8"))
    assert found["counts"] == inventori.counts(found["units"], found["waiting"], CFG)
    assert found["active_on_node_list"] == found["counts"]["active"]
    assert len({one["why_distinct"] for one in found["units"]}) == len(found["units"])
    short = json.loads((ROOT / CFG["short_from"]).read_text(encoding="utf-8"))["not_claimed"]
    for one in found["units"]:
        assert one["dituntut"] == (one["keadaan"] in CFG["claimed"] and one["nama"] not in short)
        assert all((ROOT / row["rekod_gerbang"]["fail"]).is_file() for row in one["pasangan"] if row["rekod_gerbang"])
