"""Key ring versioning: rotation keeps old ciphertext readable."""

from __future__ import annotations

import json

import pytest
from cryptography.fernet import Fernet

from app.crypto import decrypt_mobile, encrypt_mobile
from app.errors import ApiError


def test_ciphertext_carries_key_version_prefix():
    token = encrypt_mobile("13800012345")
    assert token.startswith("v1:")
    assert token.count(":") == 1
    assert decrypt_mobile(token) == "13800012345"


def test_rotation_writes_with_current_key_and_reads_old_key(monkeypatch):
    old_key = Fernet.generate_key().decode("utf-8")
    new_key = Fernet.generate_key().decode("utf-8")
    monkeypatch.delenv("CONTRACT_ENC_KEY", raising=False)
    monkeypatch.setenv("CONTRACT_ENC_KEYS", json.dumps({"v1": old_key, "v2": new_key}))
    monkeypatch.setenv("CONTRACT_ENC_KEY_VERSION", "v2")

    new_token = encrypt_mobile("13900005678")
    assert new_token.startswith("v2:")
    assert decrypt_mobile(new_token) == "13900005678"

    old_token = "v1:" + Fernet(old_key.encode("utf-8")).encrypt(b"13800012345").decode("utf-8")
    assert decrypt_mobile(old_token) == "13800012345"


def test_legacy_unprefixed_ciphertext_is_still_readable(monkeypatch):
    key = Fernet.generate_key().decode("utf-8")
    monkeypatch.delenv("CONTRACT_ENC_KEY", raising=False)
    monkeypatch.setenv("CONTRACT_ENC_KEYS", json.dumps({"v1": key}))
    legacy = Fernet(key.encode("utf-8")).encrypt(b"13800012345").decode("utf-8")
    assert ":" not in legacy
    assert decrypt_mobile(legacy) == "13800012345"


def test_unknown_key_version_is_rejected():
    with pytest.raises(ApiError) as excinfo:
        decrypt_mobile("v9:not-a-token")
    assert excinfo.value.status_code == 500
    assert excinfo.value.code == "encrypted_value_invalid"


def test_missing_key_is_reported(monkeypatch):
    monkeypatch.delenv("CONTRACT_ENC_KEY", raising=False)
    monkeypatch.delenv("CONTRACT_ENC_KEYS", raising=False)
    with pytest.raises(ApiError) as excinfo:
        encrypt_mobile("13800012345")
    assert excinfo.value.status_code == 500
    assert excinfo.value.code == "encryption_key_missing"


def test_invalid_keyring_json_is_reported(monkeypatch):
    monkeypatch.setenv("CONTRACT_ENC_KEYS", "{not json")
    with pytest.raises(ApiError) as excinfo:
        encrypt_mobile("13800012345")
    assert excinfo.value.code == "encryption_key_invalid"