"""Purchase order check: the order as presented compared with the record it should match, field by field."""
import re
from decimal import Decimal

from teras import arah, sisi
from teras.balasan import missing, reply
from teras.soalan import sentences, tokens

VERSION = "1.0.1"
METHOD = ("The question is split into the order as presented and the record (ERP, system, file), at words such as 'record', 'system' or 'on file'. From each "
          "side the PO number, vendor, total and status are read, and from the record a budget or approval limit. Verified = the record exists, the PO number "
          "and vendor are the same (legal suffixes such as Inc or Ltd ignored), the totals agree, the record's status is an open one, and the total is "
          "inside the budget and the approval limit. A field given on one side only is named as not compared.")
WHY_DISTINCT = "Compares the order with the record field by field and names each mismatch, the budget or limit it breaks, and every field it could not compare."
EXAMPLE = "Verify PO-4471 from Acme Corp for $12,000. Our ERP record shows PO-4471, vendor Acme Corporation, $12,000, approved."
PO = re.compile(r"(?<![\w-])(?:(PO[-#]?\s?(?=[\w/-]*\d)[A-Z0-9](?:[\w/-]*[A-Z0-9])?)|(?i:purchase\s+order|P\.O\.|PO)\s*(?i:no\.?|number|num|#|ref)?\s*[:#=]?\s*"
                r"(?=[\w/-]*\d)([A-Z0-9](?:[\w/-]*[A-Z0-9])?))")
NAME = r"((?:[A-Z0-9][\w&.'’-]*)(?:\s+(?:&\s+)?(?:[A-Z][\w&.'’-]*|of|and|de|und))*)"
VENDOR = re.compile(rf"\b(?:(?i:vendor|supplier|seller|payee|from|issued\s+to|made\s+out\s+to)(?:\s+(?i:name|is|was))*\s*:?\s*{NAME}|for\s+(?=[A-Z][a-z]){NAME})")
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
            for m in re.finditer(rf"(?<![\w-])(?:(not|un)\s*)?{re.escape(word)}(?![\w-])", text, re.I):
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


async def answer(ask, client):
    opts = ask.options
    plain = without_asked_status(ask.question, opts)
    parts = sisi.split(plain, opts["sides"])
    claim, record = read_side(parts["claim"], opts), read_side(parts["record"], opts)
    if plain != ask.question and set(record) <= {"po", "vendor"}:   # "Does our ERP show PO-7 as approved?" names the order, not what the record says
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
