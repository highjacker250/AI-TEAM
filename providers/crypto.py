"""
Secure API key encryption and masking utilities for AI-TEAM Providers.
Uses the same Fernet key derivation scheme as app.py (/api/env) so
all secrets remain encrypted at rest inside database.sqlite.
"""
from __future__ import annotations

import base64
import json
import os
import sqlite3
from pathlib import Path
from typing import List

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

ROOT = Path(__file__).parent.parent
ENC_PREFIX = "enc:v1:"


def _get_db_path() -> Path:
    try:
        from . import manager as pm
        if getattr(pm, "DB", None) is not None and pm.DB != (ROOT / "database.sqlite"):
            return Path(pm.DB)
    except Exception:
        pass
    env_path = os.environ.get("DATABASE_PATH")
    if env_path:
        return Path(env_path)
    return ROOT / "database.sqlite"


def get_fernet() -> Fernet:
    """Get or lazily initialize the workspace Fernet encryption key."""
    db_path = _get_db_path()
    conn = sqlite3.connect(db_path, timeout=20.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT)")
        row = conn.execute("SELECT value FROM settings WHERE key='env_encryption_key'").fetchone()
        if row and row["value"]:
            raw_key = row["value"]
            if isinstance(raw_key, str):
                raw_key = raw_key.encode()
            return Fernet(raw_key)

        password = os.environ.get("AI_TEAM_SECRET")
        if password:
            salt = os.urandom(16)
            kdf = PBKDF2HMAC(
                algorithm=hashes.SHA256(),
                length=32,
                salt=salt,
                iterations=100000,
            )
            derived = base64.urlsafe_b64encode(kdf.derive(password.encode("utf-8")))
        else:
            # Generate cryptographically random per-DB Fernet key (no hardcoded secret fallback)
            derived = Fernet.generate_key()
        conn.execute(
            "INSERT OR REPLACE INTO settings(key, value) VALUES('env_encryption_key', ?)",
            (derived.decode(),),
        )
        conn.commit()
        return Fernet(derived)
    finally:
        conn.close()


def encrypt_secret(plaintext: str) -> str:
    """Encrypt a secret string with Fernet, preserving empty strings."""
    if not plaintext:
        return ""
    if plaintext.startswith(ENC_PREFIX):
        return plaintext
    token = get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")
    return f"{ENC_PREFIX}{token}"


def decrypt_secret(stored: str) -> str:
    """Decrypt a stored secret, gracefully returning legacy plaintext."""
    if not stored:
        return ""
    if not stored.startswith(ENC_PREFIX):
        return stored
    token = stored[len(ENC_PREFIX):]
    try:
        return get_fernet().decrypt(token.encode("utf-8")).decode("utf-8")
    except (InvalidToken, ValueError, TypeError):
        return ""


def mask_secret(secret: str) -> str:
    """Mask an API key safely for UI and API responses."""
    if not secret:
        return ""
    plain = decrypt_secret(secret) if secret.startswith(ENC_PREFIX) else secret
    if not plain:
        return ""
    if len(plain) <= 8:
        return "•" * len(plain)
    return plain[:4] + "•" * min(16, max(4, len(plain) - 8)) + plain[-4:]


def encrypt_backup_keys(keys: List[str]) -> str:
    """Encrypt a list of backup API keys as JSON string."""
    cleaned = [k.strip() for k in (keys or []) if k and k.strip()]
    encrypted = [encrypt_secret(k) for k in cleaned]
    return json.dumps(encrypted)


def decrypt_backup_keys(stored_json: str) -> List[str]:
    """Decrypt stored backup key list JSON."""
    if not stored_json:
        return []
    try:
        items = json.loads(stored_json)
        if not isinstance(items, list):
            return []
        result = []
        for item in items:
            if isinstance(item, str) and item.strip():
                dec = decrypt_secret(item.strip())
                if dec:
                    result.append(dec)
        return result
    except Exception:
        return []
