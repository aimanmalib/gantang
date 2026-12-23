"""Three-way invoice match: invoice against ledger, and invoice lines against the order and the goods received.

All arithmetic is decimal and uses only the figures in the question.
"""
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from itertools import combinations

from teras.balasan import missing, reply
from teras.dokumen import read

VERSION = "1.0.0"
METHOD = ("Expected amount = invoice total - credit notes + debit notes. The ledger is subtracted from it, and any difference is tested against tax, freight, "
          "payments, discounts, double posting and swapped digits. Each line is checked against the quantity ordered, the quantity received and the order price.")
WHY_DISTINCT = "Recomputes the invoice line by line, values each quantity and price exception, and tests which named item explains the ledger difference."
EXAMPLE = "Invoice INV-7 is $1,080.00 including 8% tax. The ledger shows $1,000.00. Do they reconcile?"
CENT = Decimal("0.01")


def cents(value):
    return value.quantize(CENT, ROUND_HALF_UP)


def units(quantity, item):
    """'5 gaskets', '5 units of SKU-9' or '5 units'."""
    if not item:
        return f"{quantity:,f} units"
    return f"{quantity:,f} units of {item.upper()}" if any(c.isdigit() for c in item) else f"{quantity:,f} {item}{'' if quantity == 1 else 's'}"


def money(value, currency):
    return f"{currency + ' ' if currency else ''}{cents(value):,.2f}"


class Books:
    """The figures of one question, by document and concept."""

    def __init__(self, text):
        self.text = text.lower()
        self.facts, self.lines = read(text)
        codes = Counter(fact.currency for fact in self.facts if fact.currency)
        self.currency = codes.most_common(1)[0][0] if codes else ""
        self.mixed = sorted(codes) if len(codes) > 1 else []

    def amounts(self, concept, *docs):
        return [f.value for f in self.facts if f.concept == concept and not f.percent and (not docs or f.doc in docs)]

    def percent(self, concept, *docs):
        return next((f.value / 100 for f in self.facts if f.concept == concept and f.percent and (not docs or f.doc in docs)), None)

    def once(self, concept):
        """Sum of the different amounts of one concept; an amount repeated in a second document counts once."""
        return sum(dict.fromkeys(self.amounts(concept)), Decimal(0))

    def of(self, doc):
        return [line for line in self.lines if line.doc == doc]


def match_lines(books):
    """Pair each billed line with its order line and receipt line; value every exception."""
    billed, ordered, received = books.of("invoice"), books.of("po"), books.of("receipt")

    def partner(line, others, position):
        same = [o for o in others if o.item and o.item == line.item]
        if same:
            return same[0]
        if len(others) == len(billed) and not (line.item and any(o.item for o in others)):
            return others[position]
        return others[0] if len(others) == len(billed) == 1 else None

    findings, over, base = [], Decimal(0), Decimal(0)
    for position, line in enumerate(billed):
        order, receipt = partner(line, ordered, position), partner(line, received, position)
        name = f" for {line.item}s" if line.item and not any(c.isdigit() for c in line.item) else f" for {line.item.upper()}" if line.item else ""
        price = line.price if line.price is not None else (order.price if order else None)
        agreed = order.price if order and order.price is not None else price
        taken = "approved" if "approved" in books.text and "received" not in books.text else "received"
        caps = [(o.quantity, word) for o, word in ((receipt, taken), (order, "ordered")) if o and o.quantity]
        allowed, word = min(caps, default=(line.quantity, "billed"), key=lambda cap: cap[0])
        base += line.quantity * (price or 0)
        if line.quantity > allowed:
            extra = line.quantity - allowed
            worth = extra * price if price is not None else None
            over += worth or 0
            findings.append({"check": "quantity", "item": line.item, "billed": line.quantity, word: allowed, "over": extra, "amount": worth,
                             "text": f"billed {units(line.quantity, line.item)} but only {allowed:,f} were {word}"
                                     + (f", {extra:,f} too many ({extra:,f} x {price:,.2f} = {money(worth, books.currency)})" if worth is not None else "")})
        if price is not None and agreed is not None and price != agreed:
            payable = min(line.quantity, allowed)
            worth = (price - agreed) * payable
            over += max(worth, 0)
            findings.append({"check": "price", "item": line.item, "billed_price": price, "order_price": agreed, "amount": worth,
                             "text": f"billed at {price:,.2f}{name} against an order price of {agreed:,.2f} "
                                     f"({payable:,f} x {price - agreed:,.2f} = {money(worth, books.currency)})"})
    return findings, over, base


