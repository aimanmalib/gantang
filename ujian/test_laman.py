"""The catalogue page: complete in both languages, true to the catalogue and to the network's verdicts, and safe to put on the public address."""
import json
import re
import shutil
import struct
import subprocess
import sys
import zlib
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import create_app
from skrip.lalu_telegraph import opening, shorten
from teras import inventori, katalog, laman, pantau, papan, tetapan
from teras.daftar import Records

ROOT = Path(__file__).resolve().parent.parent
LANGUAGES = tetapan.page()["languages"]
VOID = {"meta", "link", "path", "input", "img", "br"}


class Reader(HTMLParser):
    """Visible text, tags with their attributes, and whether every tag is closed in order."""
    def __init__(self, text):
        super().__init__()
        self.words, self.tags, self.open, self.wrong = [], [], [], []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        if tag not in VOID:
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def handle_endtag(self, tag):
        if not self.open or self.open.pop() != tag:
            self.wrong.append(tag)

    def handle_data(self, data):
        if data.strip() and self.open[-1:] not in (["script"], ["style"]):
            self.words.append(data.strip())

    def every(self, tag, **wanted):
        return [attrs for name, attrs in self.tags if name == tag and all(attrs.get(key.rstrip("_")) == value for key, value in wanted.items())]


def row(service, status, *states):
    return {"service": service, "registration_id": 7000, "activation_status": status, "at": "2026-12-27T01:00:00+00:00",
            "intents": [{"intent_id": f"I{number}", "state": state} for number, state in enumerate(states)]}


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app()) as found:
        yield found


@pytest.fixture(scope="module")
def pages(client):
    return {language: client.get(path).text for language, path in LANGUAGES.items()}


@pytest.mark.parametrize("name", sorted(path.name for path in (ROOT / "laman").glob("*.html")))
def test_a_template_holds_no_words_of_its_own(name):
    text = (ROOT / "laman" / name).read_text(encoding="utf-8")
    assert re.search(r"\w", re.sub(laman.SLOT, "", " ".join(Reader(text).words))) is None
    spoken = re.findall(r'(?:aria-label|title|alt|placeholder)="([^"]*)"', text)
    assert all(laman.SLOT.fullmatch(value) for value in spoken), spoken


def test_the_languages_hold_the_same_words():
    def shape(value):
        return {key: shape(item) for key, item in value.items()} if isinstance(value, dict) else sorted(re.findall(r"\{\w+\}", value))
    held = [laman.words(language) for language in LANGUAGES]
    assert len(held) == 2 and shape(held[0]) == shape(held[1])
    assert all(text.strip() for words in held for part in ("ui", "groups") for text in words[part].values())
    assert all(item["title"] and item["does"] for words in held for item in words["services"].values())
    same = [key for key, text in held[0]["ui"].items() if text == held[1]["ui"][key]]
    assert same == ["brand"], "left untranslated"


def test_every_service_and_reserve_has_a_place_words_and_a_question():
    placed = [name for held in tetapan.page()["groups"].values() for name in held]
    everything = {entry["name"] for entry in tetapan.services() + tetapan.reserves()}
    assert len(placed) == len(set(placed)) and set(placed) == everything
    assert all(question.strip() for held in tetapan.page()["groups"].values() for question in held.values())
    for language in LANGUAGES:
        assert set(laman.words(language)["services"]) == everything
        assert set(laman.words(language)["groups"]) == set(tetapan.page()["groups"])


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_page_lists_what_is_live(pages, language):
    read, live = Reader(pages[language]), katalog.live()
    assert not read.wrong and not read.open and "{{" not in pages[language]
    assert read.every("html")[0]["lang"] == language
    assert sorted(attrs["data-name"] for attrs in read.every("details", class_="row")) == sorted(live)
    assert sorted(attrs["value"] for attrs in read.every("option")) == sorted(live)
    names = [attrs["id"] for _, attrs in read.tags if "id" in attrs]
    assert len(names) == len(set(names))
    assert {attrs["href"][1:] for attrs in read.every("a") if attrs["href"].startswith("#")} <= set(names)
    ui = laman.words(language)["ui"]
    assert "Telegraph" in ui["direct"] and ui["direct"].split(".")[0] in pages[language]


