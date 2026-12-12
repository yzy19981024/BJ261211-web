# 网页版开发约定

## 定位

本仓库是 `一方报价管理系统` 的浏览器版，独立于桌面版 `BJ261211`。
不包含桌面窗口、PySide6、PyInstaller、DMG/EXE 或自动更新代码。

## 目录职责

- `app/main.py`：FastAPI 应用、路由、静态资源、模板和健康检查。
- `app/config.py`：数据目录、上传/备份/导出路径和上传限制。
- `app/database.py`：SQLite 连接、结构初始化、迁移和一致性备份。
- `app/routes/`：导入、查询、数据库管理、界面设置、报价单导出。
- `app/services/`：报价计算、Excel、查询和界面设置存储。
- `templates/`、`static/`：页面结构、样式和交互。
- `tools/run_local.py`：本地启动并打开浏览器。
- `tools/check_environment.py`：运行依赖检查和修复；不涉及桌面构建。
- `docs/SERVER_DEPLOY.md`：服务器部署说明。

## 开发规则

- 只修改与需求相关的文件，不做无关重构。
- 报价公式、折扣换算、查询规则、Excel 字段映射、批次语义和导出范围以 `docs/PRODUCT_RULES.md` 为准。
- 不修改数据库结构、不迁移/删除用户数据，除非有明确需求和已确认的备份方案。
- 普通功能只运行相关测试；不创建无关虚拟数据库。
- 界面设置存 `ui_settings.json`，媒体存 `uploads/ui/`，不写入 SQLite 结构。
- 提交前检查 `git status`、`git diff`；不使用 `git add .`。
- 服务器更新采用拉取源码 + 重启服务，不引入客户端自动更新。
