"""Work out the invoice total, the ledger position and what a difference between them equals, from the figures of one question.

Every amount that takes part in the answer is marked as placed. What stays unmarked is reported, so the reply can say that it is not sure.
"""
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from itertools import combinations

from teras.dokumen import read

CENT, ZERO = Decimal("0.01"), Decimal(0)
SIDE_NOTES = ("claimed", "tolerance", "rate", "percent")  # figures that say something about the amounts and are not amounts to place


def cents(value):
    return value.quantize(CENT, ROUND_HALF_UP)


def money(value, currency):
    return f"{currency + ' ' if currency else ''}{cents(value):,.2f}"


class Books:
    """The figures of one question, by document and concept."""

    def __init__(self, text):
        self.text = text.lower().replace(" + ", " plus ")
        self.facts, self.lines = read(text)
        codes = Counter(fact.currency for fact in self.facts if fact.currency)
        self.currency = codes.most_common(1)[0][0] if codes else ""
        self.mixed = sorted(codes) if len(codes) > 1 else []
        for fact in self.find("credit", "ledger"):
            # Both sides of one journal entry: "debit $1,250 and credit $1,250".
            other_side = [f for f in self.find("total", "ledger") if "debit" in f.text.lower() and (f.sentence, f.value) == (fact.sentence, fact.value)]
            if other_side and "note" not in fact.text.lower():
                fact.concept = "total"
        self.discounted = ZERO  # the discount already taken off the stated invoice total

    def find(self, concept, *docs):
        return [f for f in self.facts if f.concept == concept and not f.percent and (not docs or f.doc in docs)]

    def amounts(self, concept, *docs):
        return [f.value for f in self.find(concept, *docs)]

    def percent(self, concept, *docs):
        return next((f.value / 100 for f in self.facts if f.concept == concept and f.percent and (not docs or f.doc in docs)), None)

    def once(self, concept):
        """Sum of the amounts of one concept. Amounts of one sentence add up; the same amount said again elsewhere counts once."""
        said = {}
        if concept == "payment" and not self.find(concept):
            return sum((f.value for f in self.facts if f.paid), ZERO)
        for fact in self.find(concept):
            said.setdefault((fact.sentence, fact.doc), Counter())[fact.value] += 1
        union = Counter()
        for amounts in said.values():
            union |= amounts
        return sum(union.elements(), ZERO)

    def place(self, *concepts):
        for fact in self.facts:
            fact.placed |= fact.concept in concepts

    def place_values(self, doc, *values):
        for fact in self.facts:
            fact.placed |= fact.doc == doc and fact.value in values

    def loose(self, *known):
        """Amounts that took no part in the answer and do not repeat one that did."""
        known = {abs(value) for value in known if value is not None} | {f.value for f in self.facts if f.placed}
        known |= {line.quantity * line.price for line in self.lines if line.price is not None}
        left = [f.value for f in self.facts if not f.placed and not f.percent and f.concept not in SIDE_NOTES and f.value not in known]
        return list(dict.fromkeys(left))

    def of(self, doc):
        return [line for line in self.lines if line.doc == doc]


def _whole(values):
    """The amount that is the sum of all the others, if there is one."""
    top = max(values)
    return top if len(values) > 2 and sum(values) == 2 * top else None


def stated_total(books, extra, ledger):
    """(amount, sentence) for the invoice as the question states it. Loose amounts are added up when they are a list or when their sum is what the ledger has."""
    facts = books.find("total", "invoice")
    if not facts:
        return None, ""
    named, plain = [f for f in facts if f.named], [f for f in facts if not f.named]
    values = [f.value for f in facts]
    refs = {f.ref for f in facts if f.ref}
    chosen, note = None, ""
    a_list = len(facts) > 1 and all(f.listed for f in facts[1:])
    grown = next((b.value for a in plain for b in facts if extra and a.value + extra == b.value), None)
    if grown is not None:
        chosen = grown  # "totals $189, being $180 plus $9 tax"
        facts = [f for f in facts if f.value in (grown, grown - extra)]
    elif _whole(values) is not None and not a_list:
        chosen = _whole(values)
    elif named and len({f.value for f in named}) == 1:
        chosen = named[0].value
        # Amounts of single lines may stand next to the total.
        facts = facts if sum(f.value for f in plain) == chosen else named
    elif len(values) > 1 and (len(refs) == len(values) or len(values) in (len(books.of("invoice")), sum(q.quantity for q in books.of("invoice")))
                              or a_list or not named and sum(values) == ledger):
        chosen = sum(values, ZERO)
        what = "invoices" if len(refs) == len(values) else "invoice amounts"
        note = f"The {what} add up to {' + '.join(f'{v:,.2f}' for v in values)} = {chosen:,.2f}."
    else:
        first = (named or plain)[-1 if named else 0]
        chosen, facts = first.value, [first]
    for fact in facts:
        fact.placed = True
    return chosen, note


