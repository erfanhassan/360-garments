import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from cryptography.fernet import Fernet, InvalidToken
from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import get_settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def create_access_token(
    subject: str,
    factory_id: str,
    role: str,
    expires_delta: Optional[timedelta] = None,
) -> str:
    settings = get_settings()
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    payload: Dict[str, Any] = {
        "sub": subject,
        "factory_id": factory_id,
        "role": role,
        "exp": expire,
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_access_token(token: str) -> Optional[Dict[str, Any]]:
    settings = get_settings()
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        return None


def _get_fernet() -> Fernet:
    """Derive a valid 32-byte URL-safe base64 Fernet key from ENCRYPTION_KEY."""
    settings = get_settings()
    raw = settings.ENCRYPTION_KEY.encode("utf-8")
    try:
        # If the user supplied an already-valid Fernet key, use it directly
        return Fernet(raw)
    except Exception:
        digest = hashlib.sha256(raw).digest()
        derived_key = base64.urlsafe_b64encode(digest)
        return Fernet(derived_key)


def encrypt_secret(plaintext: str) -> str:
    if not plaintext:
        return ""
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    try:
        return _get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        raise ValueError("Failed to decrypt stored credential (invalid key or corrupted token)")


def generate_api_key(prefix: str = "gf360") -> str:
    return f"{prefix}_{secrets.token_urlsafe(32)}"


def generate_hmac_secret() -> str:
    return secrets.token_hex(32)


def hash_api_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def compute_hmac_signature(secret: str, body: bytes) -> str:
    mac = hmac.new(secret.encode("utf-8"), body, hashlib.sha256)
    return f"sha256={mac.hexdigest()}"


def verify_hmac_signature(secret: str, body: bytes, provided_signature: str) -> bool:
    if not provided_signature:
        return False
    expected = compute_hmac_signature(secret, body)
    # Accept either "sha256=<hex>" or raw "<hex>"
    expected_raw = expected.removeprefix("sha256=")
    provided_clean = provided_signature.strip()
    return hmac.compare_digest(expected, provided_clean) or hmac.compare_digest(
        expected_raw, provided_clean
    )
