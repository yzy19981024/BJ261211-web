"""普通用户与管理员账号的数据库操作。

账号表分开存放（users / admins），密码只保存 scrypt 哈希。
管理员启用/禁用/删除时校验“至少保留一个可用管理员”，避免把后台锁死。
"""
from __future__ import annotations

import psycopg

from app.database import connect
from app.security import hash_password, validate_password, validate_username, verify_password


def _find_by_username(db, table: str, username: str):
    # 表名只来自本模块内部常量，不接受外部输入。
    return db.execute(
        f"SELECT id, username, password_hash, is_active FROM {table} "
        "WHERE lower(username) = lower(?)",
        (username,),
    ).fetchone()


def authenticate_user(username: str, password: str) -> dict | None:
    username = (username or "").strip()
    if not username or not password or len(username) > 50 or len(password) > 256:
        return None
    with connect() as db:
        row = _find_by_username(db, "users", username)
        if not row or not row["is_active"]:
            return None
        if not verify_password(password, row["password_hash"]):
            return None
        return {"id": row["id"], "username": row["username"]}


def authenticate_admin(username: str, password: str) -> dict | None:
    username = (username or "").strip()
    if not username or not password or len(username) > 50 or len(password) > 256:
        return None
    with connect() as db:
        row = _find_by_username(db, "admins", username)
        if not row or not row["is_active"]:
            return None
        if not verify_password(password, row["password_hash"]):
            return None
        return {"id": row["id"], "username": row["username"]}


def create_user(username: str, password: str) -> dict:
    username = validate_username(username)
    password = validate_password(password)
    try:
        with connect() as db:
            row = db.execute(
                "INSERT INTO users(username, password_hash, is_active) "
                "VALUES(?, ?, TRUE) RETURNING id, username",
                (username, hash_password(password)),
            ).fetchone()
            return row
    except psycopg.errors.UniqueViolation as exc:
        raise ValueError("该用户名已被注册") from exc


def create_admin(username: str, password: str) -> dict:
    username = validate_username(username)
    password = validate_password(password)
    try:
        with connect() as db:
            row = db.execute(
                "INSERT INTO admins(username, password_hash, is_active) "
                "VALUES(?, ?, TRUE) RETURNING id, username",
                (username, hash_password(password)),
            ).fetchone()
            return row
    except psycopg.errors.UniqueViolation as exc:
        raise ValueError("该管理员用户名已存在") from exc


def list_accounts() -> dict:
    with connect() as db:
        users = db.execute(
            "SELECT id, username, is_active, "
            "to_char(created_at, 'YYYY-MM-DD HH24:MI:SS') AS created_at "
            "FROM users ORDER BY id"
        ).fetchall()
        admins = db.execute(
            "SELECT id, username, is_active, "
            "to_char(created_at, 'YYYY-MM-DD HH24:MI:SS') AS created_at "
            "FROM admins ORDER BY id"
        ).fetchall()
    return {"users": users, "admins": admins}


def _target(db, table: str, account_id: int, label: str):
    row = db.execute(
        f"SELECT id, username, is_active FROM {table} WHERE id = ? FOR UPDATE",
        (account_id,),
    ).fetchone()
    if not row:
        raise LookupError(f"{label}不存在")
    return row


def _admin_guard(db, target: dict, *, deleting: bool) -> None:
    total = db.execute("SELECT COUNT(*) AS total FROM admins").fetchone()["total"]
    active = db.execute(
        "SELECT COUNT(*) AS total FROM admins WHERE is_active = TRUE"
    ).fetchone()["total"]
    if deleting and total <= 1:
        raise ValueError("不能删除最后一个管理员")
    if target["is_active"] and active <= 1:
        raise ValueError("不能禁用或删除最后一个可用管理员")


def set_user_active(user_id: int, active: bool) -> None:
    with connect() as db:
        _target(db, "users", user_id, "用户")
        db.execute("UPDATE users SET is_active = ? WHERE id = ?", (bool(active), user_id))


def reset_user_password(user_id: int, password: str) -> None:
    password = validate_password(password)
    with connect() as db:
        _target(db, "users", user_id, "用户")
        db.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (hash_password(password), user_id),
        )


def delete_user(user_id: int) -> None:
    with connect() as db:
        _target(db, "users", user_id, "用户")
        db.execute("DELETE FROM users WHERE id = ?", (user_id,))


def set_admin_active(admin_id: int, active: bool) -> None:
    with connect() as db:
        # 串行化管理员状态修改，避免并发下同时禁用最后两个可用管理员。
        db.execute("LOCK TABLE admins IN SHARE ROW EXCLUSIVE MODE")
        target = _target(db, "admins", admin_id, "管理员")
        if not active:
            _admin_guard(db, target, deleting=False)
        db.execute("UPDATE admins SET is_active = ? WHERE id = ?", (bool(active), admin_id))


def reset_admin_password(admin_id: int, password: str) -> None:
    password = validate_password(password)
    with connect() as db:
        _target(db, "admins", admin_id, "管理员")
        db.execute(
            "UPDATE admins SET password_hash = ? WHERE id = ?",
            (hash_password(password), admin_id),
        )


def delete_admin(admin_id: int) -> None:
    with connect() as db:
        db.execute("LOCK TABLE admins IN SHARE ROW EXCLUSIVE MODE")
        target = _target(db, "admins", admin_id, "管理员")
        _admin_guard(db, target, deleting=True)
        db.execute("DELETE FROM admins WHERE id = ?", (admin_id,))
