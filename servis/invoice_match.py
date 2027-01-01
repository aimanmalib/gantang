"""Three-way invoice match: invoice against ledger, and invoice lines against the order and the goods received.

All arithmetic is decimal and uses only the figures in the question.
"""
import re
from decimal import Decimal

from teras import arah, catatansah, duamatawang, invoisbaris, invoisberat, invoisbutir, invoiskata, invoispesanan, invoisringkas, kadartetap, terimabertahap, tukarmata
from teras.balasan import missing, reply
from teras.invois import INSIDE, Books, cents, explain, invoice_total, ledger_total, money, share, within_tolerance
from teras.struktur import hinges, repeated_goods, unmatched

VERSION = "1.8.0"
METHOD = ("Expected amount = invoice total - credit notes + debit notes. The ledger is subtracted from it, and any difference is tested against tax, freight, "
          "payments, discounts, double posting and swapped digits. Each line is checked against the quantity ordered, the quantity received and the order price. "
          "Lines given as quantity x item at price, in a table, or as prices per item with counts are worked out one by one, tax rounded once; a cent is rounding. "
          "A price per thousand is applied to the valid count.")
WHY_DISTINCT = "Recomputes the invoice line by line, values each quantity and price exception, and tests which named item explains the ledger difference."
EXAMPLE = "Invoice INV-7 is $1,080.00 including 8% tax. The ledger shows $1,000.00. Do they reconcile?"
UNPOSTED = re.compile(r"\b(?:not|no|only|missing|without|never|nothing)\b|n't\b")  # said of an invoice that has no ledger entry


HOW_MUCH = re.compile(r"\W*(?:and\s+|so\s+)?(?:by\s+how\s+much|how\s+much\b[^?]{0,60}\b(?:over\w*|exceed\w*|too\s+much|more|less|differ\w*))\b", re.I)


def units(quantity, item):
    """'5 gaskets', '5 units of SKU-9' or '5 units'."""
    if not item:
        return f"{quantity:,f} units"
    return f"{quantity:,f} units of {item.upper()}" if any(c.isdigit() for c in item) else f"{quantity:,f} {item}{'' if quantity == 1 else 's'}"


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

    findings, over, base, priced = [], Decimal(0), Decimal(0), True
    pairs = [(partner(line, ordered, position), partner(line, received, position)) for position, line in enumerate(billed)]
    books.doubts += unmatched(billed, ordered, received, pairs)
    for line, (order, receipt) in zip(billed, pairs, strict=True):
        name = f" for {line.item}s" if line.item and not any(c.isdigit() for c in line.item) else f" for {line.item.upper()}" if line.item else ""
        price = line.price if line.price is not None else (order.price if order else None)
        agreed = order.price if order and order.price is not None else price
        taken = "approved" if "approved" in books.text and "received" not in books.text else "received"
        caps = [(o.quantity, word) for o, word in ((receipt, taken), (order, "ordered")) if o and o.quantity]
        allowed, word = min(caps, default=(line.quantity, "billed"), key=lambda cap: cap[0])
        base += line.quantity * (price or 0)
        priced = priced and price is not None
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
    return findings, over, base if priced else Decimal(0)


def many(books):
    """Several invoices, each with its own ledger figure: match them by invoice number."""
    amounts = [f for f in books.facts if f.ref and not f.percent and f.concept in ("total", "balance")]
    invoices, ledger = ({f.ref: f.value for f in amounts if f.doc == doc} for doc in ("invoice", "ledger"))
    single = [f for f in amounts if f.doc == "ledger"]
    if len(single) == 1 and re.search(r"\b(?:are|were|both|all|together|combined|total\w*)\b", single[0].text, re.I):
        return None  # "INV-1 and INV-2 are recorded as $3,000": one posting for all of them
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
                hint = explain(books, row["invoice_amount"], row["invoice_amount"], row["ledger_amount"])[2]
                hint = f"; {hint}" if "digits" in hint or "double" in hint else ""
                said.append(f"{row['invoice']} is {money(row['invoice_amount'], code)} on the invoice and {money(row['ledger_amount'], code)} in the ledger, "
                            f"a difference of {money(abs(row['difference']), code)}{hint}")
        text = (f"No. {len(wrong)} of {len(rows)} invoices {'does' if len(wrong) == 1 else 'do'} not reconcile: {'; '.join(said)}. "
                f"Net difference: {money(net, code)}. The other {len(rows) - len(wrong)} match.")
    for fact in amounts:
        fact.placed = True
    if any(None in (row["invoice_amount"], row["ledger_amount"]) for row in rows) and not UNPOSTED.search(books.text):
        books.doubts += [row["invoice"] for row in rows if None in (row["invoice_amount"], row["ledger_amount"])]
    books.doubt_differences(net, net, *(row["difference"] for row in rows))
    return finish(text, not wrong, net, books.loose(), code, books.text, rows=rows)


