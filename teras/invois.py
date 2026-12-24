"""Work out the invoice total, the ledger position and what a difference between them equals, from the figures of one question.

Every amount that takes part in the answer is marked as placed. What stays unmarked is reported, so the reply can say that it is not sure.
"""
import re
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from itertools import combinations

from teras.berlaku import CONFIRMED_IN, in_the_books, not_made
from teras.dokumen import read
from teras.kata import unknown
from teras.pasti import (
    ACTED,
    ASKED,
    CHARGE_WORD,
    CONDITION,
    FRACTION,
    LEDGER_SAYS,
    MORE,
    NOT_PAID,
    NOT_RECEIVED,
    NOW,
    PAID_BARE,
    PAYING,
    PLAIN_GAP,
    REPEATED,
    SAME_AGAIN,
    SUMS_UP,
    UNCOUNTED,
    WAS,
    WE_DID,
    WHAT_IS_LEFT,
    follows_up,
    said_again,
    says,
)
from teras.struktur import CHANGED_BY, absorb, added_before, changes, counts_or_numbers, left_out, other_invoice

# The tax is already inside the amount, or comes on top of it.
INSIDE = re.compile(r"(?<!not )(?<!n't )(?<!not yet )\bincl\w*|(?<!top )\bof (?:which|that|it|this|them)\b|\bbeing\b|\bcontain\w*|\bcomprising\b|"
                    r"\((?=[^)]*(?:\btax|\bvat|\bgst|\bsst|freight|shipping)\b)", re.I)
ON_TOP = re.compile(r"\bplus\b|(?:\bnot|n't)(?: yet)? incl\w*|\bbefore (?:adding )?(?:\d[\d.]*% )?(?:\w+ )?(?:tax|vat|gst|sst)\b|\bexclu\w*|"
                    r"\bnet of (?:\w+ )?(?:tax|vat|gst|sst)\b|\badd(?:ed)?\b|"
                    r"\bapplies\b|\bextra\b|\bon top\b|"
                    r"\band (?:\w+ )?(?:tax|vat|gst|sst) (?:at|of) \d[\d.]*%", re.I)
AFTER_PAYMENT = re.compile(r"\bafter (?:\w+ ){0,2}(?:\S*\d\S* )?(?:\w+ )?(?:payment|deposit|instal)", re.I)
CENT, ZERO = Decimal("0.01"), Decimal(0)
# The ledger, or the person who keeps it, as the place where a tax was added.
IN_LEDGER = re.compile(r"\bledger|\bbooks\b|\bgl\b|\berp\b|\bthere\b|\bpost(?:ed|ing|s)?\b|\bbook(?:ed|ing|keep\w*)\b|\brecord(?:ed|ing)\b|\benter(?:ed|ing)\b|"
                       r"\baccount(?:ing|ants?)\b|"
                       r"\bclerk\b|\bsystem\b", re.I)
