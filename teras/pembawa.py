"""Figures about carriers that a question gives: the on-time share of the one it is about, and what a scenario adds to the late share."""
import re

ADDED = re.compile(r"\b(?:adds?|adding|raises?|increases?|lifts?|worsens?|plus)\b[^.;?!%]{0,60}?(\d{1,2}(?:\.\d+)?)\s*(?:%|per\s?cent(?:age)?)?[\s-]*(points?|pp\b)"
                    r"|\b(?:late|delay)\b[^.;?!%]{0,40}?"
                   r"\b(?:rises?|goes\s+up|increases?|up)\s+(?:by\s+)?(\d{1,2}(?:\.\d+)?)\s*(?:%|per\s?cent)", re.I)


def added(text):
    """What a scenario adds to the late share: points as a positive fraction, a rise in per cent of itself as a negative one; None when nothing is added."""
    if m := ADDED.search(text):
        return float(m[1]) / 100 if m[1] else -float(m[3]) / 100
    return None


SHARES = re.compile(r"(?<!\w)(\w{0,2}?[A-Z][\w.&'-]*(?:[ -][A-Z][\w.&'-]*){0,2})\s*(?:[:|;=,(-]|\bat\b|\bis\b)\s*(\d{1,3}(?:\.\d+)?)\s?%")   # a name starts where a word does


def of_carrier(text):
    """The on-time share of the carrier the question is about, from a list with the shares of several ("Maersk 71.2 %, MSC 58 %"); None without such a list."""
    rows = {m[1].strip(): float(m[2]) for m in SHARES.finditer(text)}
    if len(rows) < 2 or not re.search(r"\b(?:reliab|on[- ]time)", text, re.I):
        return None
    counted = {name: len(re.findall(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text)) for name in rows}
    named = [name for name, count in counted.items() if count > 1]
    return min(rows[named[0]], 100) / 100 if len(named) == 1 else None
