"""会话身份读取与 API 权限依赖。

普通用户与管理员使用同一个签名 Cookie，但在 session 中占用完全独立的键：
- 用户：user_id / username
- 管理员：admin_id / admin_username
这样两种登录状态互不覆盖，管理员退出也不会影响普通用户会话。
"""
from __future__ import annotations

from fastapi import HTTPException, Request

from app.database import connect


def get_current_user(request: Request) -> dict | None:
    """返回当前有效普通用户；用户被禁用或删除后立即失效。"""
    user_id = request.session.get("user_id")
    if not isinstance(user_id, int):
        return None
    with connect() as db:
        row = db.execute(
            "SELECT id, username, is_active FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    if not row or not row["is_active"]:
        return None
    return row


def get_current_admin(request: Request) -> dict | None:
    """返回当前有效管理员；管理员被禁用或删除后立即失效。"""
    admin_id = request.session.get("admin_id")
    if not isinstance(admin_id, int):
        return None
    with connect() as db:
        row = db.execute(
            "SELECT id, username, is_active FROM admins WHERE id = ?",
            (admin_id,),
        ).fetchone()
    if not row or not row["is_active"]:
        return None
    return row


def require_user(request: Request) -> dict:
    """普通用户 API 依赖；未登录统一返回 401 JSON。"""
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="请先登录")
    return user


def require_admin(request: Request) -> dict:
    """管理员 API 依赖；普通用户无权访问管理员接口。"""
    admin = get_current_admin(request)
    if not admin:
        raise HTTPException(status_code=401, detail="请先以管理员身份登录")
    return admin


def require_user_or_admin(request: Request) -> dict:
    """同时接受普通用户或管理员，返回统一操作人信息。

    role=admin 时拥有全部批次管理权限；role=user 时只能操作自己上传的批次。
    """
    admin = get_current_admin(request)
    if admin:
        return {"id": admin["id"], "username": admin["username"], "role": "admin"}
    user = get_current_user(request)
    if user:
        return {"id": user["id"], "username": user["username"], "role": "user"}
    raise HTTPException(status_code=401, detail="请先登录")


def safe_redirect_target(target: str | None, fallback: str) -> str:
    """只允许站内相对路径，避免登录 next 参数造成开放重定向。"""
    if not target:
        return fallback
    if not target.startswith("/") or target.startswith("//"):
        return fallback
    # 反斜杠在部分浏览器会被当作斜杠，控制字符也不应出现在跳转目标中。
    if "\\" in target or any(ord(char) < 32 for char in target):
        return fallback
    return target
