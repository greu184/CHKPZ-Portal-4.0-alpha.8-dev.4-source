"""AES-GCM primitive for future root-only vault service, never a web secret endpoint.

Runtime activation is denied until step-up MFA and the root-only key service are verified.
No fallback cipher, key file or generated plaintext.
"""
import os
import base64
from app.domain.canonical import canonical_bytes


def aad(project,secret,version,key_version):
    return canonical_bytes([project,secret,version,key_version])


def encrypt(key,project,secret,version,key_version,plaintext):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    if len(key)!=32:
        raise ValueError("invalid key length")
    nonce=os.urandom(12)
    cipher=AESGCM(key).encrypt(nonce,plaintext,aad(project,secret,version,key_version))
    return base64.b64encode(nonce).decode(),base64.b64encode(cipher).decode()


def decrypt(key,project,secret,version,key_version,nonce,cipher):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    if len(key)!=32:
        raise ValueError("invalid key length")
    return AESGCM(key).decrypt(base64.b64decode(nonce,validate=True),base64.b64decode(cipher,validate=True),
                               aad(project,secret,version,key_version))
