"""Is the fixed compensation of Regulation (EC) 261/2004 owed? Decided by the notice given, the length of the delay and the cause that the question states."""
import re
from typing import NamedTuple

RULE = re.compile(r"\bEU\s?-?261\b|\bUK\s?-?261\b|\bEC\s?-?261\b|\b261/2004\b|\bair\s+passenger\s+rights\s+regulation\b", re.I)
OUTSIDE = {  # causes that the airline does not control (recitals 14 and 15; Court of Justice cases on each)
    "severe weather": r"blizzards?|snow\w*|storms?|hurricanes?|typhoons?|fog|ice|icing|lightning|weather|volcan\w+|ash\s+cloud",
    "a closed airport or runway": r"(?:airport|runway|airspace)\s+(?:was\s+|is\s+)?clos\w+|clos\w+\s+(?:of\s+)?(?:the\s+)?(?:airport|runway|airspace)",
    "a decision of air traffic control": r"air\s+traffic\s+control\w*|ATC\b[^.?!]{0,20}(?:strike|restriction\w*|slot\w*)",
    "a security or political risk": r"security\s+(?:risk|alert|threat)|bomb\s+threat|sabotage|terror\w*|political\s+(?:unrest|instability)|war",
    "a bird strike": r"bird\s+strikes?"}
INSIDE = {"a technical fault": r"technical\s+(?:fault|problem|issue|defect|failure)|mechanical|engine\s+(?:fault|problem|failure)|maintenance",
          "a lack of crew": r"crew\s+(?:shortage|sickness|illness|absence|rotation)|(?:pilot|captain)s?\s+(?:sickness|illness|shortage)|sick\s+(?:crew|pilots?|captain)"
              r"|staff\s+shortage|short\s+of\s+(?:crew|staff)",
          "a strike of the airline's own staff": r"(?:own|cabin\s+crew|pilots?['’]?|airline)\s+(?:staff\s+)?strike",
          "low bookings": r"(?:low|poor|few)\s+(?:bookings?|demand|load)|commercial\s+reasons?|overbook\w+"}
CANCELLED = re.compile(r"\bcancel\w*", re.I)
NOTICE = re.compile(r"\b(\d{1,3}|one|two|three|four)\s+(days?|weeks?|hours?)\s+(?:before|prior\s+to|ahead\s+of|in\s+advance)|\b(\d{1,3})[- ](days?"
    r"|weeks?)['’]?\s+notice", re.I)
LATE = re.compile(r"\b(?:delay\w*|late|later)\b[^.?!]{0,40}?\b(\d{1,2}(?:\.\d+)?)\s*(?:h\b|hours?)|\b(\d{1,2}(?:\.\d+)?)[- ]?(?:h\b|hours?)[- ]+(?:\w+\s+){0,2}?(?:delay"
    r"|late)", re.I)
COUNT = {"one": 1, "two": 2, "three": 3, "four": 4}
AMOUNT = re.compile(r"(?:€|EUR\s?|£|GBP\s?)\s?(250|400|600|220|350|520)\b", re.I)
KEPT = "Still owed: the choice between a refund and another flight (article 8), and meals and a hotel while waiting (article 9)."


class Told(NamedTuple):
    owed: bool
    text: str


def causes(question, table):
    return [name for name, words in table.items() if re.search(rf"\b(?:{words})", question, re.I)]


def read(question):
    """The Told of a question about this compensation whose facts decide it, or None."""
    if not RULE.search(question) or not re.search(r"\b(?:compensat\w+|owed?|entitle\w+|pay\w*|get\s+(?:the\s+)?(?:EUR|GBP|[€£]))", question, re.I):
        return None
    outside, inside = causes(question, OUTSIDE), causes(question, INSIDE)
    asked = AMOUNT.search(question)
    coin = {"€": "EUR", "£": "GBP"}.get(asked[0][0], asked[0][:3].upper()) if asked else ""
    sum_ = "the fixed compensation" + (f" of {coin} {asked[1]}" if asked else "")
    notice = NOTICE.search(question)
    days = None
    if notice:
        count, unit = float(COUNT.get((notice[1] or "").lower()) or notice[1] or notice[3]), (notice[2] or notice[4]).lower()
        days = count * {"d": 1, "w": 7, "h": 1 / 24}[unit[0]]
    if CANCELLED.search(question):
        if days is not None and days >= 14:
            return Told(False, f"No, {sum_} is not owed: the passengers were told {days:g} days before departure, and from 14 days it falls away (article 5(1)(c)). "
                               "The choice between a refund and another flight stays (article 8).")
        event = "cancellation"
    else:
        late = LATE.search(question)
        if not late:
            return None
        hours = float(late[1] or late[2])
        if hours < 3:
            return Told(False, f"No, {sum_} is not owed: the delay is {hours:g} hours, and it starts at 3 hours late at the destination (Court of Justice, C-402/07 "
                f"Sturgeon).")
        event = "delay"
    if bool(outside) == bool(inside):
        return None   # no cause, or one of each kind
    if outside:
        early = f" The notice of {days:g} days, less than 14, does not change that." if days is not None else ""
        return Told(False, f"No, {sum_} is not owed: the {event} comes from {' and '.join(outside[:2])}, an extraordinary circumstance (article 5(3)), as long as the "
            f"airline can show that "
                           f"no reasonable measure would have avoided it.{early} {KEPT}")
    return Told(True, f"Yes, {sum_} is owed: the {event} comes from {inside[0]}, which is part of an airline's normal work and no extraordinary circumstance (article 5(3))"
                      + (f", and the notice of {days:g} days is less than 14" if days is not None else "") + ". It is EUR 250 up to 1,500 km, EUR 400 up to 3,500 km (and "
                          r"on all longer "
                      "flights inside the EU) and EUR 600 beyond, for flights that leave from the EU or arrive there with an EU airline"
                      + ("; another flight at nearly the same times can end the claim." if event == "cancellation" else "."))
