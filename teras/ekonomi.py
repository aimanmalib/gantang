"""Reading a question about World Bank indicators: which indicators and years it names, and how a figure is written."""

import re

YEAR = re.compile(r"(?<![\d$€£.,-])((?:19[6-9]|20\d)\d)(?![\d%]|-\d|[.,]\d)")
CODE = re.compile(r"\b[a-z]{2}(?:\.[a-z0-9]+){2,4}\b", re.I)
BASE = re.compile(r"\bconstant\s+(?:19|20)\d\d\b|\b(?:19|20)\d\d\s+(?:us\$|dollars|prices)", re.I)   # "constant 2015 US$" is a price base, not the year asked
STAMP = re.compile(r"\b(?:as of|updated|snapshot|retrieved|released|published|accessed)\s+(?:(?:in|on|of)\s+)?"
                   r"(?:\d{1,2}\s+)?(?:[a-z]+\s+)?(?:\d{1,2},?\s+)?(?:19|20)\d\d\b", re.I)


def indicators(text, rule):
    """[(code, name)] in the order named. The longest words win, so "GDP per capita" is no GDP and "GDP growth" no level."""
    if codes := [code.upper() for code in CODE.findall(text) if code.upper() in rule["indicators"].values() or code.count(".") >= 2]:
        names = {code: name for name, code in rule["indicators"].items()}
        return [(code, names.get(code, code)) for code in dict.fromkeys(codes)]
    low, place = text.lower(), list(rule["indicators"])
    hits = [(-len(hit[0]), place.index(name), hit.start(), hit.end(), name)
            for name, words in rule["indicator_words"].items() for word in words for hit in re.finditer(rf"(?<!\w)(?:{word})(?!\w)", low)]
    taken = []
    for _, _, start, end, name in sorted(hits):
        if all(end <= first or start >= last for first, last, _ in taken):
            taken.append((start, end, name))
    return [(rule["indicators"][name], name) for name in dict.fromkeys(name for _, _, name in sorted(taken))]


def years(given, text):
    """The years a question asks for, in the order written, the parameter among them."""
    text = BASE.sub(" ", text)
    found = YEAR.findall(STAMP.sub(" ", text)) or ([] if given else YEAR.findall(text))
    return sorted({*found, given} if given else set(found))


def unit_of(title, code, rule):
    held = next((unit for word, unit in rule["units"].items() if word in title), "")
    return held or ("%" if code.endswith((".ZS", ".ZG")) else "")


def written(value, unit):
    """5117993853016.51 US dollars as "5.118 trillion US dollars (5,117,993,853,017)"; a percentage as published."""
    if unit.startswith("%"):
        return f"{value:g} {unit}"
    tail = f" {unit}" if unit else ""
    for size, word in ((1e12, "trillion"), (1e9, "billion"), (1e6, "million")):
        if abs(value) >= size:
            return f"{value / size:.4g} {word}{tail} ({value:,.0f})"
    return (f"{value:,.0f}" if float(value).is_integer() else f"{value:,.2f}") + tail


def change(first, second, unit):
    """How the second figure stands to the first: points between percentages, else percent."""
    gap = second - first
    if unit.startswith("%"):
        return gap, f"{abs(gap):.3g} percentage points"
    return gap, f"{abs(gap) / abs(first) * 100:.3g} %" if first else f"{abs(gap):,.4g}"
