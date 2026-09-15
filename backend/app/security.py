"""密码哈希 + JWT + 密钥管理。"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path

from jose import jwt, JWTError

from .config import settings

WEAK_SECRETS = {"", "changeme", "secret", "password", "12345678", "secretkey"}


def _ensure_secret_key() -> str:
    """读取或生成 SECRET_KEY。首次启动生成随机 64 位并落盘。"""
    p = Path(settings.SECRET_KEY_FILE)
    env = os.getenv("SECRET_KEY")
    if env:
        if len(env) < 32 or env.lower() in WEAK_SECRETS:
            raise RuntimeError("SECRET_KEY 过弱：长度需 ≥32 且为随机串")
        return env
    if p.exists():
        key = p.read_text(encoding="utf-8").strip()
        if len(key) >= 32 and key.lower() not in WEAK_SECRETS:
            return key
    # 生成新密钥
    key = secrets.token_urlsafe(48)
    p.write_text(key, encoding="utf-8")
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass
    return key


SECRET_KEY = _ensure_secret_key()


# ---------- 密码（PBKDF2-HMAC-SHA256） ----------
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000)
    return f"pbkdf2_sha256$200000${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, rounds, salt_b64, hash_b64 = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(hash_b64)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, int(rounds))
        return hmac.compare_digest(dk, expected)
    except Exception:
        return False


# ---------- JWT ----------
def create_token(user_id: int, role: str) -> str:
    payload = {
        "sub": str(user_id),
        "role": role,
        "iat": int(time.time()),
        "exp": int(time.time()) + settings.JWT_EXPIRE_DAYS * 86400,
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=settings.JWT_ALG)


def decode_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[settings.JWT_ALG])
    except JWTError:
        return None
