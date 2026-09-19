"""Authenticated credential storage and redaction."""

import base64
import binascii
import hashlib
import json
import os
from collections.abc import Mapping
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from omnexa.core.config import settings

DEFAULT_ENCRYPTION_KEY = 'dev-only-integration-key-change-me-000000'


def parse_key_versions(value: str | None) -> dict[str, str]:
    if not value:
        return {}
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        parsed = None
    if isinstance(parsed, dict):
        versions = {str(version): str(key) for version, key in parsed.items()}
        if all(versions.values()):
            return versions
    versions = {}
    for item in value.split(','):
        if '=' not in item:
            raise ValueError('Integration key versions must be a JSON object or version=key pairs')
        version, key = item.split('=', 1)
        version = version.strip()
        key = key.strip()
        if not version or not key:
            raise ValueError('Integration key versions must be a JSON object or version=key pairs')
        versions[version] = key
    return versions


class CredentialCipher:
    def __init__(
        self,
        key: str | bytes | None = None,
        version: str | None = None,
        key_versions: Mapping[str, str | bytes] | None = None,
    ) -> None:
        self._key_versions: dict[str, bytes] = {}
        self._primary_version = version or settings.integration_encryption_key_version
        if not self._primary_version:
            raise ValueError('Integration encryption key version is required')
        raw_key = key
        if raw_key is None and key_versions and self._primary_version in key_versions:
            raw_key = key_versions[self._primary_version]
        if raw_key is None:
            raw_key = settings.integration_encryption_key
        self._load_key(self._primary_version, raw_key)
        if key_versions:
            for ver, k in key_versions.items():
                if ver == self._primary_version:
                    continue
                self._load_key(ver, k)
        if self._primary_version not in self._key_versions:
            raise ValueError(f'Primary key version {self._primary_version} not loaded')
        self._cipher = AESGCM(self._key_versions[self._primary_version])

    @staticmethod
    def _key_bytes(version: str, raw_key: str | bytes) -> bytes:
        if isinstance(raw_key, bytes):
            if len(raw_key) < 32:
                raise ValueError(
                    f'Integration encryption key version {version} must contain at least 32 bytes'
                )
            return raw_key if len(raw_key) == 32 else hashlib.sha256(raw_key).digest()

        if not raw_key:
            raise ValueError(
                f'Integration encryption key version {version} must contain at least 32 bytes'
            )
        encoded = raw_key.encode()
        try:
            padded = raw_key + '=' * (-len(raw_key) % 4)
            decoded = base64.b64decode(padded.encode(), altchars=b'-_', validate=True)
        except (ValueError, binascii.Error):
            decoded = b''
        if len(decoded) == 32:
            return decoded
        if len(encoded) == 32:
            return encoded
        if len(encoded) >= 32:
            return hashlib.sha256(encoded).digest()
        raise ValueError(
            f'Integration encryption key version {version} must contain at least 32 bytes'
        )

    def _load_key(self, version: str, raw_key: str | bytes) -> None:
        if not version:
            raise ValueError('Integration encryption key version is required')
        key_bytes = self._key_bytes(version, raw_key)
        if settings.app_env.lower() == 'production':
            default_bytes = self._key_bytes(version, DEFAULT_ENCRYPTION_KEY)
            if key_bytes == default_bytes:
                raise ValueError('Production environment requires a non-default encryption key')
        self._key_versions[version] = key_bytes

    @property
    def version(self) -> str:
        return self._primary_version

    @property
    def versions(self) -> tuple[str, ...]:
        return tuple(self._key_versions.keys())

    def encrypt(self, credentials: dict[str, Any]) -> dict[str, str]:
        nonce = os.urandom(12)
        plaintext = json.dumps(
            credentials,
            sort_keys=True,
            separators=(',', ':'),
        ).encode()
        ciphertext = self._cipher.encrypt(nonce, plaintext, None)
        return {
            'version': self._primary_version,
            'nonce': base64.urlsafe_b64encode(nonce).decode(),
            'ciphertext': base64.urlsafe_b64encode(ciphertext).decode(),
        }

    def decrypt(self, envelope: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(envelope, dict):
            raise ValueError('Invalid credential envelope')
        version = envelope.get('version')
        if not isinstance(version, str) or version not in self._key_versions:
            raise ValueError(f'Unsupported credential key version: {version}')
        try:
            cipher = AESGCM(self._key_versions[version])
            nonce = base64.urlsafe_b64decode(str(envelope['nonce']).encode())
            ciphertext = base64.urlsafe_b64decode(str(envelope['ciphertext']).encode())
            plaintext = cipher.decrypt(nonce, ciphertext, None)
            value = json.loads(plaintext.decode())
        except Exception as exc:
            raise ValueError('Unable to decrypt integration credentials') from exc
        if not isinstance(value, dict):
            raise ValueError('Invalid credential payload')
        return value

    def re_encrypt(self, envelope: dict[str, Any]) -> dict[str, str]:
        credentials = self.decrypt(envelope)
        return self.encrypt(credentials)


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
