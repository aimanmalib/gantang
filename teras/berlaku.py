"""Whether a credit, discount or payment in the text took place. One that was refused, asked for, promised or is still to come changes no amount."""
import re

from teras.kala import maybe_a_plan, not_yet, only_a_time, still_to_come
from teras.pasti import says
from teras.soalan import sentences

REDUCTIONS = ("credit", "discount", "payment", "withholding", "debit_note")
CONFIRMED_IN = ("credit", "discount", "withholding", "debit_note", "absorbed")  # their sentences have a word list of their own in config/kata.yaml
KINDS = r"(?:credit|discount|rebate|refund|payment|deposit|instal+ment|allowance|reduction)"
NOT = r"(?:not|never|cannot|\w+n['’]t|(?:did|does|do|has|have|had|was|were|is|are|would|could|should|ca|wo)nt)"
# "The credit is not in the ledger" denies the posting and not the credit.
POSTING = (r"(?:\w+ ){0,3}?(?:(?:in|on) (?:the|our) (?:ledger|books|gl|system|accounts)|reflect\w*|show\w*|post(?:ed|ing)?|record\w*|book(?:ed)?|enter(?:ed)?|"
           r"yet applied(?! for)|includ\w*|deduct\w*|match\w*|taken off|reduce\w*|updat\w*)\b")
DENIED = re.compile(rf"\b(?:{NOT}|without|neither|nor|none|nobody|nothing)\b(?! {POSTING})|\bno\b(?!\.? ?\d)", re.I)
# The one who would have to give it did not: "the supplier did not apply a credit".
GIVER_DENIED = re.compile(r"\b(?:supplier|vendor|they|he|she|seller|company|invoice|bill)\s+(?:\w+\s+)?(?:(?:did|does|do|has|have|had|was|were|is|will|would|could|can)"
                          r"(?:\s+not\b|n['’]?t\b)|never\b)|(?:\bnot|n['’]t)\s+[^.;]*\bby (?:the |our )?(?:supplier|vendor|seller|company|them)\b", re.I)
WISHED = re.compile(r"\b(?:ask(?:s|ed|ing)?|want(?:s|ed|ing)?|request\w*|expect(?:s|ed|ing)?|hop(?:e|es|ed|ing)|wait(?:s|ed|ing)?|await\w*|promis\w*|claim(?:s|ed|ing)?|"
                    r"need(?:s|ed)?|seek\w*|demand\w*|offer\w*|would|will|shall|should|could|can|may (?:be|get|give|issue|send|make|pay|apply|come|receive|credit|"
                    r"take|still|yet|also|not|have)|might|must|if|unless|until|once|to be|"
                    r"applied for|apply for|(?:yet|still) to|(?:is|are|was|were|be|has|have|had) (?:\w+ )?to (?:be|get|give|issue|send|make|pay|apply|come|"
                    r"receive|credit|take|follow))\b", re.I)
OWED_BEFORE = re.compile(r"\b(?:owed|due) (?:to )?(?:us|them) (?:\w+ ){0,4}?is\b|"
                         r"\b(?:due|owed|owing|outstanding|open|unpaid) is (?:an?|the|our|this)\b|"
                         r"\b(?:owe[sd]?|due)\s+(?:(?:us|them|to)\s+)?(?:an?|the|this|that|our|another|\W?\d|\W?$)", re.I)
DUE_AFTER = re.compile(r"\s*(?:\w+\s+){0,4}?(?:(?:is|are|was|were|falls|fell|comes|remains|stays)\s+(?:\w+\s+){0,2}?)?"
                       r"(?:due|owed|owing|outstanding|open|unpaid|expected)\b", re.I)
# "We should have $3,700 in the ledger after the credit": the wish is about the ledger.
LEDGER_SHOULD = re.compile(r"\b(?:ledger|books|gl|balance)\s+(?:should|must|would|will)\b", re.I)
# What may be said about a reduction that took place: "the credit was issued on Friday", "the credit is in the ledger", "the credit has not been posted".
BE = r"(?:is|are|was|were|has|have|had|did|does|do|got)"
FILLER = r"(?:(?:now|already|also|both|all|then|later|since|only|just|been|being|properly|correctly|duly|here|not|never|yet|on)\s+)*"
CONFIRMING = (rf"(?:n['’]t\s+)?{FILLER}(?:given|issued|applied|received|sent|credited|debited|granted|made|paid|settled|cleared|agreed|approved|confirmed|deducted|taken|"
              r"posted|recorded|booked|entered|reflected|included|shown|show|reflect|include|dated|withheld|held back|from|for (?:early|prompt|damaged|late|goods|returned)|"
              r"in (?:the|our|its) (?:ledger|books|invoice)|on (?:the|our|this) (?:invoice|ledger|bill|account)|(?:the|our) (?:ledger|books)|"
              r"explains?|equal|the (?:same|whole|difference|gap|reason)|why|what|\W*\d)")