def invoice_total(books, base, ledger=None):
    """(total, sentence, arithmetic error). The stated total wins; the parts are added up to check it."""
    subtotal, freight, taxes, other = (books.find(name, "invoice") for name in ("subtotal", "freight", "tax", "other"))
    parts_base = next((f.value for f in subtotal), None) or base or None
    fees = sum((f.value for f in other), ZERO)
    if parts_base is None and fees and not books.find("total", "invoice"):
        parts_base, fees = fees, ZERO  # "a rental fee of $500 plus 10% tax": the fee is what is sold
    amount, rate = sum((f.value for f in taxes), ZERO), books.percent("tax", "invoice", "po", "ledger")
    extras = [("tax", amount), ("freight", sum((f.value for f in freight), ZERO)), ("fees", fees)]
    stated, note = stated_total(books, sum(value for _, value in extras), ledger)
    if stated is not None and any(f.value == stated - sum(value for _, value in extras) != stated for f in books.find("total", "invoice")):
        books.place("tax", "freight", "other")
        return stated, note, ZERO
    if parts_base is not None and stated == parts_base and _added_later(books, stated):
        stated = None  # "12 units at $15 for $180 plus $9 tax"
    if parts_base is None and stated is not None and (any(v for _, v in extras) or rate) and " plus " in books.text and "including" not in books.text:
        parts_base, stated = stated, None  # "$1,000 plus $80 tax": the amount given is the goods value
    if parts_base is None:
        if stated is None:  # "$4,000 outstanding" or "$4,000, paid in full" is all that is said about the invoice
            other = next(iter(books.find("balance", "invoice") or books.find("payment", "invoice")), None)
            if other is None:
                return None, "", ZERO
            other.placed, stated = True, other.value
        return stated, note, ZERO
    books.place("tax", "freight", "other", "subtotal")
    if not amount and rate:
        extras[0] = ("tax", cents(parts_base * rate))
    total = parts_base + sum(value for _, value in extras)
    shown = " + ".join([f"goods {parts_base:,.2f}", *(f"{name} {value:,.2f}" for name, value in extras if value)])
    off = _share(books, "discount", parts_base)
    reduced = off and [f for f in books.find("discount", "invoice") if cents(f.value) == cents(total - off)]
    if stated is None and reduced and books.percent("discount"):
        stated = total - off  # "less 10% discount comes to $2,700": the amount is what is left, not the discount
        reduced[0].placed, off = True, cents(parts_base * books.percent("discount"))
    if stated is not None and off and cents(stated) == cents(total - off):
        books.discounted = off
        books.place("discount")
        return stated, f"Invoice total = {shown} - discount {off:,.2f} = {stated:,.2f}.", ZERO
    if stated is not None and cents(total) != cents(stated):
        known = not base or rate or amount or not any(word in books.text for word in ("tax", "vat", "freight", "shipping"))
        if known:
            return stated, f"The invoice parts add up to {money(total, books.currency)} ({shown}), not the stated {money(stated, books.currency)}.", stated - total
    return (stated if stated is not None else total), (f"Invoice total = {shown} = {total:,.2f}." if total != parts_base else ""), ZERO


def _added_later(books, stated):
    """True when tax or freight is added with "plus" after the stated amount."""
    at = next((index for index, f in enumerate(books.facts) if f.value == stated and f.doc == "invoice"), len(books.facts))
    return any(f.concept in ("tax", "freight", "other") and f.text.lower().startswith(("plus", "+")) for f in books.facts[at + 1:])


def _share(books, concept, base):
    """An amount given as a percentage of the invoice, or as a figure."""
    rate = books.percent(concept)
    return cents(base * rate) if rate else books.once(concept)


