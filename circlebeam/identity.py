"""Device identity: an ECDSA P-256 key and a self-signed certificate.

Generated on the device by the system `openssl` command; the private key never
leaves the device (mode 600 in a 700 directory). The identity is the SHA-256
fingerprint of the certificate (DER). Reinstalling creates a new identity, so
contacts must approve the unit again: identities are never copied between units.
"""
import hashlib
import os
import secrets
import ssl
import subprocess
from dataclasses import dataclass


@dataclass(frozen=True)
class Identity:
    directory: str
    cert_path: str
    key_path: str
    cert_pem: str
    fingerprint: str          # hex SHA-256 of the DER certificate

    @property
    def short_code(self):
        """What both households compare on screen when pairing."""
        return fingerprint_code(self.fingerprint)


def fingerprint_of(cert_pem):
    der = ssl.PEM_cert_to_DER_cert(cert_pem)
    return hashlib.sha256(der).hexdigest()


def fingerprint_code(fp):
    """12 hex characters in three groups, e.g. 3F2A-91C0-7D44."""
    s = fp[:12].upper()
    return "-".join(s[i:i + 4] for i in range(0, 12, 4))


def ensure_identity(directory, openssl="openssl"):
    """Load the identity in `directory`, creating it on first use."""
    os.makedirs(directory, mode=0o700, exist_ok=True)
    os.chmod(directory, 0o700)
    key = os.path.join(directory, "device.key")
    crt = os.path.join(directory, "device.crt")
    if not (os.path.exists(key) and os.path.exists(crt)):
        cn = "motibeam-%s" % secrets.token_hex(8)      # random, carries no household data
        old = os.umask(0o077)
        try:
            subprocess.run([openssl, "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", key],
                           check=True, capture_output=True)
            subprocess.run([openssl, "req", "-new", "-x509", "-key", key, "-subj", "/CN=%s" % cn,
                            "-days", "3650", "-sha256", "-out", crt], check=True, capture_output=True)
        finally:
            os.umask(old)
    os.chmod(key, 0o600)
    with open(crt) as f:
        pem = f.read()
    return Identity(directory, crt, key, pem, fingerprint_of(pem))
