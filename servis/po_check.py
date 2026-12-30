"""Purchase order check: the order as presented compared with the record it should match, field by field."""
import re
from decimal import Decimal

from teras import arah, eksport, patahbaris, pesanan, sisi
from teras.balasan import missing, reply
from teras.soalan import sentences, tokens

VERSION = "1.2.0"
METHOD = ("The question is split into the order as presented and the record (ERP, system, file), at words such as 'record', 'system' or 'on file'. From each "
          "side the PO number, vendor, total and status are read, and from the record a budget or approval limit. Verified = the record exists, the PO number "
          "and vendor are the same (legal suffixes such as Inc or Ltd ignored), the totals agree, the record's status is an open one, and the total is "
          "inside the budget and the approval limit. A field given on one side only is named as not compared. In a register the row of the order asked for "
          "is the record. An order on its own is checked by adding up its lines; ordered, received and billed quantities are compared when all are given. An export "
          "of a system (cells, key=value, JSON) is checked part by part: header, each line, subtotal, total, approval limit and budget headroom.")
WHY_DISTINCT = "Compares the order with the record field by field and names each mismatch, the budget or limit it breaks, and every field it could not compare."
EXAMPLE = "Verify PO-4471 from Acme Corp for $12,000. Our ERP record shows PO-4471, vendor Acme Corporation, $12,000, approved."
PO = re.compile(r"(?<![\w-])(?:(PO[-#]?\s?(?=[\w/-]*\d)[A-Z0-9](?:[\w/-]*[A-Z0-9])?)|(?i:purchase\s+order|P\.O\.|PO)\s*(?i:no\.?|number|num|#|ref)?\s*[:#=]?\s*"
                r"(?=[\w/-]*\d)([A-Z0-9](?:[\w/-]*[A-Z0-9])?))")
NAME = r"((?:[A-Z0-9][\w&.'’-]*)(?:\s+(?:&\s+)?(?:[A-Z][\w&.'’-]*|of|and|de|und))*)"
VENDOR = re.compile(rf"\b(?:(?i:vendor|supplier|seller|payee|from|issued\s+to|made\s+out\s+to)(?:\s+(?i:name|is|was))*\s*:?\s*{NAME}|for\s+(?=[A-Z][a-z]){NAME})")
NO_STATUS = r"(?![\w-]|\s+to\s+(?-i:[A-Z])|\s+(?:vendor|supplier)s?\b)"   # "issued to Acme" and "approved vendors" say nothing about the order
BUDGET = re.compile(r"\b(?:budget|remaining|available|left)\b[^$€£\d]{0,30}$", re.I)
LIMIT = re.compile(r"\b(?:limit|authori[sz]ed\s+up\s+to|authority|threshold|cap)\b[^$€£\d]{0,30}$", re.I)


def norm_po(value):
    return re.sub(r"^PO", "", re.sub(r"[^A-Z0-9]", "", value.upper())) if value else None


def norm_vendor(value, suffixes):
    if not value:
        return None
    words = re.sub(r"[^\w\s&]", " ", value.lower()).split()
    while words and words[-1] in suffixes:
        words.pop()
    return " ".join(w for w in words if w not in ("the",)) or None


def status_of(text, opts):
    """The record's status word: the one written last wins; 'not approved' is not approved."""
    found = []
    for kind in ("bad", "ok"):
        for word in opts["statuses"][kind]:
            for m in re.finditer(rf"(?<![\w-])(?:(not|un)\s*)?{re.escape(word)}{NO_STATUS}", text, re.I):
                found.append((m.start(), "bad" if m.group(1) and kind == "ok" else kind, m.group().lower()))
    return max(found)[1:] if found else (None, None)


def without_asked_status(question, opts):
    """The question with the status words blanked in a sentence that only asks for them ("Is PO-7 genuine and approved?", "Is it approved in our ERP?"):
    they are no record. A status in a clause of its own behind a named record ("Does it match our system, where it is approved?") is kept."""
    words = "|".join(re.escape(word) for kind in opts["statuses"].values() for word in kind)
    out = question
    for start, end in sentences(question):
        put = question[start:end]
        if put.rstrip().endswith("?") and arah.STARTS.match(put):
            for m in re.finditer(rf"(?<![\w-])(?:{words})(?![\w-])", put, re.I):
                if not re.search(r"[,;:]|\b(?:where|which|whose)\b", sisi.split(put[:m.start()], opts["sides"])["record"], re.I):
                    out = out[:start + m.start()] + " " * len(m.group()) + out[start + m.end():]
    return out