NOT_THERE = re.compile(r"\b(?:not|miss\w*|without|left out|exclud\w*|omit\w*|never)\b", re.I)
PER_UNIT = re.compile(r"\b(?:each|per|price\w*|units?|half|twice|double|times|order\w*|receiv\w*)\b", re.I)
NO_MATCH = re.compile(r"\b(?:not|n't) (?:match|agree|tie|reconcile|equal|balance)|\bmissing\b", re.I)
ON_INVOICE = re.compile(r"\binvoice|\bbill|\bvendor|\bsupplier", re.I)
SIDE_NOTES = ("claimed", "tolerance", "rate", "absorbed", "elsewhere")  # figures that say something about the amounts and are not amounts to place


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
        self.doubts = [match.group() for match in FRACTION.finditer(text)] + [match[1] for match in REPEATED.finditer(text)]  # figures whose part in the answer is a guess
        self.doubts += [f.value for f in self.facts if f.hedged and not f.percent and f.concept not in SIDE_NOTES]
        self.doubts += [f"{f.value.normalize():f}%" if f.percent else f.value for f in self.facts
                        if f.concept in ("payment", "discount", "withholding") and ASKED.search(f.text)]  # "is that the 10% discount?" asks and does not tell
        stated = {f.doc for f in self.facts if f.tied and f.concept in ("total", "subtotal", "balance")}
        for fact in self.facts:
            if not fact.tied and fact.doc in stated:
                fact.concept = "stray"  # "where did the other $500 go?": nothing says that it is an amount of the invoice or the ledger
            elif not fact.tied:
                self.doubts.append(fact.value)
        if not self.of("receipt"):
            self.doubts += [f'"{match.group()}"' for match in NOT_RECEIVED.finditer(text)]
        for fact in self.find("credit", "ledger"):
            if re.match(r"\W*(?:with|less|minus)\b", fact.text, re.I) and not re.search(r"\bnot\b|\bunapplied\b", fact.said, re.I):
                self.doubts.append(fact.value)  # "$1,000 with a credit of $200": is the credit already in the $1,000?
        for fact in self.facts:
            if fact.concept in ("discount", "credit", "withholding", "tax", "freight", "other") and not in_the_books(fact, text) and (
                    says(WE_DID, fact.said) or (says(ACTED, fact.said) and not says(NOT_THERE, fact.said))):
                self.doubts.append(f"{fact.value.normalize():f}%" if fact.percent else fact.value)
            elif fact.concept == "credit" and "refund" in (fact.text + fact.tail).lower() and self.find("payment"):
                self.doubts.append(fact.value)  # a refund of a payment raises the balance, a refund on the invoice lowers it
        self.doubts += [f'the word "{word}"' for word in unknown(
            text, {f.said for f in self.facts if f.concept == "payment"}, {f.said for f in self.facts if f.concept in CONFIRMED_IN})]
        self.doubts += [f'"{match.group()}"' for match in SAME_AGAIN.finditer(text)]
        now = NOW.search(text)
        for fact in self.facts:
            bare = codes and not fact.currency and not fact.percent and fact.value and fact.concept not in SIDE_NOTES  # "we paid for 40 of them"
            past = fact.doc == "ledger" and says(WAS, fact.said) and now and not says(NOW, fact.said)
            if bare or past or (fact.concept == "discount" and says(CONDITION, fact.said)):
                self.doubts.append(f"{fact.value.normalize():f}" + "%" * fact.percent if bare or fact.percent else fact.value)
        other_invoice(self, text)
        absorb(self)
        added_before(self)
        changes(self)
        left_out(self, text)
        counts_or_numbers(self, text)
        self._doubt_payments(text)
        not_made(self, text)
        self._doubt_taxes()
        self._doubt_quantities()
        self.discounted = ZERO  # the discount already taken off the stated invoice total

    def _doubt_payments(self, text):
        """Payments that were not made, and payments told without an amount."""
        whole = not self.find("balance", "ledger") and self.once("payment") in self.amounts("total", "invoice")  # "payable in two instalments of $1,200"
        self.doubts += [f.value for f in self.facts if f.concept == "payment" and not f.percent and not whole and says(NOT_PAID, f.said)]
        if not any(f.paid or f.concept == "payment" for f in self.facts) and self.find("balance", "ledger") and (told := PAID_BARE.search(text)):
            self.doubts.append(f'"{told.group()}"')  # "it has been paid": how much?
        if self.find("balance", "ledger"):
            self.doubts += [f'"{match.group()}"' for match in UNCOUNTED.finditer(text)]

    def _doubt_taxes(self):
        """A charge the ledger is said to hold, and a tax amount that does not follow from its rate."""
        for fact in self.facts:
            if fact.concept in ("tax", "freight", "other") and (fact.doc == "ledger" or (fact.percent and not says(ON_INVOICE, fact.said))) and (
                    says(IN_LEDGER, fact.said) or self._after_ledger(fact)) and not says(NOT_THERE, fact.said):
                self.doubts.append(f"{fact.value.normalize():f}%" if fact.percent else fact.value)
        rates = {f.value / 100 for f in self.facts if f.percent and f.concept == "tax"}
        bases = {f.value for f in self.facts if not f.percent} | {sum(line.quantity * line.price for line in self.of("invoice") if line.price is not None)}
        rate = next(iter(rates), ZERO)
        shares, with_tax = {cents(base * rate) for base in bases}, {cents(base * (1 + rate)) for base in bases}
        for fact in self.find("tax") if len(rates) == 1 else []:
            if fact.value in shares:
                continue
            if fact.value in with_tax:
                fact.concept, fact.named = "total", True  # "plus 20% VAT = $7,200"
            elif not any(abs(base * rate - fact.value) < 1 for base in (*bases, *(b - fact.value for b in bases))):
                self.doubts.append(fact.value)

    def _after_ledger(self, fact):
        """"The ledger shows $6,480. Someone added 8% tax.": the sentence follows a ledger amount and does not say where the tax went."""
        return says(ON_TOP, fact.said) and any(f.doc == "ledger" and f.sentence == fact.sentence - 1 for f in self.facts)

    def _doubt_quantities(self):
        """"Last month it was 35 hours": a second quantity of the same goods on the same document."""
        for doc in ("invoice", "ledger"):
            priced = {line.item: line.quantity for line in self.of(doc) if line.price is not None and line.quantity}
            self.doubts += [f"{line.quantity:f} {line.item}s" for line in self.of(doc) if line.item in priced and line.quantity not in (0, priced[line.item])]

    def tax_rate(self):
        """The rate of all taxes together: "5% GST and 7% PST"."""
        rates = [f for f in self.facts if f.concept == "tax" and f.percent]
        different = {f.value: f for f in rates}
        if len(different) > 1 and not (len({f.sentence for f in rates}) == 1 and re.search(r"\d% (?:\w+ ){1,2}(?:and|plus|,) (?:a )?\d", rates[0].said, re.I)):
            self.doubts += [f"{value.normalize():f}%" for value in different]
            return rates[0].value / 100
        return sum(different) / 100 if rates else None

    def find(self, concept, *docs):
        return [f for f in self.facts if f.concept == concept and not f.percent and (not docs or f.doc in docs)]

    def amounts(self, concept, *docs):
        return [f.value for f in self.find(concept, *docs)]

    def percent(self, concept, *docs):
        return next((f.value / 100 for f in self.facts if f.concept == concept and f.percent and (not docs or f.doc in docs)), None)

    def distinct(self, facts):
        """The amounts to count. One sentence adds up. An amount said again in another sentence counts again when the text says it is a new one."""
        by_doc, counted, matched = {}, {}, Counter()
        for fact in facts:
            kept, same = by_doc.setdefault(fact.doc, []), counted.setdefault((fact.doc, fact.value), [])
            here = (fact.doc, fact.value, fact.sentence)
            earlier = len(same) - matched[here, "counted"]
            # Each earlier mention can stand for one amount of this sentence.
            if earlier > matched[here, "repeated"]:
                new = said_again(fact, same[earlier - 1])
                if new is None:
                    self.doubts.append(fact.value)
                if not new:
                    matched[here, "repeated"] += 1
                    continue
            elif same and same[-1].sentence == fact.sentence and follows_up(fact, same[-1]):
                self.doubts.append(fact.value)  # "we paid $1,000 on 3 May and the payment of $1,000 cleared on 5 May"
            matched[here, "counted"] += 1
            same.append(fact)
            kept.append(fact)
        union = Counter()
        for kept in by_doc.values():
            union |= Counter(f.value for f in kept)  # the payment made and the payment in the ledger are one payment
        values = list(union.elements())
        whole = _whole(values) if values else None  # "payments total $2,500: $1,000 in March and $1,500 in April"
        summed = [f for f in facts if f.value == whole and not f.listed and SUMS_UP.search(f"{f.text} {f.tail}")]
        return [whole] if summed else values  # "$1,500, $1,000 and $500" only happens to add up

    def once(self, concept):
        """Sum of the amounts of one concept, each counted once."""
        if concept == "payment" and not self.find(concept):
            return sum((f.value for f in self.facts if f.paid), ZERO)
        return sum(self.distinct(self.find(concept)), ZERO)

    def place(self, *concepts):
        for fact in self.facts:
            fact.placed |= fact.concept in concepts

    def place_values(self, doc, *values):
        for fact in self.facts:
            fact.placed |= fact.doc == doc and fact.value in values

    def loose(self, *known, ledger=None):
        """Figures that took no part in the answer and do not repeat one that did, and the ones whose part is a guess."""
        known = {abs(value) for value in known if value is not None} | {line.quantity * line.price for line in self.lines if line.price is not None}
        prices = {line.price for line in self.lines if line.quantity}
        used = {}
        for fact in self.facts:
            if fact.placed and not fact.percent:
                used.setdefault(fact.value, {}).setdefault(fact.doc, fact)
        left = [line.price for line in self.lines if not line.quantity and line.price not in prices | known]  # "$10 per tyre for fitting"
        for fact in self.facts:
            if fact.placed or fact.concept in SIDE_NOTES:
                continue
            if fact.percent:
                left.append(f"{fact.value.normalize():f}%")
                continue
            twins = used.get(fact.value, {})  # by document
            if fact.doc == "invoice" and fact.concept in ("total", "stray"):
                seen = fact.value in known or "invoice" in twins  # an invoice amount that only equals the ledger is still open
            else:
                seen = fact.value in known or fact.value == ledger or bool(twins)
            # The same figure as one that was used, but the text does not say that it is the same amount.
            if not seen or (fact.doc in twins and said_again(fact, twins[fact.doc]) is not False):
                left.append(fact.value)
        return list(dict.fromkeys([*left, *self.doubts]))

    def told_difference(self):
        """The difference in "the ledger is $1,000 lower than the invoice", when one side has no amount of its own."""
        told = self.find("claimed")
        if len({fact.value for fact in told}) != 1 or any(fact.percent or fact.concept not in ("claimed", "total") for fact in self.facts):
            return None
        fact = told[0]
        entered = PER_UNIT.search(self.text) or CHANGED_BY.search(fact.text) or MORE.match(fact.tail) or says(PAYING, fact.said) or CHARGE_WORD.search(fact.said)
        if entered or (says(NOT_THERE, fact.said) or re.search(r"\bno\b", fact.said, re.I)) and not says(NO_MATCH, fact.said):
            self.doubts.append(fact.value)
        return fact.value

    def doubt_differences(self, invoice, *gaps):
        """A figure read as a difference ("$500 less than") has to be the difference that was found. If it is not, it was something else."""
        paid_or_open = self.find("payment") or self.find("balance", "ledger")
        for fact in self.find("claimed"):
            entered = MORE.match(fact.tail) and not PLAIN_GAP.fullmatch(fact.text) and "?" not in fact.tail  # "we billed $500 more"
            found = {abs(invoice - self.once("payment"))} if says(PAYING, fact.said) and paid_or_open else {abs(gap) for gap in gaps}
            if entered or fact.value not in found or CHARGE_WORD.search(fact.text):
                self.doubts.append(fact.value)

    def doubt_remainders(self, ledger, settled):
        """An amount read as a payment or a reduction that may be what was left after it."""
        for fact in self.facts:
            same = not settled and fact.value == ledger and fact.doc != "ledger"
            if fact.concept in ("payment", "credit", "discount") and not fact.percent and (same or WHAT_IS_LEFT.search(fact.text)):
                self.doubts.append(fact.value)
            elif fact.doc == "ledger" and fact.concept in ("total", "balance") and re.match(r"\s*(?:less|minus)\b", fact.tail, re.I):
                self.doubts.append(fact.value)  # "the ledger has $5,000 less $200"

    def of(self, doc):
        return [line for line in self.lines if line.doc == doc]


