"""管理员账号管理 API：用户与管理员列表、启停、重置密码、删除、修改账号。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from app.auth import require_admin
from app.security import DEFAULT_PASSWORD
from app.services import accounts

router = APIRouter(
    prefix="/api/admin",
    tags=["账号管理"],
    dependencies=[Depends(require_admin)],
)


class ActivePayload(BaseModel):
    is_active: bool


class PasswordPayload(BaseModel):
    password: str = DEFAULT_PASSWORD


class AccountPayload(BaseModel):
    username: str
    password: str = DEFAULT_PASSWORD


class AccountUpdatePayload(BaseModel):
    username: str | None = None
    password: str | None = None


def _handle(exc: Exception):
    if isinstance(exc, LookupError):
        raise HTTPException(404, str(exc))
    if isinstance(exc, ValueError):
        raise HTTPException(400, str(exc))
    raise HTTPException(500, f"账号操作失败：{exc}")


@router.get("/accounts")
def list_accounts(
    response: Response,
    user_page: int = 1,
    user_page_size: int = 5,
    user_q: str = "",
    user_status: str = "all",
):
    response.headers["Cache-Control"] = "no-store, max-age=0"
    return accounts.list_accounts(user_page, user_page_size, user_q, user_status)


@router.post("/users/{user_id}/active")
def set_user_active(user_id: int, payload: ActivePayload):
    try:
        accounts.set_user_active(user_id, payload.is_active)
    except Exception as exc:
        _handle(exc)
    return {"ok": True}


@router.post("/users/{user_id}/approve")
def approve_user(user_id: int):
    try:
        accounts.approve_user(user_id)
    except Exception as exc:
        _handle(exc)
    return {"ok": True}


@router.post("/users/{user_id}/reject")
def reject_user(user_id: int):
    try:
        accounts.reject_user(user_id)
    except Exception as exc:
        _handle(exc)
    return {"ok": True}


@router.post("/users/{user_id}/password")
def reset_user_password(user_id: int, payload: PasswordPayload):
    try:
        accounts.reset_user_password(user_id, payload.password)
    except Exception as exc:
        _handle(exc)
    return {"ok": True}


@router.patch("/users/{user_id}")
def update_user(user_id: int, payload: AccountUpdatePayload):
    try:
        return accounts.update_user(user_id, payload.username, payload.password)
    except Exception as exc:
        _handle(exc)


@router.delete("/users/{user_id}")
def delete_user(user_id: int):
    try:
        accounts.delete_user(user_id)
    except Exception as exc:
        _handle(exc)
    return {"ok": True}


@router.post("/admins")
def create_admin(payload: AccountPayload):
    try:
        return accounts.create_admin(payload.username, payload.password)
    except Exception as exc:
        _handle(exc)


@router.post("/admins/{admin_id}/active")
def set_admin_active(admin_id: int, payload: ActivePayload):
    try:
        accounts.set_admin_active(admin_id, payload.is_active)
    except Exception as exc:
        _handle(exc)
    return {"ok": True}


@router.post("/admins/{admin_id}/password")
def reset_admin_password(admin_id: int, payload: PasswordPayload):
    try:
        accounts.reset_admin_password(admin_id, payload.password)
    except Exception as exc:
        _handle(exc)
    return {"ok": True}


@router.patch("/admins/{admin_id}")
def update_admin(admin_id: int, payload: AccountUpdatePayload):
    try:
        return accounts.update_admin(admin_id, payload.username, payload.password)
    except Exception as exc:
        _handle(exc)


@router.delete("/admins/{admin_id}")
def delete_admin(admin_id: int):
    try:
        accounts.delete_admin(admin_id)
    except Exception as exc:
        _handle(exc)
    return {"ok": True}