SAID_AFTER = re.compile(rf"\s*(?:(?:{KINDS}|note|memo|debit|tax|cheque|transfer|withholding|retention|supplier|early|partial|down)\s+){{0,4}}?(?:that\s+|which\s+)?{BE}\b\s*"
                        rf"(?!\s*{CONFIRMING}\b)[a-z]", re.I)
# The same about "it" or "the credit" in a sentence without an amount.
ABOUT_IT = (rf"(?:(?:it|this|that|they)|the\s+(?:\w+\s+)?{KINDS}(?:\s+(?:note|memo))?)\s+{BE}(?:n['’]t)?\s+"
            rf"(?!{CONFIRMING}\b|not (?:match|agree|tie|reconcile|balance|equal)|n['’]t)\w+")
SAID_LATER = re.compile(rf"^\W*(?:(?:and|but)\s+)?{ABOUT_IT}", re.I)
SAID_ALSO = re.compile(rf"(?:[,;]|\b(?:and|but|though|although|because|while))\s+{ABOUT_IT}", re.I)
# "It is given at the audit.", "At the audit.": what a sentence without an amount must look like to tell when the reduction is given.
ABOUT_GIVING = re.compile(rf"^\W*(?:(?:and|but|only|just)\s+)*(?:it|this|that|they|(?:the|this|that)\s+(?:\w+\s+)?{KINDS}|in|on|at|by|from|after|before)\b|"
                          r"^\W*\S*\d\S*(?:\s+[a-z]+)?\W*$", re.I)  # or a bare "01/03/27.", "30 days."
BARE_NO = re.compile(r"(?:^|[.?!]\s+)no\b[.,!]?(?=\s+[a-z]|\s*$)", re.I)
REASON = re.compile(r"\b(?:explains?|account(?:s|ed)?|covers?|difference|discrepancy|gap|why|what|match\w*|reconcile\w*|agree|ledger|books|how)\b", re.I)
# Given back, given to somebody else, or a thing of the past.
GIVEN_BACK = re.compile(r"\bback\b|\b(?:to|for) (?:another|the other|other|the customer|someone|them)\b|\bbefore\W*$|"
                        r"\b(?:another|different|other) (?:\w+ )?(?:supplier|vendor|customer|company|invoice|bill|order|account|job)\b|\bbefore this\b|"
                        r"\blate\b(?! (?:fee|charge|delivery|goods|payment fee))|\b(?:it|this) (?:is|was) (?:for|from)\b|\bonly (?:the|an?)\b|"
                        r"\b(?:supplier|vendor|they) (?:still )?(?:has|have) (?:the|our)\b", re.I)
# "A payment of $300 is due" gives a payment, although "due" reads like an open balance.
OF_A_KIND = re.compile(rf"\b{KINDS}\s*(?:\b(?:of|for)|:)?\s*\W?$", re.I)
DUE_FOR = re.compile(rf".*?\b(?:due|owed|owing|outstanding|unpaid) (?:for|as) (?:the |an? |our )?{KINDS}\b", re.I)  # "$300 is still owing for the deposit"
DUE_KIND = re.compile(rf"\b{KINDS}\s+(?:still\s+|now\s+)?(?:due|owed|owing|outstanding|expected)\b[^,;]*$", re.I)  # "Payment due: $300"
# A credit or discount that somebody else received; the supplier who received a payment is as it should be.
THEY_GOT = re.compile(r"\b(?:they|he|she|supplier|vendor|customer|company|client) (?:\w+ )?(?:got|received)\b|"
                      r"\b(?!(?:we|i|and|or|then|also|now|been|was|were|is|are|have|has|had|later|since|just|already|goods|invoice|credit|discount|rebate|refund|note|memo|"
                      r"which|that)\b)[a-z]+ (?:got|received)\b", re.I)
# Without an amount of its own a sentence can still take back what another one says: "They did not give it.", "We asked for a credit."
GIVING = (r"(?:give\w*|gave|giving|get|got|receiv\w*|issued?|sent|send|ma[dk]e|paid|pay|agreed?|granted|allow(?:ed)?|happen\w*|"
          r"c[ao]me|go|went|true|correct|right|approved?|do|done|have|had)")
