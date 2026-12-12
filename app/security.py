"""密码哈希、校验以及管理员查看密码所需的加密存储。

登录校验仍使用 scrypt 哈希；另外保存一份 Fernet 对称加密的密码，供管理员
后台查看/修改。加密密钥来自 CREDENTIAL_KEY（缺失时回退 SESSION_SECRET），
因此生产环境必须长期保存该密钥，否则旧密码无法解密。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os

from cryptography.fernet import Fernet, InvalidToken

from app.config import CREDENTIAL_KEY, SESSION_SECRET

SCRYPT_N = 2 ** 14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
DEFAULT_PASSWORD = "123456"


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def hash_password(password: str) -> str:
    """生成 scrypt 哈希；每次使用新的 16 字节随机盐。"""
    if not isinstance(password, str) or not password:
        raise ValueError("密码不能为空")
    salt = os.urandom(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt,
        n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=SCRYPT_DKLEN,
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    """校验密码；哈希损坏或格式未知时返回 False，不抛异常。"""
    if not isinstance(password, str) or not isinstance(stored, str):
        return False
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = _unb64(digest)
        actual = hashlib.scrypt(
            password.encode("utf-8"), salt=_unb64(salt),
            n=int(n), r=int(r), p=int(p), dklen=len(expected),
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError, MemoryError):
        return False


def _credential_fernet() -> Fernet:
    """由长期密钥派生 Fernet 密钥；密钥变化会导致旧密文不可解密。"""
    material = CREDENTIAL_KEY or SESSION_SECRET or "bj261211-local-credential-key"
    key = base64.urlsafe_b64encode(hashlib.sha256(material.encode("utf-8")).digest())
    return Fernet(key)


def encrypt_password(password: str) -> str:
    """加密一份密码供管理员查看；登录仍校验 scrypt 哈希。"""
    if not isinstance(password, str) or not password:
        raise ValueError("密码不能为空")
    return _credential_fernet().encrypt(password.encode("utf-8")).decode("ascii")


def decrypt_password(token: str) -> str:
    """解密管理员可见密码；空值、旧账号或密钥不匹配时返回空串。"""
    if not isinstance(token, str) or not token:
        return ""
    try:
        return _credential_fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, TypeError):
        return ""


def validate_username(raw: str) -> str:
    """规范化并校验用户名；允许中文、字母、数字和常见符号，禁止空白与路径分隔符。"""
    username = (raw or "").strip()
    if not 2 <= len(username) <= 50:
        raise ValueError("用户名长度需为 2-50 个字符")
    if any(ch.isspace() for ch in username):
        raise ValueError("用户名不能包含空白字符")
    if any(ord(ch) < 32 for ch in username):
        raise ValueError("用户名包含不可见控制字符")
    if "/" in username or "\\" in username:
        raise ValueError("用户名不能包含斜杠")
    return username


def validate_password(raw: str) -> str:
    """密码最少 6 位、最多 128 位；不限制字符种类，允许中文和符号。"""
    password = raw or ""
    if len(password) < 6:
        raise ValueError("密码至少 6 位")
    if len(password) > 128:
        raise ValueError("密码最长 128 位")
    return password