def colours(png):
    """How often each colour occurs in an 8-bit PNG without interlace."""
    width, height, depth, kind, _, _, interlace = struct.unpack(">IIBBBBB", png[16:29])
    assert (depth, interlace) == (8, 0) and kind in (2, 6)
    at, packed, step = 8, b"", 3 if kind == 2 else 4
    while at < len(png):
        size, name = struct.unpack(">I4s", png[at:at + 8])
        packed += png[at + 8:at + 8 + size] if name == b"IDAT" else b""
        at += size + 12
    raw, line, above, count = zlib.decompress(packed), width * step, bytearray(width * step), Counter()
    for row in range(height):
        start = row * (line + 1)
        rule, now = raw[start], bytearray(raw[start + 1:start + 1 + line])
        for i in range(line) if rule else ():
            left, up, corner = now[i - step] if i >= step else 0, above[i], above[i - step] if i >= step else 0
            if rule == 4:
                far = abs(up - corner), abs(left - corner), abs(left + up - 2 * corner)  # how far left, up and corner are from the guess
                add = (left, up, corner)[far.index(min(far))]
            else:
                add = (0, left, up, (left + up) // 2)[rule]
            now[i] = (now[i] + add) & 255
        count.update(bytes(now[i:i + 3]).hex() for i in range(0, line, step))
        above = now
    return count


def test_the_preview_picture_shows_the_measure_with_grain():
    found = colours((ROOT / "laman" / "aset" / "og.png").read_bytes())
    scene = (ROOT / "laman" / "aset" / "sukat.js").read_text()
    wood = re.search(r"WOOD = \[(.+?)\]", scene)[1]
    grain = re.search(r"approved: \[(.+?)\]", scene)[1]
    for name, tones, least in (("wood", wood, 5000), ("grain", grain, 5000)):
        seen = sum(found[tone] for tone in re.findall(r"#(\w{6})", tones))
        assert seen >= least, f"{name}: {seen} pixels"


def test_the_preview_needs_no_script_and_every_file_answers(client, pages):
    read = Reader(pages["en"])
    meta = {attrs.get("property") or attrs.get("name"): attrs.get("content") for attrs in read.every("meta")}
    base = tetapan.registration()["public_base"]
    assert meta["og:title"] and meta["twitter:card"] == "summary_large_image" and meta["og:image"].startswith(f"{base}/aset/og.png")
    picture = client.get(meta["og:image"].removeprefix(base))
    assert picture.headers["content-type"] == "image/png" and picture.content[:4] == b"\x89PNG" and len(picture.content) <= 300 * 1024
    linked = [attrs["href"] for attrs in read.every("link") if attrs["rel"] in ("icon", "stylesheet", "preload")]
    linked += [attrs["src"] for attrs in read.every("script") if "src" in attrs]
    assert len(linked) == 5
    for address in linked:
        assert client.get(address).status_code == 200, address
    assert client.get("/favicon.ico").headers["content-type"].startswith("image/svg")
    robots = client.get("/robots.txt").text
    assert "Allow: /" in robots and "Disallow" not in robots


def test_a_stylesheet_names_only_files_that_exist():
    named = re.findall(r'url\("([^"]+)"\)', (ROOT / "laman" / "aset" / "gaya.css").read_text(encoding="utf-8"))
    assert named and set(named) <= set(laman.assets())


@pytest.mark.parametrize("path", ["/aset/none.css", "/aset/../app.py", "/aset/%2e%2e/%2e%2e/config/daftar.yaml", "/aset//etc/passwd"])
def test_only_the_page_s_own_files_are_served(client, path):
    assert client.get(path).status_code == 404


def test_the_policy_allows_this_address_only(client):
    policy = client.get("/").headers["content-security-policy"]
    assert "default-src 'none'" in policy and "unsafe" not in policy and "http" not in policy and "*" not in policy


def test_the_example_is_what_the_service_answers(client, pages):
    first = tetapan.page()["first_service"]
    data = json.loads(re.search(r'id="data">(.*?)</script>', pages["en"], re.S)[1])
    question = next(service["ask"] for service in data["services"] if service["name"] == first)
    assert data["first"] == first and data["sample"] == client.get(f"/m/{first}", params={"question": question}).json()
    assert data["sample"]["confidence"] > .9


def test_text_from_outside_never_becomes_markup():
    services, evil = katalog.live(), "</script><img src=x>"
    board = papan.board({name: row(name, "active", "approved") for name in services}, "2026-12-27T01:00:00+00:00")
    text = laman.render(services, board, "en", {"answer": evil})
    assert evil not in text and "<img" not in text
    assert laman.fill("set", {"key": "m", "set_title": evil, "amount": "", "items": ""}).count("<img") == 0


# --- verdicts ----------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("status, states, expected", [
    ("active", ["approved"], "approved"), ("pending", ["approved"], "approved"), ("active", ["queued", "approved"], "approved"),
    ("active", ["inconclusive"], "active"), ("pending", ["queued"], "waiting"), ("pending", ["running"], "waiting"),
    ("rejected", ["rejected"], "refused"), ("rejected", ["approved", "rejected"], "refused"), ("unknown_id", [], "unregistered")])
