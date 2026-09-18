"""Authenticated credential storage and redaction."""

import base64
import hashlib
import json
import os
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from omnexa.core.config import settings


class CredentialCipher:
    def __init__(self, key: str | bytes | None = None, version: str | None = None) -> None:
        raw_key = key if key is not None else settings.integration_encryption_key
        if isinstance(raw_key, str):
            try:
                decoded = base64.urlsafe_b64decode(raw_key.encode())
            except Exception:
                decoded = b''
            if len(decoded) == 32:
                key_bytes = decoded
            elif len(raw_key.encode()) == 32:
                key_bytes = raw_key.encode()
            elif len(raw_key) >= 32:
                key_bytes = hashlib.sha256(raw_key.encode()).digest()
            else:
                raise ValueError('Integration encryption key must contain at least 32 bytes')
        else:
            if len(raw_key) < 32:
                raise ValueError('Integration encryption key must contain at least 32 bytes')
            key_bytes = raw_key[:32]
        self._cipher = AESGCM(key_bytes)
        self.version = version or settings.integration_encryption_key_version

    def encrypt(self, credentials: dict[str, Any]) -> dict[str, str]:
        nonce = os.urandom(12)
        plaintext = json.dumps(
            credentials,
            sort_keys=True,
            separators=(',', ':'),
        ).encode()
        ciphertext = self._cipher.encrypt(nonce, plaintext, None)
        return {
            'version': self.version,
            'nonce': base64.urlsafe_b64encode(nonce).decode(),
            'ciphertext': base64.urlsafe_b64encode(ciphertext).decode(),
        }

    def decrypt(self, envelope: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(envelope, dict):
            raise ValueError('Invalid credential envelope')
        if envelope.get('version') != self.version:
            raise ValueError('Unsupported credential key version')
        try:
            nonce = base64.urlsafe_b64decode(str(envelope['nonce']).encode())
            ciphertext = base64.urlsafe_b64decode(str(envelope['ciphertext']).encode())
            plaintext = self._cipher.decrypt(nonce, ciphertext, None)
            value = json.loads(plaintext.decode())
        except Exception as exc:
            raise ValueError('Unable to decrypt integration credentials') from exc
        if not isinstance(value, dict):
            raise ValueError('Invalid credential payload')
        return value


class SecretValue:
    def __init__(self, value: str) -> None:
        self._value = value

    def reveal(self) -> str:
        return self._value

    def __repr__(self) -> str:
        return 'SecretValue(redacted)'

    def __str__(self) -> str:
        return '[REDACTED]'


_SECRET_KEY_PARTS = (
    'secret',
    'token',
    'password',
    'authorization',
    'client_secret',
    'access_token',
    'refresh_token',
    'signing_secret',
)


def redact(value: Any) -> Any:
    if isinstance(value, SecretValue):
        return '[REDACTED]'
    if isinstance(value, dict):
        return {
            key: '[REDACTED]'
            if any(part in str(key).lower() for part in _SECRET_KEY_PARTS)
            else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, tuple):
        return [redact(item) for item in value]
    return value


def stable_hash(value: Any) -> str:
    payload = json.dumps(
        redact(value),
        sort_keys=True,
        separators=(',', ':'),
        default=str,
    ).encode()
    return hashlib.sha256(payload).hexdigest()
