"""Rules of a return policy beside the plain window: the holiday extension of a season, windows for members, and which shop of several a question means."""
import datetime as dt
import re

from teras.tempoh import WORDS

NOT_MEMBER = re.compile(r"\b(?:not|no|non|without|never|nor|\w+n['’]t)[\s-]+(?:(?!how\b|if\b|whether\b|what\b|sure\b|only\b)[\w'’-]+\s+){0,6}"
                        r"(?:members?|memberships?|member's|cards?|cardholders?|cardmembers?)\b", re.I)
COMPARE = re.compile(r"\b(?:longer|longest|shorter|shortest|more generous|better|compare\w*|versus|vs\.?)(?!\w)", re.I)
COUNT = r"(\d{1,4}|an?|" + "|".join(WORDS) + r")\s+(day|week|month)s?"
AFTER = re.compile(rf"\b(?:after|within|in|at|past)\s+{COUNT}\b(?!\s+(?:ago|from))|\b{COUNT}\s+(?:after|later|since|ago|old|past|too\s+(?:long|late))\b", re.I)
AGO = re.compile(rf"\b{COUNT}\s+ago\b", re.I)
LENGTH = {"day": 1, "week": 7, "month": 30}
SELLER = re.compile(r"\b(?:at|from|to|on|does|do|will|is|has)\s+(?:the\s+|a\s+|an\s+)?$", re.I)
OWNER = re.compile(r"['’]?s?\s+(?:return|refund|exchange|holiday|store|policy|allow|accept|take|give)", re.I)


def matches(words, text):
    return bool(re.search(rf"(?<![\w-])(?:{words})(?![\w-])", text, re.I))


def plain_member(text):
    """The text without the memberships and cards it says the buyer does not have."""
    return NOT_MEMBER.sub(" ", text)


def seller_rank(text, start, end):
    """0 when the name at this place is the shop ("at Best Buy", "Nike's return policy"), 1 when it can be the brand of the goods."""
    return 0 if SELLER.search(text[max(0, start - 12):start]) or OWNER.match(text, end) else 1


def exception(entry, question, names):
    """The first category or member window whose words are in the question; the shop's own name is left out unless the rule is about its card or club."""
    asked = plain_member(question)
    rest = " ".join(re.sub("|".join(re.escape(name) for name in names), " ", asked, flags=re.I).split())
    return next((item for item in entry["exceptions"] if matches(item["words"], asked if item.get("member") else rest)), None)


def other_windows(entry, special):
    """What the limits say about members when the question names no membership, and about others when it does."""
    if special and special.get("member"):
        return [f"Without that membership or card: {entry['days']} days."] if entry["days"] else []
    held = [f"{item['what']}: {item['days']} days" for item in entry["exceptions"] if item.get("member")]
    return [f"A longer window for {'; '.join(held)}. The question names none, so it is not used."] if held else []


def season(entry, question, start, last):
    """The holiday rule that moves the last day for a purchase on `start`, or None."""
    question = plain_member(question)
    for rule in entry.get("holiday", []):
        if rule.get("words") and not matches(rule["words"], question):
            continue
        if rule["from"] <= start <= rule["to"] and not (rule.get("not") and matches(rule["not"], question)):
            return rule if rule["until"] > last else None
    return None


def in_days(count, unit):
    return (int(count) if count.isdigit() else WORDS.get(count.lower(), 1)) * LENGTH[unit.lower()]


def days_asked(text):
    """The days of "after 45 days", "two weeks later" or "a month ago" (a month as 30 days), or None."""
    found = AFTER.search(text)
    return in_days(found[1] or found[3], found[2] or found[4]) if found else None


def bought_ago(question, today):
    """The day of "I bought it 40 days ago", or None."""
    found = AGO.search(question)
    return today - dt.timedelta(days=in_days(found[1], found[2])) if found else None


def told(entry, rule):
    """The holiday rule as half a sentence."""
    gives = f" ({rule['gives']})" if rule.get("gives") else ""
    return f"{entry['label']} takes back purchases made from {rule['from'].isoformat()} to {rule['to'].isoformat()} through {rule['until'].isoformat()}{gives}"
