"""A purchase order written as an export of a system (cells between ; or |, key=value, JSON): header, line items, approval limit and budget are read and added up again."""
import re
from decimal import Decimal

NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
CUR = r"(?:(?:[A-Z]{1,3})?[$€£¥]|(?:USD|EUR|GBP|MYR|RM|CAD|AUD|SGD|CHF|JPY|NZD)\s?)"
KEYS = {"subtotal": r"sub(?:[ _-]?total)?|net(?:[ _-]?(?:total|amount))?|goods|lines?[ _-]?total", "shipping": r"ship(?:ping)?|freight|frt|delivery|carriage",
        "handling": r"hndl|handling|hdl",
        "tax": r"(?:sales[ _-]?)?tax|vat|gst|hst|sst", "discount": r"disc(?:ount)?|rebate",
        "total": r"(?:grand|po|order|stated|header)?[ _-]?tot(?:al)?(?:[ _-]?(?:amount|due|value))?|gross|amount(?:[ _-]?due)?",
        "limit": r"(?:approval|signing|spend)?[ _-]?(?:cap|limit|ceiling|authority|threshold|max(?:imum)?)",
        "budget": r"alloc(?:ated|ation)?|budget(?:[ _-]?(?:total|amount))?|appropriation|funds",
        "used": r"encumb(?:ered|rance|rances)?|committed|commitments|spent|used|consumed|obligated",
        "left": r"headroom|avail(?:able)?|remaining|balance|uncommitted"}
FIELD = re.compile("|".join(rf"(?P<{name}>(?<![\w-])(?:{words}))" for name, words in KEYS.items()) , re.I)
VALUE = re.compile(rf"[\"']?\s*(?:=|:|>)\s*[\"']?\s*-?{CUR}?\s?({NUM})(?![\w%-])")
CELL = r"\s*[;|\t]\s*"
LINE = re.compile(rf"(?:(?<=[;|\t])|(?<=[;|\t] ))({NUM}){CELL}(?:[A-Za-z]{{1,8}}{CELL})?{CUR}?({NUM}){CELL}{CUR}?({NUM})(?![\w.,]*\w)")
PRICE_FIRST = re.compile(r"\b(?:rate|price|unit[ _-]?(?:price|cost))\b[^;|\t]*[;|\t]\s*(?:qty|quantity|units)\b", re.I)
JSON_LINE = re.compile(rf"\"(?:qty|quantity|units)\"\s*:\s*\"?({NUM})\"?\s*,\s*\"(?:rate|price|unit_?price|unit_?cost)\"\s*:\s*\"?({NUM})\"?\s*,\s*"
                       rf"\"(?:ext(?:ended|ension)?|amount|line_?total|total|stated_?ext)\"\s*:\s*\"?({NUM})", re.I)
ROLE = re.compile(r"\b(?:approved|signed|authori[sz]ed)(?:[ _-]?by)?\s*[;|:=]\s*\"?([A-Za-z][\w .&/-]{2,40}?)\s*[;|\",]", re.I)
CODE = re.compile(r"(?<![\w-])(?:PRJ|PROJ|CC|WBS|GL|BUD|FUND)-[\w-]+")


def number(text):
    return Decimal(text.replace(",", ""))


def money(value):
    return f"{value:,.2f}"


def looks_like(text):
    return len(re.findall(r"[;|\t]", text)) > 5 or len(re.findall(r"\w=", text)) > 2 or text.count('":') > 3


def parts(text, po):
    """(what is asked, the export of the order asked for): the export starts at the order's second mention, or at the first mark of a record."""
    at = [m.start() for m in re.finditer(re.escape(po), text)] if po else []
    signs = re.search(r"(?:^|\s)#\s|[\w\"]+[;|][^\s;|]|\{\s*\"|\w+=[\d\"]", text)
    start = signs.start() if signs else 0
    held = next((spot for spot in at if spot >= start), None)
    data = text[start:]
    if held is not None and (tag := re.search(r"([A-Z][A-Z_-]{1,14})\s*[;|=]\s*$", text[start:held])):   # "PO_HDR;" before each order of a register
        opens = [m.start() for m in re.finditer(rf"(?<![\w-]){re.escape(tag[1])}\s*[;|=]", text[start:])]
        mine = max(spot for spot in opens if start + spot <= held)
        after = [spot for spot in opens if spot > mine]
        data = text[start + mine:]
        if after:
            data = text[start + mine:start + after[0]] + (" " + tail if (tail := shared(text[start + after[-1]:])) else "")
    return text[:start], data


def shared(text):
    """The approval and budget records behind the last order: they hold for every order of the export."""
    found = re.search(r"(?<!\w)(?:MATRIX|APPROVALS?|LIMITS?|BUDGET|FUNDS)\b", text)
    return text[found.start():] if found else ""


