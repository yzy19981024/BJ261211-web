"""Jinja2 模板对象，集中放在这里避免 main 与路由互相导入。"""
from fastapi.templating import Jinja2Templates

from app.config import APP_DIR

templates = Jinja2Templates(directory=str(APP_DIR / "templates"))
