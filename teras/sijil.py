"""Read the few fields of an X.509 certificate that a reply names (dates, serial, names, CRL address), and the serials a revocation list holds.

DER is read directly so that no certificate library is needed; anything that does not parse gives empty fields, never an exception.
"""
import datetime as dt

COMMON_NAME = bytes.fromhex("550403")
ORGANISATION = bytes.fromhex("55040a")
ALT_NAMES = bytes.fromhex("551d11")
CRL_POINTS = bytes.fromhex("551d1f")


def element(data, at):
    """(tag, start of content, end of content) of the DER element at `at`."""
    tag, size, at = data[at], data[at + 1], at + 2
    if size & 0x80:
        count = size & 0x7F
        size, at = int.from_bytes(data[at:at + count], "big"), at + count
    return tag, at, at + size


def children(data, start, end):
    found = []
    while start < end:
        tag, inner, stop = element(data, start)
        found.append((tag, inner, stop))
        start = stop
    return found


def moment(tag, raw):
    text = raw.decode("ascii").rstrip("Z")
    form = "%y%m%d%H%M%S" if tag == 0x17 else "%Y%m%d%H%M%S"
    return dt.datetime.strptime(text, form).replace(tzinfo=dt.UTC)


def name_part(data, start, end, oid):
    for _, set_start, set_end in children(data, start, end):
        for _, seq_start, seq_end in children(data, set_start, set_end):
            parts = children(data, seq_start, seq_end)
            if len(parts) == 2 and data[parts[0][1]:parts[0][2]] == oid:
                return data[parts[1][1]:parts[1][2]].decode("utf-8", "replace")
    return ""


def alt_names(data, start, end):
    for _, ext_start, ext_end in children(data, start, end):
        parts = children(data, ext_start, ext_end)
        if parts and data[parts[0][1]:parts[0][2]] == ALT_NAMES:
            _, seq_start, seq_end = element(data, parts[-1][1])
            return [data[s:e].decode("ascii", "replace") for tag, s, e in children(data, seq_start, seq_end) if tag == 0x82]
    return []


def extension(data, start, end, oid):
    """(start, end) of the value of one extension, or None."""
    for _, ext_start, ext_end in children(data, start, end):
        parts = children(data, ext_start, ext_end)
        if parts and data[parts[0][1]:parts[0][2]] == oid:
            return parts[-1][1], parts[-1][2]
    return None


def primitives(data, start, end, tag):
    """Every primitive element with this tag, at any depth."""
    found = []
    for kind, inner, stop in children(data, start, end):
        if kind == tag:
            found.append(data[inner:stop])
        elif kind & 0x20:
            found += primitives(data, inner, stop, tag)
    return found


def crl_urls(data, start, end):
    place = extension(data, start, end, CRL_POINTS)
    if not place:
        return []
    return [u.decode("ascii", "replace") for u in primitives(data, place[0], place[1], 0x86) if u[:7].lower() == b"http://" or u[:8].lower() == b"https://"]


def revoked(der):
    """(serials, this update, next update) of a certificate revocation list; None when the bytes are not one. The signature is not checked."""
    try:
        _, list_start, _ = element(der, 0)
        _, tbs_start, tbs_end = element(der, list_start)
        parts = children(der, tbs_start, tbs_end)
        if parts[0][0] == 0x02:
            parts = parts[1:]
        times = [moment(tag, der[s:e]) for tag, s, e in parts[2:4] if tag in (0x17, 0x18)]
        rows = next(((s, e) for tag, s, e in parts[2 + len(times):] if tag == 0x30), None)
        serials = {int.from_bytes(der[children(der, s, e)[0][1]:children(der, s, e)[0][2]], "big") for _, s, e in children(der, *rows)} if rows else set()
        return serials, times[0], times[1] if len(times) > 1 else None
    except (IndexError, ValueError, TypeError):
        return None


def read(der):
    """{not_before, not_after, serial, crl, subject, issuer, issuer_org, names}; empty dict when the bytes are not a certificate."""
    try:
        _, cert_start, cert_end = element(der, 0)
        _, tbs_start, tbs_end = element(der, cert_start)
        parts = children(der, tbs_start, tbs_end)
        if parts[0][0] == 0xA0:
            parts = parts[1:]
        issuer, validity, subject = parts[2], parts[3], parts[4]
        (tag1, s1, e1), (tag2, s2, e2) = children(der, validity[1], validity[2])
        extensions = next(((s, e) for tag, s, e in parts if tag == 0xA3), None)
        place = element(der, extensions[0])[1:] if extensions else None
        return {"not_before": moment(tag1, der[s1:e1]), "not_after": moment(tag2, der[s2:e2]), "serial": int.from_bytes(der[parts[0][1]:parts[0][2]], "big"),
                "crl": crl_urls(der, *place) if place else [],
                "subject": name_part(der, subject[1], subject[2], COMMON_NAME), "issuer": name_part(der, issuer[1], issuer[2], COMMON_NAME),
                "issuer_org": name_part(der, issuer[1], issuer[2], ORGANISATION),
                "names": alt_names(der, *place) if place else []}
    except (IndexError, ValueError, UnicodeDecodeError):
        return {}
