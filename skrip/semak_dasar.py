#!/usr/bin/env python3
"""Read every return-policy page in config/peruncit.yaml and config/peruncit-2.yaml again and check that each quote is still on it, word for word.

    uv run python skrip/semak_dasar.py              # report: one line per retailer, rc 1 when a quote is gone or a page was not read
    uv run python skrip/semak_dasar.py --excerpts   # also rewrite the test fixture ujian/rakaman/return-window.json

A page that sends its text only inside script data is read there too (strings of 60+ characters that read as prose), after the visible text.
"""
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path

import httpx
import yaml

ROOT = Path(__file__).resolve().parent.parent
SKIP, BLOCK = {"script", "style", "noscript", "svg", "template"}, {"p", "div", "li", "br", "h1", "h2", "h3", "h4", "tr", "td", "th", "section", "dd", "dt"}
STRING = re.compile(r'"((?:[^"\\]|\\.){80,})"')
TEMPLATE = re.compile(r"`((?:[^`\\$]|\\.|\$(?!\{)){80,})`")   # script template literals without ${}: static HTML
BLOCK_TAG = re.compile(r"</?(?:" + "|".join(BLOCK) + r"|ul|ol)\b[^>]*>", re.I)
READERS = 8   # pages read at the same time, each from a different retailer
SPAN = 200   # characters kept on each side of a quote in the fixture


class Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.scripts, self.skip, self.script = [], [], 0, None

    def handle_starttag(self, tag, attrs):
        self.script = [] if tag == "script" else self.script
        self.skip += tag in SKIP
        self.out += [" "] if tag in BLOCK else []

    def handle_endtag(self, tag):
        if tag == "script" and self.script is not None:
            self.scripts.append("".join(self.script))
            self.script = None
        self.skip -= tag in SKIP and self.skip > 0
        self.out += [" "] if tag in BLOCK else []

    def handle_data(self, data):
        if self.script is not None:
            self.script.append(data)
        if not self.skip:
            self.out.append(data)


def plain(html):
    parser = Text()
    parser.feed(html)
    found = []
    for script in parser.scripts:
        values = [m[1] for m in TEMPLATE.finditer(script)]
        for m in STRING.finditer(script):
            try:
                values.append(json.loads(f'"{m[1]}"'))
            except ValueError:
                continue
        for value in values:
            value = " ".join(re.sub(r"<[^>]+>", "", re.sub(BLOCK_TAG, " ", value)).replace("\u00a0", " ").split())
            if len(value) >= 60 and value.count(" ") >= len(value) / 12:
                found.append(value)
    return " ".join("".join(parser.out).replace("\u00a0", " ").split()) + (" [EMBEDDED PAGE DATA] " + " | ".join(found) if found else "")


def main(rewrite):
    parts = [yaml.safe_load((ROOT / "config" / name).read_text(encoding="utf-8"))["retailers"] for name in ("peruncit.yaml", "peruncit-2.yaml")]
    table = parts[0] | parts[1]
    agent = yaml.safe_load((ROOT / "config" / "had.yaml").read_text(encoding="utf-8"))["user_agent"]
    pages, gone = {}, 0
    with httpx.Client(headers={"User-Agent": agent}, follow_redirects=True, timeout=20) as client, ThreadPoolExecutor(READERS) as pool:
        def read(entry):
            try:
                return client.get(entry["url"])
            except httpx.HTTPError as error:
                return error
        for (key, entry), page in zip(table.items(), pool.map(read, table.values()), strict=True):
            quotes = [entry["quote"], *(item["quote"] for item in entry["exceptions"] if not item.get("url")), *([entry["fee_quote"]] if entry["fee_quote"] else []),
                      *(rule["quote"] for rule in entry.get("holiday", []) if not rule.get("url"))]
            if entry.get("by_hand"):
                print(f"{key}: read by hand on {entry['read']}, not checked here")
                continue
            if isinstance(page, httpx.HTTPError) or page.status_code != 200:   # a refusal says nothing about the policy text
                print(f"{key}: not read ({type(page).__name__ if isinstance(page, httpx.HTTPError) else f'HTTP {page.status_code}'})", flush=True)
                gone += 1
                continue
            text = plain(page.text)
            missing = [quote for quote in quotes if quote not in text]
            gone += bool(missing)
            print(f"{key}: {'ok' if not missing else 'CHANGED: ' + ' | '.join(q[:60] for q in missing)}")
            spans = sorted((max(0, text.find(q) - SPAN), text.find(q) + len(q) + SPAN) for q in quotes if q in text)
            merged = []
            for low, high in spans:
                merged[-1:] = [(merged[-1][0], max(high, merged[-1][1]))] if merged and low <= merged[-1][1] else [*merged[-1:], (low, high)]
            pages[key] = {"url": entry["url"], "read": entry["read"], "excerpts": [text[low:high] for low, high in merged]}
    if rewrite:
        path = ROOT / "ujian" / "rakaman" / "return-window.json"
        held = json.loads(path.read_text(encoding="utf-8"))
        held["pages"] |= {key: page for key, page in pages.items() if "own_url" not in table[key]}   # a page not read today, or quoted by two sites, keeps its excerpt
        path.write_text(json.dumps(held, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    return 1 if gone else 0


if __name__ == "__main__":
    sys.exit(main("--excerpts" in sys.argv[1:]))
