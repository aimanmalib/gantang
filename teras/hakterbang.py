"""Is the fixed compensation of Regulation (EC) 261/2004 owed? Decided by the notice given, the length of the delay and the cause that the question states."""
import re
from typing import NamedTuple

from teras.soalan import WORDS

RULE = re.compile(r"\bEU\s?-?261\b|\bUK\s?-?261\b|\bEC\s?-?261\b|\b261/2004\b|\bair\s+passenger\s+rights\s+regulation\b", re.I)
OUTSIDE = {  # causes that the airline does not control (recitals 14 and 15; Court of Justice cases on each)
    "severe weather": r"blizzards?|snow(?:fall|ing|ed|y)?|(?:snow|thunder|wind)?storms?|hurricanes?|typhoons?|fog(?:gy)?|ice|icing|icy|lightning"
        r"|weather|volcan(?:o|oes|ic)|ash\s+clouds?",
    "a closed airport or runway": r"(?:airport|runway|airspace)\s+(?:was\s+|is\s+)?clos(?:ed|ures?|ing)|clos(?:ed|ures?|ing)\s+(?:of\s+)?(?:the\s+)?"
        r"(?:airport|runway|airspace)",
    "a decision of air traffic control": r"air\s+traffic\s+control\w*|ATC\b[^.?!]{0,20}(?:strikes?|restriction\w*|slot\w*)",
    "a security or political risk": r"security\s+(?:risk|alert|threat)s?|bomb\s+threats?|sabotage|terror\w*|political\s+(?:unrest|instability)|war",
    "a strike outside the airline": r"(?:airport|security)\b[^.?!]{0,30}\bstrikes?",
    "a bird strike": r"birds?\s+(?:strikes?|hit|flew\s+into)|(?:hit|struck)\s+(?:by\s+)?(?:an?\s+)?(?:birds?|flock)"}
INSIDE = {"a technical fault": r"(?:technical|mechanical|engine|software|computer|IT|hydraulic|electrical|brake|system)\s+"
              r"(?:fault|problem|issue|defect|failure|trouble|leak|outage)s?|mechanical|maintenance",
          "a lack of crew": r"crew\s+(?:shortages?|sickness|illness|absences?|rotation)|(?:pilot|captain)s?\s+(?:sickness|illness|shortages?)"
              r"|(?:crew|pilot|captain|first\s+officer)s?\s+(?:\w+\s+){0,2}?(?:ill|sick)"
              r"|sick\s+(?:crew|pilots?|captain)"
              r"|staff\s+shortages?|short\s+of\s+(?:crew|staff)",
          "a strike of the airline's own staff": r"(?:own|cabin\s+crew|pilots?['’]?|airline)\s+(?:staff\s+)?strikes?",
          "low bookings": r"(?:low|poor|few)\s+(?:bookings?|demand|loads?)|commercial\s+reasons?|overbook\w+"}
DENIED = re.compile(r"(?:\b(?:no|not|without|never|neither|nor|rather\s+than)|n['’]t)\s+(?:(?:an?|any|the|due|to|because|of|by|caused|delayed|down|from|bad|severe|related|be"
    r"|been)\s+){0,5}$", re.I)   # "it was not due to weather"
GOOD_SKY = re.compile(r"\bweather\s+(?:was|is|had\s+been)\s+(?:\w+\s+)?(?:good|fine|clear|calm|perfect|normal)\b|\b(?:good|fine|clear|calm|perfect|normal)\s+weather\b", re.I)
UNTOLD = re.compile(r"\b(?:no|without(?:\s+any)?|(?:not|never|n['’]t)\s+\w+\s+(?:(?:us|me|a|any)\s+)+)\s*(?:(?:clear|official|specific)\s+)?(?:reasons?|explanations?|cause)\b"
    r"|(?:\b(?:not|never)|n['’]t)\s+(?:say|said|explain\w*|tell|told|state\w*)\s+(?:us\s+|me\s+)?why\b|\brefus\w+\s+to\s+(?:say|explain|tell\s+(?:us|me))\s+why\b"
    r"|\bunexplained\b", re.I)
ARRIVED = re.compile(r"\b(?:arriv\w+|land(?:ed|ing)|reach\w+|destination)\b", re.I)
CANCELLED = re.compile(r"\bcancel\w*", re.I)
NOTICE = re.compile(r"\b(\d{1,3}|one|two|three|four)\s+(days?|weeks?|hours?)\s+(?:before|prior\s+to|ahead|earlier|in\s+advance)|\b(\d{1,3})[- ](days?"
    r"|weeks?)['’]?\s+notice", re.I)
