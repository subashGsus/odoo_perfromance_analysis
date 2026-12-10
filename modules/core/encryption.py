"""Fernet encryption for Odoo credentials (Stage 3+ stores TestUser secrets).

Key comes ONLY from the ENCRYPTION_KEY env var (settings.ENCRYPTION_KEY).
Ciphertext is stored with a "v1:" prefix so future key rotation can
version keys. Losing the key loses the stored credentials by design —
re-import them (documented in the deployment guide, Stage 8).
"""
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

PREFIX = "v1:"


class CredentialCipher:
    def __init__(self, key: str):
        if not key:
            raise ImproperlyConfigured(
                "ENCRYPTION_KEY is not set. Generate one: "
                'python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"'
            )
        try:
            self._fernet = Fernet(key.encode() if isinstance(key, str) else key)
        except Exception as exc:
            raise ImproperlyConfigured(f"Invalid ENCRYPTION_KEY: {exc}") from exc

    def encrypt(self, plaintext: str) -> str:
        return PREFIX + self._fernet.encrypt(plaintext.encode()).decode()

    def decrypt(self, ciphertext: str) -> str:
        token = ciphertext[len(PREFIX):] if ciphertext.startswith(PREFIX) else ciphertext
        try:
            return self._fernet.decrypt(token.encode()).decode()
        except InvalidToken as exc:
            raise ImproperlyConfigured(
                "Stored credential cannot be decrypted (wrong/rotated ENCRYPTION_KEY?)."
            ) from exc

    @staticmethod
    def fingerprint(plaintext: str) -> str:
        """Non-reversible short fingerprint for masked UI display (never the secret itself)."""
        return hashlib.sha256(plaintext.encode()).hexdigest()[:10]


_cipher = None


def get_cipher() -> CredentialCipher:
    global _cipher
    if _cipher is None:
        _cipher = CredentialCipher(settings.ENCRYPTION_KEY)
    return _cipher
