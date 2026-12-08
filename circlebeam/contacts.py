"""Contacts: certificates this unit has approved, with revocation.

Approval is local and explicit: the household confirms the short code shown on
BOTH screens (approve() requires the code). A connection succeeds only when
each side has approved the other, because each side's TLS trust store holds
only its own approved, unrevoked contacts. Revocation is immediate and local.

Stored as JSON (mode 600). Labels are chosen locally and are never sent.
"""
import json
import os
import threading
import time

from .identity import fingerprint_code, fingerprint_of


class PairingError(Exception):
    pass


class ContactStore:
    def __init__(self, path):
        self.path = path
        self._lock = threading.Lock()
        self._data = {"contacts": {}}
        if os.path.exists(path):
            with open(path) as f:
                self._data = json.load(f)

    def _save(self):
        tmp = self.path + ".tmp"
        old = os.umask(0o077)
        try:
            with open(tmp, "w") as f:
                json.dump(self._data, f, indent=1)
            os.replace(tmp, self.path)
        finally:
            os.umask(old)

    def approve(self, cert_pem, label, confirm_code):
        """Approve a peer after the household confirmed its short code."""
        fp = fingerprint_of(cert_pem)
        if confirm_code.strip().upper() != fingerprint_code(fp):
            raise PairingError("confirmation code does not match")
        with self._lock:
            self._data["contacts"][fp] = {"label": label, "cert_pem": cert_pem,
                                          "state": "approved", "approved_at": int(time.time())}
            self._save()
        return fp

    def revoke(self, fp):
        with self._lock:
            c = self._data["contacts"].get(fp)
            if c:
                c["state"] = "revoked"
                c["revoked_at"] = int(time.time())
                self._save()

    def is_approved(self, fp):
        with self._lock:
            c = self._data["contacts"].get(fp)
            return bool(c and c.get("state") == "approved")

    def approved_pems(self):
        with self._lock:
            return [c["cert_pem"] for c in self._data["contacts"].values() if c.get("state") == "approved"]

    def cert_for(self, fp):
        with self._lock:
            c = self._data["contacts"].get(fp)
            return c["cert_pem"] if c and c.get("state") == "approved" else None

    def label(self, fp):
        with self._lock:
            c = self._data["contacts"].get(fp)
            return c.get("label") if c else None