def finish(text, reconciled, gap, loose, code, question="", **details):
    """`loose` are the amounts that found no place in the calculation: the answer then says so and is given with less confidence."""
    notes = []
    if loose:
        listed = " and ".join(value if isinstance(value, str) else money(value, code) for value in loose[:5])
        notes = [f"Not used in the calculation: {listed}. If this amount belongs to the invoice or the ledger, say which, and ask again."]
        text += f" This reading is not certain: {listed} could not be placed."
    elif gap and invoiskata.NAME_IT.search(question):   # "identify the discrepancy" is answered with the amount first
        rest = arah.plain_lead(text).removeprefix("The invoice does not reconcile: ")
        text = f"The discrepancy is {money(abs(cents(gap)), code)}: {rest[0].lower()}{rest[1:]}"
    elif HOW_MUCH.match(arah.asked(question)):   # "by how much" is answered with the amount first
        text = f"{money(abs(cents(gap)), code)}: {arah.plain_lead(text)[0].lower()}{arah.plain_lead(text)[1:]}"
    return reply(text, method=METHOD, confidence="unplaced" if loose else "computed", verdict="reconciled" if reconciled else "not_reconciled",
                 fields={"reconciled": reconciled, "discrepancy": abs(cents(gap)), "explanation": text},
                 limitations=["Uses only the figures in the question; no accounting system was read.", *notes], **details)


