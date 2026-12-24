"""Attach each figure in a question to the business document it belongs to: invoice, purchase order, goods receipt, ledger.

The rules look at words next to the figure first, then at the last document named in the sentence, then at the sentence before.
"""
import re
from bisect import bisect
from dataclasses import dataclass
from decimal import Decimal

from teras.pasti import GAP_AFTER, MORE, OWN_NOUN, PAYING, POINTING, hedged, is_charge, tied
from teras.soalan import MONTH, sentences, tokens

DOCUMENTS = {
    "ledger": r"(?:general |ap |accounts payable |sub-?)?ledger|accounts payable|gl\b|posted|postings?|booked|recorded|journal|(?:the|our|its|my|your|their) books|"
              r"ap\b|erp|entry|entries|accounting (?:system|records?)",
    "po": r"purchase orders?|pos?\b|ordered|order\b|contract(?:ed)?|agreed|authori[sz]ed|approved",
    "receipt": r"goods receipts?(?: notes?)?|receiving (?:report|log|record)s?|grns?\b|delivery notes?|packing slips?|received(?! (?:an?|the|your|our) (?:\w+ )?invoice)|"
               r"delivered|receipts?|time ?sheets?|warehouse (?:confirmed|counted|log)",
    "invoice": r"invoices?|invoiced|billed|bills?\b|charged|charges",
}
CONCEPTS = {
    "unit_price": r"each\b|per (?:unit|piece|item|box|case|kg|hour|licen[cs]e|seat|\w+)|apiece|/ ?(?:unit|ea|pc|kg|hr|hour)\b|unit (?:price|cost)|price per unit|"
                  r"(?:agreed|contract(?:ed)?|hourly|daily|unit|po|order) (?:rate|price)",
    "credit": r"credit (?:notes?|memos?)|credit of|credited(?! to)|credits?\b(?! (?:to|card|terms?|account))|refund(?:s|ed)?\b",
    "debit_note": r"debit (?:notes?|memos?)",
    "withholding": r"withholding(?: tax)?|withheld|retention|retainage",
    "tax": r"(?:(?:sales|state|input|output|service|consumption|value[- ]added|local|city|excise|import|goods and services|use|turnover) )?tax\b|vat\b|[ph]st\b|"
           r"[csiq]?gst\b|sst\b|qst\b|ppn\b|iva\b|tva\b|mwst\b|(?:(?:import|customs|excise|stamp) )?dut(?:y|ies)\b|lev(?:y|ies)\b",
    "freight": r"freight|shipping|handling|delivery (?:charge|fee)s?|surcharge",
    "discount": r"discounts?|rebate",
    "payment": r"(?:(?:down|up-?front|initial|partial|part|advance|interim|progress|prior) )?payments?\b(?! terms)|paid|remitted|remittance|deposit|prepaid|"
               r"prepayment|advance",
    "tolerance": r"toleran\w+|threshold|allow\w*(?: for)?(?: an?)? (?:variance|difference)|(?:differences?|variances?)(?: of)? (?:under|below|up to|less than|within|"
                 r"smaller than)",
    "rate": r"exchange rate|fx rate",
    "fee": r"(?:bank|wire|transfer|transaction|processing) (?:fees?|charges?)",
    "other": r"(?:[a-z-]+ )?fees?\b|(?:service|admin\w*|fuel|set-?up|call-?out) charges?|mark-?up\b|interest\b|penalt(?:y|ies)\b",
    "claimed": r"difference|discrepancy|variance|mismatch|gap\b|shortfall|(?:off|out|short|differs?|differ|apart|lower|higher|less|more|exceeds?[\w ]*|wrong|misses|"
               r"(?:over|under)(?:stated|states?|posted|recorded|paid|billed|charged)?(?: it| the \w+)?) by|missing|the other",
    "subtotal": r"sub-?total|(?:before|excluding|net of) (?:tax|vat|gst|sst)\b(?! of\b)|pre-tax|goods\b(?! (?:receipts?|received|notes?))|merchandise|"
                r"net\b(?! (?:balance|amount due|of\b))",
    "balance": r"balance|outstanding|open item|remaining|owed|owing|unpaid|open\b|due\b(?! (?:on|in|by|date|within))",
    "total": r"after (?:adding )?(?:the )?(?:tax|vat|gst|sst)\b|total|amount(?: due)?|gross|including (?:tax|vat|gst)|sum",
}
PREFIXES = {"inv": "invoice", "invoice": "invoice", "po": "po", "purchase order": "po", "order": "po", "grn": "receipt", "gr": "receipt",
            "goods receipt": "receipt", "receipt": "receipt", "je": "ledger", "gl": "ledger", "ap": "ledger", "journal entry": "ledger",
            "account": "ledger", "acct": "ledger"}
