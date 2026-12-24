"""How the amounts of a question hang together, whatever words are used: already taken off or not, about this invoice or another one, an amount or a change."""
import re
from collections import Counter

from teras.dokumen import COUNTED, PREFIXES
from teras.pasti import says
from teras.soalan import MONTH, sentences, tokens

REDUCTIONS = ("credit", "payment", "discount", "withholding", "debit_note")
CHARGES = ("tax", "freight", "fee", "other")
OTHER_PAPERS = {"cn", "cm", "cr", "dn", "dm", "so", "sku", "pmt", "pay", "line", "item", "credit note", "credit memo"}
# "$5,500 after a $500 credit", "net of the deposit", "with the credit already taken off".
TAKEN = re.compile(r"\b(?:after|net(?: of)?|once|following|incl\w*|allowing for|taking|reflect\w*|considering|counting|deducting|subtracting|applying|because of|"
                   r"thanks to|due to|(?<!paid )down)\b[^,;]*$", re.I)
TAKEN_TAIL = re.compile(r"^[^,;.]*\b(?:already|off|includ\w*|reflected|taken|in it|inside)\b|^[^;.]*\b(?:now|leav\w*|mak(?:es|ing)|giv(?:es|ing)|brings?|down to)\b", re.I)
SURELY_TAKEN = re.compile(r"\b(?:after|net of|incl(?:\.|ud(?:es|ing))?)\s+(?:(?:deducting|taking off|applying|subtracting|the|a|an|our|your|their|its|this|that)\s+)*"
                          r"(?:[^\w\s]?\d[\d,.]*%?\s+)?(?:[a-z]+\s+)?(?:credit|payment|discount|deposit|rebate|refund)", re.I)
LESS = re.compile(r"[\s,(]*(?:already\s+)?(?:less|minus)\b", re.I)
# "Reduced by $500" tells a change, not a difference between the two documents.
CHANGED_BY = re.compile(r"\b(?:reduc\w*|increas\w*|rais\w*|cut|lowered|decreas\w*|dropped|drop|went (?:up|down)|gone (?:up|down)|go(?:es)? (?:up|down)|adjust\w*|"
                        r"brought down|changed?|grew|rose|fell|came down|corrected)\s+(?:\w+\s+){0,3}?by\W*$", re.I)

BILL_NEXT = re.compile(r"\b(?:on|against|for|to|towards?|from|off|of)\s+(?:the|an?|our|this|that|their|your)\s*$", re.I)  # up to the invoice amount
PARTY = re.compile(r"\b(?:[Ss]upplier|[Vv]endor|[Cc]ompany|[Cc]ustomer|[Cc]lient|[Bb]ranch)\s+([A-Z]|\d+)\b")
MONTH_OF = re.compile(rf"\b({MONTH})(?:'s|’s)?\s+(?:invoice|bill|payment|credit|ledger|order|amount|total|balance)", re.I)
MONTH_ALONE = re.compile(rf"(?<!\d )(?<!\dth )(?<![\w-])((?=[A-Z])(?i:{MONTH}))\b(?!\s+\d)")
FOR_MONTH = re.compile(rf"\b[Ff]or (?:the )?(?=[A-Z])(?i:{MONTH})\b(?!\s+\d)|\b[Tt]he (?=[A-Z])(?i:{MONTH}) (?:invoice|bill)\b")
PAID = re.compile(r"\b(?:paid|pay|payments?|instal+ments?|deposits?)\b", re.I)
CAPITALS = re.compile(r"(?<![\w-])[A-Z][a-z]{2,}(?:\s+[A-Z][a-z]+)*")
NOT_NAMES = frozenset("""accounts and april are august balance bill but can check client company could credit customer debit december did does february friday goods
    has have her his how invoice invoices its january july
    june ledger march may monday november note october order our payment payments please purchase receipt saturday september should sunday supplier suppliers tax the their
    this they thursday total tuesday vendor wednesday what when where which who why with you your""".split())
ACTS = re.compile(r"(?:'s|’s)|\s+(?:gave|sent|billed|invoiced|charged|paid|has|had|owes)\b")
WAS_CREDITED = re.compile(r"[\s,]*(?:was|were|is|has been|got)\s+(?:\w+\s+)?(?:credited|refunded|reversed|written off)\b", re.I)
COMPARED = re.compile(r"(?<![\w$€£.,])(?:\d+|one|two|three|four|five|six|ten|a few|some)\s+(?:\w+\s+)?(?:less|fewer|more|short|extra|over|too many|"
                      r"other|missing|broken|dozen|pairs?|"
                      r"bad|damaged|back)\b", re.I)
