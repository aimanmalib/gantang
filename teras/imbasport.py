"""The table of a port scan (nmap -sV): versions with a well-known weakness, from config/versi-lemah.yaml. Nothing is scanned here."""
import re
from functools import cache

import yaml

from teras.tetapan import ROOT

ROW = re.compile(r"\b(\d{1,5})/(tcp|udp)\s+open\s+(\S{1,40})\s*((?:(?!\d{1,5}/(?:tcp|udp)\b)[^\n]){0,120})", re.I)
RANK = ("critical", "high", "medium")


@cache
def table():
    return yaml.safe_load((ROOT / "config" / "versi-lemah.yaml").read_text(encoding="utf-8"))


def order(version):
    """8.2p1 -> (8, 2, 1): numbers in the order they stand."""
    return tuple(int(part) for part in re.findall(r"\d+", version))[:4]


def read(question):
    """[(port, what runs there, weakness or None)] of the rows of a scan, worst first; [] without rows."""
    out = []
    for port, kind, service, banner in ROW.findall(question):
        banner = re.split(r"[,;?]|\.(?:\s|$)", " ".join(banner.split()))[0].strip(" .").removesuffix(" and")
        known = None
        for row in table():
            m = re.search(rf"(?:{row['name']})\D{{0,20}}?(\d+(?:\.\d+)+(?:p\d+|[a-z])?)", banner, re.I)
            if m and order(row["from"]) <= order(m[1]) <= order(row["to"]) and (not row.get("exact") or m[1].lower() == row["exact"]):
                known = row if known is None or RANK.index(row["severity"]) < RANK.index(known["severity"]) else known
        out.append((f"{port}/{kind.lower()}", banner if known or re.search(r"\d", banner) else service, known))
    return sorted(out, key=lambda one: RANK.index(one[2]["severity"]) if one[2] else len(RANK))


def told(rows):
    """(answer, severity of the worst or None)."""
    weak, rest = [row for row in rows if row[2]], [row for row in rows if not row[2]]
    names = "; ".join(f"{what} on {port}" for port, what, _ in rest)
    if not weak:
        return (f"No version in this scan is on the short list of well-known weaknesses kept here ({names}). That is no proof of safety: check each version against its "
            f"maker's notices."), None
    port, what, worst = weak[0]
    text = f"{worst['severity'].capitalize()}: {what} on {port} {worst['what']} ({worst['cve']}). Fix: {worst['fix']}."
    text += "".join(f" {row['severity'].capitalize()}: {what} on {port} {row['what']} ({row['cve']}); {row['fix']}." for port, what, row in weak[1:])
    return (text + (f" Nothing well known is listed here for {names}." if names else "") + " Judged by the version shown; a distribution can have patched it without a new "
        r"number.", worst["severity"])
