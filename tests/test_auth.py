"""密码哈希与用户名/密码校验的单元测试（不依赖数据库）。"""
import unittest

from app.auth import safe_redirect_target
from app.security import (
    DEFAULT_PASSWORD,
    decrypt_password,
    encrypt_password,
    hash_password,
    validate_password,
    validate_username,
    verify_password,
)


class SecurityTest(unittest.TestCase):
    def test_password_is_hashed_not_plaintext(self):
        digest = hash_password("example-pass")
        self.assertNotIn("example-pass", digest)
        self.assertTrue(digest.startswith("scrypt$"))
        self.assertTrue(verify_password("example-pass", digest))
        self.assertFalse(verify_password("wrong-pass", digest))

    def test_same_password_uses_different_salt(self):
        first = hash_password("same-pass")
        second = hash_password("same-pass")
        self.assertNotEqual(first, second)
        self.assertTrue(verify_password("same-pass", first))
        self.assertTrue(verify_password("same-pass", second))

    def test_invalid_stored_hash_is_rejected(self):
        self.assertFalse(verify_password("x", "not-a-valid-hash"))
        self.assertFalse(verify_password("x", ""))

    def test_username_validation(self):
        self.assertEqual(validate_username("  张三 "), "张三")
        with self.assertRaises(ValueError):
            validate_username("a")
        with self.assertRaises(ValueError):
            validate_username("bad name")
        with self.assertRaises(ValueError):
            validate_username("bad/name")

    def test_safe_redirect_target(self):
        self.assertEqual(safe_redirect_target("/admin", "/"), "/admin")
        self.assertEqual(safe_redirect_target("https://evil.example", "/"), "/")
        self.assertEqual(safe_redirect_target("//evil.example", "/"), "/")
        self.assertEqual(safe_redirect_target("/\\evil.example", "/"), "/")
        self.assertEqual(safe_redirect_target("", "/"), "/")

    def test_password_validation(self):
        self.assertEqual(validate_password("123456"), "123456")
        with self.assertRaises(ValueError):
            validate_password("12345")
        with self.assertRaises(ValueError):
            validate_password("x" * 129)

    def test_admin_view_password_is_encrypted_and_reversible(self):
        token = encrypt_password(DEFAULT_PASSWORD)
        self.assertNotIn(DEFAULT_PASSWORD, token)
        self.assertEqual(decrypt_password(token), DEFAULT_PASSWORD)
        self.assertEqual(decrypt_password(""), "")
        self.assertEqual(decrypt_password("not-a-token"), "")


if __name__ == "__main__":
    unittest.main()