def _whole(values):
    """The amount that is the sum of all the others, if there is one."""
    top = max(values)
    return top if len(values) > 2 and sum(values) == 2 * top else None


def stated_total(books, extra, ledger):
    """(amount, sentence) for the invoice as the question states it. Loose amounts are added up when they are a list or when their sum is what the ledger has."""
    facts = books.find("total", "invoice")
    kept = {}
    for fact in list(facts):
        first = kept.setdefault((fact.value, fact.ref), fact)
        new = said_again(fact, first) if first.sentence != fact.sentence else True
        if not new:  # the same amount in another sentence is the same invoice
            books.doubts += [fact.value] if new is None else []
            fact.placed = True
            facts.remove(fact)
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
        if not a_list and len(refs) != len(values) and len({f.sentence for f in facts}) > 1:
            # They only happen to add up to the ledger: the second may be somebody else's bill.
            books.doubts += [f.value for f in facts[1:] if not re.search(r"\b(?:invoice|"
                                                                         r"it) also\b", f.text, re.I)]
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
    amount, rate = sum((f.value for f in taxes), ZERO), books.tax_rate()
    markup = books.percent("other", "invoice") or books.percent("freight", "invoice")
    extras = [("tax", amount), ("freight", sum((f.value for f in freight), ZERO)), ("fees", fees)]
    extra = sum(value for _, value in extras)
    sums = books.amounts("total", "invoice")
    if rate and not amount:  # "$900; with 10% tax it comes to $990"
        extra = next((cents(low * rate) for low in sums if low + cents(low * rate) in sums), extra)
    stated, note = stated_total(books, extra, ledger)
    if stated is not None and any(f.value == stated - extra != stated for f in books.find("total", "invoice")):
        books.place("tax", "freight", "other")
        return stated, note, ZERO
    if parts_base is not None and stated == parts_base and _added_later(books, stated):
        stated = None  # "12 units at $15 for $180 plus $9 tax"
    if parts_base is None and stated is not None and (any(v for _, v in extras) or rate or markup) and ON_TOP.search(books.text) and not INSIDE.search(books.text):
        parts_base, stated = stated, None  # "$1,000 plus $80 tax": the amount given is the goods value
    if parts_base is None and stated is not None and (off := _taken_off(books, stated)):
        books.discounted = off
        books.place("discount")
        return stated - off, f"Invoice total = {stated:,.2f} - discount {off:,.2f} = {stated - off:,.2f}.", ZERO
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
        if stated is None and (extras[1][1] or fees or markup) and ledger != parts_base + sum(value for _, value in extras):
            books.doubts.append(f"{(rate * 100).normalize():f}%")  # is the tax on the goods only, or on the freight and fees too?
    if markup and not fees and not extras[1][1]:
        extras[2] = ("fees", cents(parts_base * markup))
    total = parts_base + sum(value for _, value in extras)
    shown = " + ".join([f"goods {parts_base:,.2f}", *(f"{name} {value:,.2f}" for name, value in extras if value)])
    off = share(books, "discount", parts_base)
    reduced = off and [f for f in books.find("discount", "invoice") if cents(f.value) == cents(total - off)]
    if stated is None and reduced and books.percent("discount"):
        stated = total - off  # "less 10% discount comes to $2,700": the amount is what is left, not the discount
        reduced[0].placed, off = True, cents(parts_base * books.percent("discount"))
    if stated is not None and off and cents(stated) == cents(total - off):
        books.discounted = off
        books.place("discount")
        return stated, f"Invoice total = {shown} - discount {off:,.2f} = {stated:,.2f}.", ZERO
    if stated is not None and cents(total) != cents(stated):
        books.doubts += [f.value for f in books.find("total", "invoice") if base and f.value == stated and not f.named]
        known = rate or amount or not any(word in books.text for word in ("tax", "vat", "freight", "shipping"))
        if known:
            return stated, f"The invoice parts add up to {money(total, books.currency)} ({shown}), not the stated {money(stated, books.currency)}.", stated - total
    return (stated if stated is not None else total), (f"Invoice total = {shown} = {total:,.2f}." if total != parts_base else ""), ZERO


