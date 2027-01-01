"""The figures of the README, in both languages, are the figures of the records."""
import asyncio
import copy
import json
import re

import pytest

from app import run
from skrip import readme
from teras import katalog
from teras.tetapan import page

FOUND = readme.records()
TEXTS = {name: (readme.ROOT / name).read_text(encoding="utf-8") for name in readme.FILES}
PAGES = [*readme.FILES, "THIRD_PARTY.md", "CONTRIBUTING.md", "SECURITY.md", "CHANGELOG.md"]


@pytest.mark.parametrize("name", readme.FILES)
def test_the_file_says_what_the_records_say(name):
    assert readme.filled(TEXTS[name], FOUND, readme.FILES[name]) == TEXTS[name], "run: uv run python skrip/readme.py"


@pytest.mark.parametrize("name", readme.FILES)
def test_the_file_has_every_block_once(name):
    assert sorted(block[1] for block in readme.BLOCK.findall(TEXTS[name])) == sorted(readme.BLOCKS)


@pytest.mark.parametrize("name", readme.FILES)
def test_every_registration_has_its_row(name):
    lines = [line for line in TEXTS[name].splitlines() if line.startswith("| **`")]
    numbers = {re.search(r"\[(\d+)\]", line)[1] for line in lines}
    assert len(lines) == len(numbers) == FOUND["counts"]["registered"]
    assert numbers == {one["id"] for one in FOUND["units"]} | {said.split()[0] for said in FOUND["waiting"].values()}


@pytest.mark.parametrize("language", ["en", "ms"])
def test_another_inventory_gives_another_text(language):
    other = copy.deepcopy(FOUND)
    other["counts"] |= {"active": 901, "waiting": 902, "refused": 903, "registered": 904}
    other["counts"]["pairs_by_test"] = {"approved": 905, "inconclusive": 906}
    other["read_at"] = "2026-12-31T12:34:00+08:00"
    said = readme.node(other, language)
    assert all(str(number) in said for number in range(901, 907)) and "2026, 04:34 UTC" in said
    assert "904" in readme.headline(other, language)


@pytest.mark.parametrize(("state", "word"), [("approved", "approved, 3 of 5"), ("rejected", "refused, 3 of 5"), ("inconclusive", "inconclusive, 6 asked"),
                                             ("queued", "queued"), ("running", "being tested"), ("waiting", "waiting")])
def test_the_word_of_the_node_is_kept(state, word):
    row = {"ujian_nod": "queued", "kata_nod": "running"} if state == "running" else {"ujian_nod": state}
    assert readme.tested({**row, "lulus": 3, "dinilai": 5, "ditanya": 6}, "en") == word


@pytest.mark.parametrize("language", ["en", "ms"])
def test_a_pair_under_test_counts_as_undecided_and_a_refused_one_is_named(language):
    other = copy.deepcopy(FOUND)
    for one in other["units"]:
        for row in one["pasangan"]:
            row["ujian_nod"] = "approved"
    other["counts"]["pairs_by_test"] = {"queued": 341, "rejected": 1}
    assert "341" in readme.node(other, language) and "`X_GENERAL`" not in readme.node(other, language)
    name = next(one for one in other["units"] if one["keadaan"] == "active")
    name["pasangan"].append(name["pasangan"][0] | {"intent": "X_GENERAL", "ujian_nod": "rejected"})
    assert readme.node(other, language).endswith(f": `X_GENERAL` (`{name['nama']}`).")


def test_questions_asked_in_an_undecided_test_are_counted():
    other = copy.deepcopy(FOUND)
    row = next(row for one in other["units"] if one["keadaan"] == "active" for row in one["pasangan"] if row["ujian_nod"] != "rejected")
    before = sum(pair["ditanya"] for one in other["units"] if one["keadaan"] == "active" for pair in one["pasangan"]
                 if pair["ujian_nod"] == "inconclusive" and pair is not row)
    row |= {"ujian_nod": "inconclusive", "ditanya": 777}
    assert f"with {before + 777} questions asked" in readme.node(other, "en")


def test_a_case_that_went_wrong_shows_in_the_sum():
    other = copy.deepcopy(FOUND)
    record = other["units"][0]["pasangan"][0]["rekod_gerbang"]
    total = sum(pairs[0]["rekod_gerbang"]["golden_correct"] for _, _, pairs in readme.rows(FOUND))
    record["golden_correct"] -= 1
    assert f" {total - 1} came out right" in readme.checks(other, "en")


def test_a_judge_run_below_the_mark_is_named():
    judges = [{"judge": "adapter 7", "passed": 7, "total": 10}, {"judge": "adapter 8", "passed": 8, "total": 10}]
    record = {"golden_correct": 12, "golden_cases": 12, "judges": judges}
    assert readme.checked(record, "en") == "12 of 12 cases; adapter 7 7/10 (below my mark of 8), adapter 8 8/10"