def invoice_total(books, base):
    """(total, sentence, arithmetic error). The stated total wins; the parts are added up to check it."""
    stated = books.amounts("total", "invoice")
    parts_base = next(iter(books.amounts("subtotal", "invoice") or (books.amounts("balance", "invoice") if stated else [])), None) or base or None
    amount, rate = sum(books.amounts("tax", "invoice"), Decimal(0)), books.percent("tax", "invoice", "po", "ledger")
    extras = [("tax", amount), ("freight", sum(books.amounts("freight", "invoice"), Decimal(0)))]
    if parts_base is None and stated and (any(v for _, v in extras) or rate) and " plus " in books.text and "including" not in books.text:
        parts_base, stated = sum(stated, Decimal(0)), []  # "$1,000 plus $80 tax": the amount given is the goods value
    if parts_base is None:
        if not stated:
            return None, "", Decimal(0)
        return stated[0], "", Decimal(0)
    if not amount and rate:
        extras[0] = ("tax", cents(parts_base * rate))
    total = parts_base + sum(value for _, value in extras)
    shown = " + ".join([f"goods {parts_base:,.2f}", *(f"{name} {value:,.2f}" for name, value in extras if value)])
    if stated and cents(total) != cents(stated[0]):
        known = not base or rate or amount or not any(word in books.text for word in ("tax", "vat", "freight", "shipping"))
        if known:
            return stated[0], f"The invoice parts add up to {money(total, books.currency)} ({shown}), not the stated {money(stated[0], books.currency)}.", stated[0] - total
    return (stated[0] if stated else total), (f"Invoice total = {shown} = {total:,.2f}." if total != parts_base else ""), Decimal(0)


def ledger_total(books):
    """(amount, note). Balances win over postings; two equal postings are kept as posted twice."""
    balance = books.amounts("balance", "ledger")
    if balance:
        return balance[-1], ""
    posted = books.amounts("total", "ledger") + books.amounts("subtotal", "ledger")
    if not posted:
        paid = books.amounts("payment", "ledger")
        return (sum(paid, Decimal(0)), "") if paid else (None, "")
    if any(word in books.text for word in ("twice", "duplicate", "two times")) and len(posted) == 1:
        return posted[0] * 2, f"The ledger holds the same posting of {money(posted[0], books.currency)} twice."
    if "debit" in books.text and "credit" in books.text and len(set(posted)) == 1:
        return posted[0], ""
    if len(posted) > 1:
        return sum(posted, Decimal(0)), f"The ledger postings add up to {' + '.join(f'{p:,.2f}' for p in posted)} = {sum(posted):,.2f}."
    return posted[0], ""


def explain(books, invoice, expected, ledger):
    """(settled, sentence): what the difference equals. settled = a normal reason, so the two still reconcile."""
    gap, code = expected - ledger, books.currency
    rate = books.percent("discount")
    normal = [("the payment already made", books.once("payment")), ("the withholding", books.once("withholding")),
              ("the discount", books.once("discount") + (cents(invoice * rate) if rate else 0))]
    normal = [(name, value) for name, value in normal if value and value != ledger]
    for size in range(1, len(normal) + 1):
        for chosen in combinations(normal, size):
            if sum(value for _, value in chosen) == gap:
                return True, f"{' plus '.join(f'{name} ({money(value, code)})' for name, value in chosen)} accounts for the whole difference"
    credit, tax_rate = books.once("credit"), books.percent("tax")
    errors = [("the credit note, which the ledger does not reflect", -credit), ("the credit note posted with the wrong sign", -2 * credit),
              ("the debit note, which the ledger does not include", books.once("debit_note")),
              ("the tax, which the ledger leaves out", books.once("tax") or (cents(invoice - invoice / (1 + tax_rate)) if tax_rate else Decimal(0))),
              ("the freight, which the ledger leaves out", books.once("freight"))]
    errors = [(name, value) for name, value in errors if value]
    for size in (1, 2):
        for chosen in combinations(errors, size):
            if sum(value for _, value in chosen) == gap:
                return False, f"it equals {' plus '.join(f'{name} ({money(abs(value), code)})' for name, value in chosen)}"
    if ledger == 2 * expected:
        return False, "the ledger is exactly double, which points to the invoice being posted twice"
    if gap % 9 == 0 and sorted(f"{cents(expected)}") == sorted(f"{cents(ledger)}"):
        return False, "the two amounts have the same digits in another order and the difference divides by 9, which points to swapped digits when posting"
    return False, "no credit, payment, tax, freight or discount in the question accounts for it"


