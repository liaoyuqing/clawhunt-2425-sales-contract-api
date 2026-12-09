"""Envelope encryption for the signer mobile number.

The ciphertext carries a key version prefix, for example ``v1:gAAAA...``. The key
ring is read from the environment at call time, so a new key can be introduced
for writes while old rows stay readable with their old key:

* ``CONTRACT_ENC_KEYS`` is a JSON object mapping version to Fernet key.
* ``CONTRACT_ENC_KEY`` is the current key (registered under the current version).
* ``CONTRACT_ENC_KEY_VERSION`` selects the version used for new ciphertext.

Real keys are supplied at runtime only; tests generate their own keys. The
plaintext never reaches sales_contracts.signer_mobile_enc and no API response
echoes the ciphertext.
"""

from __future__ import annotations

import json
import os

from cryptography.fernet import Fernet, InvalidToken

from app.errors import ApiError

DEFAULT_KEY_VERSION = "v1"
KEYRING_ENV = "CONTRACT_ENC_KEYS"
CURRENT_KEY_ENV = "CONTRACT_ENC_KEY"
VERSION_ENV = "CONTRACT_ENC_KEY_VERSION"


def _keyring() -> tuple[dict[str, str], str]:
    ring: dict[str, str] = {}
    raw = os.getenv(KEYRING_ENV)
    if raw:
        try:
            parsed = json.loads(raw)
        except ValueError as exc:
            raise ApiError(
                500, "encryption_key_invalid", "CONTRACT_ENC_KEYS is not valid JSON"
            ) from exc
        if not isinstance(parsed, dict):
            raise ApiError(
                500, "encryption_key_invalid", "CONTRACT_ENC_KEYS must be a JSON object"
            )
        for version, key in parsed.items():
            if isinstance(key, str) and key:
                ring[str(version)] = key
    version = os.getenv(VERSION_ENV, DEFAULT_KEY_VERSION)
    current = os.getenv(CURRENT_KEY_ENV)
    if current:
        ring.setdefault(version, current)
    if not ring:
        raise ApiError(500, "encryption_key_missing", "no contract encryption key is configured")
    if version not in ring:
        raise ApiError(
            500,
            "encryption_key_missing",
            "the current contract encryption key version is not in the key ring",
        )
    return ring, version


def encrypt_mobile(plain: str) -> str:
    ring, version = _keyring()
    token = Fernet(ring[version].encode("utf-8")).encrypt(plain.encode("utf-8")).decode("utf-8")
    return version + ":" + token


def decrypt_mobile(token: str | None) -> str | None:
    if not token:
        return None
    ring, _current = _keyring()
    version, separator, body = token.partition(":")
    candidates = [(version, body)] if separator and version in ring else [(key_version, token) for key_version in ring]
    for key_version, ciphertext in candidates:
        try:
            return Fernet(ring[key_version].encode("utf-8")).decrypt(ciphertext.encode("utf-8")).decode("utf-8")
        except InvalidToken:
            continue
    raise ApiError(500, "encrypted_value_invalid", "stored value cannot be decrypted")


def mask_mobile(plain: str | None) -> str | None:
    if not plain:
        return None
    length = len(plain)
    if length < 8:
        return "*" * length
    return plain[:3] + "*" * (length - 7) + plain[-4:]