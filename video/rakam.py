"""Pictures and figures for the film, all from the running service, the node and the records of the entry.

    python3 video/rakam.py [fall ask source services]     takes on the live page -> video/assets/ (about a minute; Playwright and ffmpeg)
    python3 video/rakam.py --facts <gantang-penilai> <gantang-rekod>     -> video/fakta.json, the only source of a figure in the film

What is asked and how long a take lasts: video/rakaman.json. A take is filmed frame by frame on a stopped clock, so it is smooth on a slow machine.
"""
import asyncio
import json
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "assets"
PLAN = json.loads((HERE / "rakaman.json").read_text(encoding="utf-8"))
SETTLE = "document.getAnimations().forEach((one) => one.finish())"
FULL = "#scene[data-full]"


class Take:
    """Frames of one page, joined to a film clip."""

    def __init__(self, page, name):
        self.page, self.name, self.folder, self.count = page, name, Path(tempfile.mkdtemp()), 0

    async def frame(self, repeat=1):
        shot = self.folder / f"{self.count:04}.jpg"
        await self.page.screenshot(path=shot, type="jpeg", quality=93)
        for n in range(1, repeat):
            shutil.copy(shot, self.folder / f"{self.count + n:04}.jpg")
        self.count += repeat

    def join(self):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(PLAN["fps"]), "-i", self.folder / "%04d.jpg", "-c:v", "libx264", "-preset", "fast",
                        "-crf", "16", "-vf", f"scale={PLAN['clip_width']}:-2", "-g", "15", "-pix_fmt", "yuv420p", ASSETS / f"{self.name}.mp4"], check=True)
        shutil.rmtree(self.folder)
        print(self.name, self.count, "frames")


async def opened(browser, stopped=False):
    context = await browser.new_context(viewport=PLAN["viewport"], device_scale_factor=PLAN["scale"], color_scheme="light")
    page = await context.new_page()
    if stopped:
        await page.clock.install(time=0)
        await page.clock.pause_at(1)
    await page.goto(PLAN["site"] + "/")
    if not stopped:
        await page.locator(FULL).wait_for()
    return page


async def fall(browser):
    page = await opened(browser, stopped=True)
    await page.evaluate("document.fonts.ready")
    await page.evaluate(SETTLE)
    take = Take(page, "fall")
    for _ in range(round(PLAN["fall_s"] * PLAN["fps"])):
        await page.clock.run_for(round(1000 / PLAN["fps"]))
        await take.frame()
    take.join()


async def ask(browser):
    page = await opened(browser)
    box, question = page.locator("#question"), PLAN["ask"]["question"]
    await box.fill("")
    take = Take(page, "ask")
    await take.frame(6)
    for end in range(1, len(question) + PLAN["ask"]["letters"], PLAN["ask"]["letters"]):
        await box.fill(question[:end])
        await take.frame(2)
    await take.frame(8)
    await page.locator("#send").hover()
    await take.frame(6)
    await page.locator("#send").click()
    await page.locator("#send:not([disabled])").wait_for()
    await page.wait_for_function("text => document.getElementById('asked').textContent === text", arg=question)
    print("reply on screen from second", take.count / PLAN["fps"], "|", await page.locator(".said").inner_text())
    await page.mouse.move(5, 5)
    await take.frame(PLAN["fps"])
    take.join()


async def source(browser):
    page = await opened(browser)
    await page.select_option("#service", PLAN["source"]["service"])
    await page.locator("#question").fill(PLAN["source"]["question"])
    await page.locator("#send").click()
    await page.locator("#send:not([disabled])").wait_for()
    await page.wait_for_timeout(500)
    await page.screenshot(path=ASSETS / "source.jpg", type="jpeg", quality=93)
    print("source |", await page.locator("#answer").inner_text())


async def services(browser):
    page = await opened(browser)
    await page.locator("#services").screenshot(path=ASSETS / "services.jpg", type="jpeg", quality=85)
    tops = await page.evaluate("""names => { const top = document.getElementById('services').getBoundingClientRect().top;
      return names.map((name) => { const box = document.querySelector(`.pick[data-service="${name}"]`).closest('.row').getBoundingClientRect();
        return [name, Math.round(box.top - top), Math.round(box.height)]; }); }""", PLAN["rows"])
    (ASSETS / "services.json").write_text(json.dumps(tops))
    print("services", tops)


async def record(names):
    from playwright.async_api import async_playwright
    ASSETS.mkdir(exist_ok=True)
    async with async_playwright() as play:
        browser = await play.chromium.launch()
        await asyncio.gather(*(globals()[name](browser) for name in names))
        await browser.close()


def read(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": PLAN["agent"]}), timeout=30) as reply:
        return json.load(reply)


def facts(judges, records):
    """One file with every figure the film says, and where it was read."""
    stock = json.loads((HERE.parent / "rekod" / "inventori.json").read_text(encoding="utf-8"))
    monitor = json.loads((HERE.parent / "rekod" / "kebolehpercayaan.json").read_text(encoding="utf-8"))
    asked = PLAN["ask"]
    started = time.monotonic()
    run = subprocess.run(["uv", "run", "--frozen", "--quiet", "python", "skrip/ulang.py"], cwd=judges, capture_output=True, text=True, check=True)
    seconds = round(time.monotonic() - started, 1)
    adapters = [u["id"] for u in json.loads((judges / "rekod" / "inventori.json").read_text(encoding="utf-8"))["units"]]
    states = [read(f"{PLAN['node']}/api/wasm/{one}")["wasm"]["activation_status"] for one in adapters]
    looked = subprocess.run(["uv", "run", "--frozen", "--quiet", "python", "-m", "kolam.pantau"], cwd=records, capture_output=True, text=True, check=False)
    pool = json.loads(looked.stdout.splitlines()[-1])["total"]
    use = next(r for r in json.loads((records / "rekod" / "mcp.json").read_text(encoding="utf-8")) if r["id"] == PLAN["request"])
    told = {"read_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "inventory": {"read_at": stock["read_at"], **stock["counts"]},
            "validation": read(f"{PLAN['node']}/api/miners/{asked['registration']}/validation"),
            "reply": read(f"{PLAN['site']}/m/{asked['service']}?" + urllib.parse.urlencode({"question": asked["question"]})),
            "source_reply": read(f"{PLAN['site']}/m/{PLAN['source']['service']}?" + urllib.parse.urlencode({"question": PLAN["source"]["question"]})),
            "monitor": {key: monitor[key] for key in ("dari", "hingga", "pusingan", "up", "selang_min")},
            "request": {key: use[key] for key in ("date_utc", "input", "result", "answered_by", "version", "network", "cost")},
            "adapters": {"registered": len(adapters), "states": {state: states.count(state) for state in set(states)}},
            "replay": {"seconds": seconds, "lines": run.stdout.rstrip().splitlines()},
            "pool": {key: pool[key] for key in ("sent", "counted", "waiting", "held", "refused")}}
    (HERE / "fakta.json").write_text(json.dumps(told, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print({key: told[key] for key in ("inventory", "adapters", "pool")}, seconds)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--facts"]:
        facts(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        asyncio.run(record(sys.argv[1:] or ["fall", "ask", "source", "services"]))
