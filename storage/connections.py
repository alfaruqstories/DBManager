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
_CRYPTO_REQUIRED_MESSAGE = (
    "cryptography is required to store credentials securely. "
    "Install dependencies from requirements.txt before saving secrets."
)


# ---------------------------------------------------------------------------
# Encryption helpers
# ---------------------------------------------------------------------------

def _get_fernet():
    """Return a Fernet instance, generating a key if needed."""
    try:
        from cryptography.fernet import Fernet
    except ImportError:
        raise RuntimeError(_CRYPTO_REQUIRED_MESSAGE)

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
    return fernet.encrypt(plaintext.encode()).decode()


def _decrypt(ciphertext: str) -> str:
    try:
        fernet = _get_fernet()
    except RuntimeError:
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
        """Return a copy with uri (and ssh password) decrypted."""
        record = dict(raw)
        if "uri_encrypted" in record:
            record["uri"] = _decrypt(record.pop("uri_encrypted"))
        # Decrypt SSH password if present
        if "ssh" in record and record["ssh"] and "password_encrypted" in record["ssh"]:
            ssh = dict(record["ssh"])
            ssh["password"] = _decrypt(ssh.pop("password_encrypted"))
            record["ssh"] = ssh
        return record

    def _encrypt_record(self, record: Dict) -> Dict:
        """Return a copy with uri (and ssh password) encrypted for storage."""
        raw = dict(record)
        uri = raw.pop("uri", "")
        raw["uri_encrypted"] = _encrypt(uri)
        # Encrypt SSH password if present
        if "ssh" in raw and raw["ssh"] and raw["ssh"].get("password"):
            ssh = dict(raw["ssh"])
            ssh["password_encrypted"] = _encrypt(ssh.pop("password", ""))
            raw["ssh"] = ssh
        return raw

    # ------------------------------------------------------------------
    # Public CRUD
    # ------------------------------------------------------------------

    def get_all(self) -> List[Dict]:
        """Return [{id, name, type, color, group}] — no URI or SSH secrets (safe for sidebar)."""
        raws = self._load_raw()
        result = []
        for r in raws:
            result.append({
                "id": r["id"],
                "name": r["name"],
                "type": r["type"],
                "color": r.get("color", ""),
                "group": r.get("group", ""),
            })
        return result

    def get(self, conn_id: str) -> Optional[Dict]:
        """Return full record including decrypted URI and SSH config, or None."""
        for raw in self._load_raw():
            if raw["id"] == conn_id:
                return self._decrypt_record(raw)
        return None

    def add(
        self,
        name: str,
        db_type: str,
        uri: str,
        color: str = "",
        group: str = "",
        ssh: Optional[Dict] = None,
    ) -> Dict:
        """Persist a new connection, return {id, name, type, color, group}."""
        conn_id = str(uuid.uuid4())
        record = {
            "id": conn_id,
            "name": name,
            "type": db_type.lower(),
            "uri": uri,
            "color": color or "",
            "group": group or "",
            "ssh": ssh or None,
        }
        raw = self._encrypt_record(record)
        raws = self._load_raw()
        raws.append(raw)
        self._save_raw(raws)
        return {"id": conn_id, "name": name, "type": db_type.lower(), "color": color or "", "group": group or ""}

    def delete(self, conn_id: str):
        """Remove a connection by id."""
        raws = self._load_raw()
        raws = [r for r in raws if r["id"] != conn_id]
        self._save_raw(raws)

    def update(
        self,
        conn_id: str,
        name: Optional[str] = None,
        uri: Optional[str] = None,
        color: Optional[str] = None,
        group: Optional[str] = None,
        ssh: Optional[Dict] = None,
    ) -> Optional[Dict]:
        """Update fields. Returns {id, name, type, color, group} or None if not found."""
        raws = self._load_raw()
        updated = None
        for i, raw in enumerate(raws):
            if raw["id"] == conn_id:
                record = self._decrypt_record(raw)
                if name is not None:
                    record["name"] = name
                if uri is not None:
                    record["uri"] = uri
                if color is not None:
                    record["color"] = color
                if group is not None:
                    record["group"] = group
                if ssh is not None:
                    record["ssh"] = ssh
                raws[i] = self._encrypt_record(record)
                updated = {
                    "id": record["id"],
                    "name": record["name"],
                    "type": record["type"],
                    "color": record.get("color", ""),
                    "group": record.get("group", ""),
                }
                break
        if updated:
            self._save_raw(raws)
        return updated

    # ------------------------------------------------------------------
    # Import / Export bundle
    # ------------------------------------------------------------------

    def export_bundle(self) -> str:
        """
        Export all connections as a portable JSON bundle.
        URIs are in plaintext so the bundle can be imported on another machine.
        Warn the user this file contains credentials.
        """
        raws = self._load_raw()
        connections = []
        for raw in raws:
            record = self._decrypt_record(raw)
            # Strip internal id so importing gives fresh ids
            export_record = {
                "name": record["name"],
                "type": record["type"],
                "uri": record.get("uri", ""),
                "color": record.get("color", ""),
                "group": record.get("group", ""),
            }
            if record.get("ssh"):
                ssh = dict(record["ssh"])
                export_record["ssh"] = ssh
            connections.append(export_record)
        bundle = {"version": 1, "connections": connections}
        return json.dumps(bundle, indent=2)

    def import_bundle(self, bundle_json: str) -> List[Dict]:
        """
        Import connections from a bundle JSON string.
        Returns list of {id, name, type} for newly added connections.
        """
        bundle = json.loads(bundle_json)
        connections = bundle.get("connections", [])
        added = []
        for c in connections:
            record = self.add(
                name=c.get("name", "Imported"),
                db_type=c.get("type", "postgresql"),
                uri=c.get("uri", ""),
                color=c.get("color", ""),
                group=c.get("group", ""),
                ssh=c.get("ssh"),
            )
            added.append(record)
        return added
