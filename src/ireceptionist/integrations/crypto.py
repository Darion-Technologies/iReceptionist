"""Authenticated encryption helpers for per-tenant integration secrets at rest."""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken


class CredentialEncryptionError(ValueError):
    """Raised when encrypting or decrypting a tenant credential fails."""


def _derive_fernet(secret_key: str) -> Fernet:
    clean = (secret_key or "").strip()
    if len(clean) < 16:
        raise CredentialEncryptionError(
            "CREDENTIAL_ENCRYPTION_KEY (or AUTH_SESSION_SECRET) must be at least 16 characters."
        )
    digest = hashlib.sha256(f"ireceptionist:tenant-cred:v1:{clean}".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(plaintext: str, secret_key: str) -> str:
    """Encrypt a plaintext credential with Fernet and tag with `enc:v1:`."""
    raw = (plaintext or "").strip()
    if not raw:
        return ""
    token = _derive_fernet(secret_key).encrypt(raw.encode("utf-8")).decode("ascii")
    return f"enc:v1:{token}"


def decrypt_secret(ciphertext: str, secret_key: str) -> str:
    """Decrypt a stored `enc:v1:` credential using `secret_key`."""
    raw = (ciphertext or "").strip()
    if not raw:
        return ""
    if not raw.startswith("enc:v1:"):
        raise CredentialEncryptionError("Unsupported encrypted credential format.")
    payload = raw[len("enc:v1:") :]
    try:
        return _derive_fernet(secret_key).decrypt(payload.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise CredentialEncryptionError("Unable to decrypt credential with current key.") from exc


def mask_secret(plaintext: str) -> str:
    """Return a non-sensitive masked preview of a secret string."""
    raw = (plaintext or "").strip()
    if not raw:
        return ""
    if len(raw) <= 10:
        return "****"
    return f"{raw[:4]}...{raw[-4:]}"