def _taken_off(books, stated):
    """The discount in "$1,000 less a 5% discount", when no amount after it says what is left."""
    at = next((index for index, f in enumerate(books.facts) if f.concept == "discount" and f.doc == "invoice"), None)
    if at is None or not re.match(r"[\s,(]*(?:less|minus)\b", books.facts[at].text, re.I) or any(f.doc == "invoice" and f.concept == "total" for f in books.facts[at + 1:]):
        return ZERO
    return share(books, "discount", stated)


def _added_later(books, stated):
    """True when tax or freight is added with "plus" after the stated amount."""
    at = next((index for index, f in enumerate(books.facts) if f.value == stated and f.doc == "invoice"), len(books.facts))
    return any(f.concept in ("tax", "freight", "other") and f.text.lower().startswith(("plus", "+")) for f in books.facts[at + 1:])


def share(books, concept, base):
    """An amount given as a percentage of the invoice, or as a figure."""
    share = sum((cents(base * f.value / 100) for f in books.facts if f.concept == concept and f.percent), ZERO)
    if not share or concept == "discount":
        return share or books.once(concept)
    amount = books.once(concept)
    return share if amount in (ZERO, share) else share + amount


def ledger_total(books):
    """(amount, note, is it an open balance). Balances win over postings; two equal postings are kept as posted twice."""
    balance = books.find("balance", "ledger")
    if books.find("total", "ledger"):  # "the ledger shows $3,600. The $400 is still unpaid": the second sentence is not about the ledger
        balance = [f for f in balance if re.search(r"ledger|books|balance|\bgl\b|\bap\b", f.said, re.I)]
    if balance:
        balance[-1].placed = True
        entered = books.amounts("total", "ledger")
        if entered and balance[-1].value not in (entered[-1], sum(entered), entered[-1] - books.once("payment"), sum(entered) - books.once("payment")):
            books.doubts.append(balance[-1].value)  # two ledger figures that do not lead to each other
        for fact in books.find("total", "ledger") + books.find("payment", "ledger"):
            fact.placed = True  # the postings that lead to the balance
        return balance[-1].value, "", True
    facts = books.find("total", "ledger") + books.find("subtotal", "ledger")
    facts = facts or books.find("payment", "ledger")
    for fact in facts:
        fact.placed = True
    if not facts:
        return None, "", False
    posted = books.distinct(facts)
    if facts[0].concept == "payment":
        return sum(posted, ZERO), "", False
    if any(word in books.text for word in ("twice", "duplicate", "two times")) and len(posted) == 1 and posted[0] / 2 not in books.amounts("total", "invoice"):
        if posted[0] not in books.amounts("total", "invoice"):
            books.doubts.append(posted[0])  # is this one of the two postings, or already both together?
        return posted[0] * 2, f"The ledger holds the same posting of {money(posted[0], books.currency)} twice.", False
    if "debit" in books.text and "credit" in books.text and len(set(posted)) == 1:
        return posted[0], "", False
    whole = _whole(posted)
    if whole is not None and not all(f.listed for f in facts[1:]):  # "$200, $300 and $100" only happens to hold a sum
        return whole, "", False
    if len(posted) > 1:
        whole_ledger = [f for f in facts if LEDGER_SAYS.search(f.text)]
        books.doubts += [f.value for f in facts if whole_ledger and f not in whole_ledger and not f.listed and not f.ref]  # "we posted $320. The ledger shows $2,910"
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
    paid = share(books, "payment", invoice)
    balance = balance or bool(paid and AFTER_PAYMENT.search(books.text) and books.find("total", "ledger"))
    normal = [("the payment already made", "payment", paid), ("the withholding", "withholding", share(books, "withholding", invoice)),
              ("the discount", "discount", ZERO if books.discounted else share(books, "discount", invoice))]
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
    credit, tax_rate = share(books, "credit", invoice), books.tax_rate()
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
