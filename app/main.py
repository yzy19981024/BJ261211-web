"""FastAPI 应用入口。

本文件只负责装配中间件、路由、静态资源、模板和健康检查；业务规则分别放在
services 与 routes 模块。会话使用 Starlette SessionMiddleware，普通用户和
管理员共用签名 Cookie、但 session 键完全分开。
"""
import logging
import secrets

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app.auth import get_current_admin, get_current_user
from app.config import APP_DIR, SESSION_COOKIE_SECURE, SESSION_SECRET
from app.database import init_db
from app.routes import analytics, auth, imports, quotes, quote_sheet, settings as ui_settings_routes
from app.routes.admin import router as admin_router
from app.routes.database import router as database_router
from app.templating import templates

logger = logging.getLogger(__name__)

APP_VERSION = "1.0.0"
app = FastAPI(title="一方报价管理系统", version=APP_VERSION)

# SESSION_SECRET 未配置时生成进程内临时密钥并警告：本地可启动，但重启后会话失效。
# 生产环境必须显式设置长期随机密钥，否则多 worker/重启会导致登录状态丢失。
_session_secret = SESSION_SECRET
if not _session_secret:
    _session_secret = secrets.token_urlsafe(48)
    logger.warning("未设置 SESSION_SECRET，已使用临时随机密钥；生产环境必须设置固定随机密钥。")
app.add_middleware(
    SessionMiddleware,
    secret_key=_session_secret,
    session_cookie="bj261211_session",
    max_age=14 * 24 * 60 * 60,
    same_site="lax",
    https_only=SESSION_COOKIE_SECURE,
)


@app.middleware("http")
async def no_cache_html(request: Request, call_next):
    """HTML 页面不允许浏览器缓存，确保部署后普通刷新即可拿到新脚本版本。"""
    response = await call_next(request)
    if response.headers.get("content-type", "").startswith("text/html"):
        response.headers["Cache-Control"] = "no-store, max-age=0"
    return response

# 前端静态文件和模板位于源码目录/打包资源目录，不放入用户数据目录。
app.mount("/static", StaticFiles(directory=str(APP_DIR / "static")), name="static")

app.include_router(auth.router)
app.include_router(imports.router)
app.include_router(quotes.router)
app.include_router(database_router)
app.include_router(admin_router)
app.include_router(analytics.router)
app.include_router(ui_settings_routes.router)
app.include_router(quote_sheet.router)


@app.on_event("startup")
def startup() -> None:
    """首次运行时创建 PostgreSQL 结构；已有数据库只执行幂等初始化。"""
    init_db()


@app.get("/health")
def health() -> dict:
    """独立健康检查，不依赖数据库和首页模板渲染。"""
    return {"ok": True, "app": "一方报价管理系统", "version": APP_VERSION}


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    """普通用户主界面；未登录跳转登录页。"""
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login?next=/", status_code=303)
    return templates.TemplateResponse(
        request=request, name="index.html", context={"username": user["username"]}
    )


@app.get("/admin", response_class=HTMLResponse)
def admin_page(request: Request):
    """独立管理员后台；未登录跳转管理员登录页。"""
    admin = get_current_admin(request)
    if not admin:
        return RedirectResponse("/admin/login", status_code=303)
    return templates.TemplateResponse(
        request=request, name="admin.html", context={"admin": admin}
    )