def fields(data):
    """{name: value} with the first value of each name; line totals inside JSON items do not count."""
    data, found = JSON_LINE.sub(" ", data), {}
    for m in FIELD.finditer(data):
        if (value := VALUE.match(data, m.end())) and m.lastgroup not in found:
            found[m.lastgroup] = number(value[1])
    return found


def columns(data):
    """The amounts under a row of headings ("SUB;SHIP;TOTAL 100.00;5.00;105.00"), whose last heading and first value may have run together."""
    for mark in ";|\t":
        cells = [cell.strip() for cell in data.split(mark)]
        for first in range(len(cells)):
            names = []
            while first + len(names) < len(cells) and (m := re.match(r"[A-Za-z][A-Za-z _-]*", cells[first + len(names)])) and m.group() == cells[first + len(names)]:
                names.append(m.group())
            joined = cells[first + len(names)] if first + len(names) < len(cells) else ""
            head, _, value = joined.partition(" ")
            known = [m.lastgroup if (m := FIELD.fullmatch(name)) else None for name in (*names, head)]
            if len(names) < 2 or "total" not in known or len(set(known) - {None}) < 2:
                continue
            row = [value, *cells[first + len(names) + 1:]][:len(known)]
            row[-1] = row[-1].split(" ")[0]
            read = {name: re.fullmatch(rf"{CUR}?({NUM})", cell) for name, cell in zip(known, row, strict=False) if name}
            return {name: number(m[1]) for name, m in read.items() if m}
    return {}


def items(data):
    rows = [tuple(map(number, m.groups())) for m in JSON_LINE.finditer(data)] or [tuple(map(number, m.groups())) for m in LINE.finditer(data)]
    return [(b, a, c) for a, b, c in rows] if PRICE_FIRST.search(data) else rows


def checked(text, po, vendor, same_name, tolerance):
    """([(check, passed, sentence)], total) of an export, or None when the text is none or states no total."""
    if not looks_like(text):
        return None
    put, data = parts(text, po)
    headed = columns(data)
    found, rows = headed | fields(data), [row for row in items(data) if not headed or not set(row) <= set(headed.values())]   # "100.00|5.00|105.00" under headings is no line
    if "total" not in found or len(found) + bool(rows) < 3:
        return None
    total, out = found["total"], []
    claimed = re.search(rf"{CUR}\s?({NUM})", put)
    faults = [f"{po} is not in the export"] if po and po not in data else []
    if vendor and not same_name(vendor, data):
        faults.append(f"the export does not name {vendor}")
    faults += [f"{code} is not in the export" for code in dict.fromkeys(CODE.findall(put)) if code not in data]
    if claimed and abs(number(claimed[1]) - total) > tolerance:
        faults.append(f"{money(number(claimed[1]))} is claimed and the export has {money(total)}")
    out.append(("header", not faults, "; ".join(faults) or (
        f"order, supplier and total of {money(total)} agree with the claim" if claimed else "the order and its supplier are in the export")))
    if rows:
        wrong = [f"{q:,f} × {money(p)} is {money(q * p)}, not {money(e)}" for q, p, e in rows if abs(q * p - e) > tolerance]
        out.append(("line items", not wrong, "; ".join(wrong) or f"all {len(rows)} lines multiply out"))
    base = sum((e for _, _, e in rows), Decimal(0)) if rows else found.get("subtotal")
    if rows and "subtotal" in found:
        fits = abs(base - found["subtotal"]) <= tolerance
        out.append(("subtotal", fits, f"the lines come to {money(base)}" + ("" if fits else f", not the stated {money(found['subtotal'])}")))
    if base is not None:
        base = found.get("subtotal", base)
        extras = [(name, found[name]) for name in ("shipping", "handling", "tax", "discount") if name in found]
        due = base + sum((-value if name == "discount" else value for name, value in extras), Decimal(0))
        told = money(base) + "".join(f" {'-' if name == 'discount' else '+'} {name} {money(value)}" for name, value in extras)
        fits = abs(due - total) <= tolerance
        out.append(("total", fits, f"{told} = {money(due)}" + ("" if fits else f", not the stated {money(total)}")))
    if "limit" in found:
        role, fits = ROLE.search(data), total <= found["limit"]
        out.append(("approval limit", fits, f"the total of {money(total)} is {'within' if fits else 'over'} the {money(found['limit'])} limit"
                    + (f" of the approver ({role[1]})" if role else "")
                    + ("" if fits else f" by {money(total - found['limit'])}")))
    room = found.get("left", found["budget"] - found.get("used", Decimal(0)) if "budget" in found else None)
    if room is not None:
        fits = total <= room
        out.append(("budget headroom", fits, f"{money(room)} is free, " + (
            f"{money(room - total)} more than the total" if fits else f"{money(total - room)} less than the total")))
    return out, total
