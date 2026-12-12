"""密码哈希、用户名/密码校验。

密码使用标准库 hashlib.scrypt 加盐哈希，数据库中只保存哈希串，绝不保存明文。
哈希串格式：scrypt$n$r$p$<base64 salt>$<base64 digest>
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os

SCRYPT_N = 2 ** 14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32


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
