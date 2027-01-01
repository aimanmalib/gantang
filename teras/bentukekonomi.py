"""Forms of an economic figure that are not the yearly one: the core rate, a monthly change, a group of people, a part of a country, one month. None is replaced by it."""
import re

from teras.statistikas import AMERICA, DEBT, MONTH, NAMES, QUARTER, SHARE

NOT_WANTED = re.compile(r"\b(?:not|rather\s+than|instead\s+of)\s+(?:the\s+)?(?:core|monthly|underlying)\b", re.I)
SPAN = re.compile(rf"\b(?:from|between)\s+(?:{NAMES})(?:\s+20\d\d)?\s+(?:to|and)\s+(?:{NAMES})\b", re.I)   # prices "from May to June"
TO_GDP = re.compile(r"\bGDP\b", re.I)


def other_form(text, labels, rule, known):
    """The words of the question that ask for another figure than the indicators `labels` hold, or "". `known` = words of country names, in small letters."""
    text = NOT_WANTED.sub(" ", text)
    if "inflation rate" in labels and (span := SPAN.search(text)):
        return span[0]
    for label in labels:
        for pattern in rule["other_forms"].get(label, []):
            if found := re.search(rf"(?<![\w-])(?:{pattern})(?![\w-])", text, re.I):
                return " ".join(found[0].split())
        for pattern in rule["word_beside"].get(label, []):   # a word that is not known there may name another figure: "shelter inflation"
            for found in re.finditer(pattern, text):
                word = found[1].lower()
                if word not in rule["plain_words"] and word not in known:
                    return " ".join(found[0].split()).strip(" .?!")
    return ""


def part_of_america(text, rule):
    """The state or city that a question about the United States names, or ""."""
    return next((place for place in rule["us_places"] if re.search(rf"(?<![\w-]){re.escape(place)}(?![\w-])", text)), "") if AMERICA.search(text) else ""


def dollars_of_debt(text):
    """Whether the public debt of the United States is asked as an amount, which the yearly share of GDP does not answer."""
    return bool(DEBT.search(text) and AMERICA.search(text) and not (SHARE.search(text) and TO_GDP.search(text)))


def one_month(text):
    """The month or quarter the question names, as it is written there, or ""."""
    found = MONTH.search(text) or QUARTER.search(text)
    return found[0] if found else ""
