"""Signs that a figure may not mean what its place in the sentence suggests: whether the text ties it to a document, and whether it repeats an earlier one."""
import re
from functools import lru_cache

from teras.soalan import MONTH

# Written after a figure that is a difference between two amounts: "$500 less than", "$500 lower at", "$500 short".
GAP_AFTER = re.compile(
    r"\s*(?:(?:is|are|was|were|being)\s+)?(?:"
    r"(?:less|more|lower|higher|greater|smaller|larger)\b(?=\s*(?:than|at|in|on|by)\b|\s*[.,;:?!)]|\s*$)|(?:short|shy|apart|adrift)\b|too (?:high|low|much|little)\b|"
    r"off from\b|(?:over|under|above|below|off|out|beyond)\b(?=\s*[.,;:?!)]|\s*$|\s+(?:the |our |its )?(?:invoice|ledger|bill|books|total|amount)\b)|"
    r"(?:shortfall|shortage|overstatement|understatement|excess|overage|error|gap|mismatch|variance|difference|discrepancy)\b|"
    r"(?:missing|unaccounted|unexplained|unreconciled)\b)", re.I)
# "We paid $1,500 more": a further payment, unless "than" follows.
PAYING = re.compile(r"\b(?:(?:over|under|short)-?(?:pay|paid|payments?)|pay|pays|paid|paying|payments?|remit\w*|sent|wired|transferred|settled|deposit\w*|"
                    r"instal+ments?|credit\w*|refund\w*)\b", re.I)
# A bare "$500 more" is a difference only right after another amount, or after "is", "by" and the like.
PLAIN_GAP = re.compile(r"[\s,(;:–—-]*(?:(?:or|so|i\.e\.,?|that is|that's|which is)\s*)?|.*\b(?:is|are|was|were|by|about|exactly|be)\s*", re.I | re.S)
MORE = re.compile(r"\s*more\b(?!\s+than\b)", re.I)
# Words right before an amount that present it as the amount of the document named earlier in the clause.
LEAD = re.compile(r"(?:\b(?:for|of|at|as|is|was|were|are|be|to|with|has|have|had|holds?|carr(?:y|ies|ied)|shows?|showed|showing|says|reads?|lists?|gives?|an?|"
                  r"the|this|that|"
                  r"only|just|still|now|currently|also|about|exactly|and|i\.e\.,?|namely|debits?|credits?|dollars?|worth|by)|[:=(@/–—-]|^)\s*$", re.I)
DOC_WORD = re.compile(r"(?:\b(?:invoice[sd]?|bill(?:s|ed)?|charge[sd]?|ledger|books|gl|ap|po|orders?|ordered|receipts?|entr(?:y|ies)|postings?|posted|booked|recorded|"
                      r"entered|keyed|"
                      r"agreed|approved|authori[sz]ed|accounts?|amounts?|value|totals?|payable|receivable|lines?|items?|versus|vs|against)\b\.?(?:\s+(?:us|me|them|"
                      r"you))?)[\s,]*$", re.I)
OWN_NOUN = re.compile(r"\s+(?:\w+\s+)?(?P<doc>invoice|bill|ledger|journal|purchase order|po)\b", re.I)
POINTING = re.compile(r"\b(?:the|this|that|an?|our|their|its|your)\s*$", re.I)
AT_ONCE = re.compile(r"\s*(?:(?:was|were|is|are|has been|have been)\s+)?(?:invoiced|billed|charged|posted|booked|recorded|entered)\b|\s+(?:on|in|per|to) (?:the|"
                     r"our) (?:invoice|ledger|bill|books)\b", re.I)
IT_SHOWS = re.compile(r"(?:^|[,;]|\d%? (?:tax|vat|gst|sst))\s*(?:it|this|they)\s+(?:also\s+|still\s+|now\s+|then\s+)?(?:shows?|has|have|holds?|lists?|carries|totals?|"
                      r"says|is|was|comes?|came)\s*(?:for|at|to)?\s*$", re.I)
FIRST_ITEM = re.compile(r"(?:\b(?:shows?|lists?|has|bills?|charges|covers|includes)\b|[:,])\s*(?:an?\s+)?[a-z][\w-]*(?:\s+[a-z][\w-]*)?(?:\s+(?:for|of|at))?\s*$", re.I)
# A charge next to priced goods: "5 laptops at $1,200 plus $300 setup".
CHARGE_BEFORE = re.compile(r"[\s,;)]*(?P<plus>\bplus\b|\+)?\s*(?:\band\b|\bwith\b)?\s*(?:an?\s+|the\s+)?(?P<name>(?!for\b|"
                           r"with\b)(?:[a-z][\w-]+\s+){0,2}?[a-z][\w-]{2,})?\s*(?:\b(?:for|of|at|is|was)|:)?\s*$", re.I)
