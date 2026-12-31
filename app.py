"""HTTP entry point: the catalogue page at /, and /healthz, /m/<name>, /yaml/<file>.

    uv run python app.py            # listens on 0.0.0.0:8080 (HOST and PORT override it)

Direct questions are never written anywhere. Those that come through the Telegraph node are kept privately for a limited time
(teras/rakamnod.py). The server access log is off because it would contain both; one line per request records the service, the verdict,
the time taken and an outline (size, which parameters, does it hold a URL, a table ...).
"""
import asyncio
import logging
import os
import re
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from starlette.background import BackgroundTask

from teras import arah, balasan, katalog, laman, rakamnod
from teras.klien import Client, SourceDown
from teras.pagar import Blocked
from teras.tetapan import ROOT, limits

SPACES = re.compile(r"[^\S\n]+")
MOST_ROW, MOST_ALONE = limits()["max_unbroken_chars"] + 1, limits()["max_digits_alone"] + 1
UNBROKEN = re.compile(rf"(?<![A-Za-z])[A-Za-z]{{{MOST_ROW}}}|(?<!\d)\d{{{MOST_ROW}}}|(?<!\w)\d{{{MOST_ALONE},}}+(?!\w)")
YAML_FILE = re.compile(r"[a-z0-9-]+-v[0-9]+\.yaml")
log = logging.getLogger("gantang")
OUTLINE = {
    "url": r"https?://", "github": r"github", "gitlab": r"gitlab", "slug": r"(?<![\w-])[\w-]{1,40}/[\w.-]", "hash": r"\b(?=[0-9a-f]*\d)[0-9a-f]{7,40}\b",
    "digits": r"\d", "json": r"[{\[]\s*[\"{]", "table": r"\|.*\|", "lines": r"\n[^\n]+\n", "diff": r"(?m)^@@ ", "asks": r"\?",
    "code": r"`[^`\n]+`|```|[=!]=|\w\(\w*\)|[;{]\s*$",
    "outcome": r"\b(?:pass|fail|succe|green|red|error)\w*",
    "ci": r"\b(?:CI|checks?|tests?|builds?|pipeline|jobs?|workflow)\b",
    "points": r"\b(?:PR|pull request|commit|run|branch|merge request)\b", "units": r"\d\s?(?:[kM]?W|kWh|MWh|kVA|°?\s?[CF]|V|A|%)\b",
    "evm": r"\b0x[0-9a-f]{40}\b", "tx": r"\b0x[0-9a-f]{64}\b", "block": r"\bblocks?\b", "past": r"\b(?:was|were|had|did|as of|on that day)\b",
    "day": r"\b\d{4}-\d\d-\d\d\b|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? \d{1,4}\b", "hour": r"\b\d{1,2}:\d\d\b|\b\d{1,2} ?[ap]m\b",
    "now": r"\b(?:now|current(?:ly)?|latest|today)\b", "money": r"[$€£]|\b(?:USD|EUR|GBP)\b", "yesno": r"^\W*(?:is|are|was|were|does|do|did|has|have|can|will|should)\b",
}


def outline(service, params):
    """What a question looked like, in words from the fixed list above: enough to see why a service asked for more input, nothing of what was said."""
    known = [name for name in ("question", *(param["name"] for param in service.params())) if params.get(name, "").strip()]
    text = "\n".join(params[name] for name in known)[:limits()["max_question_chars"]]
    return f"given={'+'.join(known) or '-'} size={len(text) // 100}00 has={'+'.join(n for n, pattern in OUTLINE.items() if re.search(pattern, text, re.I)) or '-'}"