def test_the_state_says_what_the_network_said(status, states, expected):
    assert papan.state(row("a", status, *states)) == expected


def test_the_page_shows_the_newest_reading(tmp_path, monkeypatch):
    names = sorted(katalog.live())
    published = tmp_path / "status.json"
    monkeypatch.setenv("GANTANG_STATUS", str(published))
    with TestClient(create_app()) as client:
        papan.publish(published, {name: row(name, "pending", "queued") for name in names}, "2026-12-27T01:00:00+00:00")
        text = client.get("/").text
        assert "2026-12-27 01:00 UTC" in text and f'<li data-state="waiting"><b>{len(names)}</b>' in text and 'data-state="approved"' not in text
        papan.publish(published, {name: row(name, "active", "approved") for name in names[1:]}, "2026-12-27T01:10:00+00:00")
        assert "2026-12-27 01:10 UTC" in client.get("/").text  # the same address again, after a newer reading
        text = client.get("/ms/").text
        assert "2026-12-27 01:10 UTC" in text and f'<li data-state="approved"><b>{len(names) - 1}</b>' in text and '<li data-state="unregistered"><b>1</b>' in text


@pytest.mark.parametrize("content", [None, "", "{", "[]", '{"read_at": "", "services": {}}', '{"services": {}}'])
def test_without_a_readable_file_the_committed_record_is_used(tmp_path, content):
    published, record = tmp_path / "status.json", tmp_path / "status.jsonl"
    record.write_text("\n".join(json.dumps(row("a", status, state)) for status, state in (("pending", "queued"), ("active", "approved"))))
    if content is not None:
        published.write_text(content)
    assert papan.load(published, record) == papan.board({"a": row("a", "active", "approved")}, "2026-12-27T01:00:00+00:00")


def test_the_watcher_publishes_what_it_read(tmp_path):
    records, status, board = Records(tmp_path / "daftar.jsonl"), tmp_path / "status.jsonl", tmp_path / "data" / "status.json"
    records.add(kind="result", service="fx-midrate", action="register", registration_id=812, sha="0x1", intents=["FX_NOW_EUR"], url="u", tx="t")

    def busy(path):
        raise pantau.Skip("429")

    def answer(path):
        rows = {"intents": [{"intent_id": "FX_NOW_EUR", "state": "approved"}]} if path.endswith("/validation") else {"miner": {}}
        return 200, {"activation_status": "active"} | rows
    pantau.poll(records, status, get=busy, out=lambda line: None, board=board)
    assert not board.exists()  # nothing was read, so nothing is called a new reading
    pantau.poll(records, status, get=answer, out=lambda line: None, board=board)
    held = json.loads(board.read_text())
    assert held["services"] == {"fx-midrate": {"id": 812, "state": "approved", "intents": {"FX_NOW_EUR": "approved"}}} and held["read_at"]
    assert [path.name for path in board.parent.iterdir()] == ["status.json"]


# --- the image ---------------------------------------------------------------------------------------------------------------------


