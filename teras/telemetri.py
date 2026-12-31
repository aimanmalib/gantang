"""Telemetry written into a question as data: CSV and other tables, JSON, key=value log lines, metric scrapes, and lists such as "R1 5.2 kW, R2 6.1 kW".

Everything becomes rows of {metric: value} in kW, kWh, kVA and degrees Celsius. Column names decide the metric, by the words in config/telemetri.yaml.
"""

import datetime as dt
import json
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from functools import cache

from teras.tetapan import telemetry

NUM = r"-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+(?:\.\d+)?"
STAMP = re.compile(
    r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?\s?(?:Z|UTC|[+-]\d{2}:?\d{2})?)?|(?<![\d:])\d{1,2}:\d{2}(?::\d{2})?(?:\s?(?:Z|UTC))?(?![\d:])"
)
UNIT = r"MW|kW|W|°\s?C|°\s?F|C|F|MWh|kWh|kVA|V|A|%"
CELL = re.compile(rf"\s*[\"']?({NUM})\s*({UNIT})?[\"']?\s*")
PAIR = re.compile(rf"(?<![\w.%-])([A-Za-z][\w.%-]{{0,60}})\s*=\s*\"?({NUM}|(?i:nan|null|none|n/a)\b)\s*({UNIT})?(?![\w:])\"?")
TEXT_PAIR = re.compile(r"\b([A-Za-z]\w*)\s*[=:]\s*\"?([A-Za-z][\w.-]*)\"?")
SPOKEN = re.compile(rf"^\W*(?:{STAMP.pattern})\W+([\w./-]*)\s*\b([A-Za-z]+)\s+({NUM})\s*({UNIT})?\s*$")  # "[02:05] pod6 inlet 27.3"
SCRAPE = re.compile(rf"^\s*([A-Za-z_][\w.:]*)(?:\{{([^}}]*)\}})?\s*(?:=\s*[A-Za-z]\w*\s*:\s*|\s)\s*({NUM})\s*({UNIT})?\s*$")
LISTED = re.compile(
    rf"((?:[A-Za-z]{{1,24}}+[ -])?(?:[A-Z][\w-]{{0,80}}|[a-z]{{0,24}}+[-_]?[A-Z0-9][\w-]{{0,60}}))"
    rf"\s*(?::|=|\(|\bat\b|\bis\b|\bdraws\b|\breads\b|\bshows\b)?\s*(?<![\d.])({NUM})\s*({UNIT})(?!\w|/)"
)
RUN = re.compile(rf"(?<![\w.,])(?<!\d, )((?:(?:{NUM})\s*(?:{UNIT})?\s*(?:,(?!\d{{3}}(?!\d))|;|/|\band\b|,\s*and\b)\s*){{2,}}(?:{NUM}))\s*({UNIT})(?!\w)")
HEADED = re.compile(r"\(\s*(°\s?[CF]|[CF]|kW|W|MW|kWh)\s*\)\s*:?|\bin\s+(°\s?[CF]|[CF]|kW|W|MW|kWh)\s*:")
NAMED = re.compile(rf"(\d{{1,2}}:\d{{2}}|[A-Za-z][\w-]*[\w])\s*(?:=|:|\s)\s*({NUM})(?=\s*(?:[,;)\n]|\.(?!\d)|and\b|$))")
TIMED = re.compile(rf"((?:\d{{4}}-\d{{2}}-\d{{2}}[T ])?\d{{1,2}}:\d{{2}})\s*(?:->|=>|→|[:=–]|-(?=\s)|at|was|is)?\s*({NUM})\s*({UNIT})(?!\w)")
BARE_AFTER = re.compile(r"(?<![\d:])(\d{1,2}:\d{2})\s*(?:->|=>|→|[:=]|at|was|is)?\s+(\d+(?:\.\d+)?)(?![\w:%]|\.\d)")
CLOCK = r"\d{1,2}:\d{2}|\d{1,2}\s?(?:am|pm)\b|noon\b|midnight\b"
BARE_BEFORE = re.compile(rf"(?<![\w.:-])(\d+(?:\.\d+)?)\s*(?:°\s?C|C|degrees|kW)?\s+at\s+({CLOCK})", re.I)


@dataclass
class Row:
    who: str = ""
    at: str = ""
    values: dict = field(default_factory=dict)  # metric -> Decimal, or None when the cell is empty
    more: list = field(default_factory=list)  # (column, metric, value) of further columns that hold the same metric: hall_a_kw, hall_b_kw
    first: dict = field(default_factory=dict)  # metric -> the column that was read


