"""Encryption-at-rest store for cloud credentials and other local secrets.

``CloudConnection.credentials`` historically persisted provider secrets
(AWS secret keys, Azure client secrets, GCP service-account JSON) as
plaintext JSON in SQLite.  This module wraps those payloads in Fernet
(AES-128-CBC + HMAC) before they hit the database.

Key management:
    * ``REAPER_DATA_ENCRYPTION_KEY`` — base64-urlsafe Fernet key (preferred;
      inject via your secret manager / orchestrator).
    * Fallback: an auto-generated key file at
      ``<data-dir>/.reaper-master.key`` (mode 0600).  This protects the
      database file if it is copied, backed up, or leaked without the key
      file — it does NOT protect against an attacker with host access.

Stored format is versioned (``enc:v1:<fernet-token>``) so the scheme can be
rotated later.  ``decrypt_credentials`` transparently passes through
legacy plaintext dicts, so existing rows keep working and are encrypted on
their next save.
"""

from __future__ import annotations

import base64
import functools
import hashlib
import json
import os
import stat
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from reaper.utils.error_handler import get_logger

logger = get_logger(__name__)

_PREFIX = "enc:v1:"
_DEFAULT_KEY_FILENAME = ".reaper-master.key"


def _data_dir() -> Path:
    return Path(os.getenv("REAPER_DATA_DIR", "data"))


def _key_file_path() -> Path:
    override = os.getenv("REAPER_MASTER_KEY_FILE")
    if override:
        return Path(override)
    return _data_dir() / _DEFAULT_KEY_FILENAME


def _load_or_create_master_key() -> bytes:
    """Return the 32-byte Fernet key, generating + persisting it if needed."""
    env_key = (os.getenv("REAPER_DATA_ENCRYPTION_KEY") or "").strip()
    if env_key:
        # Accept either a raw Fernet key or arbitrary secret material.
        try:
            Fernet(env_key.encode())
            return env_key.encode()
        except Exception:
            digest = hashlib.sha256(env_key.encode()).digest()
            return base64.urlsafe_b64encode(digest)

    key_path = _key_file_path()
    try:
        if key_path.is_file():
            key = key_path.read_bytes().strip()
            Fernet(key)  # validate
            return key
    except (OSError, ValueError):
        logger.warning("Master key file unreadable/invalid — regenerating")

    key_path.parent.mkdir(parents=True, exist_ok=True)
    key = Fernet.generate_key()
    # Write with owner-only permissions; os.open avoids the permissive umask
    # window of write_text().
    fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, key)
    finally:
        os.close(fd)
    try:
        key_path.chmod(stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass
    logger.info(f"Generated data encryption key at {key_path}")
    return key


@functools.lru_cache(maxsize=1)
def _fernet() -> Fernet:
    return Fernet(_load_or_create_master_key())


def reset_fernet_cache() -> None:
    """Drop the cached Fernet instance (tests / key rotation)."""
    _fernet.cache_clear()


def is_encrypted(value: Any) -> bool:
    return isinstance(value, str) and value.startswith(_PREFIX)


def encrypt_credentials(credentials: dict[str, Any]) -> str:
    """Serialize + encrypt a credentials dict for DB storage."""
    token = _fernet().encrypt(json.dumps(credentials).encode("utf-8"))
    return _PREFIX + token.decode("ascii")


def decrypt_credentials(value: Any) -> dict[str, Any]:
    """Decrypt a stored credentials value.

    Accepts the encrypted string form, a legacy plaintext dict (returned
    as-is for backward compatibility), or ``None``.
    """
    if value is None:
        return {}
    if isinstance(value, dict):
        return value  # legacy plaintext row — re-encrypted on next save
    if not isinstance(value, str):
        raise ValueError(f"Unsupported credentials payload type: {type(value).__name__}")
    if not value.startswith(_PREFIX):
        # Unknown string form — do not silently treat as plaintext JSON blob.
        raise ValueError("Credentials payload is not in a recognized format")
    try:
        raw = _fernet().decrypt(value[len(_PREFIX):].encode("ascii"))
        return json.loads(raw.decode("utf-8"))
    except (InvalidToken, ValueError) as exc:
        raise ValueError(
            "Unable to decrypt stored credentials — wrong/missing "
            "REAPER_DATA_ENCRYPTION_KEY or corrupted record"
        ) from exc


def write_private_file(path: str | Path, content: str) -> Path:
    """Write ``content`` to ``path`` with owner-only (0600) permissions.

    Used for on-disk credential material (GCP service-account JSON,
    kubeconfig).  ``os.open`` with an explicit mode avoids the window where
    a permissive umask would leave the secret world-readable.
    """
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, content.encode("utf-8"))
    finally:
        os.close(fd)
    try:
        p.chmod(stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass
    return p


def mask_secret(value: Any, visible: int = 4) -> str:
    """Return a display-safe masked form of a secret (e.g. ``••••wxyz``)."""
    s = str(value or "")
    if not s:
        return ""
    if len(s) <= visible:
        return "•" * len(s)
    return "•" * 8 + s[-visible:]


def mask_credentials(credentials: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of credentials with secret values masked.

    Non-secret identifiers (ids, regions, project ids, ARNs, paths) are kept
    so the UI can still display *which* connection is configured.
    """
    secret_keys = {
        "secret_access_key",
        "client_secret",
        "service_account_json",
        "service_account_key",
        "private_key",
        "password",
        "token",
        "access_token",
        "refresh_token",
        "kubeconfig",
        "session_token",
    }
    masked: dict[str, Any] = {}
    for k, v in (credentials or {}).items():
        if k.lower() in secret_keys and v:
            masked[k] = mask_secret(v)
        else:
            masked[k] = v
    return masked
