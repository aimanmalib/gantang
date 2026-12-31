"""A period that the text writes a second time in minutes or hours: "30-day month = 43,200 min", "one week (10,080 minutes)". It is the period, not a downtime."""
import re
from decimal import Decimal

FIGURE = r"(?P<n>\d{1,3}(?:,\d{3})+|\d+)(?:\.0+)?\s*(?P<unit>hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b"
MINUTES = {"h": Decimal(60), "m": Decimal(1), "s": Decimal(1) / 60}
PERIOD = (r"(?:days?|weeks?|months?|quarter|year|cycle|window|period|(?:19|20)\d\d|jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
          r"|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
AGAIN = re.compile(rf"(?:(?P<sign>=|:|\b(?:of|is|or)\b|\bi\.e\.,?)\s*{FIGURE}|(?P<bracket>\()\s*(?:=\s*)?{FIGURE.replace('<n>', '<n2>').replace('<unit>', '<unit2>')}"
                   rf"(?:\s+(?:in\s+)?(?:total|all))?\s*\))", re.I)
BEFORE = re.compile(rf"\b{PERIOD}\W{{0,3}}$", re.I)


def without(text, minutes):
    """The text without the figures that only repeat its period of `minutes`. The figure has to be the whole period and to stand beside a word for it."""
    def kept(m):
        figure, unit = m["n"] or m["n2"], (m["unit"] or m["unit2"])[0].lower()
        same = Decimal(figure.replace(",", "")) * MINUTES[unit] == minutes
        return " " if same and BEFORE.search(text[max(0, m.start() - 16):m.start()]) else m[0]
    return AGAIN.sub(kept, text)
