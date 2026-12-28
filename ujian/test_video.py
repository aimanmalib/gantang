"""The film says nothing that its record of facts does not hold. No media is needed: words, plan and facts are tracked, pictures and sound are not."""
import importlib.util
import json
import re
from pathlib import Path

FILM = Path(__file__).resolve().parent.parent / "video"


def load(name):
    return json.loads((FILM / name).read_text(encoding="utf-8"))


def lay():
    spec = importlib.util.spec_from_file_location("susun", FILM / "susun.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def figures(text):
    return {float(found.replace(",", "")) for found in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}


def allowed(facts):
    """The figures each line may say, worked out from the facts."""
    stock, pool, monitor, judge = facts["inventory"], facts["pool"], facts["monitor"], load("hakim.json")
    reply, test = facts["reply"], facts["validation"]["intents"][0]
    from datetime import datetime
    hours = (datetime.fromisoformat(monitor["hingga"]) - datetime.fromisoformat(monitor["dari"])).total_seconds() // 3600
    day = datetime.fromisoformat(facts["read_at"]).day
    return {"reply": {reply["invoice_total"], reply["expected_amount"], reply["ledger_total"], reply["discrepancy"], reply["invoice_total"] - reply["expected_amount"]},
            "source": {facts["source_reply"]["year"]},
            "table": {day, stock["registered"], stock["active"], stock["waiting"], stock["refused"]},
            "node": {test["passed"], test["graded"]}, "open_pairs": {stock["pairs_by_test"]["inconclusive"]},
            "monitor": {hours, monitor["up"], monitor["pusingan"]},
            "judge": figures(judge["right"]) | figures(judge["wrong"]),
            "replay": {facts["adapters"]["registered"], round(facts["replay"]["seconds"])},
            "pool": {day, pool["sent"], pool["counted"] // 100 * 100, pool["waiting"] // 100 * 100, pool["held"]}}


def wrong(lines, facts):
    may = allowed(facts)
    return {line["id"]: left for line in lines if (left := figures(line["sari"]) - may.get(line["id"], set()))}


def test_every_figure_in_the_words_comes_from_the_facts():
    lines, facts = load("skrip.json")["baris"], load("fakta.json")
    assert wrong(lines, facts) == {}
    changed = [line | {"sari": line["sari"].replace("47 were", "48 were")} for line in lines]
    assert wrong(changed, facts) == {"table": {48}}


def test_the_words_about_the_adapters_and_the_replay_hold():
    facts = load("fakta.json")
    assert set(facts["adapters"]["states"]) == {"pending"}  # "has not decided on any of them yet"
    assert facts["replay"]["lines"][-1].endswith("every figure is the same.")
    assert facts["request"]["cost"]["usd"] == 0.01 and "test" in facts["request"]["cost"]["token"]  # "one cent in test dollars"


def test_the_pictures_are_laid_from_the_same_facts():
    film, module = load("filem.json"), lay()
    shown = json.loads(film["teks"]["facts"])
    again = module.screen(load("fakta.json"), load("rakaman.json"), load("hakim.json"), shown["rows"])
    assert {key: value for key, value in shown.items() if key != "at"} == again


def test_the_film_keeps_to_the_length_the_event_asks_for():
    film = load("filem.json")
    starts = [line["mula"] for line in film["suara"]]
    assert 120 <= film["tempoh"] <= 170 and starts == sorted(starts)
    assert [line["id"] for line in film["suara"]] == [line["id"] for line in load("skrip.json")["baris"]]
