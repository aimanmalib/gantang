"""The node's epoch scores: the mean of a pair, the record, and the README, the page and the inventory that repeat it. No network."""
import copy
import json
import re
from html import escape

import pytest

from skrip import readme, skor_nod
from teras import inventori, katalog, laman, papan, skor
from teras.tetapan import ROOT, intents_of, page, services

CFG = inventori.settings()
HELD = json.loads((ROOT / CFG["score_file"]).read_text(encoding="utf-8"))
FOUND = readme.records()
PAIRS = [(name, intent, found) for name, held in HELD["services"].items() for intent, found in held.items()]


def rows(scores, intent="A"):
    """Rows of /scores in no order, with fields of the node that are not kept."""
    return [{"intent_id": intent, "epoch_id": epoch, "score": value, "scored_at": f"t{epoch}", "rank": 7, "failure_reason": ""} for epoch, value in scores.items()]


def test_only_the_newest_epochs_count():
    found = skor.summary(rows({epoch: 1 if epoch > 292 else 0 for epoch in (303, 290, 292, *range(293, 303), 291)}), 10)
    assert (found["purata"], found["bilangan"], found["epoch_pertama"], found["epoch_terakhir"], found["masa_terakhir"]) == (1, 10, 294, 303, "t303")


def test_a_missing_epoch_is_left_out_and_is_not_a_zero():
    found = skor.summary(rows({300: 0.9, 302: None, 305: 0.6}), 10)
    assert (found["purata"], found["bilangan"], found["epoch_pertama"], found["epoch_terakhir"]) == (0.75, 2, 300, 305)
    assert skor.summary(rows({300: 1, 301: 0}), 10)["purata"] == 0.5, "a score of 0 counts"


def test_a_pair_without_a_score_has_none():
    assert skor.summary([], 10) is None and skor.summary(rows({300: None}), 10) is None
    miner = {"slug": "team-one", "supported_intents": ["A", "B"], "validation": [{"intent_id": "C"}]}
    first = ("one", miner, rows({300: 0.4}) + rows({300: 1}, "B") + rows({300: 1}, "Z"))
    held = skor.record([first, ("two", {"slug": "team-two", "supported_intents": ["A"]}, None)], CFG, "node", "now")
    assert {intent: found and found["purata"] for intent, found in held["services"]["one"].items()} == {"A": 0.4, "B": 1, "C": None}
    assert held["services"]["two"] == {"A": None} and skor.of(held, "three", "A") is None and skor.of(held, "one", "Z") is None
    assert held["slugs"] == {"one": "team-one", "two": "team-two"}
    assert "rank" not in json.dumps(held)


def test_the_record_names_the_slug_under_which_the_node_lists_each_service():
    registered = {entry["name"]: entry["slug"] for entry in services()}
    assert set(HELD["slugs"]) == set(HELD["services"]) and "{slug}" in HELD["source"]
    assert HELD["slugs"] == {name: registered[name] for name in HELD["services"]}


def test_every_mean_of_the_record_is_the_mean_of_the_scores_beside_it():
    assert any(found for _, _, found in PAIRS)
    for name, intent, found in PAIRS:
        if found:
            epochs = [int(epoch) for epoch in found["skor"]]
            assert found["purata"] == round(sum(found["skor"].values()) / len(epochs), 4), (name, intent)
            assert (len(epochs), min(epochs), max(epochs)) == (found["bilangan"], found["epoch_pertama"], found["epoch_terakhir"]) and len(epochs) <= HELD["newest"]


def test_the_inventory_repeats_the_record():
    held = json.loads((ROOT / CFG["file"]).read_text(encoding="utf-8"))
    assert skor.join(copy.deepcopy(held), HELD) == held, "run: uv run python skrip/skor_nod.py"
    named = {one["nama"] for one in held["units"]} | set(held["waiting"])
    assert set(HELD["services"]) == named


def cells(text):
    """{service: the cell of the node's score}."""
    return {re.search(r"`([^`]+)`", line)[1]: line.split(" | ")[4] for line in text.splitlines() if line.startswith("| **`")}