ON_TOP_OF = re.compile(r"\bon top of\b|\badd(?:ed)? to (?:the|a|an)\s*$", re.I)
EACH = re.compile(r"\b(?:each|per|apiece|every|a (?:unit|piece|box))\b", re.I)
NOT_THIS = re.compile(r"\b(?:the other|the rest|not|(?:not|n't) (?:show|have|say|list|read|hold|carry)|instead of|"
                      r"rather than)\s*$", re.I)  # "it shows $430, not $340", "we posted the other $400"
NO_FIGURE = re.compile(r"(?<!\bno )(?<!\bor )\b(?:credit(?:ed)?(?: notes?| memos?)?|refund(?:ed)?|rebate|discount(?:ed)?|deposit)\b(?! (?:side|card|"
                       r"terms|account|column))", re.I)
KINDS = r"(?:credit|discount|tax|vat|gst|sst|freight|shipping|fee|deposit|payment|rebate|refund|charge)"
# Somewhere in the text a credit, tax or fee is said to be in an amount already.
IN_ALREADY = re.compile(rf"\balready (?:in\b|(?:includ\w*|has|have|contains?)(?! \S*\d)|taken|off|less|net|reflect\w*|counted)\b|\bin (?:it|that|there) already\b|"
                        rf"\b(?:with|without|counting) (?:(?:the|that|this|its) (?:\w+ )?{KINDS}\b|(?:it|that)\b(?! \w))|"
                        rf"\b(?:the|that|this|its) (?:\w+ )?{KINDS} (?:is|was) (?:already |also )?"
                        r"(?:in|part of|inside|included)\b", re.I)
MAYBE_OFF = re.compile(r"\b(?:incl\w*|after|now|off|makes?|making|already|inside|part of|comes? to|came to)\b", re.I)
IN_LEDGER_TOO = re.compile(rf"\b(?:incl\w*|with|plus|after|and)\b.*?\b{KINDS}\b|\b{KINDS}\b.*?\b(?:incl\w*|too|also|as well)\b", re.I)
LEFT_OUT = re.compile(r"\b(?:not|without|left out|because|miss\w*|exclud\w*|omit\w*|no)\b|n't\b", re.I)
ASKS = re.compile(r"\b(?:only|just|check|about|look at|reconcile|confirm|review|need|want)\b", re.I)
NEWER = re.compile(r"\b(?:now|then|later|before|earlier|first|until|used to|since|at last|in the end|finally)\b", re.I)
SEVERAL = re.compile(r"\b(?:invoices|bills)\b", re.I)


def added_before(books):
    """"A late fee of $35 was added to the invoice, which is now $735": a charge told before the amount may already be in it."""
    for fact in books.facts:
        at = books.facts.index(fact)
        if ON_TOP_OF.search(fact.tail) or any(f.concept in ("total", "subtotal") and f.sentence == fact.sentence for f in books.facts[:at]):
            continue  # the amount without the charge is given too, or the charge comes on top of the amount
        later = [f for f in books.facts if f.sentence == fact.sentence and f.doc == "invoice" and f.concept in ("total", "balance", "stray") and not f.percent]
        if fact.concept in CHARGES and later and at < books.facts.index(later[0]) and not books.lines:
            books.doubts.append(f"{fact.value.normalize():f}%" if fact.percent else fact.value)


def absorb(books):
    """Reductions that the stated invoice amount already contains get the concept "absorbed"; the ones that may be in it are named as doubtful."""
    for fact in books.facts:
        if fact.concept not in REDUCTIONS:
            continue
        near = [f for f in books.facts if f.sentence == fact.sentence and f.concept in ("total", "subtotal", "balance", "stray") and not f.percent]
        stated = [f for f in near if f.doc == "invoice"]
        first = books.facts.index(fact) < min((books.facts.index(f) for f in stated), default=0)  # "less a $150 credit, the invoice reads $1,850"
        if not stated or not (TAKEN.search(fact.text) or (first and not books.lines) or TAKEN_TAIL.search(fact.tail)):
            continue
        whole = {f.value for f in books.facts if f.doc == "invoice" and f.concept in ("total", "subtotal", "balance") and not f.percent}
        taken = {value - (value * fact.value / 100 if fact.percent else fact.value) for value in whole}
        settling = any(f.concept == "payment" and f.sentence == fact.sentence for f in books.facts)  # "paid $4,900 after a 2% discount"
        if taken & whole or (fact.percent and (settling or not says(SURELY_TAKEN, fact.said))):
            continue  # both the amount before and the amount after are given
        off = sum(f.value for f in books.facts if f.sentence == fact.sentence and f.concept == fact.concept and not f.percent)
        if BILL_NEXT.search(fact.tail) or any(f.doc == "ledger" and f.value + off in whole for f in near):
            continue  # "after a payment of $2,000 on the $5,000 invoice"; "the ledger has $3,000 for the invoice of $5,000 after a payment of $2,000"
        if says(SURELY_TAKEN, fact.said) and len(near) == len(stated) == 1:
            fact.concept = "absorbed"
        elif (first and not books.lines) or not LESS.match(fact.text):
            books.doubts.append(fact.value)


