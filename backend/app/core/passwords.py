"""密码哈希：PBKDF2-SHA256。

存储格式 ``pbkdf2_sha256$<iterations>$<salt hex>$<digest hex>``。
迭代次数写在串里，将来调高不会让旧密码失效。
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

ALGORITHM = "pbkdf2_sha256"
ITERATIONS = 260_000
MIN_LENGTH = 8
MAX_LENGTH = 256


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return f"{ALGORITHM}${ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt_hex, digest_hex = stored.split("$")
        if algorithm != ALGORITHM:
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(iterations))
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (AttributeError, TypeError, ValueError):
        return False


#: 用户名不存在时也跑一次同代价的哈希，避免用响应时间枚举账号。
DUMMY_HASH = hash_password(secrets.token_hex(24))


def password_problem(password: str) -> str | None:
    """返回不满足要求的原因；合法时返回 None。"""
    if len(password) < MIN_LENGTH:
        return f"密码至少需要 {MIN_LENGTH} 位"
    if len(password) > MAX_LENGTH:
        return f"密码不能超过 {MAX_LENGTH} 位"
    if password.strip() != password:
        return "密码首尾不能是空白字符"
    return None
