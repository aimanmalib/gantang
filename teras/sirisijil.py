"""A certificate's serial number set beside a list of revoked serials that the question gives."""
import re

SERIAL = r"(?:[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2})+|0x[0-9A-Fa-f]{4,40}|(?=[0-9A-Fa-f]*\d)[0-9A-Fa-f]{6,40}|\d{4,40})"
LIST = re.compile(rf"\b(?:lists?|listing|contains?|shows?|names?|holds?|with)?\s*(?:the\s+)?(?:revoked"
                  rf"|withdrawn)\s+(?:certificate\s+)?serials?(?:\s+numbers?)?\s*(?::|=|are|is)?\s*"
                  rf"[\[({{]?\s*(?P<list>{SERIAL}(?:\s*(?:,|;|and|,\s*and)\s*{SERIAL})*)\s*[\])}}]?", re.I)
OWN = re.compile(rf"\bserial(?:\s+(?:number|no\.?))?\s*(?::|=|#|is|of)?\s*(?P<own>{SERIAL})", re.I)


def plain(serial):
    return re.sub(r"^0x|:", "", serial.lower()).lstrip("0")


def told(text):
    """The text with the list replaced by what it says about the certificate at hand; the text as it is when there is no list, or no single serial beside it."""
    lists = list(LIST.finditer(text))
    if len(lists) != 1:
        return text
    m = lists[0]
    own = {plain(found["own"]): found["own"] for found in OWN.finditer(text[:m.start()] + " " * len(m[0]) + text[m.end():])}
    if len(own) != 1:
        return text
    key, serial = own.popitem()
    revoked = {plain(one) for one in re.findall(SERIAL, m["list"])}
    says = f"; the certificate with serial {serial} is revoked; " if key in revoked else f"; the serial {serial} is not among the revoked ones; "
    return f"{text[:m.start()].rstrip()}{says}{text[m.end():]}"