FILLER = (r"(?:\s|(?<= of )(?:that|it|this|which)\b|\(|\)|,(?= (?:including|excluding))|(?:in|of|for|as|is|was|has|have|had|been|already|a|an|the|early|payment(?= discount)|"
          r"trade|state|still|now|currently|\d+(?:\.\d+)?%)\b)*")
BREAK = re.compile(r"[;,()+]|\band\b|\bplus\b|\bbut\b|\bwhile\b|\bless\b|\bminus\b|(?<!paid )\bwith\b|\bagainst\b|\bversus\b|\bvs\b", re.I)

CLAUSE = re.compile(BREAK.pattern + r"|:(?=\s+(?:the |our |an? )?invoice)", re.I)

DOC_RE = {name: re.compile(rf"\b(?:{pattern})", re.I) for name, pattern in DOCUMENTS.items()}
CONCEPT_RE = {name: re.compile(rf"(?<!\w)(?:{pattern})", re.I) for name, pattern in CONCEPTS.items()}
AFTER_RE = {name: re.compile(rf"{FILLER}(?:{pattern})", re.I) for name, pattern in CONCEPTS.items()}
DOC_AFTER = re.compile(r"\s*(?:(?!tie|agree|match|reconcil|compar|correspond|outstanding|owed|due|unpaid|open)\w+\s+){0,2}?"
                       r"(?:in|on|to|into|per|by|under)\s+(?:(?:the|our|its|a|an)\s+)?(?:\w+\s+)??"
                       r"(?P<doc>ledger|general ledger|accounts payable|books|gl\b|"
                       r"purchase order|po\b|invoice|goods receipt|grn\b)(?!\s*(?:as|at|for|with|of|shows?|has|balance|entry|posting|total|is)\b)", re.I)
QTY_AFTER = re.compile(r"\s*(?:of\s+[\w-]+\s+)?(?:(?:were|was|are|have been|had been|actually|only|units?|items?)\s+)*"
                       r"(?P<verb>received|delivered|ordered|billed|invoiced|accepted|approved)\b", re.I)
MONEY_SHAPE = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d{2}")
BEFORE_AMOUNT = re.compile(r"(?:\b(?:total\w*|amount\w*|for|of|at|as|is|was|shows?|has|have|had|balance|rate|posted|recorded|booked|paid|price|ledger)|[:=@x×])\s*$", re.I)
VERBS = {"received": "receipt", "delivered": "receipt", "accepted": "receipt", "approved": "receipt", "ordered": "po", "billed": "invoice", "invoiced": "invoice"}
NAMED_AFTER = {"ledger": "ledger", "general ledger": "ledger", "accounts payable": "ledger", "books": "ledger", "gl": "ledger", "purchase order": "po",
               "po": "po", "invoice": "invoice", "goods receipt": "receipt", "grn": "receipt"}
OUT_OF = re.compile(r"\s*(?:out )?of (?:the )?", re.I)
WHOSE = re.compile(r"\b(?:whose|which)\b", re.I)  # points back at the document named just before
# Between a label and the figure it introduces: "total $300", "tax of 30", "total amount due: 3,000".
LEADS_ON = re.compile(r"\w*(?:[\s:=(]|(?:amounts?|due|value|price|charges?|fee|invoice|before|excluding|including|tax|gross|grand|down|"
                      r"by|with|is|was|of|for|at|to|comes|a|the)\b)*", re.I)
