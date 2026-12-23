"""Attach each figure in a question to the business document it belongs to: invoice, purchase order, goods receipt, ledger.

The rules look at words next to the figure first, then at the last document named in the sentence, then at the sentence before.
"""
import re
from bisect import bisect
from dataclasses import dataclass
from decimal import Decimal

from teras.soalan import sentences, tokens

DOCUMENTS = {
    "ledger": r"(?:general |ap |accounts payable |sub-?)?ledger|accounts payable|gl\b|posted|postings?|booked|recorded|journal|(?:the|our|its) books|"
              r"ap\b|erp|entry|entries|accounting (?:system|records?)",
    "po": r"purchase orders?|pos?\b|ordered|order\b|contract(?:ed)?|agreed|authori[sz]ed|approved",
    "receipt": r"goods receipts?(?: notes?)?|receiving (?:report|log|record)s?|grns?\b|delivery notes?|packing slips?|received(?! (?:an?|the|your|our) (?:\w+ )?invoice)|"
               r"delivered|receipts?|warehouse (?:confirmed|counted|log)",
    "invoice": r"invoices?|invoiced|billed|bills?\b|charged|charges",
}
CONCEPTS = {
    "unit_price": r"each\b|per (?:unit|piece|item|box|case|kg|hour|licen[cs]e|seat|\w+)|apiece|/ ?(?:unit|ea|pc|kg|hr|hour)\b|unit (?:price|cost)|price per unit",
    "credit": r"credit (?:notes?|memos?)|credit of|credited(?! to)|credits?\b(?! (?:to|card|terms?|account))",
    "debit_note": r"debit (?:notes?|memos?)",
    "withholding": r"withholding(?: tax)?|withheld|retention|retainage",
    "tax": r"(?:sales |state |input )?tax\b|vat\b|gst\b|hst\b",
    "freight": r"freight|shipping|handling|delivery (?:charge|fee)s?|surcharge",
    "discount": r"discounts?|rebate",
    "payment": r"payments?\b(?! terms)|paid|remitted|remittance|deposit|prepaid|prepayment|advance",
    "tolerance": r"toleran\w+|threshold",
    "rate": r"exchange rate|fx rate",
    "claimed": r"difference|discrepancy|variance|mismatch|gap",
    "subtotal": r"sub-?total|before tax|excluding (?:tax|vat|gst)|pre-tax|net of tax|goods value|merchandise",
    "balance": r"balance|outstanding|open item|remaining|net\b",
    "total": r"total|amount(?: due)?|gross|including (?:tax|vat|gst)|sum",
}
PREFIXES = {"inv": "invoice", "invoice": "invoice", "po": "po", "purchase order": "po", "order": "po", "grn": "receipt", "gr": "receipt",
            "goods receipt": "receipt", "receipt": "receipt", "je": "ledger", "gl": "ledger", "ap": "ledger", "journal entry": "ledger",
            "account": "ledger", "acct": "ledger"}
FILLER = r"(?:\s|\(|\)|,(?= (?:including|excluding))|(?:in|of|for|as|is|was|a|an|the|early|payment(?= discount)|trade|state|\d+(?:\.\d+)?%)\b)*"
BREAK = re.compile(r"[;,()]|\band\b|\bplus\b|\bbut\b|\bwhile\b|\bless\b|\bminus\b|\bwith\b|\bagainst\b|\bversus\b|\bvs\b", re.I)

DOC_RE = {name: re.compile(rf"\b(?:{pattern})", re.I) for name, pattern in DOCUMENTS.items()}
CONCEPT_RE = {name: re.compile(rf"(?<!\w)(?:{pattern})", re.I) for name, pattern in CONCEPTS.items()}
AFTER_RE = {name: re.compile(rf"{FILLER}(?:{pattern})", re.I) for name, pattern in CONCEPTS.items()}
DOC_AFTER = re.compile(r"\s*(?:\w+\s+){0,2}?(?:in|on|to|per|by|under)\s+(?:(?:the|our|its|a|an)\s+)?(?:\w+\s+)??(?P<doc>ledger|general ledger|accounts payable|books|gl\b|"
                       r"purchase order|po\b|invoice|goods receipt|grn\b)(?!\s*(?:as|at|for|with|of|shows?|has|balance|entry|posting|total|is)\b)", re.I)
QTY_AFTER = re.compile(r"\s*(?:of\s+[\w-]+\s+)?(?:(?:were|was|are|have been|had been|actually|only|units?|items?)\s+)*"
                       r"(?P<verb>received|delivered|ordered|billed|invoiced|accepted|approved)\b", re.I)
MONEY_SHAPE = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d{2}")
BEFORE_AMOUNT = re.compile(r"(?:\b(?:total\w*|amount\w*|for|of|at|as|is|was|shows?|has|have|had|balance|rate|posted|recorded|booked|paid|price)|[:=@x×])\s*$", re.I)
VERBS = {"received": "receipt", "delivered": "receipt", "accepted": "receipt", "approved": "receipt", "ordered": "po", "billed": "invoice", "invoiced": "invoice"}
NAMED_AFTER = {"ledger": "ledger", "general ledger": "ledger", "accounts payable": "ledger", "books": "ledger", "gl": "ledger", "purchase order": "po",
               "po": "po", "invoice": "invoice", "goods receipt": "receipt", "grn": "receipt"}
GENERIC = {"", "unit", "item", "piece", "pc", "pcs", "ea", "x", "good", "product"}


