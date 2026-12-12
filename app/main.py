"""FastAPI 应用入口。

本文件只负责装配路由、静态资源、模板和健康检查；业务规则分别放在
services 与 routes 模块，避免把所有逻辑集中在入口文件中。
"""
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.config import APP_DIR
from app.database import init_db
from app.routes import imports, quotes, quote_sheet, settings as ui_settings_routes
from app.routes.database import router as database_router

APP_VERSION = "1.0.0"
app = FastAPI(title="一方报价管理系统", version=APP_VERSION)

# 前端静态文件和模板位于源码目录/打包资源目录，不放入用户数据目录。
app.mount("/static", StaticFiles(directory=str(APP_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(APP_DIR / "templates"))

app.include_router(imports.router)
app.include_router(quotes.router)
app.include_router(database_router)
app.include_router(ui_settings_routes.router)
app.include_router(quote_sheet.router)


@app.on_event("startup")
def startup() -> None:
    """首次运行时创建数据库结构；已有数据库只执行兼容性初始化。"""
    init_db()


@app.get("/health")
def health() -> dict:
    """独立健康检查，不依赖首页模板渲染。"""
    return {"ok": True, "app": "一方报价管理系统", "version": APP_VERSION}


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    """渲染主界面。使用当前 Starlette 的 request-first 模板调用方式。"""
    return templates.TemplateResponse(request=request, name="index.html")