CHARGE_AFTER = re.compile(r"\s+(?:for|of)\s+(?!(?:the|this|all|everything|both|a total|\d)\b)[a-z]|\s+(?!(?:in|on|to|was|is|and|but|total|altogether|overall|for|of|"
                          r"per|each|as|due|by|which|while)\b)[a-z]", re.I)
NOT_A_CHARGE = re.compile(r"\b(?:comes?|coming|costs?|equals?|which|that|totals?|totall?ing|amount\w*|makes?|making|giving|gives|or|so|being|sum|altogether|worth|"
                          r"price\w*|rate|each|"
                          r"it|this|billed|charged|in|all)\b", re.I)
NOT_A_NAME = re.compile(r"\b(?:other|rest|we|they|it|so|why|where|what|which|who|how|is|are|was|were|not|from|because|budget)\b", re.I)
NEXT_ITEM = re.compile(r"[\s,;(]*(?:(?:and|plus|\+)\s+)?(?:an?\s+)?[a-z][\w-]*(?:\s+[a-z][\w-]*)?(?:\s+(?:for|of|at)|\s*:)?\s*$", re.I)
SPLIT = re.compile(r"[;,()]|\band\b|\bbut\b|\bwhile\b", re.I)
# The amount is mentioned, but it did not happen, is not settled, or belongs to another time.
HEDGED = re.compile(r"\b(?:never|cancell?ed|revers(?:ed|al)|void(?:ed)?|bounced|pending|promised|requested|proposed|disputed?|rejected|refused|draft|budget(?:ed)?|"
                    r"estimate[ds]?|quot(?:e|ed|ation)|last (?:week|month|year|quarter)|previous(?:ly)?|originally|should have|instead of|suspense|returned|need(?:s|"
                    r"ed)?|should (?:i|we)|do (?:i|we)|wrong account|(?:another|different|other) account|elsewhere|(?:another|different|other|"
                    r"second) (?:\w+ )?(?:supplier|vendor|company|customer|client|invoice|bill|job|project|branch|entity)|unrelated|"
                    r"by mistake|in error|mis-?posted|replac\w+|"
                    r"supersed\w+|corrected|updated|amended|revised|re-?issued|removed|deleted|duplicate|changed)\b", re.I)
UNDONE = re.compile(r"\b(?:never|cancell?ed|reversed|void(?:ed)?|bounced|withdrawn|rejected|refused|returned)\b", re.I)  # also after an "and"
FRACTION = re.compile(r"\b(?:half|(?:a|one|two|three)[- ](?:thirds?|quarters?|fifths?))\b(?! (?:an? )?(?:hour|day|dozen))", re.I)
# A payment that has not happened, or not yet.
NOT_PAID = re.compile(r"\b(?:not|never|\w+n't)\b(?! (?:\w+ ){0,3}?(?:in|on|reflect\w*|show\w*|post\w*|record\w*|book\w*|enter\w*|appl\w*|include\w*|deduct\w*|"
                      r"match\w*|taken off|"
                      r"reduce\w*|updat\w*)\b)|\b(?:(?<!left )to pay\b|left (?:\w+ )?\W?\d|yet to|waiting|awaiting|on hold|held|scheduled|planned|tomorrow|"
                      r"next (?:week|month|year|\w+day)|will|would|"
                      r"going to|about to|to be paid|"
                      r"payable in|due in|due to|unpaid|failed|blocked|stopped|stuck|queued?|plan|intend\w*|expect\w*|hope\w*|want\w*|supposed|declined|bounced|"
                      r"in transit|unreleased|post-?dated|owes?|must)\b", re.I)
PAID_BARE = re.compile(r"(?<!not )(?<!not been )(?<!n't )(?<!n't been )(?<!never )(?<!never been )\b(?:(?:paid|settled|cleared)\b|after (?:the |our |a |this |"
                       r"that )?payment\b)", re.I)
# An amount told through another one.
SAME_AGAIN = re.compile(r"\bthe (?:last|previous|other|earlier|old|first) (?:one|invoice|bill)\b|"
                        r"\b(?:the )?same (?:amount|sum|figure|payment|again)\b(?!\s*\?)|\b(?:as much|that much) again\b|\b(?:doubled|halved|tripled?)\b", re.I)
