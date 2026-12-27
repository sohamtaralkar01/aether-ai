import base64
import hashlib
from cryptography.fernet import Fernet, InvalidToken
from ..config import settings


def _get_fernet() -> Fernet:
    raw_key = settings.encryption_key.strip()
    if not raw_key:
        if settings.is_production:
            raise RuntimeError("AETHER_ENCRYPTION_KEY must be set in production to store provider API keys.")
        raw_key = settings.jwt_secret
    digest = hashlib.sha256(raw_key.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(plaintext: str) -> str:
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_secret(token: str) -> str:
    try:
        return _get_fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt stored secret — encryption key mismatch or corrupted data.") from exc


def mask_secret(plaintext: str, visible: int = 4) -> str:
    clean = plaintext.strip()
    if not clean:
        return ""
    if len(clean) <= visible:
        return "•" * len(clean)
    return f"••••••{clean[-visible:]}"
