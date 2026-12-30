"""Document checks: hashes, signatures and certificate chains, from data written in a question. Pure functions; `cryptography` does the arithmetic."""
import base64
import binascii
import hashlib
import json
import re
import warnings
from dataclasses import dataclass
from functools import cache

import certifi
from cryptography import x509
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

PEM = re.compile(r"-----BEGIN ([A-Z ]+)-----\s*([A-Za-z0-9+/=\s]+?)\s*-----END \1-----")
JWS = re.compile(r"(?<![\w.-])(eyJ[\w-]+)\.([\w-]+)\.([\w-]+)(?![\w.-])")
HEX = re.compile(r"(?<![\w+/=-])(?:0x)?([0-9a-fA-F]{32,128})(?![\w+/=-])")
SIZES = {32: ["md5"], 40: ["sha1"], 56: ["sha224"], 64: ["sha256", "sha3_256"], 96: ["sha384"], 128: ["sha512"]}
TITLES = {"md5": "MD5", "sha1": "SHA-1", "sha224": "SHA-224", "sha256": "SHA-256", "sha3_256": "SHA3-256", "sha384": "SHA-384", "sha512": "SHA-512"}
WEAK = {"md5", "sha1"}
NAMES_HASH = re.compile(r"\bsha3?[- ]?\d{1,3}\b|\bmd5\b", re.I)
SIGNATURE = re.compile(r"\bsignature\b(?:\s*\((?:base64|hex)\))?\s*(?:is|=|:)?\s*[\"'`]?((?:0x)?[A-Za-z0-9+/_-]{60,}={0,2})", re.I)
# "It came with an RSA signature (PKCS#1 v1.5, SHA-256), base64: ...": words between the noun and the value; and the lines or groups that a long value is broken into.
LOOSE_SIGNATURE = re.compile(r"\bsignature\b[^\"“”]{0,80}?(?<![\w+/=.-])((?:0x)?[A-Za-z0-9+/_-]{80,}={0,2}|[A-Za-z0-9+/]{60,79}(?=\s+[A-Za-z0-9+/]{16}))(?![\w.])", re.I)
MORE_LINES = re.compile(r"\s+([A-Za-z0-9+/]{16,}={0,2}|[A-Za-z0-9+/]{1,15}={1,2})(?![\w+/=.:-])")
RAW_KEY = re.compile(r"\bpublic\s+key\b(?:\s*\((?:hex|ed25519)\))?\s*(?:is|=|:)?\s*[\"'`]?(?:0x)?([0-9a-fA-F]{64})(?![0-9a-fA-F])", re.I)
MARKED = re.compile(r"<{3,}\s?(.+?)\s?>{3,}|-{3,}\s?BEGIN (?:DOCUMENT|TEXT|MESSAGE)\s?-{3,}\s?(.+?)\s?-{3,}\s?END (?:DOCUMENT|TEXT|MESSAGE)\s?-{3,}", re.S)
SERIAL = re.compile(r"\bserial(?:\s+(?:number|no\.?))?\W{0,3}(?:0x)?[0-9a-fA-F]{16,40}\b", re.I)   # the number of a certificate is no hash
CONTENT = [re.compile(rf"\b(?:text|document|content|contents|message|string|file)\b[^\"“'`\n]{{0,40}}{mark}", re.I | re.S)
           for mark in (r'"([^"]+)"', r"“([^”]+)”", r"`([^`]+)`", r"'([^'\n]+)'(?!\w)")]
# One quoted passage of several words, after a colon or a word for a piece of writing: read as the text only when a hash or a signature comes with it.
PASSAGE = re.compile(r"(?::|\b(?:reads?|says?|saying|states?|stating|instruction|letter|notice|statement|order|invoice|note|e-?mail|receipt|contract|memo|clause|sentence|"
                     r"certificate|deed|offer|words?)\b[^\"“”`\n]{0,40}"
                     r"|(?:\b(?:md5|sha3?-?\d{1,3}(?:-\d{3})?|hash|digest|checksum)|[0-9a-f]{32})\s+(?:for|of|over))\s*"
                     r"(?<!\bstamped )(?<!\bmarked )(?<!\blabelled )(?<!\btitled )(?<!\bcalled )(?:\"([^\"]+)\"|“([^”]+)”)", re.I)
JWS_HASH = {"256": hashes.SHA256, "384": hashes.SHA384, "512": hashes.SHA512}


