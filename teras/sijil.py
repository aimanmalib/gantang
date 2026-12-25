"""Read the few fields of an X.509 certificate that a reply names: validity dates, subject and issuer common names, DNS names.

DER is read directly so that no certificate library is needed; anything that does not parse gives empty fields, never an exception.
"""
import datetime as dt

COMMON_NAME = bytes.fromhex("550403")
ORGANISATION = bytes.fromhex("55040a")
ALT_NAMES = bytes.fromhex("551d11")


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


def read(der):
    """{not_before, not_after, subject, issuer, issuer_org, names}; empty dict when the bytes are not a certificate."""
    try:
        _, cert_start, cert_end = element(der, 0)
        _, tbs_start, tbs_end = element(der, cert_start)
        parts = children(der, tbs_start, tbs_end)
        if parts[0][0] == 0xA0:
            parts = parts[1:]
        issuer, validity, subject = parts[2], parts[3], parts[4]
        (tag1, s1, e1), (tag2, s2, e2) = children(der, validity[1], validity[2])
        extensions = next(((s, e) for tag, s, e in parts if tag == 0xA3), None)
        return {"not_before": moment(tag1, der[s1:e1]), "not_after": moment(tag2, der[s2:e2]),
                "subject": name_part(der, subject[1], subject[2], COMMON_NAME), "issuer": name_part(der, issuer[1], issuer[2], COMMON_NAME),
                "issuer_org": name_part(der, issuer[1], issuer[2], ORGANISATION),
                "names": alt_names(der, *element(der, extensions[0])[1:]) if extensions else []}
    except (IndexError, ValueError, UnicodeDecodeError):
        return {}
