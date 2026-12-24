"""Whether a sentence about a credit, discount or payment speaks of a time that is still to come: "the credit comes on Friday", "it is issued later"."""
import re
from bisect import bisect_left
from functools import lru_cache

from teras.tetapan import words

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
# "Q2", "H1 2027", "FY27", "EOM", "2027", "the second half": like a day, on either side of today.
PERIOD = (r"(?<!\bthe )(?<!\bfor )(?<!\blast )(?<!\bour )(?:(?:q[1-4]|[1-4]q|h[12]|[12]h|[fc]y ?['’]?\d{2,4})(?:[ /-]?['’]?\d{2,4})?|eo(?:[dwmqy]|fy)|cob)|"
          r"\b(?:in|from|on|by|at|after|before|during|early|late|mid|starting)[ -](?:the )?(?:(?:fiscal|financial|calendar|tax|new|early|late|mid) )?"
          r"(?:year )?20\d\d(?![.,]?\d)|\b(?:in|from|on|by|at|after|before) (?:the )?(?:\w+ ){0,2}(?:quarter|half|half-year|year|month|week|weekend)")
# A day or month may lie on either side of today; the tense decides. "The March invoice" and "for March" give no time of giving.
DATE = (rf"(?<!\bthe )(?<!\bof )(?<!\blast )(?<!\bsince )(?<!\bdated )(?<!\bour )(?:{DAY}|(?<!\bfor ){MONTH})|"
        r"\b(?:in|from|on|by|early|late|mid|this|starting) (?:may|march)|\b(?:on|from|by) (?:the )?\d[\w/.-]*|\bthis (?:week|month|quarter|year)|\btonight|\bat month[ -]end|"
        + PERIOD)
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

# What a reduction may be given in, on, by or from besides a time: the words `place` of config/kata.yaml, a sum, or a document number.
OBJECT = re.compile(r"\b(?P<preposition>in|on|at|by|from|after|before|with|under|against|to|per)\s+(?:(?:the|our|this|that|your|its|their|an?|same|whole|original|"
                    r"one|two|three|four|five|six|ten|twelve)\s+)*(?P<object>[^\s,;:()?!]+)", re.I)
SUM_OR_NUMBER = re.compile(r"\W*[$€£¥].*|.*%|(?=.*\d)(?!20\d\d\b).{4,}")
# "The ledger shows $3,000 after a payment of $1,000": what the balance is after, and not when anything is given.
AFTER_A_SUM = re.compile(r"\b(?:after|before)\s+(?:\w+\s+){0,3}?(?:payments?|deposits?|credits?|discounts?|refunds?|rebates?)\s+(?:notes?\s+)?of\s+(?=\W?\d)", re.I)

# A date without a preposition: "Credit of $300 1 March", "month 3", "3/2027", "the week after".
ANY_MONTH = rf"(?:{MONTH}|march|may)"
CLOCK = re.compile(rf"(?<!\bdated )(?<!\bof )(?<!\bfor )(?:\b\d{{1,2}}(?:st|nd|rd|th)?(?: of)? {ANY_MONTH}|\b{ANY_MONTH} \d|"
                   r"(?<![\w-])20\d\d-\d|(?<!\binvoice )(?<!\bbill )(?<![\w$€£¥.,-])20\d\d(?:0[1-9]|1[0-2])[0-3]\d\b|(?<![\w-])\d{1,2}[/-](?:\d{1,2}[/-])?\d{4}\b|"
                   r"(?<!\binvoice )(?<!\bbill )(?<![\w$€£¥.,-])20\d\d\b(?![,.-]?\d)|\b(?:day|week|month|quarter|year|period) (?:\d|after\b)|\bwith the goods\b)", re.I)
OPENING = re.compile(r"\W*(?:in|on|at|by|from|after|before)(?:\s+[\w-]+){1,4}\s*$", re.I)
AFTER_VERB = re.compile(r"[^\s,;:()?!]+")
NUMBERED = re.compile(r"\b(?:invoice|bill) (?:no\.? |number )?#?[\w-]*\d[\w-]*", re.I)
PURPOSE = re.compile(r"\bfor (?:(?:the|our|this|an?|some) )?(?:[a-z]+ )?[a-z]+\b", re.I)
REWARD = re.compile(r"\b(?:early|prompt) payment discount\b", re.I)
NOT_GIVING = re.compile(r"\bto pay\b|\bcomes? to\b", re.I)
TIME_WORD = re.compile(r"\b(?:days?|weeks?|months?|quarters?|years?|half|renewal|time)\b", re.I)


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


def tells_of_the_past(said):
    """No clause of the sentence tells of giving without the past tense."""
    return _happened(said) and not still_to_come(said)


