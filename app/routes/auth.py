"""开放注册、普通用户登录/退出、独立管理员登录/退出页面。"""
from __future__ import annotations

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.auth import get_current_admin, get_current_user, safe_redirect_target
from app.services import accounts
from app.templating import templates

router = APIRouter(tags=["认证"])


def _login_page(request: Request, *, error: str = "", username: str = "", next_url: str = "", notice: str = "", status_code: int = 200):
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"error": error, "username": username, "next": next_url, "notice": notice},
        status_code=status_code,
    )


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = "", registered: int = 0):
    if get_current_user(request):
        return RedirectResponse("/", status_code=303)
    notice = "注册申请已提交，请等待管理员审核通过后再登录。" if registered else ""
    return _login_page(request, next_url=safe_redirect_target(next, "/"), notice=notice)


@router.post("/login")
def login_submit(
    request: Request,
    username: str = Form(""),
    password: str = Form(""),
    next: str = Form(""),
):
    user = accounts.authenticate_user(username, password)
    target = safe_redirect_target(next, "/")
    if not user:
        reason = accounts.user_login_block_reason(username)
        error = {
            "pending": "注册申请正在等待管理员审核，通过后即可登录。",
            "rejected": "注册申请未通过审核，请联系管理员。",
            "inactive": "账号已被禁用，请联系管理员。",
        }.get(reason, "用户名或密码错误，或账号已被禁用。")
        return _login_page(
            request,
            error=error,
            username=username.strip(),
            next_url=target,
            status_code=400,
        )
    # 只覆盖普通用户键，不触碰同一浏览器里的管理员会话。
    request.session["user_id"] = user["id"]
    request.session["username"] = user["username"]
    return RedirectResponse(target, status_code=303)


@router.get("/register", response_class=HTMLResponse)
def register_page(request: Request):
    if get_current_user(request):
        return RedirectResponse("/", status_code=303)
    return templates.TemplateResponse(
        request=request, name="register.html", context={"error": "", "username": ""}
    )


@router.post("/register")
def register_submit(
    request: Request,
    username: str = Form(""),
    password: str = Form(""),
    password2: str = Form(""),
):
    if password != password2:
        return templates.TemplateResponse(
            request=request,
            name="register.html",
            context={"error": "两次输入的密码不一致", "username": username},
            status_code=400,
        )
    try:
        user = accounts.create_user(username, password)
    except ValueError as exc:
        return templates.TemplateResponse(
            request=request,
            name="register.html",
            context={"error": str(exc), "username": username},
            status_code=400,
        )
    request.session.pop("user_id", None)
    request.session.pop("username", None)
    return RedirectResponse("/login?registered=1", status_code=303)


@router.get("/logout")
def logout(request: Request):
    request.session.pop("user_id", None)
    request.session.pop("username", None)
    return RedirectResponse("/login", status_code=303)


def _admin_login_page(request: Request, *, error: str = "", username: str = "", status_code: int = 200):
    return templates.TemplateResponse(
        request=request,
        name="admin_login.html",
        context={"error": error, "username": username},
        status_code=status_code,
    )


@router.get("/admin/login", response_class=HTMLResponse)
def admin_login_page(request: Request):
    if get_current_admin(request):
        return RedirectResponse("/admin", status_code=303)
    return _admin_login_page(request)


@router.post("/admin/login")
def admin_login_submit(
    request: Request,
    username: str = Form(""),
    password: str = Form(""),
):
    admin = accounts.authenticate_admin(username, password)
    if not admin:
        return _admin_login_page(
            request,
            error="管理员用户名或密码错误，或账号已被禁用。",
            username=username.strip(),
            status_code=400,
        )
    # 管理员会话使用独立键，与普通用户会话互不影响。
    request.session["admin_id"] = admin["id"]
    request.session["admin_username"] = admin["username"]
    return RedirectResponse("/admin", status_code=303)


@router.get("/admin/logout")
def admin_logout(request: Request):
    request.session.pop("admin_id", None)
    request.session.pop("admin_username", None)
    return RedirectResponse("/admin/login", status_code=303)
