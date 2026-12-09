"""Envelope encryption for the signer mobile number.

The key is read from CONTRACT_ENC_KEY (urlsafe base64 Fernet key) at call time.
The plaintext never reaches the database column sales_contracts.signer_mobile_enc,
and no API response echoes the ciphertext.
"""

from __future__ import annotations

import os

from cryptography.fernet import Fernet, InvalidToken

from app.errors import ApiError


def _fernet() -> Fernet:
    key = os.getenv("CONTRACT_ENC_KEY")
    if not key:
        raise ApiError(500, "encryption_key_missing", "CONTRACT_ENC_KEY is not configured")
    return Fernet(key.encode("utf-8"))


def encrypt_mobile(plain: str) -> str:
    return _fernet().encrypt(plain.encode("utf-8")).decode("utf-8")


def decrypt_mobile(token: str | None) -> str | None:
    if not token:
        return None
    try:
        return _fernet().decrypt(token.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ApiError(500, "encrypted_value_invalid", "stored value cannot be decrypted") from exc


def mask_mobile(plain: str | None) -> str | None:
    if not plain:
        return None
    length = len(plain)
    if length < 8:
        return "*" * length
    return plain[:3] + "*" * (length - 7) + plain[-4:]
