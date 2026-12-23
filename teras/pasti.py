"""Signs that a figure may not mean what its place in the sentence suggests: whether the text ties it to a document, and whether it repeats an earlier one."""
import re
from functools import lru_cache

from teras.soalan import MONTH

# Written after a figure that is a difference between two amounts: "$500 less than", "$500 lower at", "$500 short".
GAP_AFTER = re.compile(
    r"\s*(?:(?:is|are|was|were|being)\s+)?(?:"
    r"(?:less|more|lower|higher|greater|smaller|larger)\b(?=\s*(?:than|at|in|on|by)\b|\s*[.,;:?!)]|\s*$)|(?:short|shy|apart|adrift)\b|too (?:high|low|much|little)\b|"
    r"(?:over|under|above|below|off|out|beyond)\b(?=\s*[.,;:?!)]|\s*$|\s+(?:the |our |its )?(?:invoice|ledger|bill|books|total|amount)\b)|"
    r"(?:shortfall|shortage|overstatement|understatement|excess|overage|error|gap|mismatch|variance|difference|discrepancy)\b|"
    r"(?:missing|unaccounted|unexplained|unreconciled)\b)", re.I)
# Words right before an amount that present it as the amount of the document named earlier in the clause.
LEAD = re.compile(r"(?:\b(?:for|of|at|as|is|was|were|are|be|to|with|has|have|had|holds?|carr(?:y|ies|ied)|shows?|showed|showing|says|reads?|lists?|gives?|an?|the|this|that|"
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
                    r"ed)?|should (?:i|we)|do (?:i|we)|wrong account|(?:another|different|other) account|elsewhere|by mistake|in error|mis-?posted|replac\w+|"
                    r"supersed\w+|corrected|updated|amended|revised|re-?issued|removed|deleted|duplicate|changed)\b", re.I)
UNDONE = re.compile(r"\b(?:never|cancell?ed|reversed|void(?:ed)?|bounced|withdrawn|rejected|refused|returned)\b", re.I)  # also after an "and"
FRACTION = re.compile(r"\b(?:half|(?:a|one|two|three)[- ](?:thirds?|quarters?|fifths?))\b(?! (?:an? )?(?:hour|day|dozen))", re.I)
# "We paid twice, $1,000 each time": how often an amount was paid is not worked out.
REPEATED = re.compile(r"\b(?:pay|pays|paid|payments?|credit\w*|refund\w*)\b[^.?!]{0,80}?(\b(?:twice|thrice|(?:\d+|two|three|four|five|six) times|each time|(?:per|a|each|"
                      r"every) (?:week|month|quarter|year)|"
                      r"weekly|monthly|quarterly)\b)", re.I)
# Goods that did not come, told without a quantity that can be matched.
NOT_RECEIVED = re.compile(r"\b(?:never arrived|(?:did not|didn't|have not|haven't|has not|hasn't) (?:arrived?|come)|not (?:been )?(?:received|delivered)|undelivered|"
                          r"back-?ordered|short[- ]shipped|damaged|sent back|(?:was|were|is|are|for) free|free of charge|(?:got|kept|accepted|used|worked) (?:only |"
                          r"just )?\d+)\b", re.I)
ASKED = re.compile(r"\b(?:is|was|could|would|might|can) (?:it|this|that|the difference)\b", re.I)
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


@lru_cache(maxsize=64)
def _signs(sentence):
    """(dates in the sentence, does it speak of another amount)"""
    return frozenset(m.group().lower() for m in WHEN.finditer(sentence)), bool(AGAIN.search(sentence))


def said_again(fact, earlier):
    """An amount seen before in another sentence: True = a new one, False = the same one, None = the text does not tell."""
    if fact.sentence == earlier.sentence:
        return None
    (dates, another), (before, _) = _signs(fact.said), _signs(earlier.said)
    if another or (dates and before and dates.isdisjoint(before)):
        return True
    return False if BACK.search(fact.text) or not (dates or before) and fact.said.strip(" .") == earlier.said.strip(" .") else None
