"""document-seal: hashes, signatures, tokens, certificates and linked files. Keys and tokens are made here and never stored."""
import asyncio
import base64
import datetime as dt
import hashlib
import json

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

from app import run
from teras import katalog, meterai
from teras.klien import Client
from ukur.rakaman import Replay

EC, OTHER, ED = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1()), ed25519.Ed25519PrivateKey.generate()


def ask(params, client=None):
    return asyncio.run(run(katalog.live()["document-seal"], {"question": params} if isinstance(params, str) else params, client or Replay()))


def pem(key):
    return key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()


def part(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def token(key, kind="ES256", claims=None):
    text = part(json.dumps({"alg": kind}).encode()) + "." + part(json.dumps(claims or {"sub": "invoice 7"}).encode())
    if isinstance(key, ed25519.Ed25519PrivateKey):
        signature = key.sign(text.encode())
    else:
        r, s = decode_dss_signature(key.sign(text.encode(), ec.ECDSA(hashes.SHA256())))
        signature = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    return f"{text}.{part(signature)}"


# --- tokens -------------------------------------------------------------------------------------------------------------------------------

def test_a_signed_token_and_its_key():
    for key, kind in ((EC, "ES256"), (ED, "EdDSA")):
        body = ask(f"Is this signed document authentic? {token(key, kind)} Public key: {pem(key)}")
        assert body["authentic"] is True and body["verdict"] == "Authentic", kind


def test_a_token_that_must_not_pass():
    good = token(EC)
    head, claims, signature = good.split(".")
    changed = f"{head}.{part(json.dumps({'sub': 'invoice 8'}).encode())}.{signature}"
    unsigned = f"{part(json.dumps({'alg': 'none'}).encode())}.{claims}.{signature}"
    for text, key in ((good, OTHER), (changed, EC), (unsigned, EC), (token(EC, "HS256"), EC), (token(EC, "RS256"), EC), (token(EC, "EdDSA"), EC)):
        body = ask(f"Is this signed document authentic? {text} Public key: {pem(key)}")
        assert body["authentic"] is False, text


def test_the_reason_a_token_fails_is_the_right_one():
    """A signature that the key does verify is still refused when the token claims an algorithm that the key is not for, or none."""
    for kind, why in (("HS256", "does not go with the ECDSA secp256r1 key"), ("none", "nobody signed it")):
        text = part(json.dumps({"alg": kind}).encode()) + "." + part(b"{}")
        body = ask(f"Is this signed document authentic? {text}.{part(EC.sign(text.encode(), ec.ECDSA(hashes.SHA256())))} Public key: {pem(EC)}")
        assert body["authentic"] is False and why in body["answer"]


def test_a_token_without_a_key_is_not_judged():
    assert ask(f"Is this signed document authentic? {token(EC)}")["authentic"] is None


def test_a_token_whose_algorithm_is_not_text():
    odd = part(json.dumps({"alg": 5}).encode()) + "." + part(b"{}") + "." + part(b"x" * 64)
    assert ask(f"Is this signed document authentic? {odd} Public key: {pem(EC)}")["authentic"] is False


# --- hashes and signatures ----------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("kind", "verdict"), [("sha256", "Authentic"), ("sha384", "Authentic"), ("sha3_256", "Authentic"),
                                              ("sha1", "Likely authentic"), ("md5", "Likely authentic")])
def test_a_matching_hash_and_the_broken_kinds(kind, verdict):
    digest = hashlib.new(kind, b"Paid in full").hexdigest()
    body = ask(f'Is the document "Paid in full" authentic? Its {meterai.TITLES[kind]} is {digest}')
    assert body["verdict"] == verdict and ("broken" in body["answer"]) is (kind in meterai.WEAK)
    assert ask(f'Is the document "Paid in part" authentic? Its {meterai.TITLES[kind]} is {digest}')["authentic"] is False


def test_the_wrong_key_and_a_signature_without_a_key():
    text = "Is the document \"pay 100\" authentic? Signature: " + base64.b64encode(EC.sign(b"pay 100", ec.ECDSA(hashes.SHA256()))).decode()
    assert ask(f"{text} Public key: {pem(EC)}")["authentic"] is True
    assert ask(f"{text} Public key: {pem(OTHER)}")["authentic"] is False
    assert ask(text)["authentic"] is None