def moment(text):
    """A stamp as an aware or naive datetime, or None. Clock times without a date share one day."""
    text = re.sub(r"\s?(?:Z|UTC)$", "+00:00", text.strip())
    if text == "24:00":  # the end of the day
        return dt.datetime(2000, 1, 2)  # noqa: DTZ001 (no zone is stated)
    try:
        return dt.datetime.fromisoformat(
            text if "-" in text[:5] else f"2000-01-01T{text:0>5}" if re.fullmatch(r"\d{1,2}:\d{2}", text) else f"2000-01-01T{text}"
        )
    except ValueError:
        return None


def clock(text):
    """7am, 5 pm, noon and midnight as HH:MM."""
    text = text.strip().lower()
    if m := re.fullmatch(r"(\d{1,2})\s?(am|pm)", text):
        return f"{int(m[1]) % 12 + (12 if m[2] == 'pm' else 0):02}:00"
    return {"noon": "12:00", "midnight": "00:00"}.get(text, text)


def words(name):
    name = re.sub(r"power[ _]?factor", "pf", name, flags=re.I)
    return [w for w in re.split(r"[^a-z0-9]+", re.sub(r"([a-z])([A-Z][a-z])", r"\1_\2", name).lower()) if w]


@cache
def metric(name, unit="", fallback=""):
    """(metric, factor, is Fahrenheit) for a column name and the unit beside its value, or None."""
    cfg, parts = telemetry(), words(name)
    if unit:
        parts = [*parts, *words(unit.replace("°", "deg"))]
    kind = next((m["kind"] for m in cfg["metrics"] if set(m["words"]) & set(parts)), None)
    if not kind and len(parts) < 3 and set(parts) & {*cfg["roles"]["it"], *cfg["roles"]["total"], *cfg["roles"]["cooling"]} - set(cfg["who"]):
        kind = "energy" if fallback.endswith("wh") else "power" if fallback else None  # a column called only "Total" or "IT"
    if not kind:
        return None
    units = set(parts) & {w for m in cfg["metrics"] for w in m["words"]}
    factor = next((Decimal(str(cfg["scale"][w])) for w in reversed(parts) if w in cfg["scale"]), None)
    if factor is None:
        bare = kind in ("power", "energy", "kva") and not units & {"kw", "kwh", "kva", "kilowatts"}
        factor = Decimal(str(cfg["scale"].get(fallback.lower(), 1))) if bare else Decimal(1)
    role = next((r for r, names in cfg["roles"].items() if set(names) & set(parts)), None)
    if role and kind in ("power", "energy", "temp", "pue", "amps"):
        if role == "limit" or kind in ("power", "energy"):
            kind = f"{kind}_{role}"
    return kind, factor, kind.startswith("temp") and bool({"f", "degf"} & set(parts))


def value(raw, meaning):
    if raw is None:
        return None
    _, factor, fahrenheit = meaning
    try:
        number = Decimal(str(raw).replace(",", ""))
    except InvalidOperation:
        return None
    return (number - 32) * 5 / 9 if fahrenheit else number * factor


def cell(raw):
    """(number text or None, unit, is it a value cell at all)."""
    if raw is None or isinstance(raw, str) and raw.strip().lower() in {str(n).lower() for n in telemetry()["none"] if n is not None}:
        return None, "", True
    m = CELL.fullmatch(str(raw))
    return (m[1], m[2] or "", True) if m and not isinstance(raw, bool) else (None, "", False)


def record(pairs, fallback):
    """A Row from (name, raw value) pairs, or None when no value has a known metric."""
    row, cfg = Row(), telemetry()
    for name, raw in pairs:
        parts, (number, unit, is_value) = words(name), cell(raw)
        stamp = STAMP.search(str(raw)) if raw is not None else None
        if stamp and (set(parts) & set(cfg["when"]) or stamp.group() == str(raw).strip()):
            row.at = row.at or str(raw).strip()
            continue
        meaning = metric(name, unit, fallback)
        if is_value and meaning and not (raw is None and not meaning):
            if row.values.get(meaning[0]) is None:
                row.values[meaning[0]] = value(number, meaning)
                row.first[meaning[0]] = name
            elif meaning[0].endswith("_cooling") and number:
                row.values[meaning[0]] += value(number, meaning)  # cooling, UPS losses and lighting are all overhead
            elif number and meaning[0] in ("power", "temp"):
                row.more.append((name, meaning[0], value(number, meaning)))
        elif not is_value and (set(parts) & set(cfg["who"]) or not row.who) and len(str(raw)) < 60:
            row.who = row.who if row.who and not set(parts) & set(cfg["who"]) else str(raw).strip()
        elif is_value and set(parts) & set(cfg["who"]) and number:
            row.who = row.who or number
    return row if row.values else None