@pytest.mark.parametrize("name", readme.FILES)
def test_the_table_of_the_readme_gives_every_mean_and_runs_from_high_to_low(name):
    shown = cells((ROOT / name).read_text(encoding="utf-8"))
    assert set(shown) == set(HELD["services"])
    means = []
    for service, cell in shown.items():
        wanted = [found for found in HELD["services"][service].values()]
        assert re.findall(r"\d\.\d\d \(\d+\)", cell) == [f"{one['purata']:.2f} ({one['bilangan']})" for one in wanted if one], service
        assert len(cell.split("<br>")) == len(wanted)
        have = [one["purata"] for one in wanted if one]
        means.append(sum(have) / len(have) if have else -1)
    assert means == sorted(means, reverse=True)


@pytest.mark.parametrize("language", ["en", "ms"])
def test_the_sentence_counts_the_pairs_again(language):
    other = copy.deepcopy(FOUND)
    active = [one for one in other["units"] if one["keadaan"] == "active"]
    for held in other["scores"]["services"].values():
        for intent in held:
            held[intent] = None
    values = {active[0]["nama"]: 0.496, active[1]["nama"]: 0.494, active[2]["nama"]: 0.1}   # the first is printed as 0.50
    for name, mean in values.items():
        intent = next(iter(other["scores"]["services"][name]))
        other["scores"]["services"][name][intent] = {"purata": mean, "bilangan": 4, "epoch_pertama": 401, "epoch_terakhir": 404}
    said, pairs = readme.scores(other, language), sum(len(one["pasangan"]) for one in active)
    wanted = {"en": [f"3 of {pairs} pairs", "1 with a mean of 0.5 or more and 2 below", "401 to 404"],
              "ms": [f"3 daripada {pairs} pasangan", "1 dengan purata 0.5 atau lebih dan 2 di bawahnya", "401 hingga 404"]}[language]
    assert all(part in said for part in wanted), said
    first = [line for line in readme.table(other, language).splitlines() if line.startswith("| **`")][:3]
    assert [re.search(r"`([^`]+)`", line)[1] for line in first] == list(values)


@pytest.mark.parametrize("language", ["en", "ms"])
def test_the_page_shows_the_mean_of_every_service_from_the_same_record(language):
    assert page()["score_record"] == CFG["score_file"]
    services, text = katalog.live(), laman.words(language)["ui"]
    shown = laman.render(services, papan.board({}, HELD["read_at"]), language, {})
    parts = {re.match(r'data-name="([^"]+)"', part)[1]: part for part in shown.split('<details class="row" ')[1:]}
    for name, service in services.items():
        for intent in intents_of(service.entry):
            found = skor.of(HELD, name, intent)
            said = text["score_none"] if found is None else text["score_line"].format(
                mean=f"{found['purata']:.2f}", epochs=found["bilangan"], first=found["epoch_pertama"], last=found["epoch_terakhir"])
            lead = f"<code>{intent}</code>: " if len(intents_of(service.entry)) > 1 else f"<dt>{escape(text['row_score'])}</dt><dd>"
            assert lead + escape(said) in parts[name], (name, intent)
    assert escape(text["score_text"].format(newest=HELD["newest"], score_time=laman.moment(HELD["read_at"]))) in shown


def test_a_new_reading_changes_the_scores_and_nothing_else(tmp_path):
    before = json.loads((ROOT / CFG["file"]).read_text(encoding="utf-8"))
    one = before["units"][0]
    inventori.put(tmp_path / CFG["file"], inventori.as_text(before))
    miner = {"slug": "s", "supported_intents": one["intent"]}

    def get(path):
        return {"miner": miner} if path == CFG["miner"].format(id=one["id"]) else {"scores": rows({500: 0.123}, one["intent"][0])}
    skor_nod.refresh({one["nama"]: one["id"]}, get, CFG, tmp_path, "later")
    after, held = (json.loads((tmp_path / CFG[key]).read_text(encoding="utf-8")) for key in ("file", "score_file"))
    assert after["units"][0]["pasangan"][0]["skor_epoch"]["purata"] == 0.123 and held["read_at"] == "later"
    for found in (before, after):
        for unit in found["units"]:
            for row in unit["pasangan"]:
                row["skor_epoch"] = None
    assert before == after