CONDITION = re.compile(r"\b(?:only|if|unless|until|late|missed|expired|too late|would|could|might|lapsed|lost)\b", re.I)
WAS = re.compile(r"\b(?:was|were|had|before|until|used to|showed|stood)\b", re.I)
NOW = re.compile(r"\bnow\b", re.I)
# The amount after a payment, credit or discount, not the amount of it: "with the credit it is $4,200".
WHAT_IS_LEFT = re.compile(r"\b(?:left|leaves?|leaving|(?:it|this|that|invoice|which) (?:is|was|comes? to|came to|becomes?|drops to|went to)|(?:makes?|made|"
                          r"brings?|brought) it(?: down)?"
                          r"(?: to)?)\b[^,;]*$", re.I)
CHARGE_WORD = re.compile(r"\b(?:tax|vat|gst|sst|freight|shipping|credit|discount|fee)\b", re.I)
# The ledger as a whole, as opposed to one posting in it.
LEDGER_SAYS = re.compile(r"\b(?:ledger|books|gl)\b(?: \w+)? (?:shows?|says?|has|is|stands|holds?|reads?|carries|had|showed)\b|^\s*it also shows", re.I)
# What makes one amount the sum of the others: "payments total $2,500: $1,000 in March and $1,500 in April".
SUMS_UP = re.compile(r"\b(?:total\w*|sum|altogether|in all|overall|came to|come to|comes to|add(?:s|ed|ing)? up|combined|together|made up of|consist\w*|being|"
                     r"split|namely|i\.e)\b|:\s*$", re.I)
# A payment told without its amount: "two have been paid", "the rest in June", "settled in full".
UNCOUNTED = re.compile(r"\b(?:(?:one|two|three|four|five|six|both|all|none|some|most|first|second|third|last|final|\d) (?:of (?:them|these|those|"
                       r"the \w+) )?(?:\w+ )?(?:has|have|was|were|is|"
                       r"are|went|cleared|paid|made|gone|bounced)\b(?! \S*\d)|(?:the|its|their) (?:rest|remainder|remaining (?:amount|balance|sum|part|half)|"
                       r"other half|outstanding (?:amount|part))"
                       r"\b(?! (?:is|was|of|in the ledger|on the ledger|remains|stays)\b)|the balance (?:was|has been|got) (?:paid|settled|cleared)|in full\b|"
                       r"fully (?:paid|settled)|"
                       r"(?:paid|settled|cleared) (?:it |them )?(?:all|off|completely|entirely))", re.I)
# "We paid twice, $1,000 each time": how often an amount was paid is not worked out.
REPEATED = re.compile(r"\b(?:pay|pays|paid|payments?|credit\w*|refund\w*)\b[^.?!]{0,80}?(\b(?:twice|thrice|(?:\d+|two|three|four|five|six) times|each time|(?:per|a|each|"
                      r"every) (?:week|month|quarter|year)|"
                      r"weekly|monthly|quarterly)\b)", re.I)
# Goods that did not come, told without a quantity that can be matched.
NOT_RECEIVED = re.compile(r"\b(?:never arrived|(?:did not|didn't|have not|haven't|has not|hasn't) (?:arrived?|come)|not (?:been )?(?:received|delivered)|undelivered|"
                          r"back-?ordered|short[- ]shipped|damaged|sent back|(?:was|were|is|are|for) free|free of charge|(?:got|kept|accepted|used|worked) (?:only |"
                          r"just )?\d+)\b", re.I)
ASKED = re.compile(r"\b(?:is|was|could|would|might|can) (?:it|this|that|the difference)\b", re.I)
# "The payment of $1,000 cleared on 5 May" tells what became of a payment; it does not make another one.
SETTLED = re.compile(r"\b(?:clear(?:s|ed|ing)?|settled|arrived?|landed|reached|process(?:ed)?|went through|gone through|go through|show(?:s|ed|n)? up|came through|"
                     r"confirm(?:s|ed)?|acknowledged?|appear(?:s|ed)?|hit|debited|value date|left (?:the|our) (?:bank|account)|bank (?:statement )?shows?|"
                     r"receipted|completed?|executed|cashed|banked|finali[sz]ed|"
                     r"received|posted|recorded|booked|entered|reconciled|credited)\b", re.I)
# Said of a payment that is still to be made.
PLANNED = re.compile(r"\b(?:approv(?:e|ed|al)|schedul\w*|initiat\w*|authori[sz]\w*|plan(?:ned)?|instruct\w*|arrang\w*|issued|agreed|submitted|set up|prepared|started|"
                     r"will|to be|going to|due)\b", re.I)
# Somebody on the ledger side did it, which says nothing about the invoice.
WE_DID = re.compile(r"\bwe (?:then |now |later |have |have now )?(?:added|took|removed|corrected|changed)\b", re.I)
ACTED = re.compile(r"\bthere\b(?! (?:is|was|were|are|has)\b)|\b(?:clerk|someone|somebody|book-?keeper|accountant|colleague|assistant|intern|by us|our (?:side|"
                   r"team|staff|end)|"
                   r"on top in|by mistake|in error|wrongly|mistakenly|incorrectly)\b|\b(?:in|into|to) (?:the|our) (?:ledger|books|gl)\b", re.I)