def invoice_marks(text):
    """[(sentence number, [invoice numbers in it])]"""
    spans, found = sentences(text), {}
    number = 0
    for token in tokens(text):
        while number + 1 < len(spans) and token.start >= spans[number][1]:
            number += 1
        if token.kind != "id" or token.extra in OTHER_PAPERS or PREFIXES.get(token.extra, "invoice") != "invoice":
            continue
        found.setdefault(number, []).append(re.sub(r"\W", "", token.value.split()[-1]).lower())
    return found


def bare(mark):
    return re.sub(r"^inv(?:oice)?", "", mark)


def other_invoice(books, text):
    """Set aside what belongs to an invoice that was not asked about, and name what cannot be told apart."""
    marks = {number: [bare(m) for m in named] for number, named in invoice_marks(text).items()}
    if len({m for named in marks.values() for m in named}) < 2:
        return
    first = next((f for f in books.facts if f.doc == "invoice" and f.concept in ("total", "subtotal") and not f.percent), None)
    if first is None:
        return
    asked = {marks[first.sentence][0]} if first.sentence in marks else {marks[min(marks)][0]}
    every = {m for named in marks.values() for m in named}
    spans = sentences(text)
    figures = {f.sentence for f in books.facts}
    said = {number: text[slice(*spans[number])].rstrip() for number in marks}
    wanted = {m for n, named in marks.items() for m in named if said[n].endswith("?") or (n not in figures and ASKS.search(said[n]))} or every
    listed = set(marks.get(first.sentence, ()))
    several = bool(SEVERAL.search(text))
    totals = {bare(re.sub(r"\W", "", f.ref).lower()) for f in books.facts if f.doc == "invoice" and f.concept == "total" and f.ref}
    current, aside = [], False
    for number in range(max(f.sentence for f in books.facts) + 1):
        current = marks.get(number, current)
        if number in marks:
            aside = all(f.concept in REDUCTIONS for f in books.facts if f.sentence == number)
        for fact in books.facts:
            if fact.sentence != number or fact.percent:
                continue
            if wanted != every and set(current) - wanted:
                books.doubts.append(fact.value)  # "does invoice 77 match?" next to the amount of invoice 78
            if not set(current) - asked or (aside and number not in marks and fact.doc == "ledger"):
                continue  # after an aside about another invoice, "the ledger shows" is again about the invoice asked for
            if fact.concept in REDUCTIONS and not set(current) & asked and len(totals) < 2 and not several:
                fact.concept = "elsewhere"
            elif fact.concept in REDUCTIONS or (len(totals) < 2 and not (set(current) <= listed and len(set(current)) == sum(f.sentence == number for f in books.facts))):
                books.doubts.append(fact.value)


def changes(books):
    """An amount after "reduced by" is neither a total nor the difference that was asked about."""
    books.doubts += [f.value for f in books.facts if CHANGED_BY.search(f.text)]
    for fact in books.facts:  # "it was $3,000 but now it is $3,400"
        amounts = {f.value for f in books.facts if (f.doc, f.sentence) == (fact.doc, fact.sentence) and f.concept in ("total", "balance", "stray") and not f.percent}
        if len(amounts) > 1 and fact.value in amounts and says(NEWER, fact.said):
            books.doubts.append(fact.value)


def names(text):
    """Names of companies and people: words with a capital inside a sentence, or at its start when they do something with a bill."""
    found = set()
    for match in CAPITALS.finditer(text):
        words = [word for word in match.group().lower().split() if word not in NOT_NAMES]
        opens = re.search(r"(?:^|[.?!:]\s+)$", text[max(0, match.start() - 4):match.start()])
        if words and (not opens or ACTS.match(text, match.end()) or len(match.group().split()) > 1):
            found.add(words[0])
    return found if text.upper() != text else set()


