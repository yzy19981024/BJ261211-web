"""普通用户与管理员账号的数据库操作。

账号表分开存放（users / admins）。登录使用 scrypt 哈希；另存一份 Fernet
加密密码，仅管理员后台解密展示/修改。管理员启用/禁用/删除时校验“至少保留
一个可用管理员”，避免把后台锁死。
"""
from __future__ import annotations

import psycopg

from app.database import connect
from app.security import (
    DEFAULT_PASSWORD,
    decrypt_password,
    encrypt_password,
    hash_password,
    validate_password,
    validate_username,
    verify_password,
)


def _find_by_username(db, table: str, username: str, with_approval: bool = False):
    # 表名只来自本模块内部常量，不接受外部输入。
    extra = ", approval_status" if with_approval else ""
    return db.execute(
        f"SELECT id, username, password_hash, is_active{extra} FROM {table} "
        "WHERE lower(username) = lower(?)",
        (username,),
    ).fetchone()


def authenticate_user(username: str, password: str) -> dict | None:
    username = (username or "").strip()
    if not username or not password or len(username) > 50 or len(password) > 256:
        return None
    with connect() as db:
        row = _find_by_username(db, "users", username, with_approval=True)
        if not row or not row["is_active"] or row["approval_status"] != "approved":
            return None
        if not verify_password(password, row["password_hash"]):
            return None
        return {"id": row["id"], "username": row["username"]}


def user_login_block_reason(username: str) -> str | None:
    """登录失败后的账号状态提示；不用于密码校验。"""
    username = (username or "").strip()
    if not username:
        return None
    with connect() as db:
        row = db.execute(
            "SELECT is_active, approval_status FROM users WHERE lower(username) = lower(?)",
            (username,),
        ).fetchone()
    if not row:
        return None
    if row["approval_status"] == "pending":
        return "pending"
    if row["approval_status"] == "rejected":
        return "rejected"
    if not row["is_active"]:
        return "inactive"
    return None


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
                "INSERT INTO users(username, password_hash, password_cipher, is_active, approval_status) "
                "VALUES(?, ?, ?, TRUE, 'pending') RETURNING id, username, approval_status",
                (username, hash_password(password), encrypt_password(password)),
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
                "INSERT INTO admins(username, password_hash, password_cipher, is_active) "
                "VALUES(?, ?, ?, TRUE) RETURNING id, username",
                (username, hash_password(password), encrypt_password(password)),
            ).fetchone()
            return row
    except psycopg.errors.UniqueViolation as exc:
        raise ValueError("该管理员用户名已存在") from exc


def _public_accounts(rows) -> list[dict]:
    """把数据库行转换为管理员可见账号，密码字段解密后返回。"""
    result = []
    for row in rows:
        item = dict(row)
        item["password"] = decrypt_password(item.pop("password_cipher", ""))
        result.append(item)
    return result