async def run(service, params, client):
    """One question to one service. Whatever happens, the caller gets a reply in the contract shape."""
    method = service.module.METHOD
    keep = service.entry.get("options", {}).get("keep_spacing")  # diffs and code keep their indentation
    clean = {key: (value.strip("\n") if keep else SPACES.sub(" ", value).strip()) for key, value in params.items() if value.strip()}
    question = clean.pop("question", "")
    size = limits()["max_question_chars"]
    if sum(map(len, clean.values())) + len(question) > size:
        body = balasan.reply(f"The question is longer than {size} characters. Send a shorter one.", verdict="input_too_long", method=method,
                             confidence="none", limitations=["Nothing was computed."])
    elif any(UNBROKEN.search(value) for value in (question, *clean.values())):
        body = balasan.reply("The question holds a very long row of letters or digits without a break. Send it without that row.",
                             verdict="input_too_long", method=method, confidence="none", limitations=["Nothing was computed."])
    else:
        ask = katalog.Ask(question, clean, service.entry.get("options", {}))
        try:
            async with asyncio.timeout(service.entry.get("timeout_s", limits()["request_timeout_s"])):
                body = arah.facing(await service.module.answer(ask, client), question, service.entry.get("asks_opposite"))
        except Blocked as reason:
            body = balasan.refused(str(reason), method)
        except SourceDown as reason:
            body = balasan.unavailable(str(reason), method)
        except TimeoutError:
            body = balasan.unavailable("the sources took too long", method)
        except Exception as error:  # a reply beats a 500; the log names the type and place, never the input
            trace = error.__traceback__
            while trace.tb_next:
                trace = trace.tb_next
            log.error("service=%s error=%s at %s:%s", service.name, type(error).__name__, os.path.basename(trace.tb_frame.f_code.co_filename),
                      trace.tb_lineno)
            body = balasan.reply("This question could not be processed. No figure is given.", verdict="error", method=method, confidence="none",
                                 limitations=["The input has a form this service does not read yet."])
    return body | {"service": service.name, "version": service.module.VERSION}


def openapi_params(service):
    described = [{"name": "question", "in": "query", "required": False, "schema": {"type": "string"},
                  "description": "The full question in plain text. Enough on its own."}]
    for param in service.params():
        kind = "number" if param["type"] == "number" else "string"
        described.append({"name": param["name"], "in": "query", "required": False, "schema": {"type": kind}, "description": param["description"]})
    return described


def create_app(client=None, services=None):
    logging.getLogger("uvicorn.access").disabled = True
    services = katalog.live() if services is None else services
    source_client = client or Client()

    @asynccontextmanager
    async def lifespan(_):
        yield
        await source_client.close()

    app = FastAPI(title="Gantang", version="0.1.0", lifespan=lifespan, docs_url=None, redoc_url=None)

    @app.get("/healthz")
    async def healthz():
        return {"ok": True, "commit": os.environ.get("GANTANG_COMMIT", ""), "live": sorted(services), "pending": len(katalog.pending())}

    def mount(service):
        async def endpoint(request: Request):
            started = time.monotonic()
            asked = dict(request.query_params)
            body = await run(service, asked, source_client)
            ms = round((time.monotonic() - started) * 1000)
            log.info("service=%s verdict=%s ms=%d %s", service.name, body.get("verdict", "value"), ms, outline(service, asked))
            after = BackgroundTask(rakamnod.keep, service.name, asked, body, ms) if rakamnod.wanted(request.headers) else None
            return JSONResponse(body, headers={"Cache-Control": "no-store"}, background=after)

        app.get(f"/m/{service.name}", name=service.name, summary=service.entry["compute"], openapi_extra={"parameters": openapi_params(service)})(endpoint)

    for service in services.values():
        mount(service)

    @app.get("/yaml/{file}")
    async def descriptor(file: str):
        path = ROOT / limits()["yaml_dir"] / file
        if not YAML_FILE.fullmatch(file) or not path.is_file():
            return JSONResponse({"error": "no such file"}, status_code=404)
        # The address carries the version, so its bytes never change.
        return Response(path.read_bytes(), media_type="application/yaml", headers={"Cache-Control": "public, max-age=31536000, immutable, no-transform"})

    async def ask(name, question):
        return await run(services[name], {"question": question}, source_client)

    laman.mount(app, services, ask)
    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # it would log full source addresses, names from questions included
    uvicorn.run(app, host=os.environ.get("HOST", "0.0.0.0"), port=int(os.environ.get("PORT", "8080")), access_log=False)