def left_out(books, text):
    """Counts and parties the readers passed over: "4 in June", "5 fewer", "the receipt says 55", supplier A next to supplier B."""
    found = tokens(text)
    if books.lines:
        used = Counter([f.value for f in books.facts if not f.percent] + [n for line in books.lines for n in (line.quantity, line.price)])
        seen = Counter(t.value for t in found if t.kind in ("number", "money") or (t.kind == "quantity" and not re.fullmatch(COUNTED, t.extra)))
        books.doubts += [f"{value.normalize():f}" for value in seen - used]
        books.doubts += [f'"{match.group()}"' for match in COMPARED.finditer(text)]
    orders = {re.sub(r"\W", "", t.value.split()[-1]).lower() for t in found if t.kind == "id" and PREFIXES.get(t.extra) == "po"}
    months = {match[1][:3].lower() for match in MONTH_OF.finditer(text)}
    if len(months) < 2 and FOR_MONTH.search(text) and not re.search(r"\balso\b", text, re.I):
        # "The May invoice ... the credit is for June"; the months of several payments are no such sign.
        plain = " ".join(text[start:end] for start, end in sentences(text) if not PAID.search(text, start, end))
        months = {match[1][:3].lower() for match in MONTH_ALONE.finditer(plain)}
    parties = {match[1] for match in PARTY.finditer(text)}
    if max(len(parties), len(orders), len(months), len(names(text))) > 1:
        books.doubts += [f.value for f in books.facts if not f.percent]
    for fact in books.facts:
        each = fact.concept == "claimed" and EACH.search(fact.tail)  # "$20 too much on each"
        on_top = fact.concept == "fee" and fact.doc == "invoice" and ON_TOP_OF.search(fact.tail)
        if not fact.percent and (each or on_top or (NOT_THIS.search(fact.text) and "?" not in fact.tail) or WAS_CREDITED.match(fact.tail)):
            books.doubts.append(fact.value)
    if not any(f.concept in ("credit", "discount", "absorbed", "elsewhere", "payment") for f in books.facts):
        told = [text[start:end] for start, end in sentences(text)]
        books.doubts += [f'"{match.group()}"' for said in told if not said.rstrip().endswith("?") for match in NO_FIGURE.finditer(said)]


def counts_or_numbers(books, text):
    """"Receipt 10, invoice 10 at $205": next to lines of goods, a short number after a document may count goods."""
    if books.lines:
        books.doubts += [f'"{t.value}"' for t in tokens(text) if t.kind == "id" and re.fullmatch(r"[a-z ]+\d{1,3}", t.value, re.I)
                         and PREFIXES.get(t.extra) in ("invoice", "po", "receipt")]


def hinges(books, text, invoice, gap):
    """Amounts on which the answer turns: counted or not, they are the whole difference, and the text hints that they may be in the total already."""
    facts = [f for f in books.facts if f.concept in (*REDUCTIONS, *CHARGES) or (f.concept == "claimed" and re.match(r"\s*off\b(?! (?:by|from))", f.tail, re.I))]
    if IN_ALREADY.search(text):
        return [f"{f.value.normalize():f}%" if f.percent else f.value for f in facts]
    whole = {f.value for f in books.facts if f.doc == "invoice" and not f.percent}
    billed = {f.sentence for f in books.facts if f.doc == "invoice" and f.concept in ("total", "subtotal")}
    in_ledger = any(f.doc == "ledger" and f.sentence not in billed and IN_LEDGER_TOO.search(f.said) and not LEFT_OUT.search(f.said) for f in books.facts)
    worth = []
    for fact in facts if gap else []:
        value = invoice * fact.value / 100 if fact.percent else fact.value
        if fact.concept in CHARGES and in_ledger:
            worth += [(fact, value), (fact, invoice - invoice / (1 + fact.value / 100) if fact.percent else value)]
        elif fact.concept not in (*CHARGES, "payment") and MAYBE_OFF.search(text) and not any(v - value in whole for v in whole):
            worth.append((fact, value))
    return [f"{f.value.normalize():f}%" if f.percent else f.value for f, value in worth if abs(value - abs(gap)) < 1]


def repeated_goods(lines):
    """Billed goods told twice, and a billed price that has no quantity of its own."""
    billed = [line for line in lines if line.doc == "invoice"]
    twice = Counter((line.item, line.quantity) for line in billed if line.quantity)
    counted = any(line.quantity for line in lines) and any(line.doc in ("po", "receipt") for line in lines)
    return ([f"{quantity.normalize():f} {item or 'unit'}s" for (item, quantity), times in twice.items() if times > 1]
            + [line.price for line in billed if not line.quantity and line.price is not None and counted])


def unmatched(billed, ordered, received, pairs):
    """Order and receipt lines that no billed line was compared with, and billed lines without a counterpart."""
    used = {id(line) for pair in pairs for line in pair if line}
    left = [line for line in [*ordered, *received] if id(line) not in used and (line.quantity or line.price)] if billed else []
    alone = [line for line, pair in zip(billed, pairs, strict=True) if (ordered and not pair[0]) or (received and not pair[1])]
    return [f"{line.quantity.normalize():f} {line.item or 'unit'}s" if line.quantity else line.price for line in [*left, *alone]]