def list_accounts(
    user_page: int = 1,
    user_page_size: int = 5,
    user_q: str = "",
    user_status: str = "all",
) -> dict:
    """管理员账号列表：普通用户服务端筛选/分页，管理员列表保持完整。"""
    page_size = max(1, min(5, int(user_page_size or 5)))
    page = max(1, int(user_page or 1))
    keyword = (user_q or "").strip()
    status_filter = (user_status or "all").strip().lower()
    clauses = []
    params = []
    if keyword:
        clauses.append("username ILIKE ?")
        params.append(f"%{keyword}%")
    if status_filter == "active":
        clauses.append("is_active = TRUE AND approval_status = 'approved'")
    elif status_filter == "inactive":
        clauses.append("is_active = FALSE")
    elif status_filter == "pending":
        clauses.append("approval_status = 'pending'")
    elif status_filter == "rejected":
        clauses.append("approval_status = 'rejected'")
    where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    with connect() as db:
        total_row = db.execute(
            f"SELECT COUNT(*) AS total FROM users {where_sql}",
            tuple(params),
        ).fetchone()
        total = int(total_row["total"] if total_row else 0)
        pages = max(1, (total + page_size - 1) // page_size)
        page = min(page, pages)
        offset = (page - 1) * page_size
        users = db.execute(
            f"SELECT id, username, password_cipher, is_active, approval_status, "
            f"to_char(created_at, 'YYYY-MM-DD HH24:MI:SS') AS created_at "
            f"FROM users {where_sql} ORDER BY id LIMIT ? OFFSET ?",
            tuple(params + [page_size, offset]),
        ).fetchall()
        admins = db.execute(
            "SELECT id, username, password_cipher, is_active, "
            "to_char(created_at, 'YYYY-MM-DD HH24:MI:SS') AS created_at "
            "FROM admins ORDER BY id"
        ).fetchall()
    return {
        "users": _public_accounts(users),
        "admins": _public_accounts(admins),
        "user_total": total,
        "user_page": page,
        "user_pages": pages,
        "user_page_size": page_size,
    }


def _target(db, table: str, account_id: int, label: str):
    extra = ", approval_status" if table == "users" else ""
    row = db.execute(
        f"SELECT id, username, is_active{extra} FROM {table} WHERE id = ? FOR UPDATE",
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
        target = _target(db, "users", user_id, "用户")
        if active and target.get("approval_status") != "approved":
            raise ValueError("该用户尚未通过审核，请先通过审核")
        db.execute("UPDATE users SET is_active = ? WHERE id = ?", (bool(active), user_id))


def approve_user(user_id: int) -> None:
    with connect() as db:
        _target(db, "users", user_id, "用户")
        db.execute(
            "UPDATE users SET approval_status = 'approved', is_active = TRUE WHERE id = ?",
            (user_id,),
        )


def reject_user(user_id: int) -> None:
    with connect() as db:
        _target(db, "users", user_id, "用户")
        db.execute(
            "UPDATE users SET approval_status = 'rejected', is_active = FALSE WHERE id = ?",
            (user_id,),
        )


def _update_account(table: str, label: str, account_id: int, username: str | None, password: str | None) -> dict:
    """同时修改用户名和/或密码，并同步历史上传人名称。"""
    new_username = validate_username(username) if username is not None else None
    new_password = validate_password(password) if password is not None else None
    try:
        with connect() as db:
            target = _target(db, table, account_id, label)
            old_username = target["username"]
            if new_username is not None and new_username != old_username:
                db.execute(
                    f"UPDATE {table} SET username = ? WHERE id = ?",
                    (new_username, account_id),
                )
            if new_password is not None:
                db.execute(
                    f"UPDATE {table} SET password_hash = ?, password_cipher = ? WHERE id = ?",
                    (hash_password(new_password), encrypt_password(new_password), account_id),
                )
            if new_username is not None and new_username != old_username:
                # 上传归属使用用户名文本；改名时同步更新，避免用户失去自己历史批次的删除权。
                db.execute("UPDATE batches SET uploaded_by = ? WHERE uploaded_by = ?", (new_username, old_username))
                db.execute("UPDATE quotes SET uploaded_by = ? WHERE uploaded_by = ?", (new_username, old_username))
                db.execute("UPDATE query_logs SET queried_by = ? WHERE queried_by = ?", (new_username, old_username))
    except psycopg.errors.UniqueViolation as exc:
        raise ValueError("该用户名已存在") from exc
    return {"id": account_id, "username": new_username}


def update_user(user_id: int, username: str | None = None, password: str | None = None) -> dict:
    return _update_account("users", "用户", user_id, username, password)


def update_admin(admin_id: int, username: str | None = None, password: str | None = None) -> dict:
    return _update_account("admins", "管理员", admin_id, username, password)


def reset_user_password(user_id: int, password: str = DEFAULT_PASSWORD) -> None:
    password = validate_password(password)
    with connect() as db:
        _target(db, "users", user_id, "用户")
        db.execute(
            "UPDATE users SET password_hash = ?, password_cipher = ? WHERE id = ?",
            (hash_password(password), encrypt_password(password), user_id),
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


def reset_admin_password(admin_id: int, password: str = DEFAULT_PASSWORD) -> None:
    password = validate_password(password)
    with connect() as db:
        _target(db, "admins", admin_id, "管理员")
        db.execute(
            "UPDATE admins SET password_hash = ?, password_cipher = ? WHERE id = ?",
            (hash_password(password), encrypt_password(password), admin_id),
        )


def delete_admin(admin_id: int) -> None:
    with connect() as db:
        db.execute("LOCK TABLE admins IN SHARE ROW EXCLUSIVE MODE")
        target = _target(db, "admins", admin_id, "管理员")
        _admin_guard(db, target, deleting=True)
        db.execute("DELETE FROM admins WHERE id = ?", (admin_id,))