@dataclass(frozen=True)
class Check:
    what: str
    ok: bool | None   # None = it could not be decided
    detail: str


def content_of(text):
    """The document text written in quotes after a word such as "document" or "text", exactly as given; None when there is none."""
    if held := MARKED.search(text):
        return held[1] or held[2]
    found = [(m.start(), m.group(1)) for pattern in CONTENT if (m := pattern.search(text)) and not HEX.fullmatch(m.group(1).strip())]
    return min(found)[1] if found else None


def passage_of(text):
    """The one quoted passage of a question that gives a hash or a signature with it, though no word such as "document" stands before it; None when unsure."""
    bare = PEM.sub(" ", text)
    found = [match.group(1) or match.group(2) for match in PASSAGE.finditer(bare)]
    found = list(dict.fromkeys(part for part in found if len(part.split()) > 2 and not HEX.fullmatch(part.strip())))
    return found[0] if len(found) == 1 and (signature_bytes(bare) or claimed_hashes(bare.replace(found[0], " "))) else None


def claimed_hashes(text):
    """Hashes written in the text, outside keys, certificates, signatures and quoted content."""
    for pattern in (PEM, JWS, SIGNATURE, RAW_KEY, SERIAL):
        text = pattern.sub(" ", text)
    return list(dict.fromkeys(m.group(1).lower() for m in HEX.finditer(text) if len(m.group(1)) in SIZES))


def named_kind(text, digest):
    """The hash functions a digest of this length can come from; only the one the text names, when it names one."""
    kinds = SIZES[len(digest)]
    named = [kind for kind in kinds if re.search(TITLES[kind].replace("-", "[- ]?"), text, re.I)]
    return named or kinds


def mislabelled(data, digest, text):
    """The hash function that gives this digest although the text calls it by another name, or None."""
    return next((kind for kind in TITLES if hashlib.new(kind, data).hexdigest() == digest and not re.search(TITLES[kind].replace("-", "[- ]?"), text, re.I)), None)


def hash_check(data, digest, text):
    kinds = named_kind(text, digest)
    for kind in kinds if any(re.search(TITLES[kind].replace("-", "[- ]?"), text, re.I) for kind in kinds) or not NAMES_HASH.search(text) else []:
        if hashlib.new(kind, data).hexdigest() == digest:
            weak = " This hash function is broken: a forged document can be made to have the same hash." if kind in WEAK else ""
            return Check(f"{TITLES[kind]} hash", True, f"the {TITLES[kind]} hash is {digest}, the one claimed.{weak}")
    if other := mislabelled(data, digest, text):
        weak = " MD5 and SHA-1 are broken: a forged document can be made to have the same hash." if other in WEAK else ""
        said = " or ".join(TITLES[kind] for kind in TITLES if re.search(TITLES[kind].replace("-", "[- ]?") + r"\b", text, re.I) and kind != other)
        label = f"{TITLES[other]} hash" + (f", not {said}" if said else "")
        return Check(f"{TITLES[other]} hash", True, f"the text is unchanged and only the label is wrong: {digest} is its {label}.{weak}")
    real = hashlib.new(kinds[0], data).hexdigest()
    return Check(f"{TITLES[kinds[0]]} hash", False, f"the {TITLES[kinds[0]]} hash is {real}, not the claimed {digest}")


def pems(text):
    """({label: [der bytes]}), with the line breaks a query string may have lost put back by decoding the base64 directly."""
    found = {}
    for label, body in PEM.findall(text):
        try:
            der = base64.b64decode(re.sub(r"\s+", "", body), validate=True)
        except binascii.Error:
            label, der = "BROKEN", b""
        found.setdefault(label, []).append(der)
    return found


def public_key(found, text):
    """The public key given: a PUBLIC KEY block, a JWK, an Ed25519 key in hex, or the first certificate's key."""
    try:
        if "PUBLIC KEY" in found:
            return serialization.load_der_public_key(found["PUBLIC KEY"][0])
        if match := RAW_KEY.search(text):
            return ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(match.group(1)))
        for match in re.finditer(r"\{[^{}]*\"kty\"[^{}]*\}", text):
            return from_jwk(json.loads(match.group()))
        if "CERTIFICATE" in found:
            return x509.load_der_x509_certificate(found["CERTIFICATE"][0]).public_key()
    except (ValueError, KeyError, TypeError, UnsupportedAlgorithm):
        return None
    return None