async def answer(ask, client):
    text = ask.text()
    if ask.question and not any(char.isdigit() for char in ask.question):
        text = ". ".join([ask.question, *ask.params.values()])
    if fx := tukarmata.read(ask.question):
        return finish(fx.text, True, fx.loss, [], fx.code, booked_amount=fx.booked, paid_amount=fx.paid, fx_loss=fx.loss)
    lines, total, code = invoispesanan.read(ask.question)
    if lines:
        good, over, told = invoispesanan.told(lines, total, code)
        return finish(told, good, over, [], code, invoice_total=total, supported_amount=sum(line.billed * line.price - line.over for line in lines),
                      lines=[line._asdict() for line in lines])
    if void := catatansah.read(ask.question):
        return finish(void.text, void.good, void.gap, [], void.code, invoice_total=void.invoice, supported_amount=void.order)
    if catatansah.unsettled(ask.question):
        return missing(["which ledger postings count (each with its amount, and void or not)"], EXAMPLE, METHOD)
    if held := invoisbaris.read(ask.question, {name: ask.get(name) or "" for name in ("invoice", "ledger")}):
        good, gap, told = invoiskata.told(held)
        return finish(told, good, gap, [], held.code, invoice_total=invoisbaris.worked(held)[2], ledger_total=held.ledger,
                      lines=[{"item": row.item, "quantity": row.count, "price": row.price, "amount": row.worth} for row in held.rows])
    if short := invoisringkas.read(ask.question, {name: ask.get(name) or "" for name in ("invoice", "ledger")}):
        return finish(short.text, short.good, short.gap, [], short.code, invoice_total=short.invoice, supported_amount=short.other)
    if turned := invoisberat.read(ask.question) or terimabertahap.read(ask.question) or duamatawang.read(ask.question) or kadartetap.read(ask.question):
        return finish(turned.text, turned.good, turned.gap, [], turned.code, invoice_total=turned.invoice, supported_amount=turned[-1])
    if short := invoisbutir.read(ask.question):
        return finish(short.text, short.good, short.gap, [], short.code, invoice_total=short.total, ledger_total=short.ledger, subtotal=short.subtotal, tax=short.tax)
    books = Books(text)
    several = None if books.mixed else many(books)
    if several:
        return several
    findings, over, base = match_lines(books)
    ledger, posting, balance = ledger_total(books)
    invoice, sums, slip = invoice_total(books, base, ledger)
    code = books.currency
    lines_worth = sum(line.quantity * line.price for line in books.of("invoice") if line.price is not None)
    if invoice is not None and invoice < lines_worth and not books.discounted and not books.find("discount") and any(line.price is None for line in books.of("invoice")):
        books.doubts.append(invoice)
    order_total = next(iter(books.amounts("total", "po")), None) if not any(line.price for line in books.of("po")) else None
    if (invoice is None or (ledger is None and not books.lines and order_total is None)) and (told := books.told_difference()):
        text = f"No. The invoice does not reconcile: the question gives a difference of {money(told, code)} between the invoice and the ledger."
        return finish(text, False, told, books.loose(invoice), code, books.text)
    ordered = books.of("po")
    if order_total is None and not books.of("invoice") and ordered and all(line.price is not None and line.quantity for line in ordered):
        order_total = sum(line.quantity * line.price for line in ordered)  # "PO 5 safes at $600, the invoice total is $3,100"
        if any(line.quantity not in {o.quantity for o in ordered} for line in books.of("receipt")):
            books.doubts.append(order_total)
    if invoice is None:
        return missing(["the invoice amount"], EXAMPLE, METHOD)
    if ledger is None and not (books.of("po") or books.of("receipt") or order_total is not None):
        return missing(["the ledger amount"], EXAMPLE, METHOD)
    if books.mixed:
        converted = convert(books, invoice, ledger)
        if converted is None:
            if any(form.search(ask.question) for form in duamatawang.RATE):
                return missing(["the order, the invoice and any tax in one currency (a rate was given, but not every amount could be placed)"], EXAMPLE, METHOD)
            return missing([f"the exchange rate between {' and '.join(books.mixed)}"], "add: at an exchange rate of 1.08", METHOD)
        invoice, sums, code = converted

    credit, debit = share(books, "credit", invoice), books.once("debit_note")
    books.place("credit", "debit_note")
    expected = invoice - credit + debit
    parts = [f" less credit {money(credit, code)}" if credit else "", f" plus debit note {money(debit, code)}" if debit else ""]
    if order_total is not None and invoice > order_total and not findings:
        findings.append({"check": "order total", "amount": invoice - order_total,
                         "text": f"invoice total {money(invoice, code)} is above the order total {money(order_total, code)} by {money(invoice - order_total, code)}"})
        over = invoice - order_total
        if any(line.price is None and line.quantity > 1 for line in books.of("invoice")):
            books.doubts.append(order_total)  # "the invoice says 65 boxes at $4.20": totals, or prices of one box?
    rate = books.tax_rate() or Decimal(0)
    over_gross = cents(over * (1 + rate)) if books.lines else over
    said, gap, settled, explained = [], Decimal(0), True, False
    if ledger is not None:
        before = expected
        expected, explained, reason = explain(books, invoice, expected, ledger, balance)
        if expected != before:
            parts.append(f" less payments {money(before - expected, code)}")
        gap, settled = expected - ledger, explained
        label = money(expected, code) + (f" ({money(invoice, code)}{''.join(parts)})" if any(parts) else "")
        apart = f"the invoice is {label} and the ledger shows {money(ledger, code)}, a difference of {money(abs(gap), code)}"
        if gap == 0:
            said.append(f"the ledger amount {money(ledger, code)} equals the invoice {label}")
        elif not settled and findings and cents(expected - over_gross) == cents(ledger):
            said.append(f"{apart}; that is exactly the amount billed beyond what was ordered and received")
        else:
            said.append(f"{apart} ({'invoice' if gap > 0 else 'ledger'} higher); {reason}")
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
    added = sum(books.once(part) for part in ("tax", "freight", "other"))
    taxed = added or any(books.percent(part) for part in ("tax", "freight", "other"))
    if ledger is None or not taxed or INSIDE.search(books.text) or (books.lines and gap != -added):
        books.place("tax", "freight", "other")  # parts of the stated total; a ledger that is higher by just that much leaves it open whether they were in it
    if settled and books.once("payment") == invoice:
        books.place("payment")  # payments that add up to the invoice agree with it, such as "two instalments of $1,200"
    if order_total is not None and (not findings or findings[0]["check"] == "order total"):
        books.place_values("po", order_total)
    if ledger is not None:
        books.doubt_differences(invoice, invoice - ledger, expected - ledger, over, over_gross)
        books.doubt_remainders(ledger, settled)
    books.doubts += [*hinges(books, text, invoice, None if good else shown), *repeated_goods(books.lines)]
    loose = books.loose(invoice, expected, base, over, over_gross, invoice - over_gross, ledger=ledger)
    if ledger and shown and abs(shown) > invoice and ledger not in (2 * expected, 10 * expected, 100 * expected):
        loose = loose or [shown]  # a difference above the whole invoice is more likely a misreading
    if not good and not shown:
        loose = loose or [invoice]  # "no" with a difference of nothing contradicts itself
    if expected < 0:
        loose = loose or [invoice]  # nobody asks about an invoice below zero: a figure was read for the wrong thing
    return finish(body, good, shown, loose, code, books.text, invoice_total=invoice, expected_amount=expected, ledger_total=ledger,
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