LABELLED = re.compile(rf"(?<!\w)(?:{'|'.join(f'(?:{pattern})' for pattern in CONCEPTS.values())})\w*(?:[\s:=(]|(?:of|is|was|for|due)\b)*$", re.I)
PRICE_BEFORE = re.compile(r"(?:\bat|@|[x×]|\bfor|\b(?:price|rate|cost)(?: of)?|\bpriced at|=|:)\s*$|\b(?:unit|contract|agreed)\w* (?:price|cost|rate)\b", re.I)
BY = re.compile(r"\bby\s+(?:about\s+|exactly\s+|just\s+|only\s+)?$", re.I)
FOR_ID = re.compile(r"\s+(?:for|against|on)\s+(?:invoice\s+)?", re.I)
LISTED = re.compile(rf"[\s,]*(?:\b(?:on|dated|in)\b)?[\s,]*(?:{MONTH}\b)?[\s,]*(?:\band\b|\bplus\b|\bthen\b|&)\s*(?:(?:then|later|another|a (?:second|third|further|"
                    rf"final))\b)?"
                    r"\s*(?:(?:one|of|for)\b\s*)*", re.I)
HEADING = re.compile(rf"\b(?:payments|credits|credit notes|credit memos|deposits|entries|postings)\b\s*(?:of|:|were|are)?\s*(?:(?:in |on )?{MONTH}\s*)?$", re.I)
COUNTED = (r"entr(?:y|ies)|postings?|payments?|invoices?|bills|credits?|debits?|instal+ments?|transactions?|deposits?|remittances?|charges?|amounts?|lines?|items?|"
           r"(?:notes?|memos?)")
COUNT = re.compile(rf"\b(?P<n>two|three|four|five|six|\d{{1,2}})\s+(?:\w+\s+)??(?:{COUNTED})\s+(?:of|for|at)\s*$", re.I)
PAID_IN = re.compile(r"payment|instal|deposit|remit", re.I)
INVOICE_OF = re.compile(r"\binvoice\b[^;,]*\b(?:of|for|is|was)\s*$", re.I)
COUNT_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
FIGURES = ("money", "number", "percent")
LOOK_BACK = 400  # characters before a figure that can say what it is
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
    named: bool = False   # the question itself says what the amount is
    listed: bool = False  # second or later amount of a list
    sentence: int = 0
    paid: bool = False    # "the invoice of $4,000 was paid"
    placed: bool = False  # set once the amount has a part in the answer
    said: str = ""        # the whole sentence
    tail: str = ""        # from the figure to the next one
    tied: bool = True     # the words around it say whose amount it is
    hedged: bool = False  # "a credit was requested", "last month's bill"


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
        self.breaks = [m.start() for m in CLAUSE.finditer(text, start, end)]
        self.steps = []  # (position from which it holds, document)
        here, last, clause, seen = carried, None, -1, set()
        for at, stop, name in sorted([*named, *((m.start(), m.end(), None) for m in WHOSE.finditer(text, start, end))], key=lambda step: step[:2]):
            if name is None:
                if last:
                    here = last
                    self.steps.append((stop, here))
                continue
            last = name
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


def _names_its_own(words):
    """"What is the difference if the invoice is $900": the document after the label owns the amount. Not so in "the difference between the two is $90"."""
    return any(pattern.search(words) for pattern in DOC_RE.values()) and not (re.match(r"\s*between\b", words, re.I) and re.search(r"\b(?:is|was|:)\s*$", words))


def _name(token):
    """The bare identifier: "invoice no. #A-1" -> "A-1"."""
    name = re.sub(r"^(?:invoice|purchase order|credit (?:note|memo)|journal entry)s?\s+(?:no\.?|number|#|reference|ref)?\s*#?", "", token.value, flags=re.I)
    return name.lstrip("# ")