THE_PAYMENT = re.compile(r"\b(?:the|this|that|our|your|their|its|said|same)\s+(?:\w+\s+)?(?:payment|deposit|transfer|remittance|instal+ment|wire|cheque|check|money|sum|"
                         r"amount|credit(?: note| memo)?|refund)\b|\b(?:the|this|that|same)\s*$", re.I)
ANOTHER = re.compile(r"\b(?:another|second|third|fourth|further|additional|more|other)\b", re.I)
AGAIN = re.compile(r"\b(?:another|second|third|fourth|again|later|further|additional|next|then|also|final|more)\b", re.I)
BACK = re.compile(r"\b(?:the|this|that|its|our|your|same)\b", re.I)
WHEN = re.compile(rf"\b\d{{1,2}}/\d{{1,2}}/\d{{2,4}}\b|\b\d{{4}}-\d{{2}}-\d{{2}}\b|\b(?:\d{{1,2}}\s+)?{MONTH}\b(?:\s+\d{{1,2}}\b)?|\b(?:mon|tues|wednes|thurs|fri|"
                  rf"satur|sun)day\b", re.I)


def tied(before, sentence_so_far, after, follows_goods, doc, earlier_doc, named):
    """True when the words around an amount say whose amount it is.

    `sentence_so_far` starts after the previous amount; `named` tells whether a document or an identifier stands in it.
    """
    if AT_ONCE.match(after) or (OWN_NOUN.match(after) and POINTING.search(before)) or (doc and IT_SHOWS.search(before) and (earlier_doc is None or "come" in before.lower())):
        return True
    if NOT_A_NAME.search(re.split(r"[;,]", before)[-1]) and not named:
        return False
    if follows_goods or (named and (LEAD.search(before) or DOC_WORD.search(before))):
        return True
    if doc != "invoice":
        return False
    return bool(named and FIRST_ITEM.search(before)) or (earlier_doc == doc and bool(NEXT_ITEM.fullmatch(sentence_so_far)))


def is_charge(before, after):
    """True when an unlabelled amount after a priced line is a further charge and not the total of the line."""
    found = CHARGE_BEFORE.fullmatch(before)
    if not found or NOT_A_CHARGE.search(before):
        return False
    return bool(found["plus"] or found["name"] or (re.search(r"\band\b", before) and CHARGE_AFTER.match(after)))


def hedged(before, after):
    return bool(HEDGED.search(SPLIT.split(before)[-1] + " " + SPLIT.split(after)[0]) or UNDONE.search(after))


@lru_cache(maxsize=256)
def says(pattern, sentence):
    """Whether the pattern is in the sentence. Kept, because a long sentence is asked about once for every figure in it."""
    return bool(pattern.search(sentence))


@lru_cache(maxsize=64)
def _signs(sentence):
    """(dates in the sentence, does it speak of another amount)"""
    return frozenset(m.group().lower() for m in WHEN.finditer(sentence)), bool(AGAIN.search(sentence))


def follows_up(fact, earlier):
    """True when a payment or credit seems to be the earlier one again, told at a later stage: "the payment of $1,000 cleared on 5 May"."""
    here = fact.text + " # " + fact.tail
    if fact.concept not in ("payment", "credit") or ANOTHER.search(here):
        return False
    if SETTLED.search(here) and not SETTLED.search(earlier.text + " # " + earlier.tail):
        return True
    if PLANNED.search(earlier.text + " # " + earlier.tail) and not PLANNED.search(here):
        return True
    dates, before = _signs(fact.said)[0], _signs(earlier.said)[0]
    apart = fact.sentence == earlier.sentence or (dates and before and dates.isdisjoint(before))
    return bool(apart and THE_PAYMENT.search(fact.text) and not THE_PAYMENT.search(earlier.text))


def said_again(fact, earlier):
    """An amount seen before in another sentence: True = a new one, False = the same one, None = the text does not tell."""
    if follows_up(fact, earlier):
        return False if THE_PAYMENT.search(fact.text) and SETTLED.search(fact.text + " # " + fact.tail) else None
    if fact.sentence == earlier.sentence:
        return None
    (dates, another), (before, _) = _signs(fact.said), _signs(earlier.said)
    if another or (dates and before and dates.isdisjoint(before)):
        return True
    return False if BACK.search(fact.text) or not (dates or before) and fact.said.strip(" .") == earlier.said.strip(" .") else None