def within_tolerance(books, gap, invoice):
    limit = [*books.amounts("tolerance"), *([invoice * books.percent("tolerance")] if books.percent("tolerance") else [])]
    return bool(limit) and abs(gap) <= limit[0]


def many(books):
    """Several invoices, each with its own ledger figure: match them by invoice number."""
    amounts = [f for f in books.facts if f.ref and not f.percent and f.concept in ("total", "balance")]
    invoices, ledger = ({f.ref: f.value for f in amounts if f.doc == doc} for doc in ("invoice", "ledger"))
    if len(invoices) < 2 or not ledger:
        return None
    rows, code = [], books.currency
    for ref in [*invoices, *(r for r in ledger if r not in invoices)]:
        left, right = invoices.get(ref), ledger.get(ref)
        rows.append({"invoice": ref, "invoice_amount": left, "ledger_amount": right, "difference": (left or 0) - (right or 0)})
    wrong = [row for row in rows if row["difference"] or None in (row["invoice_amount"], row["ledger_amount"])]
    net = sum(row["difference"] for row in rows)
    if not wrong:
        text = f"Yes. All {len(rows)} invoices reconcile: each ledger amount equals its invoice, {money(sum(invoices.values()), code)} in total."
    else:
        said = []
        for row in wrong:
            if row["ledger_amount"] is None:
                said.append(f"{row['invoice']} ({money(row['invoice_amount'], code)}) has no ledger entry")
            elif row["invoice_amount"] is None:
                said.append(f"{row['invoice']} is in the ledger at {money(row['ledger_amount'], code)} with no invoice")
            else:
                hint = explain(books, row["invoice_amount"], row["invoice_amount"], row["ledger_amount"])[1]
                hint = f"; {hint}" if "digits" in hint or "double" in hint else ""
                said.append(f"{row['invoice']} is {money(row['invoice_amount'], code)} on the invoice and {money(row['ledger_amount'], code)} in the ledger, "
                            f"a difference of {money(abs(row['difference']), code)}{hint}")
        text = (f"No. {len(wrong)} of {len(rows)} invoices {'does' if len(wrong) == 1 else 'do'} not reconcile: {'; '.join(said)}. "
                f"Net difference: {money(net, code)}. The other {len(rows) - len(wrong)} match.")
    return finish(text, not wrong, net, rows=rows)


def finish(text, reconciled, gap, confidence="computed", notes=(), **details):
    return reply(text, method=METHOD, confidence=confidence, verdict="reconciled" if reconciled else "not_reconciled",
                 fields={"reconciled": reconciled, "discrepancy": abs(cents(gap)), "explanation": text},
                 limitations=["Uses only the figures in the question; no accounting system was read.", *notes], **details)


