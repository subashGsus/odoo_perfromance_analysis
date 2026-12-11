"""Credential encryption helpers shared by connections + test users."""
from modules.core.encryption import CredentialCipher, get_cipher


def encrypt_credential(plaintext):
    """Return (ciphertext, fingerprint); empty plaintext -> ('','')."""
    if plaintext is None or plaintext == "":
        return "", ""
    return get_cipher().encrypt(plaintext), CredentialCipher.fingerprint(plaintext)


def decrypt_credential(ciphertext):
    if not ciphertext:
        return ""
    return get_cipher().decrypt(ciphertext)