def test_one_failed_check_outweighs_a_good_one():
    digest = hashlib.sha256(b"pay 100").hexdigest()
    bad = base64.b64encode(EC.sign(b"pay 900", ec.ECDSA(hashes.SHA256()))).decode()
    body = ask(f'Is the document "pay 100" authentic? SHA-256 {digest}. Signature: {bad} Public key: {pem(EC)}')
    assert body["authentic"] is False and body["verdict"] == "Forged"


# --- certificates -------------------------------------------------------------------------------------------------------------------------

def certificate(name, key, issuer, signer, ca, days=(-10, 300)):
    now = dt.datetime.now(dt.UTC)
    named = [x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, n)]) for n in (name, issuer)]
    made = x509.CertificateBuilder(named[1], named[0], key.public_key(), x509.random_serial_number(), now + dt.timedelta(days=days[0]), now + dt.timedelta(days=days[1]))
    return made.add_extension(x509.BasicConstraints(ca, None), True).sign(signer, hashes.SHA256()).public_bytes(serialization.Encoding.PEM).decode()


def test_certificate_chains():
    root = certificate("Test Root", OTHER, "Test Root", OTHER, True)
    good = ask({"document": certificate("Notary", EC, "Test Root", OTHER, False) + root}, Client())
    assert good["verdict"] == "Likely authentic" and "not tied to a root" in good["answer"]
    for bad, why in ((certificate("Notary", EC, "Test Root", EC, False) + root, "signature on Notary is not that of"),
                     (certificate("Notary", EC, "Someone", OTHER, False) + root, "names Someone as its issuer"),
                     (certificate("Notary", EC, "Test Root", OTHER, False, (-20, -5)) + root, "does not include today"),
                     (certificate("Notary", EC, "Leaf", OTHER, False) + certificate("Leaf", OTHER, "Leaf", OTHER, False), "not allowed to issue")):
        body = ask({"document": bad}, Client())
        assert body["authentic"] is False and why in body["answer"]


def test_a_lone_self_signed_certificate_proves_nothing():
    assert ask({"document": certificate("Me", EC, "Me", EC, True)}, Client())["authentic"] is None


def test_a_damaged_block():
    assert ask({"document": "-----BEGIN CERTIFICATE-----\nMIIBNTCB2wIUA5D\n-----END CERTIFICATE-----"})["authentic"] is False


# --- linked files -------------------------------------------------------------------------------------------------------------------------

class Files(Client):
    """One public file; any other address answers 404."""

    def __init__(self, data):
        super().__init__()
        self.data, self.asked = data, []

    async def _guarded(self, url):
        self.asked.append(url)
        found = url == "https://files.example/deed.pdf"
        return {"url": url, "status": 200 if found else 404, "body": base64.b64encode(self.data if found else b"").decode(), "read_at": "2026-12-25T00:00:00Z"}


def test_a_linked_file_is_hashed():
    digest = hashlib.sha256(b"%PDF deed").hexdigest()
    question = f"Is https://files.example/deed.pdf authentic? The registry gives SHA-256 {digest}."
    client = Files(b"%PDF deed")
    body = ask(question, client)
    assert body["authentic"] is True and client.asked == ["https://files.example/deed.pdf"] and body["evidence"][0]["source"] == "linked document"
    assert ask(question, Files(b"%PDF deed, page 2 changed"))["authentic"] is False
    body = ask(f"Is https://files.example/none.pdf authentic? SHA-256 {digest}", Files(b""))
    assert body["verdict"] == "source_unavailable" and "authentic" not in body


@pytest.mark.parametrize(("text", "phrase"), [("The issuer says the checksum does not match its register", False), ("Is a deed with serial 12 real?", None)])
def test_a_reported_finding_is_not_called_computed(text, phrase):
    body = ask(text)
    assert body["authentic"] is phrase and body["confidence"] <= 0.5