def _labels(text, inside, start, end):
    """The label written after each figure, or None when that label introduces the next figure ("at $1.50 total $300").

    Figures with nothing but labels between them form a chain. A chain that opens with a label ("tax $80 total $1,080") has its labels in front;
    one that opens with a bare figure and closes with a label ("$1,000 net $80 tax") has them behind.
    """
    labels, chain, paying = [None] * len(inside), [], PAYING.search(text, start, end)
    for index, token in enumerate(inside):
        if token.kind not in FIGURES:
            chain = []
            continue
        follower = inside[index + 1] if index + 1 < len(inside) else None
        after = text[token.end:follower.start if follower else end]
        name, match = next(((name, m) for name, pattern in AFTER_RE.items() if (m := pattern.match(after))), (None, None))
        if token.kind == "percent":
            name = "discount" if re.match(r"\s*off\b(?! by)", after, re.I) else name
            labels[index], chain = None if name in ("total", "subtotal", "balance") else name, []
            continue
        if GAP_AFTER.match(text, token.end, end) and not (MORE.match(text, token.end, end) and paying and paying.start() < token.start):
            labels[index], chain = "claimed", []
            continue
        chain.append((index, name))
        if name and follower is not None and follower.kind in FIGURES and LEADS_ON.fullmatch(after, match.end()):
            continue
        head = chain[0][0]
        before = text[inside[head - 1].end if head else start:inside[head].start]
        priced = PRICE_BEFORE.search(before) and head and inside[head - 1].kind == "quantity"
        behind = name is not None and not priced and not LABELLED.search(before)
        added = re.search(r"(?:\bplus|\+)\s*$", before, re.I)
        for position, label in chain[:-1]:
            # "$1,000 + $80 tax = $1,080": what is added carries its own label.
            labels[position] = label if behind or (added and position == head and label not in ("total", "subtotal")) else None
        labels[index], chain = name, []
    return labels


def _lists(text, inside, start):
    """Positions of the second and later amounts of a list: "payments of $1,000, $500 and $1,500", also with a date after each."""
    found, run, headed = set(), [], False
    figures = [index for index, token in enumerate(inside) if token.kind != "date"]
    for one, two in zip(figures, figures[1:], strict=False):
        between = inside[one:two + 1]
        gap = "".join(text[a.end:b.start] for a, b in zip(between, between[1:], strict=False))
        if not run:
            headed = HEADING.search(text[inside[one - 1].end if one else start:inside[one].start])
        if inside[one].kind != inside[two].kind or inside[two].kind not in FIGURES:
            run = []
        elif LISTED.fullmatch(gap):
            found.update([*run, two])
            run = []
        else:  # a bare comma counts only when the list goes on to an "and"
            run = [*run, two] if re.sub(rf"\b(?:on|in|{MONTH})\b", "", gap, flags=re.I).strip() == "," else []
            found.update(run if headed else [])
    return found


