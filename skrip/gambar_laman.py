"""Pictures of the catalogue page from a running copy: the preview image and the proof at phone and desktop size.

    python3 skrip/gambar_laman.py http://127.0.0.1:8090 <folder>            # pictures and layout checks, about a minute
    python3 skrip/gambar_laman.py http://127.0.0.1:8090 <folder> --preview  # only laman/aset/og.png

Needs Playwright with WebKit and Chromium, which the service itself does not use.
"""
import asyncio
import sys
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
VIEWS = [("320", "en", "light"), ("320", "ms", "light"), ("390", "en", "light"), ("390", "ms", "dark"), ("820", "ms", "light"),
         ("1100", "en", "light"), ("1440", "en", "light"), ("1440", "ms", "dark")]
SIZES = {"320": (320, 700), "390": (390, 844), "820": (820, 1100), "1100": (1100, 800), "1440": (1440, 900)}
PATHS = {"en": "/", "ms": "/ms/"}
TOGETHER = 4      # pages open at the same time
FULL = "#scene[data-full]"  # the grains have fallen and the stick has passed
OVERFLOW = """() => { const wide = document.documentElement.clientWidth, seen = [];
  for (const node of document.querySelectorAll('body *')) { const box = node.getBoundingClientRect();
    if (box.width && !node.closest('pre, .skip, svg') && (box.right > wide + 1 || box.left < -1)) seen.push(node.tagName + '.' + node.className); }
  return [document.documentElement.scrollWidth, wide, seen.slice(0, 5)]; }"""
OPEN_ALL = "document.querySelectorAll('.row').forEach((row) => { row.open = true; })"
PREVIEW = """.top nav, .language, form, .phone, figcaption { display: none !important } .hero { min-height: 566px !important }
  .pitch { padding: 60px 40px 0 56px !important } .lede { font-size: 23px } h1 { font-size: 84px }"""


async def view(play, webkit, base, folder, wrong, size, language, theme):
    width, height = SIZES[size]
    name, phone = f"laman-{size}-{language}-{theme}", play.devices["iPhone 13"] if width < 500 else {}
    context = await webkit.new_context(**phone | {"viewport": {"width": width, "height": height}, "device_scale_factor": 1}, color_scheme=theme)
    page, taking = await context.new_page(), []

    async def picture(kind, **how):  # taking a picture adds a style of its own, which the page's policy refuses: not a fault of the page
        taking.append(kind)
        await page.screenshot(path=folder / f"{name}{kind}.png", **how)
        taking.clear()
    page.on("pageerror", lambda error: wrong.append(f"{name}: script: {error}"))
    page.on("console", lambda line: wrong.append(f"{name}: console: {line.text}") if line.type == "error" and not taking else None)
    await page.goto(base + PATHS[language])
    await page.locator(FULL).wait_for()
    await picture("")
    await page.locator(".row summary").first.click()
    await picture("-penuh", full_page=True)
    await page.evaluate(OPEN_ALL)  # every service, not only the first
    scroll, wide, seen = await page.evaluate(OVERFLOW)
    if scroll > wide or seen:
        wrong.append(f"{name}: {scroll} > {wide} {seen}")
    await page.locator(".pick").first.click()
    await page.locator("#send").click()
    await page.locator("#send:not([disabled])").wait_for()
    await page.wait_for_timeout(900)
    await picture("-jawapan")
    print(name, scroll, wide, await page.locator("#kind").inner_text(), "|", (await page.locator(".said").inner_text())[:70])
    await context.close()


async def preview(play, base):
    browser = await play.chromium.launch()
    page = await browser.new_page(viewport={"width": 1200, "height": 630}, bypass_csp=True)
    await page.goto(base + "/")
    await page.add_style_tag(content=PREVIEW)
    await page.locator(FULL).wait_for()
    await page.screenshot(path=ROOT / "laman" / "aset" / "og.png")
    await browser.close()


async def main(base, folder, only_preview):
    folder, wrong, gate = Path(folder), [], asyncio.Semaphore(TOGETHER)
    folder.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as play:
        if only_preview:
            await preview(play, base)
            return 0
        webkit = await play.webkit.launch()

        async def one(kind):
            async with gate:
                await view(play, webkit, base, folder, wrong, *kind)
        await asyncio.gather(*map(one, VIEWS))
        await webkit.close()
    print("\n".join(wrong) or "no overflow, no script error")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1], sys.argv[2], "--preview" in sys.argv)))
