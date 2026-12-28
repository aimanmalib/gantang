"""What a screening question asks beside the name: which lists, which day, which date of birth. The past year is read for vendor-check too.

The lists it knows by name, read and not read, are in config/sekatan.yaml (`asked`, `not_read`)."""
import re
from dataclasses import dataclass
from functools import cache

from teras import sekatan

GAP = (r"consolidated|financial|economic|trade|government|treasury|state|department|autonomous|targeted|official|current|own|debarred|debarment|ineligible|excluded|"
       r"exclusions?|firms?|companies|vendors|suppliers|sanctions?|red|notice|most|wanted|sdn|list|of|and|other")
LISTED = r"(?:sanctions?|lists?|listings?|debarments?|designations?|exclusions?|blacklists?|watch-?lists?|notices?|embargo(?:es)?)"
VERBS = r"(?:sanctioned|listed|designated|debarred|blacklisted|banned|barred|excluded|wanted|sanctions?|lists?|restrictions|debarment|designation)"
BORN = re.compile(r"\b(?:born|dob|date of birth|birth\s?date|birth year|birthday|d\.o\.b\.?|year of birth)(?!\w)"
                  r"((?:(?!\bsanction|\blist)[^?!;\n]){0,60}?)(?<!\d)(1[89]\d\d|20\d\d)(?!\d)"
                  r"(?:-\d\d-\d\d)?|\(\s*b\.\s*(1[89]\d\d|20\d\d)\s*\)", re.I)
AGED = re.compile(r",?\s*\b(?:aged?|age:)\s+(\d{1,3})\b(?:\s+years?(?:\s+old)?)?|,?\s*\b(\d{1,3})[\s-]years?[\s-]old\b", re.I)
DAY = r"\s+(?:[a-z]{3,9}\.?\s+|\d{1,2}(?:st|nd|rd|th)?,?\s+){0,3}((?:19|20)\d\d)\b"
PAST = re.compile(rf"\b(?:was|were|had)\b[^?!]{{0,200}}?\b(?:in|on|as of|before|by|during|until|back in|end of|start of){DAY}|\b(?:as of|as at|since|back in){DAY}", re.I)
WHICH = re.compile(r"\b(?:which|what)\b[^?.]{0,40}\blists?\b", re.I)
WHEN = re.compile(r"\W*(?:when|(?:on |since )?(?:what|which) (?:date|day|year)|since when)\b", re.I)
OWNER = re.compile(r"\b(?:owned|controlled) by (?:an?|any|some|someone|anyone)\b|\bowners?\b[^?.]{0,60}\bsanctioned (?:person|party|entity|owner)", re.I)


@dataclass(frozen=True)
class Asked:
    """`lists`: labels of the lists the question limits itself to, empty for any list; `named`: how to say them; `unread`: lists it names that are not read;
    `year`: a past year it asks about; `which`: it asks for the lists themselves; `when`: for the date of the listing;
    `owner`: whether a listed party owns the one named."""
    lists: frozenset = frozenset()
    named: tuple = ()
    unread: tuple = ()
    year: int | None = None
    which: bool = False
    when: bool = False
    owner: bool = False


@cache
def patterns():
    """(phrase that names lists, [(name, words, labels)], [(name, words)], words that name an unread list on their own)"""
    rule = sekatan.settings()
    held = [(row["name"], row["words"], frozenset(row["labels"])) for row in rule["asked"]]
    unread = [(row["name"], row["words"]) for row in rule["not_read"]]
    who = "(?:" + "|".join(words for _, words, *_ in [*held, *unread]) + ")(?:['’]s?)?"
    group = rf"(?<![\w.-]){who}(?:(?:\s?[,/&]\s?|\s)(?:(?:and|or|nor)\s)?(?:the\s)?{who}){{0,8}}(?![\w-])"
    phrase = rf"{group}(?:\s(?:{GAP})){{0,4}}\s{LISTED}(?!\w)|\b{VERBS}\s(?:\w+\s)?(?:by|of|from|in|under|with|against)\s(?:the\s)?{group}"
    return re.compile(f"{phrase}|{rule['always_a_list']}", re.I), held, unread


def past_year(text, year_now):
    """The past year a question asks about ("was it valid in 2020?"), or None."""
    return next((year for found in PAST.finditer(text) if (year := int(found[1] or found[2])) < year_now), None)


def birth_of(text, year_now):
    """(year of birth or None, the text without the words that give it). An age gives the year within one."""
    if found := BORN.search(text):
        return int(found[2] or found[3]), text[:found.start()] + " " + text[found.end():]
    if found := AGED.search(text):
        return year_now - int(found[1] or found[2]), text[:found.start()] + " " + text[found.end():]
    return None, text


def asked_of(text, year_now):
    """What the question limits itself to; `text` is without the date of birth."""
    phrase, held, unread = patterns()
    said = " ".join(found.group() for found in phrase.finditer(text))
    some = [(name, labels) for name, words, labels in held if re.search(rf"(?<![\w.-])(?:{words})(?![\w-])", said, re.I)]
    if len(some) > 1 and some[0][0] == held[0][0] and not re.search(r"non-SDN|consolidated", said, re.I):   # "the OFAC SDN list" is the SDN list alone
        some = [row for row in some if row == some[0] or not some[0][1] <= row[1]]
    return Asked(frozenset().union(*(labels for _, labels in some)), tuple(name for name, _ in some),
                 tuple(name for name, words in unread if re.search(rf"(?<![\w.-])(?:{words})(?![\w-])", said, re.I)),
                 past_year(text, year_now), bool(WHICH.search(text)), bool(WHEN.match(text)), bool(OWNER.search(text)))