@pytest.mark.parametrize("name", readme.FILES)
def test_the_check_is_called_the_latest_one(name):
    """The records hold the newest run, which is often later than the registration: the column must not claim the opposite."""
    language = readme.FILES[name]
    heading = readme.table(FOUND, language).splitlines()[0].split("|")[-2].strip()
    assert heading == {"en": "My latest check", "ms": "Semakan terakhir saya"}[language]
    assert heading in TEXTS[name] and f"- **{heading}** " in TEXTS[name]
    assert not re.search(r"check(?:s|ed)? before (?:the )?registration|semakan (?:\w+ )?sebelum (?:pen)?daftar", TEXTS[name], re.I)


@pytest.mark.parametrize("language", ["en", "ms"])
def test_the_times_of_the_checks_are_the_oldest_and_the_newest_run(language):
    other = copy.deepcopy(FOUND)
    held = [one["pasangan"][0]["rekod_gerbang"] for one in other["units"]]
    held[3]["checked_at"], held[5]["checked_at"] = "2025-02-03T04:05:06Z", "2028-07-08T09:10:11Z"
    said = readme.checks(other, language)
    assert said.index("2025, 04:05") < said.index("2028, 09:10")


def test_check_reports_a_figure_that_was_typed_and_a_run_repairs_it(tmp_path, monkeypatch, capsys):
    copied = tmp_path / "README.md"
    copied.write_text(TEXTS["README.md"].replace(f"{FOUND['counts']['active']} active", "99 active"), encoding="utf-8")
    monkeypatch.setattr(readme, "FILES", {str(copied): "en"})
    assert readme.main(["--check"]) == 1 and "99 active" in copied.read_text(encoding="utf-8")
    assert "not what the records say" in capsys.readouterr().out
    assert readme.main([]) == 0 and copied.read_text(encoding="utf-8") == TEXTS["README.md"]
    assert readme.main(["--check"]) == 0


def test_both_languages_have_every_word():
    for name, words in readme.WORDS.items():
        if name != "note":
            assert set(words) == {"en", "ms"}, name
    assert set(readme.WORDS["tests"]["en"]) == set(readme.WORDS["tests"]["ms"])


@pytest.mark.parametrize("name", PAGES)
def test_every_file_that_is_linked_exists(name):
    text = (readme.ROOT / name).read_text(encoding="utf-8")
    for target in re.findall(r"""(?:\]\(|(?:href|src)=")([^)"#]+)""", text):
        assert "://" in target or (readme.ROOT / target).exists(), f"{name}: {target}"


def test_the_example_is_answered_as_the_readme_says():
    service = page()["first_service"]
    question = next(group[service] for group in page()["groups"].values() if service in group)
    text = TEXTS["README.md"]
    assert f"/m/{service} " in text and f"'question={question}'" in text and f"'question={question}'" in TEXTS["README.ms.md"]
    assert f"\n> {asyncio.run(run(katalog.live()[service], {'question': question}, None))['answer']}\n" in text


def test_the_event_and_the_track_are_named():
    assert all("Telegraph Season II Hackathon: Part 2" in text and "Miners / Providers" in text for text in TEXTS.values())


def test_both_languages_link_the_same_film_near_the_live_page():
    films = []
    for text in TEXTS.values():
        line, = [one for one in text.splitlines() if "https://youtu.be/" in one]
        head = text.splitlines()[:25]
        assert line in head and any("Live" in one and "https://gantang.aimanmalib.com" in one for one in head)
        films += re.findall(r"https://youtu\.be/([\w-]{11})(?![\w-])", line)
    assert len(films) == len(TEXTS) and len(set(films)) == 1


def test_the_mark_of_the_page_is_the_logo():
    drawn = [re.sub(r"^<svg[^>]*>", "", (readme.ROOT / name).read_text(encoding="utf-8")) for name in ("brand/logo.svg", "laman/aset/tanda.svg")]
    assert drawn[0] == drawn[1]


def test_words_of_the_file_are_json():
    assert json.loads((readme.ROOT / "config" / "readme.json").read_text(encoding="utf-8")) == readme.WORDS


@pytest.mark.parametrize("language", ["en", "ms"])
def test_the_blind_check_names_who_fell_short_and_counts_each_round(language):
    other = copy.deepcopy(FOUND)
    held = {"right": 2, "rounds": [{"right": 1}]}
    other["blind"] = {"needed": 4, "services_passed": 0, "not_claimed": ["alpha"], "services": [held | {"of": 5}],
                      "rounds": [{"round": n, "services": 1, "questions": 5, "right": n, "from": "2026-12-28T12:00:00+00:00"} for n in (1, 2)]}
    said = readme.blind(other, language)
    assert "`alpha`" in said and all(figure in said for figure in ({"en": ("1 of 5", "2 of 5", "0 of 1"), "ms": ("1 daripada 5", "2 daripada 5", "0 daripada 1")}[language]))
    seen = {"en": "not fully blind", "ms": "tidak buta sepenuhnya"}[language]
    assert seen not in said and seen not in readme.blind({**other, "blind": other["blind"] | {"titles_seen_from_round": 3}}, language)
    assert seen in readme.blind({**other, "blind": other["blind"] | {"titles_seen_from_round": 2}}, language)
    other["blind"]["not_claimed"] = []
    assert "`" not in readme.blind(other, language)
