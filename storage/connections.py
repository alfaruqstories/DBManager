#!/usr/bin/env python3
"""
Connection storage — persists connection metadata to ~/.dbmanager/connections.json.
URIs are encrypted with Fernet if the `cryptography` package is available,
otherwise stored as plaintext with a warning.
"""

import json
import os
import uuid
from typing import Dict, List, Optional

_CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".dbmanager")
_CONN_FILE = os.path.join(_CONFIG_DIR, "connections.json")
_KEY_FILE = os.path.join(_CONFIG_DIR, "secret.key")


# ---------------------------------------------------------------------------
# Encryption helpers
# ---------------------------------------------------------------------------

def _get_fernet():
    """Return a Fernet instance, generating a key if needed. Returns None if cryptography not installed."""
    try:
        from cryptography.fernet import Fernet
    except ImportError:
        return None

    os.makedirs(_CONFIG_DIR, exist_ok=True)
    if os.path.exists(_KEY_FILE):
        with open(_KEY_FILE, "rb") as f:
            key = f.read()
    else:
        key = Fernet.generate_key()
        with open(_KEY_FILE, "wb") as f:
            f.write(key)
        # Restrict permissions to owner-only on Unix
        try:
            os.chmod(_KEY_FILE, 0o600)
        except Exception:
            pass

    return Fernet(key)


def _encrypt(plaintext: str) -> str:
    fernet = _get_fernet()
    if fernet is None:
        return plaintext  # plaintext fallback
    return fernet.encrypt(plaintext.encode()).decode()


def _decrypt(ciphertext: str) -> str:
    fernet = _get_fernet()
    if fernet is None:
        return ciphertext  # plaintext fallback
    try:
        return fernet.decrypt(ciphertext.encode()).decode()
    except Exception:
        # Token may be plaintext from a no-crypto install — return as-is
        return ciphertext


# ---------------------------------------------------------------------------
# Storage class
# ---------------------------------------------------------------------------

class ConnectionStorage:
    """
    CRUD for saved connections.
    On disk each entry has the URI encrypted.
    In-memory, we keep the decrypted form so pool.get() can use it directly.
    """

    def __init__(self):
        os.makedirs(_CONFIG_DIR, exist_ok=True)
        self._ensure_file()

    # ------------------------------------------------------------------
    # File I/O
    # ------------------------------------------------------------------

    def _ensure_file(self):
        if not os.path.exists(_CONN_FILE):
            with open(_CONN_FILE, "w") as f:
                json.dump([], f)

    def _load_raw(self) -> List[Dict]:
        """Load raw records from disk (URIs still encrypted)."""
        try:
            with open(_CONN_FILE, "r") as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            return []

    def _save_raw(self, records: List[Dict]):
        with open(_CONN_FILE, "w") as f:
            json.dump(records, f, indent=2)
        try:
            os.chmod(_CONN_FILE, 0o600)
        except Exception:
            pass

    def _decrypt_record(self, raw: Dict) -> Dict:
        """Return a copy with uri decrypted."""
        record = dict(raw)
        if "uri_encrypted" in record:
            record["uri"] = _decrypt(record.pop("uri_encrypted"))
        return record

    def _encrypt_record(self, record: Dict) -> Dict:
        """Return a copy with uri encrypted for storage."""
        raw = dict(record)
        uri = raw.pop("uri", "")
        raw["uri_encrypted"] = _encrypt(uri)
        return raw

    # ------------------------------------------------------------------
    # Public CRUD
    # ------------------------------------------------------------------

    def get_all(self) -> List[Dict]:
        """Return [{id, name, type}] — no URI (safe for sidebar listing)."""
        raws = self._load_raw()
        result = []
        for r in raws:
            result.append({"id": r["id"], "name": r["name"], "type": r["type"]})
        return result

    def get(self, conn_id: str) -> Optional[Dict]:
        """Return full record including decrypted URI, or None."""
        for raw in self._load_raw():
            if raw["id"] == conn_id:
                return self._decrypt_record(raw)
        return None

    def add(self, name: str, db_type: str, uri: str) -> Dict:
        """Persist a new connection, return {id, name, type}."""
        conn_id = str(uuid.uuid4())
        record = {
            "id": conn_id,
            "name": name,
            "type": db_type.lower(),
            "uri": uri,
        }
        raw = self._encrypt_record(record)
        raws = self._load_raw()
        raws.append(raw)
        self._save_raw(raws)
        return {"id": conn_id, "name": name, "type": db_type.lower()}

    def delete(self, conn_id: str):
        """Remove a connection by id."""
        raws = self._load_raw()
        raws = [r for r in raws if r["id"] != conn_id]
        self._save_raw(raws)

    def update(self, conn_id: str, name: Optional[str] = None, uri: Optional[str] = None) -> Optional[Dict]:
        """Update name and/or URI. Returns {id, name, type} or None if not found."""
        raws = self._load_raw()
        updated = None
        for i, raw in enumerate(raws):
            if raw["id"] == conn_id:
                record = self._decrypt_record(raw)
                if name is not None:
                    record["name"] = name
                if uri is not None:
                    record["uri"] = uri
                raws[i] = self._encrypt_record(record)
                updated = {"id": record["id"], "name": record["name"], "type": record["type"]}
                break
        if updated:
            self._save_raw(raws)
        return updated