def _fallback(text):
    """The power or energy unit the text names when a column does not say one."""
    if m := re.search(r"\b(kWh|MWh)\b", text) if not re.search(r"\b(?:kW|MW|W)\b", text) else None:
        return m[1].lower()
    return "w" if re.search(r"\bwatts?\b|\bin W\b", text, re.I) and not re.search(r"\bkW\b", re.sub(r"\bin kW\b|kW\?", "", text)) else "kw"


def _json(text, fallback):
    decoder, at, rows, spans, wrong = json.JSONDecoder(), 0, [], [], 0
    while wrong < 50 and (m := re.compile(r"[\[{]").search(text, at)):
        try:
            data, end = decoder.raw_decode(text, m.start())
        except (ValueError, RecursionError):
            at, wrong = m.end(), wrong + 1
            continue
        found = []
        _walk(data, "", {}, found, fallback)
        if found:
            rows += found
            spans.append((m.start(), end))
        at = end
    return rows, spans


def _walk(data, name, above, out, fallback):
    if isinstance(data, list):
        for item in data:
            _walk(item, name, above, out, fallback)
    elif isinstance(data, dict):
        flat, deeper = dict(above), {}
        for key, item in data.items():
            if (
                isinstance(item, dict)
                and all(not isinstance(v, dict | list) for v in item.values())
                and any(metric(f"{key}_{k}") for k in item)
                and metric(key)
            ):
                flat |= {f"{key}_{k}": v for k, v in item.items()}
            elif isinstance(item, dict | list):
                deeper[key] = item
            else:
                flat[key] = item
        for key in {"v", "val", "value", "reading"} & set(flat):  # {"supply_air": [{"t": ..., "v": 23.1}]}: the metric is named above the value
            full = f"{flat.get('metric') or flat.get('_series') or ''} {flat.get('unit') or ''}".strip()
            if full and metric(full):
                flat[full] = flat.pop(key)
        flat.pop("_series", None)
        if row := record(flat.items(), fallback) if len(flat) > len(above) else None:
            row.who = row.who or name
            out.append(row)
        for key, item in deeper.items():
            texts = {k: v for k, v in flat.items() if isinstance(v, str)}
            _walk(item, "" if isinstance(item, list) else key, texts | {"_series": key} if isinstance(item, list) else {}, out, fallback)


SPLITS = (r"\s*\|\s*", r"\t+", r"\s*,\s*", r"\s*;\s*", r"\s{2,}", r"\s+")


def _tables(lines, fallback):
    """Tables with a header line. lines = [(start, end, text)]."""
    rows, spans, i = [], [], 0
    while i < len(lines) - 1:
        used = 0
        for split in SPLITS:
            head = [c for c in re.split(split, lines[i][2].strip().strip("|").strip())]
            if (
                len(head) < 2
                or any(cell(c)[0] for c in head)
                or not any(metric(c, fallback=fallback) for c in head)
                or len(head) > 14
                or max(map(len, head)) > 40
            ):
                continue
            body = []
            for _, _, line in lines[i + 1 :]:
                if re.fullmatch(r"[\s|:+-]*", line) and line.strip():
                    body.append(None)
                    continue
                cells = re.split(split, line.strip().removeprefix("|").removesuffix("|").strip() if "|" in line else line.strip())
                if len(cells) != len(head) or not any(cell(c)[2] for c in cells[1:] + cells[:1]):
                    break
                body.append(cells)
            made = [r for cells in body if cells and (r := record(zip(head, cells, strict=True), fallback))]
            if made:
                rows += made
                used = len(body) + 1
                break
        if used:
            spans.append((lines[i][0], lines[i + used - 1][1]))
        i += used or 1
    return rows, spans