TAKEN_BACK = re.compile(
    rf"\b{NOT}\s+(?:\w+\s+){{0,2}}?{GIVING}\b(?!\s+(?:to|with)\b)|^\W*(?:but\s+)?(?:no|not (?:yet|really|so|at all))\b[^\w]*$|\bsa(?:id|ys?) no\b|\b{NOT}\W*$|"
    rf"\b(?:no|without an?|without the)\s+(?:such\s+)?{KINDS}\b|\bnobody\b|\bnone\b|\bpaid (?:\w+ )?late\b|\btoo late\b|"
    rf"\b(?:ask|want|hop|wait|expect|need|look)\w*\s+(?:(?:the|our)\s+\w+\s+)?(?:for\s+)?(?:it|one|that|this|an?\s+\w*\s*{KINDS}|the\s+{KINDS})\b(?!\s+to\s+(?:match|agree|reconcile))|"
    rf"\b(?:it|that|this|{KINDS})\s+(?:is|was)\s+(?:only\s+|just\s+|still\s+)?(?:asked|expected|due|owed|an? (?:mistake|request|offer|promise))\b|"
    rf"\b(?:it|that|they|supplier|vendor|we|{KINDS})\s+(?:will|may|might|could|can|should|would)\s+(?:still\s+)?(?:be\s+)?{GIVING}\b", re.I)

# "Not yet applied: a credit of $300" is about the credit, unless the ledger is what lacks it.
NOT_APPLIED = re.compile(r"^(?!.*\b(?:ledger|books|gl|system|accounts?)\b).*\b(?:not|n['’]t) yet applied\b(?! for)", re.I | re.S)
# "The $300 credit is in the ledger." and nothing more about it: a posted credit, which counts like any other.
IN_THE_BOOKS = re.compile(rf"\W*the \S*\d\S* {KINDS}(?: note)? is (?:already |now )?in (?:the|our) (?:ledger|books)\W*", re.I)


def in_the_books(fact, text):
    """The sentence only says that the reduction is posted, and no other sentence speaks of it."""
    rest = text.replace(fact.said, " ", 1)
    return bool(IN_THE_BOOKS.fullmatch(fact.said)) and not re.search(rf"\b(?:it|this|that|{KINDS}|not|no|only)\b", rest, re.I)


def unmade(fact, alone):
    """True when the sentence denies the reduction, asks or wishes for it, or puts it in the future. `alone`: it gives no other kind of amount."""
    said = fact.said
    if says(DENIED, said) or says(NOT_APPLIED, said) or says(GIVER_DENIED, said) or OWED_BEFORE.search(fact.text) or DUE_KIND.search(fact.text) or DUE_AFTER.match(fact.tail):
        return True
    if not_yet(said, fact.tail, fact.concept == "payment"):
        return True
    if fact.concept not in ("payment", "withholding") and says(THEY_GOT, said):
        return True
    if fact.concept != "withholding" and (SAID_AFTER.match(fact.tail) or says(SAID_ALSO, said) or says(GIVEN_BACK, said)):
        return True
    if says(WISHED, said) and not says(LEDGER_SHOULD, said):
        return True
    return alone and said.rstrip().endswith("?") and not says(REASON, said)


def not_made(books, text):
    """Leave out every reduction that did not take place, and name what throws doubt on the others."""
    facts = [f for f in books.facts if f.concept in REDUCTIONS or (DUE_AFTER.match(f.tail) and (OF_A_KIND.search(f.text) or DUE_FOR.match(f.tail))) or DUE_KIND.search(f.text)]
    for fact in facts:
        if unmade(fact, not any(f.sentence == fact.sentence and f.concept not in (*REDUCTIONS, "unmade") for f in books.facts)):
            books.doubts.append(f"{fact.value.normalize():f}%" if fact.percent else fact.value)
            fact.concept = "unmade"
        elif maybe_a_plan(fact.said, text, fact.concept == "payment"):
            books.doubts.append(f"{fact.value.normalize():f}%" if fact.percent else fact.value)
    if not facts:
        return
    if found := BARE_NO.search(text):
        books.doubts.append(f'"{found.group().strip(" .?!,")}"')
    told = {f.sentence for f in books.facts}
    for number, (start, end) in enumerate(sentences(text)):
        if number not in told and (found := TAKEN_BACK.search(said := text[start:end].strip()) or SAID_LATER.search(said) or GIVER_DENIED.search(said)):
            books.doubts.append(f'"{found.group().strip()}"')
        elif number not in told and (still_to_come(said) or only_a_time(said) or (ABOUT_GIVING.search(said) and not said.endswith("?") and maybe_a_plan(said, text))):
            books.doubts.append(f'"{said}"')