def test_the_page_is_made_with_only_the_files_of_the_image(tmp_path):
    kept = [line[1:].strip("/") for line in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines() if line.startswith("!")]
    assert "teras" in kept and "skrip" not in kept
    for name in kept:
        if (ROOT / name).is_dir():
            shutil.copytree(ROOT / name, tmp_path / name, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copy(ROOT / name, tmp_path / name)
    code = ("from fastapi.testclient import TestClient; from app import create_app\n"
            "with TestClient(create_app()) as client: print([client.get(path).status_code for path in ('/', '/ms/', '/healthz')])")
    done = subprocess.run([sys.executable, "-W", "ignore", "-c", code], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert done.stdout.strip() == "[200, 200, 200]", done.stderr[-600:]


# --- figures of the inventory, the film and the use through the network ------------------------------------------------------------


def shown(text):
    return " ".join(" ".join(Reader(text).words).split())


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_page_counts_what_the_inventory_counts(pages, language, monkeypatch):
    held = json.loads((ROOT / "rekod" / "inventori.json").read_text(encoding="utf-8"))
    ui, services = laman.words(language)["ui"], katalog.live()

    def expected(record):
        count = record["counts"]
        figures = {"count": count["registered"], "inventory_active": count["active"], "claimed": count["claimed"]}
        return ui["lede"].format(**figures), ui["states_text"].partition("{time} UTC. ")[2].format(**figures, inventory_time=laman.moment(record["read_at"]))
    assert all(part in shown(pages[language]) for part in expected(held))
    other = held | {"read_at": "2026-12-30T04:05:06+00:00", "counts": held["counts"] | {"registered": 903, "active": 902, "claimed": 901}}
    read = laman._record
    monkeypatch.setattr(laman, "_record", lambda name: other if name.endswith("inventori.json") else read(name))
    board = papan.board({name: row(name, "active", "approved") for name in services}, "2026-12-27T01:00:00+00:00")
    text = shown(laman.render(services, board, language, {}))
    assert all(part in text and "90" in part for part in expected(other))


def test_the_page_reads_the_file_that_the_inventory_writes():
    assert tetapan.page()["inventory_record"] == inventori.settings()["file"]


def test_the_film_is_the_one_in_the_readme(pages):
    film = tetapan.page()["film"]
    for name in ("README.md", "README.ms.md"):  # linked once, with its length, where a reader sees it first
        whole = (ROOT / name).read_text(encoding="utf-8")
        line = next(line for line in whole.splitlines()[:25] if "▶" in line)
        assert f"{film['minutes']} min {film['seconds']} s]({film['url']})" in line and re.findall(r"https://youtu\.be/[\w-]+", whole) == [film["url"]]
    for text in pages.values():
        assert [attrs["href"] for attrs in Reader(text).every("a", class_="film")] == [film["url"]]
        assert f"{film['minutes']} min {film['seconds']} s" in shown(text)


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_requests_through_the_network_are_shown_as_our_own_use(pages, language):
    held, text, ui = json.loads((ROOT / "rekod" / "telegraph.json").read_text(encoding="utf-8")), shown(pages[language]), laman.words(language)["ui"]
    ids = [request["id"] for request in held["requests"]]
    assert sorted(ids) == sorted(tetapan.page()["through"]["shown"]) and set(ids) == set(laman.words(language)["through"])
    assert len(Reader(pages[language]).every("li", class_="paid")) == len(ids) < held["made"]
    assert ui["through_text"].format(made=held["made"], shown=len(ids), hidden=held["made"] - len(ids)) in text
    for request in held["requests"]:
        assert all(part in text for part in (request["receipt"], request["question"], request["answer"], laman.words(language)["through"][request["id"]]))
        assert re.fullmatch(r"0x[0-9a-f]{64}", request["receipt"])
    own = [request["own_service"] for request in held["requests"] if request["own_service"]]
    assert set(own) <= set(katalog.live()) and all(ui["through_own"].format(name=name) in text for name in own)
    assert text.count(ui["through_other"]) == len(ids) - len(own)


def test_the_record_of_requests_names_no_other_team():
    def record(name, miner, day):
        return {"id": name, "date_utc": f"2026-12-{day}T00:00:00+00:00", "input": {"question": "Q?"} | ({"miner": miner} if miner else {}),
                "result": 'Yes. example.com has 1.5 of it. More here. {"a": 1}', "answered_by": "Rival One (id 1)", "cost": {"usd": .01, "receipt": "0x1"}}
    found = shorten([record("a", "gantang-tvl", 24), record("b", "rival-two", 25), record("c", None, 26)], ["a", "b"])
    assert found["made"] == 3 and [(row["id"], row["own_service"]) for row in found["requests"]] == [("b", None), ("a", "tvl")]
    assert "ival" not in json.dumps(found) and found["requests"][0]["answer"] == "Yes. example.com has 1.5 of it."
    assert opening('No value. {"a": 1}') == "No value."


# --- three sets --------------------------------------------------------------------------------------------------------------------


def test_shared_intents_are_counted(monkeypatch, pages):
    assert laman.shared_intents() == 0 and "Shared intents: 0." in pages["en"]
    held = tetapan.intent_sets()
    monkeypatch.setattr(laman, "intent_sets", lambda: held | {"K": held["K"] + held["A"][:2]})
    assert laman.shared_intents() == 2