def _logs(lines, fallback):
    rows, spans, scraped = [], [], {}
    for start, end, line in lines:
        bare = STAMP.sub(lambda m: " " * len(m.group()), line)
        pairs = [(m[1], f"{m[2]} {m[3] or ''}".strip()) for m in PAIR.finditer(bare)]
        if pairs and any(metric(name) for name, _ in pairs):
            named = [(m[1], m[2]) for m in TEXT_PAIR.finditer(bare) if set(words(m[1])) & set(telemetry()["who"])]
            row = record(pairs + named, fallback)
            if row:
                stamp = STAMP.search(line)
                row.at = stamp.group() if stamp else ""
                lead = [
                    w
                    for w in re.findall(r"[A-Za-z][\w./-]*(?=[\s:,\]]|$)", bare[: PAIR.search(bare).start()])
                    if w.upper() not in ("INFO", "WARN", "ERROR", "DEBUG")
                ]
                row.who = row.who or next((w for w in lead if re.search(r"\d", w)), lead[-1] if lead else "")
                rows.append(row)
                spans.append((start, end))
                continue
        m = SPOKEN.match(line)
        if m and metric(m[2]) and (row := record([(m[2], f"{m[3]} {m[4] or ''}".strip())], fallback)):
            row.at, row.who = STAMP.search(line).group(), m[1]
            rows.append(row)
            spans.append((start, end))
            continue
        m = SCRAPE.match(line)
        if m and metric(re.sub(r"[.:]\d+$", "", m[1])):
            labels = re.findall(r"\"([^\"]*)\"", m[2] or "")
            scraped.setdefault(", ".join(labels), []).append((re.sub(r"[.:]\d+$", "", m[1]), f"{m[3]} {m[4] or ''}".strip()))
            spans.append((start, end))
    for who, pairs in scraped.items():
        if row := record(pairs, fallback):
            row.who = row.who or who
            rows.append(row)
    return rows, spans


def _lists(text, fallback):
    """'09:00 5.2 kW, 10:00 5.9 kW', '5.2, 5.9 and 7.4 kW', 'R1 5.2 kW, R2 6.1 kW'. At least two (three without names) of the same unit."""
    timed = list(TIMED.finditer(text))
    if len(timed) > 1 and len({m[3] for m in timed}) == 1:
        return [record([("time", m[1]), (_name(m[3]), m[2])], fallback) for m in timed], [m.span() for m in timed]
    for head in HEADED.finditer(text):
        unit = head[1] or head[2]
        stop = re.compile(r"[.?!]\s|\n\s*\n|$").search(text, head.end())
        while stop.group().strip() == "." and text[stop.end() : stop.end() + 1].isdigit():
            stop = re.compile(r"[.?!]\s|$").search(text, stop.end())
        named = [m for m in NAMED.finditer(text, head.end(), stop.start())]
        if len(named) > 1:
            return [record([("time" if ":" in m[1] else "name", m[1]), (_name(unit), m[2])], fallback) for m in named], [(head.start(), named[-1].end())]
    back = list(BACK.finditer(text))
    if len(back) > 2 and len({m[2] for m in back}) == 1 and _name(back[0][2]):
        return [record([("time", m[3]), (_name(m[2]), m[1])], fallback) for m in back], [m.span() for m in back]
    for pattern, time, figure in ((BARE_AFTER, 1, 2), (BARE_BEFORE, 2, 1)):  # the unit stands once, elsewhere in the text
        bare = list(pattern.finditer(text))
        if len(bare) > 2 and (unit := _unit_of(text, "")):
            return [record([("time", clock(m[time])), (unit, m[figure])], fallback) for m in bare], [m.span() for m in bare]
    if m := RUN.search(text):
        if _name(m[2]):
            return [record([(_name(m[2]), n)], fallback) for n in re.findall(NUM, m[1])], [m.span()]
    listed = [m for m in LISTED.finditer(text) if _name(m[3]) and not m[1].endswith("-") and not re.match(r"(?:PUE|IT|DC|PF|UPS|ASHRAE|The|A|I)\b(?![ -]\d)", m[1])]
    if (
        len(listed) > 1
        and len({m[3] for m in listed}) == 1
        and len({m[1] for m in listed}) == len(listed)
        and all(
            re.fullmatch(r"[\s,;/()&•*-]*(?:and|while|but)?\s*(?:[a-z]+\s+){0,2}", text[a.end() : b.start()]) for a, b in zip(listed, listed[1:], strict=False)
        )
    ):
        return [record([("name", m[1]), (_name(m[3]), m[2])], fallback) for m in listed], [m.span() for m in listed]
    paired = list(PAIRED.finditer(text))
    if len(paired) > 2 and (unit := _unit_of(text, text[: paired[0].start()])):
        return [record([("name", m[1]), (unit, m[2])], fallback) for m in paired], [m.span() for m in paired]
    if (m := LOOSE.search(text)) and (unit := _unit_of(text, text[: m.start()])):
        return [record([(unit, n)], fallback) for n in re.findall(r"\d+(?:\.\d+)?", m[1])], [m.span()]
    return [], []