def _planned(clause):
    """A present tense of giving with a time before or after it."""
    times = [match.start() for match in WHEN.finditer(clause)]  # found once: a long question may hold hundreds of verbs
    for verb in GIVES.finditer(clause):
        if LATER_IN_VERB.search(verb.group()):
            return True
        following = bisect_left(times, verb.end())
        if following < len(times) and not _happened(clause[verb.end():times[following]]):
            return True
        if times and times[0] < verb.start() and not _happened(clause[:verb.start()]):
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


def _strange(clause, others, given=False):
    """"at the audit", "by Easter": the words after a preposition are nothing that a reduction is given in or on, so they may be a time.
    `given`: the words follow a verb of giving, where "after our $500 payment" is a time as well."""
    place = words()["place"].split()
    for match in OBJECT.finditer(clause if given else AFTER_A_SUM.sub(" ", clause)):
        name = match["object"].rstrip(".'’\"")
        if given and match["preposition"].lower() in ("after", "before"):
            return True
        if not (re.sub(r"['’]s$", "", name.lower()) in place or SUM_OR_NUMBER.fullmatch(name) or (name[:1].isupper() and name in others)):
            return True
    return False


def _unclear(after, others):
    """What follows a present tense of giving holds a word that is not in the list `after_giving`, and is no sum, number of an invoice or name."""
    if WHEN.search(after) or CLOCK.search(after):
        return True
    known = {*words()["place"].split(), *words()["after_giving"].split()}
    plain = PURPOSE.sub(lambda match: match.group() if TIME_WORD.search(match.group()) else " ", NUMBERED.sub(" ", REWARD.sub(" ", after)))
    for match in AFTER_VERB.finditer(plain):
        name = match.group().strip(".'’\"")
        if name and not (re.sub(r"['’]s$", "", name.lower()) in known or SUM_OR_NUMBER.fullmatch(name) or (name[:1].isupper() and name in others)):
            return True
    return False


# Decision D15: a figure next to a giving that is not in the past has to be one of these, or it may be a date.
FIGURE = re.compile(r"[^\s,;:()?!]*\d(?:[^\s;()?!,]|,(?=\d))*")
SHARE_OR_MONEY = re.compile(r"[\d.,]+%|(?:[A-Z]{1,3})?[$€£¥][\d.,]+[kKmM]?")
CURRENCY_BEFORE = re.compile(r"(?:\b(?:usd|eur|gbp|myr|rm|sgd|aud|cad|chf|jpy|inr)|[$€£¥])\s*$", re.I)
UNIT_AFTER = re.compile(r"\s*(?:%|percent\b|(?:usd|eur|gbp|myr|sgd|aud|cad|chf|jpy|inr|dollars?|euros?|pounds?)\b)", re.I)
NAMED_BEFORE = re.compile(r"\b(?:invoice|bill|order|po|note|memo|ref(?:erence)?|no|number|receipt|account|contract)\b\.?\s*(?:(?:no|number)\b\.?\s*)?#?\s*$", re.I)
REFERENCE = re.compile(r"[A-Za-z]{2,}[-/#]?\d[\w-]*")  # "INV-61", known only when the question gives it elsewhere
COUNTED = re.compile(r"\s+([a-z]+)\b(\s+(?:at|@)\s+[$€£¥])?")  # "3 laptops", "200 bolts at $1.50"


def _loose_figure(clause, others):
    """A figure that is no sum, share, number of a document or count of goods, so it may be a date in any notation."""
    for match in FIGURE.finditer(clause):
        name, before, after = match.group().strip(".'’\"*"), clause[:match.start()], clause[match.end():]
        if SHARE_OR_MONEY.fullmatch(name) or CURRENCY_BEFORE.search(before) or UNIT_AFTER.match(after) or NAMED_BEFORE.search(before):
            continue
        if REFERENCE.fullmatch(name) and re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", others):
            continue
        counted = COUNTED.match(after)
        if name.isdigit() and counted and not TIME_WORD.match(counted[1]) and (counted[2] or counted[1] in words()["goods"].split()):
            continue
        return True
    return False


@lru_cache(maxsize=256)
def maybe_a_plan(said, text, payment=False):
    """The present tense, or no verb, next to something that may be a time. `text` is the question: a name that it gives elsewhere is no time."""
    others = text.replace(said.strip(), " ", 1)
    listed = payment and LIST_OF_PAYMENTS.search(GIVES.sub(" ", said))
    clauses = [clause for _, clause in _clauses(NOT_GIVING.sub(lambda match: " " * len(match.group()), said))]
    if len(clauses) > 1 and OPENING.match(clauses[0]) and _happened(clauses[1]):
        clauses = clauses[1:]  # "On Friday, the supplier issued a credit"
    for clause in clauses:
        if not listed and not _happened(clause) and (_strange(clause, others) or CLOCK.search(clause) or _loose_figure(clause, others)):
            return True
        for after in GIVES.split(clause)[1:]:  # from one verb to the next, so that a long question is read once
            if not _happened(after) and (_strange(after, others, given=True) or _unclear(after, others) or _loose_figure(after, others)):
                return True
    return False