def read_side(text, opts):
    side = {}
    if m := PO.search(text):
        side["po"] = m.group(1) or m.group(2)
    for m in VENDOR.finditer(text):
        name = re.split(r"\s+(?:for|at|with|on|in|totals?|amount)\b|\.\s", m.group(1) or m.group(2))[0].strip(" .,'’")
        if name and not PO.fullmatch(name) and not norm_po(name).isdigit():
            side["vendor"] = name
            break
    amounts, extra = [], []
    for t in tokens(text):
        if t.kind != "money":
            continue
        before = text[max(0, t.start - 40):t.start]
        key = "budget" if BUDGET.search(before) else "limit" if LIMIT.search(before) else None
        if key and key not in side:
            side[key] = t.value
        else:
            (amounts if not key else extra).append(t.value)
    if amounts:
        side["amount"] = amounts[0] if len(set(amounts)) == 1 else max(amounts)
        if len(set(amounts)) > 1:
            side["several"] = sorted(set(amounts))
    kind, word = status_of(text, opts)
    if kind:
        side["status"], side["status_ok"] = word, kind == "ok"
    return side


def money(value):
    return f"{value:,.2f}"


def worked(ask, text):
    """The reply for an order whose lines are to be added up, or whose papers give quantities; None for any other question."""
    po, vendor = ask.get("po_number") or next((m[1] or m[2] for m in PO.finditer(text)), None), ask.get("vendor") or None
    name = f"Purchase order {po}" if po else "The purchase order"
    total = pesanan.added(text)
    if total:
        limit = next((t.value for t in tokens(text) if t.kind == "money" and LIMIT.search(text[max(0, t.start - 40):t.start])), None)
        gap, over = total.total - total.due, limit is not None and total.total > limit
        fits = abs(gap) <= Decimal(str(ask.options["amount_tolerance"]))
        steps = f"the lines come to {money(total.lines)}" + "".join(f", {'less' if key == 'discount' else 'plus'} {key} {money(value)}" for key, value in total.extras)
        said = f"{name} {'adds up' if fits else 'does not add up'}: {steps}" + (f", which is {money(total.due)}" if total.extras else "")
        said += f"; the stated total is {money(total.total)}" + ("" if fits else f", {money(abs(gap))} {'too high' if gap > 0 else 'too low'}")
        ok, head = fits and not over, said + (f". The total is over the approval limit of {money(limit)}" if over else "") + "."
        head, compared = f"{'Verified' if ok else 'Not verified'}: {head}", ["line items", "total"]
    elif found := pesanan.quantities(text):
        (ok, head), compared = pesanan.three_way(name, found), list(found)
    else:
        return None
    return reply(head, verdict="verified" if ok else "not_verified", method=METHOD, confidence="partial", compared=compared,
                 fields={"po_number": po, "verified": ok, "status": "matched" if ok else "mismatch", "amount": total.total if total else None, "vendor": vendor},
                 limitations=["Works on the figures written in the question; it does not look the order up in any system."])


def exported(ask, text):
    """The reply for an order inside an export of a system, each part checked and the failed ones named first; None for any other question."""
    po, vendor = ask.get("po_number") or next((m[1] or m[2] for m in PO.finditer(text)), None), ask.get("vendor") or None
    suffixes = set(ask.options["vendor_suffixes"])
    found = eksport.checked(text, po, vendor, lambda name, data: f" {norm_vendor(name, suffixes)} " in f" {norm_vendor(data, ())} ",
                            Decimal(str(ask.options["amount_tolerance"])))
    if not found:
        return None
    checks, total = found
    failed, passed = [check for check in checks if not check[1]], [check for check in checks if check[1]]
    name = f"purchase order {po}" if po else "the purchase order"
    if failed:
        head = f"Not verified: {name} fails on {' and '.join(what for what, _, _ in failed)}: {'; '.join(told for _, _, told in failed)}."
        head += f" Passed: {'; '.join(f'{what} ({told})' for what, _, told in passed)}." if passed else ""
    else:
        head = f"Verified: {name} passes every check: {'; '.join(f'{what} ({told})' for what, _, told in passed)}."
    return reply(head, verdict="not_verified" if failed else "verified", method=METHOD, confidence="partial",
                 fields={"po_number": po, "verified": not failed, "status": "mismatch" if failed else "matched", "amount": total, "vendor": vendor},
                 mismatches=[told for _, _, told in failed], compared=[what for what, _, _ in checks],
                 checks=[{"check": what, "passed": ok, "detail": told} for what, ok, told in checks],
                 limitations=["Works on the export written in the question; it does not look the order up in any system.",
                              "A rule that the export does not state, such as a second signature, is not checked."])


def listed(text, po):
    """{"po", "vendor"} of a record written as a bare list, "On file: A-17, Acme Ltd, USD 900.00"."""
    m = re.search(rf":\s*((?=[\w/-]*\d)[\w/-]{{4,}}),\s+([^\d$€£;]{{2,80}}?),?\s+{pesanan.CUR}\s?\d", text)
    return {"po": m[1], "vendor": m[2]} if m and po else {}