def _unit_of(text, before):
    """The unit of a list that has none: the last one named before it, else the only one in the text."""
    names = [m.group() for m in re.finditer(r"°\s?[CF]\b|(?<=\d)\s?[CF]\b|\bdegrees\b|\bkW\b|\bPUE\b|\btemperatures?\b|\binlets?\b", text)]
    near = [m.group() for m in re.finditer(r"°\s?[CF]\b|(?<=\d)\s?[CF]\b|\bdegrees\b|\bkW\b|\bPUE\b|\btemperatures?\b|\binlets?\b", before)]
    held = {"C" if "C" in n or n[0] in "tiTd" else "F" if "F" in n else n for n in names}
    if len(held) == 1 or near:
        n = near[-1] if len(held) > 1 else names[0]
        return "pue" if n == "PUE" else _name("F" if "F" in n else n if n == "kW" else "C")
    return None


LOOSE = re.compile(r"(?<![\w.,:$€£-])(?!\d{1,3}(?:,\d{3})++(?![\d,]))(?<!\d, )(?<!\d; )(\d+(?:\.\d+)?(?:\s?(?:[,;]\s?(?:and\s)?|and\s)\d+(?:\.\d+)?){2,}+)(?![\w%:]|\.\d)")
PAIRED = re.compile(r"\b([A-Z][\w-]*\d[\w-]*|[A-Z])\s*[:=]?\s+(\d+(?:\.\d+)?)(?=\s*(?:[,;)\n]|\.(?!\d)|and\b|$))")
BACK = re.compile(rf"({NUM})\s*({UNIT})\s+at\s+(\d{{1,2}}:\d{{2}})")


def _name(unit):
    unit = unit.replace("°", "").strip()
    return {"MW": "power mw", "kW": "power kw", "W": "power w", "C": "temp c", "F": "temp f", "kWh": "energy kwh", "MWh": "energy mwh"}.get(unit)


def read(text):
    """(rows, the text without the data). Rows are in the order written."""
    fallback = _fallback(text)
    rows, spans = _json(text, fallback)
    rest = _blank(text, spans)
    lines, at = [], 0
    for line in rest.split("\n"):
        lines.append((at, at + len(line), line))
        at += len(line) + 1
    for reader in (_tables, _logs):
        more, used = reader([entry for entry in lines if entry[2].strip()], fallback)
        rows, rest = rows + more, _blank(rest, used)
        lines = [(a, b, rest[a:b]) for a, b, _ in lines]
    if not rows:
        rows, used = _lists(rest, fallback)
        rest = _blank(rest, used)
    rows = [row for row in rows if row]
    if re.search(r"\btenths? of (?:a )?(?:degree|°)", rest, re.I):
        for row in rows:
            row.values |= {kind: v / 10 for kind, v in row.values.items() if kind.startswith("temp") and v is not None}
    return (rows if any(v is not None for row in rows for v in row.values.values()) else []), rest


def wide(rows, asked):
    """hall_a_kw and hall_b_kw in one row: the column the question names, or one row for each column."""
    if not any(row.more for row in rows):
        return rows
    out = []
    for row in rows:
        kinds = {kind for _, kind, _ in row.more}
        for kind in kinds:
            columns = [(row.first[kind], row.values[kind]), *((name, v) for name, k, v in row.more if k == kind)]
            for name, v in columns:
                out.append(Row(_column(name) if len(kinds) == 1 else row.who, row.at, {kind: v}))
    named = {row.who for row in out if re.search(rf"(?<!\w){re.escape(row.who)}(?!\w)", asked, re.I)}
    return [row for row in out if row.who in named] if named else out


def _column(name):
    """The device in the name of a column: "hall_b_kw" is hall b."""
    units = {"kw", "mw", "w", "kwh", "c", "f", "temp", "power", "load", "degc"}
    return " ".join(part for part in words(name) if part not in units) or name


def _blank(text, spans):
    for start, end in spans:
        text = text[:start] + re.sub(r"[^\n]", " ", text[start:end]) + text[end:]
    return text
