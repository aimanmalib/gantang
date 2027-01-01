"""The catalogue page: laman/*.html filled with the words of mesej/<language>.json, the catalogue and the network's verdicts.

The page is complete without a script. laman/aset/ adds the measure (sukat.js) and the direct call (laman.js).
A value written {{name}} in a template is escaped; {{{name}}} is markup made here.
"""
import datetime as dt
import hashlib
import json
import mimetypes
import os
import re
from collections import Counter
from functools import cache
from html import escape

from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response

from teras import papan, repoawam, skor
from teras.tetapan import ROOT, intent_sets, intents_of, limits, page, registration

PAGE = ROOT / "laman"
SLOT = re.compile(r"\{\{\{(\w+)\}\}\}|\{\{(\w+)\}\}")
POLICY = ("default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self'; connect-src 'self'; form-action 'self'; "
          "base-uri 'none'; frame-ancestors 'none'")
# Words the scripts need after the page has loaded.
SCRIPT_WORDS = ("ask", "asking", "reply_live", "confidence", "sources", "no_sources", "limits", "raw", "read_at", "error_empty", "error_long",
                "error_network", "copy", "copied")


@cache
def words(language):
    return json.loads((ROOT / "mesej" / f"{language}.json").read_text(encoding="utf-8"))


@cache
def template(name):
    return (PAGE / f"{name}.html").read_text(encoding="utf-8")


def fill(name, values):
    def put(slot):
        return str(values[slot[1]]) if slot[1] else escape(str(values[slot[2]]))
    return SLOT.sub(put, template(name))


@cache
def assets():
    """File name -> (bytes, media type, first characters of its hash). The hash is part of the address, so a file may be kept for good."""
    found = {}
    for path in sorted((PAGE / "aset").rglob("*")):
        if path.is_file():
            data = path.read_bytes()
            kind = "font/woff2" if path.suffix == ".woff2" else mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            found[path.relative_to(PAGE / "aset").as_posix()] = (data, kind, hashlib.sha256(data).hexdigest()[:12])
    return found


def asset(name):
    return f"/aset/{name}?v={assets()[name][2]}"


def _spoken(name, language, service):
    """Title and one line about a service. One that has no words yet is still shown."""
    return words(language)["services"].get(name) or {"title": name.replace("-", " ").capitalize(), "does": service.entry["compute"]}


def grouped(services):
    """[(group, [(service, question)])]. A live service that no group names goes to the last one, without an example."""
    groups = [(group, [(services[name], question) for name, question in held.items() if name in services]) for group, held in page()["groups"].items()]
    named = {service.name for _, rows in groups for service, _ in rows}
    groups[-1][1].extend((service, "") for name, service in sorted(services.items()) if name not in named)
    return [(group, rows) for group, rows in groups if rows]


def moment(text):
    """2026-12-27 01:54, as the network's clock (UTC) shows it."""
    try:
        return dt.datetime.fromisoformat(text).astimezone(dt.UTC).strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return "-"


def _links(items):
    return ", ".join(f"<code>{escape(item)}</code>" for item in items)


def _scores(service, text):
    """The node's mean of every intent. The intent is named where a service has more than one."""
    held, wanted, lines = _record(page()["score_record"]), intents_of(service.entry), []
    for intent in wanted:
        found = skor.of(held, service.name, intent)
        said = text["score_none"] if found is None else text["score_line"].format(
            mean=skor.shown(found), epochs=found["bilangan"], first=found["epoch_pertama"], last=found["epoch_terakhir"])
        lines.append((f"<code>{escape(intent)}</code>: " if len(wanted) > 1 else "") + escape(said))
    return "<br>".join(lines)


def _descriptor(name):
    """The newest descriptor of a service in the folder that /yaml/ serves."""
    versions = [int(path.stem.rpartition("-v")[2]) for path in (ROOT / limits()["yaml_dir"]).glob(f"{name}-v*.yaml")]
    return f"{name}-v{max(versions)}.yaml" if versions else ""