def read(text):
    """(facts, lines): the amounts and percentages, and the quantity lines, each attached to a document."""
    facts, lines, carried = [], [], None
    everything = tokens(text)
    for number, (start, end) in enumerate(sentences(text)):
        inside = [t for t in everything if start <= t.start < end]
        sentence = Sentence(text, start, end, carried)
        labels, listed = _labels(text, inside, start, end), _lists(text, inside, start)
        said = text[start:end]
        ref, edge, open_line, rated, earlier = "", start, None, None, None
        since = start  # end of the last amount that belongs to a document
        for index, token in enumerate(inside):
            if token.kind == "id":
                if token.extra not in ("line", "item", "account", "acct", "sku"):
                    ref = _name(token)
                continue
            if token.kind in ("date", "term"):
                continue
            stop = inside[index + 1].start if index + 1 < len(inside) else end
            doc = sentence.document(token.start)
            before = text[max(edge, token.start - LOOK_BACK):token.start]
            clause = BREAK.split(before)[-1]
            after = text[token.end:stop]
            following = DOC_AFTER.match(after)
            own = OWN_NOUN.match(after) if POINTING.search(before) else None
            if following or own:
                doc = NAMED_AFTER.get((following or own)["doc"].lower(), "ledger" if own and own["doc"].lower() == "journal" else "invoice")
            if token.kind == "quantity" and re.fullmatch(COUNTED, token.extra):
                continue  # "2 entries of $600" counts postings, not goods
            if token.kind == "quantity" or (token.kind == "number" and QTY_AFTER.match(after)) or (
                    token.kind == "number" and doc == "receipt" and re.search(r"(?:only|just|received|of|delivered|shows|for)\s*$", before, re.I)):
                verb = QTY_AFTER.match(after)
                own = VERBS.get(token.extra) or (VERBS[verb["verb"].lower()] if verb else None)
                open_line = Line(own or doc or "invoice", "" if token.extra in VERBS else _item(text, token), token.value)
                if token.kind == "quantity" and lines and lines[-1].doc == "receipt" and OUT_OF.fullmatch(before):
                    lines[-1].item, open_line.doc = open_line.item, "po"  # "received 40 of 50 drums"
                lines.append(open_line)
                edge = token.end
                continue
            if token.kind == "number" and not (token.extra == "nothing" or MONEY_SHAPE.fullmatch(text[token.start:token.end]) or BEFORE_AMOUNT.search(before)):
                continue
            concept = labels[index]
            if concept is None:
                named = _last(CONCEPT_RE, clause)
                concept = named[1] if named and not (named[1] == "claimed" and own is None and _names_its_own(clause[named[2].end():])) else None
            if concept is None and index in listed and not following and earlier and earlier[0] == doc:
                concept = earlier[1]  # the second amount of "payments of $1,000 and $1,500"
            if concept is None and rated and re.fullmatch(r"[\s(=:,]*(?:(?:is|of|or|amounts to|comes to)\s*)?", before, re.I):
                concept = rated  # "sales tax of 7.5% is $150.00"
            if token.kind != "percent" and BY.search(before) and concept in (None, "total", "balance"):
                concept = "claimed"  # "the ledger does not match by $1,000": a difference, not a balance
            if concept == "claimed" and own and labels[index] is None:
                concept = None  # "no difference between the $3,777 invoice and the ledger"
            rated = concept if token.kind == "percent" else None
            if open_line and open_line.price is None and token.kind != "percent" and concept in (None, "unit_price", "claimed") and PRICE_BEFORE.search(
                    before) and (
                    concept == "unit_price" or open_line.quantity == 1 or not re.search(r"\bfor\s*$", before, re.I)):
                concept = "unit_price"
            if concept is None and open_line and open_line.price is not None and token.kind == "money" and doc == open_line.doc == "invoice" and is_charge(before, after):
                concept = "other"
            of_invoice = INVOICE_OF.search(before)
            paid = bool(of_invoice) and concept == "payment" and labels[index] == "payment"
            if paid:
                doc, concept = "invoice", None
            elif doc == "ledger" and of_invoice and before.rstrip().endswith("of") and earlier and earlier[0] == "ledger":
                doc = "invoice"  # "the ledger shows $1,500 outstanding on invoice INV-9 of $4,000"
            follower = inside[index + 1] if index + 1 < len(inside) else None
            owner = _name(follower) if follower and follower.kind == "id" and FOR_ID.fullmatch(after) else ref  # "$500 for INV-1"
            count = COUNT.search(before)
            times = 1  # "two postings of $600" is two amounts
            if count and (concept == "unit_price" or index + 1 not in listed):
                times = COUNT_WORDS.get(count["n"].lower()) or int(count["n"])
                named = _last(CONCEPT_RE, clause)
                concept = named[1] if named else "payment" if PAID_IN.search(count.group()) else None if concept == "unit_price" else concept
            if concept == "unit_price":
                if open_line and open_line.price is None and open_line.doc == (doc or "invoice"):
                    open_line.price = token.value
                else:
                    lines.append(Line(doc or "invoice", "", Decimal(0), token.value))
            else:
                facts += [Fact(doc or "invoice", concept or ("percent" if token.kind == "percent" else "total"), token.value,
                               token.extra if token.kind == "money" else None, owner, before.strip(), token.kind == "percent", concept is not None,
                               index in listed, number, paid) for _ in range(times)]
                so_far = text[max(since, token.start - LOOK_BACK):token.start]
                named_here = bool(following) or any(since <= t.start < token.start for t in inside if t.kind == "id") or any(
                    pattern.search(so_far) for pattern in DOC_RE.values())
                goods = index and inside[index - 1].kind == "quantity" and inside[index - 1].start >= since
                sure = concept is not None or index in listed or token.kind == "percent" or paid or (
                    index and inside[index - 1].kind == "id" and inside[index - 1].start >= since and not re.search(
                        r"\b(?:we|why|other|so)\b", text[inside[index - 1].end:token.start], re.I)) or tied(
                    before, so_far, after, goods, doc, earlier and earlier[0], named_here)
                for fact in facts[-times:]:
                    fact.said, fact.tail, fact.tied, fact.hedged = said, after, sure, hedged(before, after)
                earlier = (doc, concept)
                since = since if concept == "claimed" else token.end
            behind = AFTER_RE[concept].match(after) if token.kind in ("money", "percent") and concept and concept == labels[index] else None
            edge = token.end + (behind.end() if behind else 0)  # "$80 tax = $1,080": the label is used up
        carried = sentence.document(end)
    return facts, lines