FIGURE = r"\d{1,2}(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve"
SPAN = rf"(?:({FIGURE})[- ]?(?:h|hrs?|hours?)\b(?:\s*(?:and\s+)?(\d{{1,2}})[- ]?(?:m|mins?|minutes?)\b)?|(\d{{1,3}})[- ]?(?:mins?|minutes?)\b)"
LATE = re.compile(rf"\b(?:delay\w*|late|later)\b[^.?!]{{0,40}}?\b{SPAN}|\b{SPAN}[- ]+(?:\w+\s+){{0,2}}?(?:delay|late)", re.I)
BUMPED = re.compile(r"\b(?:den(?:y|ied)|refus\w+)\s+(?:me\s+|us\s+)?boarding\b|\bbumped\s+(?:off|from)\b", re.I)
WILLING = re.compile(r"\bvolunt\w+|\b(?:passport|visa|documents?|late\s+(?:at|for|to)\s+(?:the\s+)?(?:gate|check)|drunk|unruly|safety|health)\b", re.I)
PLACED = re.compile(r"\b(?:from|via|near|at|leaving|in|(?<!due )(?<!owing )(?<!thanks )to)\s+$", re.I)   # "from Storm Lake"
COUNT = {"one": 1, "two": 2, "three": 3, "four": 4}
AMOUNT = re.compile(r"(?:€|EUR\s?|£|GBP\s?)\s?(250|400|600|220|350|520)\b", re.I)
SUMS = ("It is EUR 250 up to 1,500 km, EUR 400 up to 3,500 km (and on all longer flights inside the EU) and EUR 600 beyond, for flights that leave from the EU or arrive "
        "there with an EU airline.")
KEPT = "Still owed: the choice between a refund and another flight (article 8), and meals and a hotel while waiting (article 9)."


class Told(NamedTuple):
    owed: bool
    text: str


def causes(question, table):
    """The names of the causes that the question states; one that it denies, or a weather that it calls good, is none."""
    sky = GOOD_SKY.search(question)
    return [name for name, words in table.items() if not (sky and name == "severe weather") and any(
        not DENIED.search(before := question[max(0, m.start() - 60):m.start()])
        and not (PLACED.search(before) and re.match(r"[A-Z]\w*\s+[A-Z]", question[m.start():m.start() + 40])) for m in re.finditer(rf"\b(?:{words})\b", question, re.I))]


def hours_late(question):
    """The hours of delay, or None. With two figures the one at the arrival counts, because the rule looks at the destination."""
    def hours(m):
        whole, more, only = m.groups()[:3] if m[1] or m[3] else m.groups()[3:]
        return float(WORDS.get((whole or "0").lower(), whole or 0)) + float(more or only or 0) / 60
    told = [(hours(m), bool(ARRIVED.search(re.split(r"[,;.?!]\s|\b(?:and|but)\b", question[max(0, m.start() - 60):m.end()])[-1])))
            for m in LATE.finditer(question)]
    held = {hours for hours, _ in told}
    held = held if len(held) == 1 else {hours for hours, there in told if there}
    return held.pop() if len(held) == 1 else None


def spoken(hours):
    whole, rest = divmod(round(hours * 60), 60)
    return " ".join([f"{whole} hour{'s' * (whole != 1)}"] * bool(whole) + [f"{rest} minute{'s' * (rest != 1)}"] * bool(rest))


def concerns(question):
    """Whether the question asks for this compensation."""
    return bool(RULE.search(question) and re.search(r"\b(?:compensat\w+|owed?|entitle\w+|pay\w*|get\s+(?:the\s+)?(?:EUR|GBP|[€£]))", question, re.I))


def read(question):
    """The Told of a question about this compensation whose facts decide it, or None."""
    if not concerns(question):
        return None
    outside, inside = causes(question, OUTSIDE), causes(question, INSIDE)
    asked = AMOUNT.search(question)
    coin = {"€": "EUR", "£": "GBP"}.get(asked[0][0], asked[0][:3].upper()) if asked else ""
    sum_ = "the fixed compensation" + (f" of {coin} {asked[1]}" if asked else "")
    if BUMPED.search(question):
        return None if WILLING.search(question) else Told(True, f"Yes, {sum_} is owed: boarding was denied against the passenger's will, and the airline then pays at once "
                                                                f"(article 4(3)), also when it sold too many seats. {SUMS} {KEPT}")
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
        if (hours := hours_late(question)) is None:
            return None
        if hours < 3:
            return Told(False, f"No, {sum_} is not owed: the delay is {spoken(hours)}, and it starts at 3 hours late at the destination (Court of Justice, C-402/07 "
                f"Sturgeon).")
        event = "delay"
    unsaid = " if the passengers were told less than 14 days before departure" if event == "cancellation" and days is None else ""
    if not outside and not inside and UNTOLD.search(question):
        return Told(True, f"Yes, {sum_} is owed{unsaid}, unless the airline proves an extraordinary circumstance: no cause was given for the {event}, and the proof is the "
                          f"airline's to bring (article 5(3)). Ask it in writing for the cause. {SUMS}")
    if bool(outside) == bool(inside):
        return None   # no cause, or one of each kind
    if outside:
        early = f" The notice of {days:g} days, less than 14, does not change that." if days is not None else ""
        return Told(False, f"No, {sum_} is not owed: the {event} comes from {' and '.join(outside[:2])}, an extraordinary circumstance (article 5(3)), as long as the "
            f"airline can show that "
                           f"no reasonable measure would have avoided it.{early} {KEPT}")
    return Told(True, f"Yes, {sum_} is owed{unsaid}: the {event} comes from {inside[0]}, which is part of an airline's normal work and no extraordinary "
                      "circumstance (article 5(3))"
                      + (f", and the notice of {days:g} days is less than 14" if days is not None else "") + f". {SUMS[:-1]}"
                      + ("; another flight at nearly the same times can end the claim." if event == "cancellation" else "."))