def ledger_total(books):
    """(amount, note, is it an open balance). Balances win over postings; two equal postings are kept as posted twice."""
    balance = books.find("balance", "ledger")
    if balance:
        balance[-1].placed = True
        for fact in books.find("total", "ledger") + books.find("payment", "ledger"):
            fact.placed = True  # the postings that lead to the balance
        return balance[-1].value, "", True
    facts = books.find("total", "ledger") + books.find("subtotal", "ledger")
    facts = facts or books.find("payment", "ledger")
    for fact in facts:
        fact.placed = True
    posted = [f.value for f in facts]
    if not posted:
        return None, "", False
    if facts[0].concept == "payment":
        return sum(posted, ZERO), "", False
    if any(word in books.text for word in ("twice", "duplicate", "two times")) and len(posted) == 1:
        return posted[0] * 2, f"The ledger holds the same posting of {money(posted[0], books.currency)} twice.", False
    if "debit" in books.text and "credit" in books.text and len(set(posted)) == 1:
        return posted[0], "", False
    whole = _whole(posted)
    if whole is not None:
        return whole, "", False
    if len(posted) > 1:
        return sum(posted, ZERO), f"The ledger postings add up to {' + '.join(f'{p:,.2f}' for p in posted)} = {sum(posted):,.2f}.", False
    return posted[0], "", False


def _match(books, reasons, gap, sizes):
    """The first combination of (name, concept, value) that adds up to the gap."""
    reasons = [reason for reason in reasons if reason[2]]
    for size in sizes:
        for chosen in combinations(reasons, size):
            if sum(value for *_, value in chosen) == gap:
                books.place(*(concept for _, concept, _ in chosen))
                return " plus ".join(f"{name} ({money(abs(value), books.currency)})" for name, _, value in chosen)
    return ""


def explain(books, invoice, expected, ledger, balance=False):
    """(expected ledger amount, settled, sentence). settled = a normal reason such as a payment, so the two still reconcile."""
    paid = books.once("payment")
    normal = [("the payment already made", "payment", paid), ("the withholding", "withholding", _share(books, "withholding", invoice)),
              ("the discount", "discount", ZERO if books.discounted else _share(books, "discount", invoice))]
    normal = [reason for reason in normal if balance or reason[2] != ledger]
    if expected != ledger and (found := _match(books, normal, expected - ledger, (1, 2, 3))):
        return expected, True, f"{found} accounts for the whole difference"
    if balance and paid:
        # An open balance has to be lower by what was paid.
        books.place("payment")
        if ledger == expected:
            return expected - paid, False, f"it equals the payment ({money(paid, books.currency)}), which the ledger balance does not reflect"
        expected -= paid
    gap = expected - ledger
    if gap == 0:
        return expected, True, ""
    credit, tax_rate = books.once("credit"), books.percent("tax")
    tax = books.once("tax") or (cents(invoice - invoice / (1 + tax_rate)) if tax_rate else ZERO)
    errors = [("the credit note, which the ledger does not reflect", "credit", -credit), ("the credit note posted with the wrong sign", "credit", -2 * credit),
              ("the debit note, which the ledger does not include", "debit_note", books.once("debit_note")),
              ("the tax, which the ledger leaves out", "tax", tax), ("the freight, which the ledger leaves out", "freight", books.once("freight")),
              ("the bank fee, which is on one side only", "fee", books.once("fee")), ("the bank fee, which is on one side only", "fee", -books.once("fee")),
              ("the discount, which the ledger does not reflect", "discount", -books.discounted)]
    if found := _match(books, errors, gap, (1, 2)):
        return expected, False, f"it equals {found}"
    if ledger == 2 * expected:
        return expected, False, "the ledger is exactly double, which points to the invoice being posted twice"
    if gap % 9 == 0 and sorted(f"{cents(expected)}") == sorted(f"{cents(ledger)}"):
        return expected, False, "the two amounts have the same digits in another order and the difference divides by 9, which points to swapped digits when posting"
    return expected, False, "no credit, payment, tax, freight or discount in the question accounts for it"


def within_tolerance(books, gap, invoice):
    limit = [*books.amounts("tolerance"), *([invoice * books.percent("tolerance")] if books.percent("tolerance") else [])]
    return bool(limit) and abs(gap) <= limit[0]