async def answer(ask, client):
    text = ask.text()
    if ask.question and not any(char.isdigit() for char in ask.question):
        text = ". ".join([ask.question, *ask.params.values()])
    books = Books(text)
    several = None if books.mixed else many(books)
    if several:
        return several
    findings, over, base = match_lines(books)
    invoice, sums, slip = invoice_total(books, base)
    ledger, posting = ledger_total(books)
    code = books.currency
    order_total = next(iter(books.amounts("total", "po")), None) if not books.of("po") else None
    if invoice is None:
        return missing(["the invoice amount"], EXAMPLE, METHOD)
    if ledger is None and not (books.of("po") or books.of("receipt") or order_total is not None):
        return missing(["the ledger amount"], EXAMPLE, METHOD)
    if books.mixed:
        converted = convert(books, invoice, ledger)
        if converted is None:
            return missing([f"the exchange rate between {' and '.join(books.mixed)}"], "add: at an exchange rate of 1.08", METHOD)
        invoice, sums, code = converted

    credit, debit = books.once("credit"), books.once("debit_note")
    expected = invoice - credit + debit
    adjusted = f" ({money(invoice, code)}" + (f" less credit {money(credit, code)}" if credit else "") + (f" plus debit note {money(debit, code)}" if debit else "") + ")"
    label = money(expected, code) + (adjusted if credit or debit else "")
    if order_total is not None and invoice > order_total and not findings:
        findings.append({"check": "order total", "amount": invoice - order_total,
                         "text": f"invoice total {money(invoice, code)} is above the order total {money(order_total, code)} by {money(invoice - order_total, code)}"})
        over = invoice - order_total
    rate = books.percent("tax") or Decimal(0)
    over_gross = cents(over * (1 + rate)) if books.lines else over
    said, gap, settled, explained = [], Decimal(0), True, False
    if ledger is not None:
        gap = expected - ledger
        if gap == 0:
            said.append(f"the ledger amount {money(ledger, code)} equals the invoice {label}")
        else:
            explained, reason = explain(books, invoice, expected, ledger)
            settled = explained
            higher = "invoice" if gap > 0 else "ledger"
            said.append(f"the invoice is {label} and the ledger shows {money(ledger, code)}, a difference of {money(abs(gap), code)} ({higher} higher); {reason}")
            if not settled and findings and cents(expected - over_gross) == cents(ledger):
                said[-1] = (f"the invoice is {label} and the ledger shows {money(ledger, code)}, a difference of {money(abs(gap), code)}; that is exactly the amount "
                            "billed beyond what was ordered and received")
            if not settled and within_tolerance(books, gap, invoice):
                settled = True
                said[-1] += "; the difference is inside the stated tolerance"
    good = settled and not findings and not slip
    if ledger is not None and settled and not good:
        fault = "the invoice asks for more than was ordered and received" if findings else "the invoice does not add up"
        said[0] = f"the ledger carries it at {money(ledger, code)}, but {fault}"
    head = "Yes. The invoice reconciles: " if good else "No. The invoice does not reconcile: "
    body = head + said[0] + "." if said else head.rstrip(": ") + " with the order and receipt." if not good else "Yes. The invoice matches the order and the receipt."
    if findings:
        with_tax = f", {money(over_gross, code)} with tax" if over_gross != over else ""
        body += (f" Exceptions: {'; '.join(f['text'] for f in findings)}. Overbilled: {money(over, code)}{with_tax}. "
                 f"Supported amount: {money(invoice - over_gross - credit + debit, code)}.")
    elif books.of("invoice") and (books.of("po") or books.of("receipt")):
        body += " Billed quantities and prices are within what was ordered and received."
    body = " ".join(part for part in (body, sums, posting) if part)
    shown = gap if gap and not settled else (over_gross or slip or (Decimal(0) if explained else gap))
    return finish(body, good, shown, invoice_total=invoice, expected_amount=expected, ledger_total=ledger,
                  exceptions=[{k: v for k, v in f.items() if k != "text" and v not in (None, "")} for f in findings])


def convert(books, invoice, ledger):
    """Invoice and ledger in two currencies: use the rate in the question, in the direction that brings the two closest."""
    rate = next((f.value for f in books.facts if f.concept == "rate" and f.value), None)
    home = next((f.currency for f in books.facts if f.doc == "ledger" and f.currency and f.concept != "rate"), None)
    foreign = next((f.currency for f in books.facts if f.doc == "invoice" and f.currency and f.concept != "rate"), None)
    if not rate or not home or ledger is None:
        return None
    if home == foreign:
        return invoice, "", home
    value = min((cents(invoice * rate), cents(invoice / rate)), key=lambda v: abs(v - ledger))
    return value, f"The invoice of {money(invoice, foreign)} was converted at the stated rate {rate:f} to {money(value, home)}.", home
