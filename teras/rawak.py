"""Code that makes a secret value (a reset token, a session id) from a cryptographic generator: how many random bits it holds, and what still matters."""
import re

MAKERS = [   # (pattern with the number of bytes, bytes when none is given)
    (re.compile(r"\b(?:crypto\.)?randomBytes\s*\(\s*(\d{1,4})\s*\)"), None),
    (re.compile(r"\bsecrets\.token_(?:hex|urlsafe|bytes)\s*\(\s*(\d{1,4})?\s*\)"), 32),
    (re.compile(r"\bos\.urandom\s*\(\s*(\d{1,4})\s*\)"), None),
    (re.compile(r"\brandom_bytes\s*\(\s*(\d{1,4})\s*\)"), None),
    (re.compile(r"\bSecureRandom\.(?:hex|urlsafe_base64|bytes)\s*\(\s*(\d{1,4})?\s*\)"), 16),
]
SECRET = re.compile(r"\b(?:tokens?|session|reset|secrets?|api[ _-]?keys?|nonce|otp|invit\w+|password)\b", re.I)
ENOUGH = 128   # bits
CARE = re.compile(r"\b(?:single[- ]use|one[- ]time|used\s+once)\b", re.I)
LIMIT = re.compile(r"\b(\d{1,4}[- ]?(?:minutes?|mins?|hours?|h))\b[- ]*(?:expir\w+|lifetime|ttl)|\bexpir\w+\s+(?:in|after)\s+(\d{1,4}[- ]?(?:minutes?|mins?|hours?"
                   r"|h))\b", re.I)
DOUBT = re.compile(r"\b(?:log(?:s|ged|ging)?|console\.log|print|localStorage|http://|md5|sha1|slice|substr\w*|truncat\w+"
                   r"|plain\s?text|query\s+string|referer|GET\s+parameter)\b", re.I)


def span(text):
    count, unit = re.match(r"(\d+)[- ]?([a-zA-Z]+)", text).groups()
    unit = "hour" if unit[0].lower() == "h" else "minute"
    return f"{count} {unit}{'s' * (count != '1')}"


def read(text):
    """(good, sentence) for one such line of code, or None. A further fact that could spoil it (a log, a cut value) is not weighed: None."""
    found = [(int(m[1]) if m.re.groups and m[1] else usual) for form, usual in MAKERS for m in form.finditer(text)]
    if len(found) != 1 or not found[0] or not SECRET.search(text) or DOUBT.search(text):
        return None
    bits = found[0] * 8
    if bits < ENOUGH:
        return False, f"The generator is a cryptographic one, but {found[0]} bytes are only {bits} bits: use at least {ENOUGH // 8} bytes, better 32."
    limit = LIMIT.search(text)
    kept = [part for part in ("single use" if CARE.search(text) else "", f"the expiry after {span(next(p for p in limit.groups() if p))}" if limit else "") if part]
    return True, (f"No weakness in this line: the token comes from a cryptographic generator with {found[0]} bytes ({bits} bits), so it cannot be guessed"
                  + (f", and {' and '.join(kept)} {'limit' if len(kept) > 1 else 'limits'} the harm of a stolen one" if kept else "")
                  + ". Store only a hash of it on the server, compare in constant time and send it over HTTPS.")