def _row(service, question, judged, language, text):
    spoken, name = _spoken(service.name, language, service), service.name
    state, number, file = judged.get("state", "unregistered"), judged.get("id"), _descriptor(name)
    node = f"{registration()['node']}/api/miners/{number}/validation"
    return fill("baris", text | {
        "name": name, "service_title": spoken["title"], "does": spoken["does"], "question": question, "state": state, "state_word": text[f"state_{state}"],
        "compute": service.entry["compute"], "reads": service.entry["sources"], "intents": _links(intents_of(service.entry)),
        "scored": _scores(service, text),
        "registered": f'<a href="{escape(node)}">{number}</a>' if number else "-",
        "descriptor": f'<a href="/yaml/{escape(file)}">{escape(file)}</a>' if file else "-"})


@cache
def _record(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def _ledger(language, text):
    """The requests this team made through the network, newest first."""
    return "".join(fill("lalu", text | {
        "at": row["at"], "time": f"{moment(row['at'])} UTC", "question": row["question"], "answer": row["answer"], "receipt": row["receipt"],
        "cost": text["through_cost"].format(usd=f"{row['usd']:.2f}"), "decided": words(language)["through"][row["id"]],
        "by": text["through_own"].format(name=row["own_service"]) if row["own_service"] else text["through_other"]})
        for row in _record(page()["through"]["record"])["requests"])


def _set_columns(text):
    held = intent_sets()
    columns = (("m", held["M"] + held["R"], len(held["R"])), ("k", held["K"], 0), ("a", held["A"], 0))
    return "".join(fill("set", {
        "key": key, "set_title": text[f"set_{key}"],
        "amount": text["set_count"].format(n=len(rows)) + (f", {text['set_reserve'].format(n=spare)}" if spare else ""),
        "items": "".join(f"<li><code>{escape(row['family'])}</code></li>" for row in rows)}) for key, rows, spare in columns)


def shared_intents():
    """Families that stand in more than one set. The page prints the number; it is counted, not stated."""
    held = intent_sets()
    seen = Counter(family for rows in (held["M"] + held["R"], held["K"], held["A"]) for family in {row["family"] for row in rows})
    return sum(times > 1 for times in seen.values())


def render(services, board, language, sample, source=""):
    """The whole page as text. `sample` is the reply shown before the visitor asks anything; `source` is the repository, empty while it is private."""
    cfg, base = page(), registration()["public_base"]
    judged = {name: board["services"].get(name, {}) for name in services}
    count = Counter(row.get("state", "unregistered") for row in judged.values())
    counted, asked = _record(cfg["inventory_record"]), _record(cfg["through"]["record"])
    scores = _record(cfg["score_record"])
    figures = {"score_time": moment(scores["read_at"]), "newest": scores["newest"],
               "count": counted["counts"]["registered"], "inventory_active": counted["counts"]["active"], "claimed": counted["counts"]["claimed"],
               "inventory_time": moment(counted["read_at"]), "made": asked["made"], "shown": len(asked["requests"]),
               "hidden": asked["made"] - len(asked["requests"]),
               "time": moment(board["read_at"]), "shared": shared_intents()} | {state: count[state] for state in cfg["states"]}
    raw = words(language)["ui"]
    text = raw | {key: raw[key].format(**figures) for key in ("description", "lede", "scene_label", "states_text", "score_text", "sets_text", "through_text")}
    groups = grouped(services)
    first = cfg["first_service"] if cfg["first_service"] in services else groups[0][1][0][0].name
    questions = {service.name: question for _, rows in groups for service, question in rows}
    titles = {name: _spoken(name, language, service)["title"] for name, service in services.items()}
    other = next(name for name in cfg["languages"] if name != language)
    example = f"{base}/m/{first}"
    numbered = judged[first].get("id") or next((row["id"] for row in judged.values() if row.get("id")), "")
    data = {"words": {key: raw[key] for key in SCRIPT_WORDS}, "max": limits()["max_question_chars"], "timeout": cfg["question_timeout_s"], "base": base,
            "states": {state: raw[f"state_{state}"] for state in cfg["states"]}, "first": first, "sample": sample,
            "services": [{"name": name, "title": titles[name], "state": judged[name].get("state", "unregistered"), "ask": questions[name]}
                         for name in sorted(services, key=lambda name: (cfg["states"].index(judged[name].get("state", "unregistered")), name))]}
    return fill("index", text | {
        "lang": language, "other_lang": other, "url": base + cfg["languages"][language], "other_url": base + cfg["languages"][other],
        "other_path": cfg["languages"][other], "home": cfg["languages"][language], "url_default": base + cfg["languages"][cfg["default_language"]],
        "og_image": base + asset("og.png"), "css": asset("gaya.css"), "script": asset("laman.js"), "scene_script": asset("sukat.js"),
        "icon": asset("tanda.svg"), "font": asset("fon/figtree-latin.woff2"),
        "first": first, "first_question": questions[first], "max": limits()["max_question_chars"],
        "node_url": f"{registration()['node']}/api/miners/{numbered}/validation", "check_link": raw["check_link"].format(id=numbered),
        "curl": f"curl -G {example} --data-urlencode 'question={questions[first].replace(chr(39), '')}'",
        "options": "".join(
            f'<optgroup label="{escape(words(language)["groups"][group])}">'
            + "".join(f'<option value="{service.name}"{" selected" if service.name == first else ""}>{escape(titles[service.name])}</option>' for service, _ in rows)
            + "</optgroup>" for group, rows in groups),
        "legend": "".join(f'<li data-state="{state}"><b>{count[state]}</b> {escape(raw[f"state_{state}"])}</li>' for state in cfg["states"] if count[state]),
        "shelves": "".join(fill("kumpulan", {
            "group": group, "group_title": words(language)["groups"][group],
            "rows": "".join(_row(service, question, judged[service.name], language, text) for service, question in rows)}) for group, rows in groups),
        "film": raw["film"].format(**cfg["film"]), "film_url": cfg["film"]["url"], "deposit_url": cfg["through"]["deposit"],
        "source": fill("sumber", text | {"source_url": source}) if source else "",
        "ledger": _ledger(language, text), "sets": _set_columns(text),
        "data": json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")})


def mount(app, services, ask):
    """Routes of the page. `ask(name, question)` answers like /m/<name> and is used once, for the example."""
    cfg, held, repository = page(), {}, repoawam.Repository()

    async def example():
        if "sample" not in held:
            question = next((rows[cfg["first_service"]] for rows in cfg["groups"].values() if cfg["first_service"] in rows), "")
            held["sample"] = await ask(cfg["first_service"], question) if cfg["first_service"] in services else None
        return held["sample"]

    def show(language):
        async def endpoint():
            board = papan.load(os.environ.get("GANTANG_STATUS", ""), ROOT / cfg["status_record"])
            source = await repository.link()
            stamp = (language, board["read_at"], source)
            if held.get(language, (None,))[0] != stamp:
                held[language] = (stamp, render(services, board, language, await example(), source))
            return HTMLResponse(held[language][1], headers={"Cache-Control": "no-cache", "Content-Security-Policy": POLICY})
        return endpoint

    for language, path in cfg["languages"].items():
        app.get(path, include_in_schema=False)(show(language))

    @app.get("/aset/{name:path}", include_in_schema=False)
    async def file(name: str):
        if name not in assets():
            return PlainTextResponse("no such file", status_code=404)
        data, kind, _ = assets()[name]
        return Response(data, media_type=kind, headers={"Cache-Control": "public, max-age=31536000, immutable, no-transform"})

    @app.get("/favicon.ico", include_in_schema=False)
    async def icon():
        return RedirectResponse(asset("tanda.svg"))

    @app.get("/robots.txt", include_in_schema=False)
    async def robots():
        return PlainTextResponse("User-agent: *\nAllow: /\n")
