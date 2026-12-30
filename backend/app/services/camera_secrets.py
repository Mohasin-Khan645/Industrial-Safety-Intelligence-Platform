"""Authenticated encryption for camera credentials stored by the application."""

import base64
import secrets
from uuid import UUID

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import SecretStr


class CredentialEncryptionError(RuntimeError):
    """Credential encryption is unavailable or ciphertext could not be authenticated."""


class CameraSecrets:
    def __init__(self, encoded_key: SecretStr | None):
        if encoded_key is None:
            self._cipher: AESGCM | None = None
            return
        try:
            key = base64.urlsafe_b64decode(encoded_key.get_secret_value().encode())
            if len(key) != 32:
                raise ValueError
        except (ValueError, base64.binascii.Error):
            raise CredentialEncryptionError("Camera credential encryption key is invalid") from None
        self._cipher = AESGCM(key)

    def encrypt(self, camera_id: UUID, secret: SecretStr) -> str:
        if self._cipher is None:
            raise CredentialEncryptionError("Camera credential encryption is not configured")
        nonce = secrets.token_bytes(12)
        ciphertext = self._cipher.encrypt(
            nonce, secret.get_secret_value().encode(), camera_id.bytes
        )
        return base64.urlsafe_b64encode(nonce + ciphertext).decode()

    def decrypt(self, camera_id: UUID, encrypted: str) -> SecretStr:
        if self._cipher is None:
            raise CredentialEncryptionError("Camera credential encryption is not configured")
        try:
            packed = base64.urlsafe_b64decode(encrypted.encode())
            plaintext = self._cipher.decrypt(packed[:12], packed[12:], camera_id.bytes).decode()
        except (ValueError, UnicodeDecodeError, InvalidTag, base64.binascii.Error):
            raise CredentialEncryptionError(
                "Camera credentials could not be authenticated"
            ) from None
        return SecretStr(plaintext)
