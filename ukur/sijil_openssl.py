"""What `openssl` says about a host's certificate: the second path of the tls-cert golden cases, and the reference of the gate. No code of the service is used."""
import re
import subprocess

import certifi


def openssl(host, tries=12):
    """`openssl s_client` verdict on the host, against the same Mozilla roots, then `openssl crl` on the list the certificate names.
    Some test hosts reset half their handshakes, so it is tried again."""
    for _ in range(tries):
        done = subprocess.run(["openssl", "s_client", "-showcerts", "-connect", f"{host}:443", "-servername", host, "-verify_hostname", host, "-CAfile",
                               certifi.where()], input="", capture_output=True, text=True, timeout=20)
        lines = [line.strip() for line in done.stdout.splitlines() if line.strip().startswith(("Verify return code", "subject=", "issuer=", "verify error"))]
        # A reset handshake still prints "Verify return code: 0" but no certificate: only a reply with a subject counts.
        if any(line.startswith("Verify return code") for line in lines) and any(line.startswith("subject=") for line in lines):
            return "\n".join(lines + [revocation(done.stdout)])
    raise RuntimeError(f"openssl gave no verdict for {host}")


def revocation(output):
    """"crl: revoked" / "crl: not revoked" / "crl: none", from openssl and curl alone."""
    pem = re.search(r"-----BEGIN CERTIFICATE-----.+?-----END CERTIFICATE-----", output, re.S)
    facts = subprocess.run(["openssl", "x509", "-noout", "-serial", "-ext", "crlDistributionPoints"], input=pem.group(), capture_output=True, text=True).stdout
    serial, uri = re.search(r"serial=([0-9A-F]+)", facts), re.search(r"URI:(https?://\S+)", facts)
    if not uri:
        return "crl: none"
    body = subprocess.run(["curl", "-sS", "-m", "20", "-A", "gantang/0.1", uri.group(1)], capture_output=True, check=True).stdout
    listed = subprocess.run(["openssl", "crl", "-inform", "DER", "-noout", "-text"], input=body, capture_output=True, check=True).stdout.decode()
    return f"crl: {'revoked' if f'Serial Number: {serial.group(1)}' in listed else 'not revoked'} ({uri.group(1)}, serial {serial.group(1)})"


def valid(host):
    """Chain, dates and name accepted, and not in the revocation list the certificate names."""
    said = openssl(host)
    return bool(re.search(r"Verify return code: 0\b", said)) and "crl: revoked" not in said
