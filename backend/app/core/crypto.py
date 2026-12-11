"""Optional encryption at rest for evidence (#138).

Set ``ORACULIS_EVIDENCE_ENCRYPTION_KEY`` to a Fernet key to encrypt attached
evidence (generate with ``Fernet.generate_key()``). Empty = disabled. Files are
always hashed in plaintext for integrity verification.
"""

from __future__ import annotations

import logging

from app.core.config import settings

logger = logging.getLogger(__name__)

try:
    from cryptography.fernet import Fernet, InvalidToken  # type: ignore
except Exception:  # noqa: BLE001 - optional dependency
    Fernet = None  # type: ignore
    InvalidToken = Exception  # type: ignore

_fernet = None
_initialised = False


def _cipher():
    global _fernet, _initialised
    if _initialised:
        return _fernet
    _initialised = True
    key = (settings.evidence_encryption_key or "").strip()
    if not key:
        return None
    if Fernet is None:
        logger.warning("Evidence encryption requested but cryptography is unavailable")
        return None
    try:
        _fernet = Fernet(key.encode())
    except Exception:  # noqa: BLE001
        logger.warning("Invalid ORACULIS_EVIDENCE_ENCRYPTION_KEY — encryption disabled")
        _fernet = None
    return _fernet


def encryption_enabled() -> bool:
    return _cipher() is not None


def encrypt_bytes(data: bytes) -> bytes:
    cipher = _cipher()
    return cipher.encrypt(data) if cipher else data


def decrypt_bytes(data: bytes) -> bytes:
    cipher = _cipher()
    if cipher is None:
        return data
    try:
        return cipher.decrypt(data)
    except InvalidToken:
        return data  # legacy unencrypted file
