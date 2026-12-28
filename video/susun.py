"""Lays the film along the voice: skrip.json + video/work/suara/*.mp3 + fakta.json -> filem.json. No figure is typed here.

    python3 video/susun.py          after the voice is made, before the video kit's `bina`
"""
import json
import subprocess
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
LEAD, GAP, TAIL = 0.7, 0.95, 4.2  # seconds before the first line, between lines, after the last
LONGER = {"ask": 0.3, "table": 0.5, "mcp": 0.6, "replay": 0.7, "pool": 0.9}  # extra seconds after a line, for the eye to finish reading
CAPTION_WORDS = 9
WORDS = {"name": "Gantang", "line": "Every answer is measured.", "event": "Telegraph Season II Hackathon: Part 2", "site": "gantang.aimanmalib.com",
         "repo": "github.com/aimanmalib/gantang", "repo2": "github.com/aimanmalib/gantang-penilai",
         "music": "Music: “Deliberate Thought”, Kevin MacLeod (incompetech.com), CC BY 4.0"}


def seconds(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path], capture_output=True, text=True, check=True)
    return float(out.stdout)


def day(moment):
    at = datetime.fromisoformat(moment)
    return f"{at.day} {at:%B %Y}, {at:%H:%M} UTC"


def screen(facts, plan, judge, rows):
    """What the pictures drawn by the film show, in the words and figures of fakta.json."""
    stock, reply, use = facts["inventory"], facts["reply"], facts["request"]
    test = facts["validation"]["intents"][0]
    return {"stock": stock | {"read": day(stock["read_at"])}, "rows": rows,
            "curl": {"url": f"{plan['site']}/m/{plan['ask']['service']}", "question": plan["ask"]["question"],
                     "reply": {key: reply[key] for key in ("answer", "discrepancy", "method", "confidence", "limits")}},
            "node": {"url": f"{plan['node'].removeprefix('https://')}/api/miners/{plan['ask']['registration']}/validation", "slug": facts["validation"]["slug"],
                     "status": facts["validation"]["activation_status"],
                     "test": {k: test[k] for k in ("intent_id", "state", "asked", "answered", "graded", "passed", "reason")}},
            "monitor": facts["monitor"], "judge": judge,
            "mcp": {"question": use["input"]["question"], "answer": use["result"].split(" The authoritative")[0], "by": use["answered_by"], "day": day(use["date_utc"]),
                    "cost": f"{use['cost']['usd']} {use['cost']['token']}", "receipt": use["cost"]["receipt"], "version": use["version"]},
            "replay": facts["replay"], "pool": facts["pool"] | {"read": day(facts["read_at"])}}


def main():
    def load(name):
        return json.loads((HERE / name).read_text(encoding="utf-8"))
    at, voice = LEAD, []
    for line in load("skrip.json")["baris"]:
        voice.append({"id": line["id"], "mula": round(at, 2)})
        long = seconds(HERE / "work" / "suara" / f"{line['id']}.mp3")
        at += long + GAP + LONGER.get(line["id"], 0)
    length = round(at - GAP + TAIL, 1)
    rows = load("assets/services.json")
    shown = screen(load("fakta.json"), load("rakaman.json"), load("hakim.json"), rows)
    shown["at"] = {line["id"]: line["mula"] for line in voice} | {"finish": length}
    film = {"_note": "Written by video/susun.py. Times and pauses: the constants there; figures: fakta.json.", "tempoh": length,
            "sari": {"maks_perkataan": CAPTION_WORDS, "tanpa": ["end"]}, "suara": voice,
            "teks": WORDS | {"ask_at": f"{shown['at']['ask'] - 0.3:.2f}", "facts": json.dumps(shown, ensure_ascii=False)}}
    (HERE / "filem.json").write_text(json.dumps(film, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(length, "s", shown["at"])


if __name__ == "__main__":
    main()