@dataclass
class Fact:
    doc: str
    concept: str
    value: Decimal
    currency: str | None
    ref: str          # nearest identifier before the figure in the same sentence
    text: str         # the clause it came from
    percent: bool = False


@dataclass
class Line:
    doc: str
    item: str
    quantity: Decimal
    price: Decimal | None = None


def _last(patterns, text):
    """Name of the pattern whose last match ends furthest right (longest match breaks a tie)."""
    best = None
    for name, pattern in patterns.items():
        for match in pattern.finditer(text):
            key = (match.end(), match.end() - match.start())
            if best is None or key > best[0]:
                best = (key, name, match)
    return best


class Sentence:
    """Documents named in one sentence, found once and then asked for any position in it."""

    def __init__(self, text, start, end, carried):
        named = sorted((m.start(), m.end(), name) for name, pattern in DOC_RE.items() for m in pattern.finditer(text, start, end))
        self.breaks = [m.start() for m in BREAK.finditer(text, start, end)]
        self.steps = []  # (position from which it holds, document)
        here, clause, seen = carried, -1, set()
        for at, stop, name in named:
            if bisect(self.breaks, at) != clause:
                clause, seen = bisect(self.breaks, at), set()
            # Inside one clause a ledger keeps an invoice it only mentions.
            here = "ledger" if name == "invoice" and "ledger" in seen else name
            seen.add(name)
            self.steps.append((stop, here))
        self.carried, self.stops = carried, [stop for stop, _ in self.steps]

    def document(self, position):
        """The document named last before the position, or the one carried over from the sentence before."""
        index = bisect(self.stops, position)
        return self.steps[index - 1][1] if index else self.carried


def _item(text, token):
    if token.extra.rstrip("s") not in GENERIC:
        after = re.match(r"\s+of\s+(?:the\s+)?([\w-]+)", text[token.end:]) if token.extra.rstrip("s") in {"box", "case", "carton", "boxe", "bag", "roll"} else None
        return (after.group(1) if after else token.extra).lower().rstrip("s")
    after = re.match(r"\s+(?:of\s+)?(?:the\s+)?((?:SKU[- ]?)?[A-Z]*-?\d[\w-]*|(?<=of )[\w-]+)", text[token.end:], re.I)
    return after.group(1).lower().rstrip("s") if after and token.extra else ""


def read(text):
    """(facts, lines): the amounts and percentages, and the quantity lines, each attached to a document."""
    facts, lines, carried = [], [], None
    everything = tokens(text)
    for start, end in sentences(text):
        inside = [t for t in everything if start <= t.start < end]
        sentence = Sentence(text, start, end, carried)
        ref, edge, open_line, rated = "", start, None, None
        for index, token in enumerate(inside):
            if token.kind == "id":
                if token.extra not in ("line", "item", "account", "acct", "sku"):
                    ref = re.sub(r"^(?:invoice|purchase order|credit (?:note|memo)|journal entry)s?\s+(?:no\.?|number|#|reference|ref)?\s*#?", "", token.value, flags=re.I)
                continue
            if token.kind in ("date", "term"):
                continue
            stop = inside[index + 1].start if index + 1 < len(inside) else end
            doc = sentence.document(token.start)
            before = text[edge:token.start]
            clause = BREAK.split(before)[-1]
            after = text[token.end:stop]
            following = DOC_AFTER.match(after)
            if following:
                doc = NAMED_AFTER[following["doc"].lower()]
            if token.kind == "quantity" or (token.kind == "number" and QTY_AFTER.match(after)) or (
                    token.kind == "number" and doc == "receipt" and re.search(r"(?:only|just|received|of|delivered|shows|for)\s*$", before, re.I)):
                verb = QTY_AFTER.match(after)
                own = VERBS.get(token.extra) or (VERBS[verb["verb"].lower()] if verb else None)
                open_line = Line(own or doc or "invoice", "" if token.extra in VERBS else _item(text, token), token.value)
                lines.append(open_line)
                edge = token.end
                continue
            if token.kind == "number" and not (MONEY_SHAPE.fullmatch(text[token.start:token.end]) or BEFORE_AMOUNT.search(before)):
                continue
            concept = next((name for name, pattern in AFTER_RE.items() if pattern.match(after)), None)
            if concept is None:
                named = _last(CONCEPT_RE, clause)
                concept = named[1] if named else None
            if concept is None and rated and re.fullmatch(r"[\s(=:,]*(?:(?:is|of|or|amounts to|comes to)\s*)?", before, re.I):
                concept = rated  # "sales tax of 7.5% is $150.00"
            rated = concept if token.kind == "percent" else None
            if open_line and open_line.price is None and token.kind != "percent" and concept in (None, "unit_price", "claimed") and re.search(
                    r"(?:\bat|@|[x×]|\bfor|\bprice of|\bpriced at|=|:)\s*$|\b(?:unit|contract|agreed)\w* (?:price|cost|rate)\b", before, re.I) and (
                    concept == "unit_price" or not re.search(r"\bfor\s*$", before, re.I)):
                concept = "unit_price"
            if concept == "unit_price":
                if open_line and open_line.price is None and open_line.doc == doc:
                    open_line.price = token.value
                else:
                    lines.append(Line(doc or "invoice", "", Decimal(0), token.value))
            else:
                facts.append(Fact(doc or "invoice", concept or ("percent" if token.kind == "percent" else "total"), token.value,
                                  token.extra or None, ref, before.strip(), token.kind == "percent"))
            edge = token.end
        carried = sentence.document(end)
    return facts, lines