async def answer(ask, client):
    opts, text = ask.options, pesanan.rows(patahbaris.tables(ask.question))
    if body := exported(ask, ask.question):
        return body
    row = pesanan.register(text, ask.get("po_number") or next((m.group() for m in PO.finditer(arah.asked(text))), ""), PO)
    if row == "":
        return reply(f"Not verified: purchase order {ask.get('po_number') or 'asked for'} is not in the list given.", verdict="not_verified",
                     method=METHOD, confidence="partial",
                     fields={"po_number": ask.get("po_number") or None, "verified": False, "status": "not_listed", "amount": None, "vendor": ask.get("vendor") or None},
                     limitations=["Only the list in the question was read."])
    if not row and (body := worked(ask, text)):
        return body
    if row:
        seller = norm_vendor(ask.get("vendor"), set(opts["vendor_suffixes"]))
        named = f" Vendor: {ask.get('vendor')}." if seller and re.search(rf"\b{re.escape(seller)}\b", norm_vendor(row, ()) or "") else ""
        text = f"{arah.asked(text)}\nRecord: {pesanan.ITEM.sub(' ', row)}.{named}"
    elif text != ask.question and not sisi.split(text, opts["sides"])["record"]:   # a table of the order beside other papers is the record
        text = f"Record: {text}"
    plain = without_asked_status(text, opts)
    parts = sisi.split(plain, opts["sides"])
    claim, record = read_side(parts["claim"], opts), read_side(parts["record"], opts)
    record = listed(parts["record"], ask.get("po_number")) | record
    if plain != text and set(record) <= {"po", "vendor"}:   # "Does our ERP show PO-7 as approved?" names the order, not what the record says
        claim, record = record | claim, {}
    if ask.get("po_number"):
        claim["po"] = ask.get("po_number")
    if ask.get("vendor"):
        claim["vendor"] = ask.get("vendor")
    one_side = not record and any(k in claim for k in ("status", "budget", "limit"))
    if one_side:  # one description with a status or budget: it is the record, and nothing was presented to compare with it
        claim, record = {}, claim
    if not claim and not record:
        return missing(["the purchase order number"], EXAMPLE, METHOD)
    po = record.get("po") or claim.get("po")
    vendor = record.get("vendor") or claim.get("vendor")
    amount = record.get("amount", claim.get("amount"))
    suffixes = set(opts["vendor_suffixes"])
    if not record:
        head = (f"Not verified: no record of {f'purchase order {po}' if po else 'the purchase order'} was given to check against. "
                "This service compares an order with the record you give it and holds no purchase-order database.")
        return reply(head, method=METHOD, confidence="partial", verdict="no_record",
                     fields={"po_number": po, "verified": False, "status": "no_record", "amount": amount, "vendor": vendor},
                     mismatches=[], not_compared=["record"], limitations=["No record was in the question, so nothing could be confirmed."])
    mismatches, compared, not_compared = [], [], []
    pairs = (("po", "PO number", norm_po, str), ("vendor", "vendor", lambda v: norm_vendor(v, suffixes), str),
             ("amount", "total", lambda v: v, money))
    for key, label, norm, show in pairs:
        if one_side:
            break
        if key in claim and key in record:
            same = (abs(claim[key] - record[key]) <= Decimal(str(opts["amount_tolerance"]))) if key == "amount" else norm(claim[key]) == norm(record[key])
            compared.append(label)
            if not same:
                mismatches.append(f"{label} {show(claim[key])} presented, {show(record[key])} on record")
        elif key in claim or key in record:
            not_compared.append(label)
    if record.get("status_ok") is False:
        mismatches.append(f"the record's status is {record['status']}")
    for key, label in (("budget", "budget"), ("limit", "approval limit")):
        if key in record and amount is not None and amount > record[key]:
            mismatches.append(f"the total {money(amount)} is over the {label} of {money(record[key])}")
    for side in (claim, record):
        if "several" in side:
            not_compared.append(f"several totals ({', '.join(money(v) for v in side['several'])}), the largest was used")
    verified = not mismatches and (bool(compared) or one_side)
    status = record.get("status") or ("matched" if verified else "mismatch")
    name = f"Purchase order {po}" if po else "The purchase order"
    if verified:
        head = f"Verified: {name} matches the record" + (f" ({', '.join(compared)} agree" if compared else " (nothing presented to compare")
        head += f"; status {record['status']})." if record.get("status") else ")."
    elif mismatches:
        head = f"Not verified: {name} does not match the record: " + "; ".join(mismatches) + "."
    else:
        head = f"Not verified: {name} has a record, but no field was given on both sides to compare."
    if not_compared:
        head += f" Not compared: {', '.join(not_compared)}."
    sure = not not_compared and not one_side and {"PO number", "vendor"} <= set(compared)
    limitations = ["Compares the figures and names written in the question; it does not look the order up in any system.",
                   "Vendor names are compared after case, punctuation and legal suffixes are removed; other spellings count as a mismatch."]
    return reply(head, verdict="verified" if verified else "not_verified", method=METHOD, confidence="computed" if sure else "partial",
                 fields={"po_number": po, "verified": verified, "status": status, "amount": amount, "vendor": vendor},
                 mismatches=mismatches, compared=compared, not_compared=not_compared, budget=record.get("budget"), approval_limit=record.get("limit"),
                 limitations=limitations)