def b64url(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def from_jwk(key):
    if key["kty"] == "RSA":
        return rsa.RSAPublicNumbers(int.from_bytes(b64url(key["e"]), "big"), int.from_bytes(b64url(key["n"]), "big")).public_key()
    if key["kty"] == "OKP" and key.get("crv") == "Ed25519":
        return ed25519.Ed25519PublicKey.from_public_bytes(b64url(key["x"]))
    curve = {"P-256": ec.SECP256R1, "P-384": ec.SECP384R1, "P-521": ec.SECP521R1}[key["crv"]]()
    return ec.EllipticCurvePublicNumbers(int.from_bytes(b64url(key["x"]), "big"), int.from_bytes(b64url(key["y"]), "big"), curve).public_key()


def signed_by(key, signature, data, how=hashes.SHA256, pss=None):
    """Whether the signature is the key's. For RSA both paddings are tried unless `pss` says which; None for a key type that is not read."""
    if isinstance(key, ed25519.Ed25519PublicKey):
        tries = [()]
    elif isinstance(key, ec.EllipticCurvePublicKey):
        tries = [(ec.ECDSA(how()),)]
    elif isinstance(key, rsa.RSAPublicKey):
        both = {False: padding.PKCS1v15(), True: padding.PSS(padding.MGF1(how()), padding.PSS.AUTO)}
        tries = [(both[choice], how()) for choice in ([False, True] if pss is None else [pss])]
    else:
        return None
    for extra in tries:
        try:
            key.verify(signature, data, *extra)
            return True
        except (InvalidSignature, ValueError):
            continue
    return False


def key_name(key):
    if isinstance(key, rsa.RSAPublicKey):
        return f"RSA-{key.key_size}"
    return f"ECDSA {key.curve.name}" if isinstance(key, ec.EllipticCurvePublicKey) else "Ed25519" if isinstance(key, ed25519.Ed25519PublicKey) else "unsupported"


def signature_bytes(text):
    text = PEM.sub(" ", text)
    match = SIGNATURE.search(text)
    if not match:
        match = next((held for held in LOOSE_SIGNATURE.finditer(text) if not re.fullmatch(r"(?:0x)?[0-9a-fA-F]{1,128}|eyJ.*", held.group(1))), None)
    if not match:
        return None
    raw, at = match.group(1).removeprefix("0x"), match.end(1)
    while not raw.endswith("=") and (more := MORE_LINES.match(text, at)):
        raw, at = raw + more.group(1), more.end()
    if re.fullmatch(r"[0-9a-fA-F]+", raw) and len(raw) % 2 == 0:
        return bytes.fromhex(raw)
    try:
        return b64url(raw.rstrip("=").replace("+", "-").replace("/", "_"))
    except binascii.Error:
        return None


def signature_check(text, data, key):
    signature = signature_bytes(text)
    if signature is None:
        return None
    if key is None:
        return Check("signature", None, "a signature is given, but no readable public key to check it with")
    if data is None:
        return Check("signature", None, "a signature and a key are given, but not the signed text in quotes")
    if isinstance(key, rsa.RSAPublicKey) and len(signature) != (key.key_size + 7) // 8:
        return Check("signature", None, f"the signature has {len(signature)} bytes and this key makes {(key.key_size + 7) // 8}, so it is cut short or belongs to another key")
    result = signed_by(key, signature, data)
    if result is False and not isinstance(key, ed25519.Ed25519PublicKey):   # SHA-256 is the usual hash of a signature, not the only one
        result = any(signed_by(key, signature, data, how) for how in (hashes.SHA384, hashes.SHA512))
        if not result and re.search(r"\b(?:sha-?1|md5)(?:\s?with\s?rsa|\b[^.?!\n]{0,40}\bsignature)|\bsignature\b[^.?!\n]{0,40}\b(?:sha-?1|md5)\b", text, re.I):
            return Check("signature", None, "the signature is said to use SHA-1 or MD5, which are broken and not checked here")
    return Check("signature", result, f"the {key_name(key)} signature {'verifies' if result else 'does not verify'} with the key given" if result is not None
                 else "the key type is not one this service checks")


def jws_check(text, key):
    match = JWS.search(text)
    if not match:
        return None
    head, body, tail = match.groups()
    try:
        kind = str(json.loads(b64url(head)).get("alg", ""))
        signature = b64url(tail)
    except (ValueError, AttributeError):
        return Check("signed token", False, "the token's header is not valid")
    if kind.lower() == "none":
        return Check("signed token", False, "the token says alg = none, so nobody signed it")
    if key is None:
        return Check("signed token", None, f"the token claims a {kind} signature, but no public key was given to check it with")
    how = JWS_HASH.get(kind[2:])
    fits = (isinstance(key, rsa.RSAPublicKey) and kind[:2] in ("RS", "PS") and how) or (isinstance(key, ec.EllipticCurvePublicKey) and kind[:2] == "ES" and how) or (
        isinstance(key, ed25519.Ed25519PublicKey) and kind in ("EdDSA", "Ed25519"))
    if not fits:
        return Check("signed token", False, f"the token claims {kind[:12]}, which does not go with the {key_name(key)} key given")
    if kind[:2] == "ES":
        half = len(signature) // 2
        signature = encode_dss_signature(int.from_bytes(signature[:half], "big"), int.from_bytes(signature[half:], "big"))
    result = signed_by(key, signature, f"{head}.{body}".encode(), how or hashes.SHA256, kind[:2] == "PS")
    return Check("signed token", result, f"the {kind} signature of the token {'verifies' if result else 'does not verify'} with the key given")


def short(name):
    common = name.get_attributes_for_oid(x509.NameOID.COMMON_NAME)
    return common[0].value if common else name.rfc4514_string() or "an unnamed certificate"


@cache
def public_roots():
    """The Mozilla roots shipped with certifi. One that the library cannot read is left out."""
    found = []
    with open(certifi.where(), encoding="ascii", errors="replace") as handle, warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for der in pems(handle.read()).get("CERTIFICATE", []):
            try:
                found.append(x509.load_der_x509_certificate(der))
            except ValueError:
                continue
    return found


def link(cert, issuer):
    """Why `issuer` did not issue `cert`, or None when it did."""
    try:
        cert.verify_directly_issued_by(issuer)
    except ValueError:
        return f"{short(cert.subject)} names {short(cert.issuer)} as its issuer, not {short(issuer.subject)}"
    except (InvalidSignature, TypeError, UnsupportedAlgorithm):
        return f"the signature on {short(cert.subject)} is not that of {short(issuer.subject)}"
    try:
        if not issuer.extensions.get_extension_for_class(x509.BasicConstraints).value.ca:
            return f"{short(issuer.subject)} is not allowed to issue certificates"
    except (x509.ExtensionNotFound, ValueError):
        return f"{short(issuer.subject)} is not marked as an issuer of certificates"
    return None


def chain_checks(ders, now, signed=None, given_root=False):
    """Each certificate signed by the next one, inside its dates, and whether the chain ends at a root in the Mozilla store. With the day of signing the dates
    are held against that day. `given_root`: the question itself names the last certificate as the trusted root."""
    try:
        chain = [x509.load_der_x509_certificate(der) for der in ders]
    except ValueError:
        return [Check("certificate", False, "a certificate block cannot be read")], []
    found = []
    for cert in chain:
        start, end = cert.not_valid_before_utc, cert.not_valid_after_utc
        inside = start.date() <= signed <= end.date() if signed else start <= now <= end
        found.append(Check("certificate dates", inside, f"{short(cert.subject)} is valid from {start:%Y-%m-%d} to {end:%Y-%m-%d}"
                           + ("" if inside else f", which does not include {f'the day of signing ({signed})' if signed else f'today ({now:%Y-%m-%d})'}")))
    for cert, issuer in zip(chain, chain[1:], strict=False):
        why = link(cert, issuer)
        found.append(Check("certificate chain", why is None, why or f"{short(cert.subject)} was issued by {short(issuer.subject)}"))
    last = chain[-1]
    anchor = next((root for root in public_roots() if root == last or (root.subject == last.issuer and link(last, root) is None)), None)
    if anchor:
        found.append(Check("trusted root", True, f"the chain ends at {short(anchor.subject)}, a root in the Mozilla store"))
    elif given_root and last.subject == last.issuer:
        found.append(Check("given root", None, f"the chain ends at {short(last.subject)}, the root that the question gives as trusted"))
    else:
        own = last.subject == last.issuer
        found.append(Check("trusted root", None, f"the chain ends at {short(last.subject)}, which is {'self-signed and ' if own else ''}"
                           "not tied to a root in the Mozilla store"))
    return found, chain
