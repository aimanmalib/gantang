"""Whether a sentence about a credit, discount or payment speaks of a time that is still to come: "the credit comes on Friday", "it is issued later"."""
import re
from functools import lru_cache

DAY = r"(?:mon|tues|wednes|thurs|fri|satur|sun)day"
MONTH = r"(?:january|february|april|june|july|august|september|october|november|december|(?:jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)\b)"
DONE = (r"(?:given|issued|applied|received|sent|credited|debited|granted|made|paid|settled|cleared|agreed|approved|confirmed|deducted|taken|posted|recorded|"
        r"booked|entered|reflected|included|refunded|allowed|withheld|remitted|transferred|reduced|added|raised|invoiced|billed)")
# Only the future, whatever the verb: a bare "issued later" has not happened either.
AHEAD = (rf"(?:later(?! {DONE}\b)|next|tomorrow|soon|shortly|when|once|until|till|upon|thereafter|afterwards?|"
         r"(?:only )?after (?:we|you|they|it|that|this|the|our|full|final|delivery|\w+ing)?\s*(?:\w+ ){0,3}?(?:pay\w*|paid|settle\w*|settling|settlement|delivery|clear\w*)\b"
         r"(?!\s*(?:of|:|\W?\d))|"
         r"(?:on|with|against|as|if) (?:full |final |receipt of |the |our |we |you |it is |they are )?(?:pay|paid|payment|settlement|delivery)\b(?!\s*(?:of|:|\W?\d))|"
         rf"(?:after|before|by) (?:{DAY}|{MONTH})|from (?:today|now)|(?:each|every) (?:day|week|month|quarter|year)|after (?:this|the|our|next) (?:invoice|bill|order)|"
         r"(?:only )?after (?:\w+ ){1,4}?(?:is|are|has|have) \w+|another (?:day|week|month|quarter|year)|only then|for now|"
         r"from the (?:\w+ )?(?:day|week|month|quarter|year)|(?:over|above|under|below) (?:two|three|four|five|ten|twenty)|"
         r"(?:in|within|after) (?:\w+ )?(?:days?|weeks?|months?|quarters?|years?)|at (?:the )?(?:month|year|quarter|week)[ -]end|(?:at|by) the end)")
# A day or month may lie on either side of today; the tense decides. "The March invoice" and "for March" give no time of giving.
DATE = (rf"(?<!\bthe )(?<!\bof )(?<!\blast )(?<!\bsince )(?<!\bdated )(?<!\bour )(?:{DAY}|(?<!\bfor ){MONTH})|"
        r"\b(?:in|from|on|by|early|late|mid|this|starting) (?:may|march)|\b(?:on|from|by) (?:the )?\d[\w/.-]*|\bthis (?:week|month|quarter|year)|\btonight|\bat month[ -]end")
WHEN = re.compile(rf"\b{AHEAD}\b|{DATE}\b", re.I)
SURELY_AHEAD = re.compile(rf"\b{AHEAD}\b", re.I)
ADVERB = r"(?:(?:now|only|then|also|still|later|both|all|just|not|to|be|being|first|next|\w+ly)\s+)*"
# The present tense of giving. Next to a time it tells of a plan and not of an event.
GIVES = re.compile(rf"\b(?:(?:is|are|be|being|gets?)\s+{ADVERB}{DONE}|(?:it|that|this|credit|note|discount|rebate|refund|payment|deposit)['’]s\s+{ADVERB}{DONE}|"
                   rf"(?:is|are)\s+(?:the|an?|our|this)\s+(?:\S+\s+){{1,4}}?{DONE}|"  # "only in May is the credit issued"
                   r"comes?|appl(?:y|ies)|gives?|gets?|issues?|pays?|makes?|sends?|receives?|takes?|deducts?|grants?|allows?|credits|refunds|"
                   r"starts?|begins?|arrives?|follows?|lands?|goes|counts?|stands?|posts|clears?|settles?|transfers|remits?|qualif(?:y|ies))\b(?!-)", re.I)
