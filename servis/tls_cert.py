"""TLS certificate check: a direct handshake with the host, verified against the Mozilla root store."""
import base64
import datetime as dt
import ipaddress
import re

from teras import namadomain, sijil
from teras.balasan import missing, refused, reply

VERSION = "1.0.0"
METHOD = ("A TLS handshake is made directly with the host on port 443, using Server Name Indication, after every address of the host is checked to be public. "
          "certificate_valid is true when the chain verifies against the Mozilla root store (certifi), the certificate is inside its dates, and it names the host. "
          "When verification fails, a second handshake without verification reads the certificate so that its dates and names can be shown.")
WHY_DISTINCT = "Makes its own handshake at the moment of the question and gives the exact verification error with the certificate's own dates and names."
EXAMPLE = "Is the TLS certificate of example.com currently valid and trusted?"
TARGET = re.compile(r"(?:https?://)?(\[[0-9a-f:.]+\]|\d{1,3}(?:\.\d{1,3}){3}|[^\s/?#:\"'<>]+)(?::(\d{1,5}))?", re.I)
WITHIN = re.compile(r"\b(?:expires?|expiring|run out)\b[^.?]*?\bwithin\s+(?:the\s+next\s+)?(\d{1,4})\s+days?\b", re.I)


def host_of(ask):
    """(host, port) or (None, None). The parameter wins; otherwise the first host name or address in the question."""
    given = ask.get("host")
    if given:
        match = TARGET.match(given.strip())
        return (match.group(1).strip("[]").rstrip("."), int(match.group(2) or 443)) if match else (None, None)
    text = ask.question
    for match in re.finditer(r"(?:https?://)?(?:\[[0-9a-f:.]+\]|\d{1,3}(?:\.\d{1,3}){3}|" + namadomain.DOMAIN.pattern + r")(?::\d{1,5})?", text, re.I):
        found = TARGET.match(match.group())
        return found.group(1).strip("[]").rstrip("."), int(found.group(2) or 443)
    return None, None


def clean(host):
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        return namadomain.ascii_name(host)


async def answer(ask, client):
    host, port = host_of(ask)
    if not host:
        return missing(["the host name"], EXAMPLE, METHOD)
    try:
        host = clean(host)
    except namadomain.NotAName:
        return missing(["a valid host name"], EXAMPLE, METHOD)
    if port != 443:
        return refused(f"port {port} is not checked; only the standard TLS port 443 is", METHOD)
    outcome = await client.tls(host, port)
    cert = sijil.read(base64.b64decode(outcome.get("der") or ""))
    now = client.now()
    valid = bool(outcome["verified"])
    left = (cert["not_after"] - now).days if cert else None
    issuer = cert.get("issuer", "") + (f" ({cert['issuer_org']})" if cert.get("issuer_org") and cert["issuer_org"] != cert.get("issuer") else "")
    if valid and not cert:
        head = f"Yes. The TLS certificate of {host} is valid and trusted ({outcome.get('protocol')}); its details could not be read."
    elif valid:
        head = f"Yes. The TLS certificate of {host} is valid and trusted: issued by {issuer} to {cert.get('subject') or host}, valid until {cert['not_after']:%Y-%m-%d}"
        head += f" ({left} day{'s' if left != 1 else ''} left)" if left is not None else ""
        head += f", {outcome.get('protocol')}."
    else:
        head = f"No. The TLS certificate of {host} is not valid: {outcome['message'].rstrip('.')}."
        if cert and cert["not_after"] < now:
            head += f" It expired on {cert['not_after']:%Y-%m-%d}, {-left} days ago."
        elif cert:
            head += f" It was issued by {issuer} to {cert.get('subject') or 'an unnamed subject'} and runs until {cert['not_after']:%Y-%m-%d}."
    soon = None
    asked = WITHIN.search(ask.question)
    if asked and cert:
        soon = cert["not_after"] <= now + dt.timedelta(days=int(asked.group(1)))
        head += f" It {'does' if soon else 'does not'} expire within {asked.group(1)} days."
    elif valid and left is not None and left < ask.options["warn_days"]:
        head += f" It expires in fewer than {ask.options['warn_days']} days."
    evidence = [{"source": f"direct TLS handshake with {host}:{port}", "url": f"https://{host}/", "retrieved_at": outcome["read_at"]}]
    extra = {} if soon is None else {"expires_within_asked": soon}
    return reply(head, method=METHOD, confidence="single", verdict="valid" if valid else "invalid", fields={"certificate_valid": valid}, host=host,
                 verify_code=outcome["code"], reason=outcome["message"], protocol=outcome.get("protocol"), subject=cert.get("subject"), issuer=cert.get("issuer"),
                 issuer_org=cert.get("issuer_org"), names=cert.get("names", []), not_before=cert.get("not_before"), not_after=cert.get("not_after"),
                 days_left=left, evidence=evidence, **extra,
                 limitations=["Revocation (OCSP, CRL) is not checked.", "One handshake from one place: a host behind several servers may show another certificate elsewhere.",
                              "Trust follows the Mozilla root store; a private or company root is reported as untrusted."])