# The past or perfect of giving. "We were told of a credit" is not one.
TOLD = r"(?:told|promised|asked|offered|informed|assured|supposed|said|due|owed|to)\b"
HAPPENED = re.compile(rf"\b(?:(?:was|were|had|got|gave|came|took|went)\b(?!\s+(?:\w+ )?{TOLD})|(?:has|have|['’]ve)\s+(?:\w+\s+){{0,2}}?(?:been|had|got|come|{DONE})\b"
                      rf"(?!\s+{TOLD})|(?:we|i|they|he|she|supplier|vendor|customer|company|client|who|bank)\s+(?:(?!(?:is|are|be|gets?|being)\b)\w+\s+)?{DONE}\b)", re.I)
BARE_DONE = re.compile(rf"\b{DONE}\b", re.I)
COMES = re.compile(r"\bcomes?\b(?! (?:to|off|out|in at)\b)|\bbeing\s+(?:\w+ly\s+)?" + DONE + r"\b", re.I)
CLAUSE = re.compile(r"[,;:](?=\s)|\b(?:and|but|while|because|so|though|although|that|which)\b", re.I)
# "after we have paid", "when it is paid": the wait, and not something done.
AWAITED = re.compile(r"\b(?:after|when|once|until|till|if)\s+(?:we|you|it|they|this|(?:the|this|our) \w+)\s+(?:have|has|is|are|['’]ve)\b[^.]*", re.I)
LATER_IN_VERB = re.compile(r"\b(?:later|next)\b", re.I)  # "is later applied"
# "We paid $2,500 in March and $1,000 in April", "Payments: $500 on 1 May, $300 on 9 May": one verb or heading for a whole list.
LIST_OF_PAYMENTS = re.compile(r"\b(?:paid|made)\b|\bpayments\s*:", re.I)
STARTS_WITH_TIME = re.compile(rf"^\W*(?:(?:but|and|only|not|just|on|from|in|by)\s+)*(?:{AHEAD}\b|{DATE}\b)", re.I)


@lru_cache(maxsize=256)
def _clauses(said):
    """(start, text) of each clause."""
    found, start = [], 0
    for match in CLAUSE.finditer(said):
        found.append((start, said[start:match.start()]))
        start = match.end()
    return (*found, (start, said[start:]))


@lru_cache(maxsize=1024)
def _happened(clause):
    """The clause tells of something done, and not of a plan ("is issued on Friday")."""
    told = AWAITED.sub(" ", clause)
    if HAPPENED.search(told):
        return True
    return bool(BARE_DONE.search(GIVES.sub(" ", told))) and not SURELY_AHEAD.search(clause)


def _planned(clause):
    """A present tense of giving with a time before or after it."""
    for verb in GIVES.finditer(clause):
        if LATER_IN_VERB.search(verb.group()):
            return True
        after = clause[verb.end():]
        if (when := WHEN.search(after)) and not _happened(after[:when.start()]):
            return True
        if (when := WHEN.search(clause[:verb.start()])) and not _happened(clause[:verb.start()]):
            return True
    return False


@lru_cache(maxsize=256)
def still_to_come(said):
    """What a sentence tells about giving is a plan, whoever or whatever it is about."""
    return bool(COMES.search(said)) or any(_planned(clause) for _, clause in _clauses(said))


def only_a_time(said):
    """A fragment such as "After we pay." or "On Friday." behind the sentence with the amount."""
    return bool(STARTS_WITH_TIME.match(said)) and not _happened(said)


@lru_cache(maxsize=256)
def _undated(said):
    """Some clause gives a time and tells of nothing done."""
    return any(WHEN.search(clause) and not _happened(clause) for _, clause in _clauses(said))


def not_yet(said, tail, payment):
    """The amount in front of `tail` is given at a time that the sentence does not put in the past."""
    if still_to_come(said):
        return True
    if not _undated(said):
        return False
    at = said.find(tail) if tail.strip() else len(said.rstrip()) - 1
    own = next((clause for start, clause in reversed(_clauses(said)) if start <= at), said)
    if payment and not GIVES.search(own) and not SURELY_AHEAD.search(own) and LIST_OF_PAYMENTS.search(GIVES.sub(" ", said)):
        return False
    return not _happened(own)
