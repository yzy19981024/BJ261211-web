# 网页版开发约定

## 定位

本仓库是 `一方报价管理系统` 的浏览器版，独立于桌面版 `BJ261211`。
不包含桌面窗口、PySide6、PyInstaller、DMG/EXE 或自动更新代码。

当前架构：FastAPI + PostgreSQL（psycopg 3）+ Starlette SessionMiddleware。
不读取、不迁移旧 SQLite 数据。

## 目录职责

- `app/main.py`：FastAPI 应用、SessionMiddleware、页面路由、静态资源、健康检查。
- `app/config.py`：数据目录、数据库/会话环境变量、上传限制。
- `app/database.py`：PostgreSQL 连接、`?` → `%s` 占位符适配、幂等建表、
  管理员引导、`pg_dump`/`pg_restore` 备份恢复。
- `app/security.py`：scrypt 密码哈希、用户名/密码校验。
- `app/auth.py`：普通用户/管理员会话读取、API 权限依赖、安全跳转。
- `app/routes/`：
  - `auth.py`：注册、登录、退出、独立管理员登录；
  - `imports.py`：Excel 批次上传与归属权限；
  - `quotes.py`：报价查询、历史报价、管理员单条改删；
  - `database.py`：管理员数据库管理、导出、备份恢复；
  - `admin.py`：账号管理；
  - `analytics.py`：查询日志汇总与导出；
  - `settings.py`：全局界面设置与媒体；
  - `quote_sheet.py`：报价单导出。
- `app/services/`：报价计算、Excel、查询、账号、查询日志、数据分析、界面设置。
- `templates/`：`index.html`（普通页）、`admin.html`（管理员后台）、登录/注册页。
- `static/`：`app.js`（普通页）、`admin.js`（后台）、`theme.js`（登录页背景）。
- `tools/run_local.py`：本地启动并打开浏览器。
- `tools/check_environment.py`：运行依赖检查和修复；不涉及桌面构建。
- `docs/SERVER_DEPLOY.md`：服务器部署说明。

## 数据库约定

- 生产连接入口只有环境变量 `DATABASE_URL`；代码中不拼接数据库路径。
- `app/database.py` 的 `connect()` 打开事务连接：正常退出提交，异常回滚。
- 旧 SQL 可以继续写 `?` 占位符，由 `adapt_sql()` 在字符串字面量之外转换成
  `%s`；禁止把用户输入直接拼进 SQL。
- `quotes.uploaded_by/uploaded_at` 记录上传人和上传时间：
  - Excel 行继承批次上传人/上传时间；
  - 手动新增写当前管理员用户名/当前时间；
  - 编辑不修改这两个字段。
- 结构变更只通过 `init_db()` 的 `CREATE TABLE/INDEX IF NOT EXISTS` 增量维护；
  本版本不从 SQLite 迁移数据。
- 删除报价前必须备份；备份失败时阻止删除。

## 认证与权限

- 普通用户表 `users`、管理员表 `admins` 完全分开。
- session 键分开：`user_id/username` 与 `admin_id/admin_username`；
  同一 Cookie 内互不覆盖，退出一种身份不影响另一种。
- `/api/quotes/*`、`/api/batches/*`、`/api/quote-sheet/*` 需要登录；
  `/api/database/*`、`/api/admin/*`、设置写操作和 `/admin` 仅管理员。
- 普通用户只能隐藏/删除自己上传批次的数据；管理员可管理全部。
- 管理员禁用/删除、普通用户删除账号时，由 `app/services/accounts.py`
  校验“至少一个可用管理员”。

## 开发规则

- 只修改与需求相关的文件，不做无关重构。
- 报价公式、折扣换算、查询规则、Excel 字段映射、批次语义和导出范围以
  `docs/PRODUCT_RULES.md` 为准。
- 不修改数据库结构、不迁移/删除用户数据，除非有明确需求和已确认的备份方案。
- 普通功能只运行相关测试；不创建无关虚拟数据库。
- 界面设置（标题/颜色/媒体/透明度/图标）存 `ui_settings.json`，媒体存 `uploads/ui/`，图标存 `uploads/ui/icons/`，不写入数据库结构。
- 提交前检查 `git status`、`git diff`；不使用 `git add .`。
- 服务器更新采用拉取源码 + 重启服务，不引入客户端自动更新。

## 测试与本地 PostgreSQL

无数据库单元测试：

```bash
.venv/bin/python -m unittest discover -s tests -v
```

真实 PostgreSQL 测试可使用已安装的 `pgserver`（只用于本地测试，不加入
`requirements.txt`）：

```bash
PGDATA="$(mktemp -d)/data" python - <<'PY'
import os, time, pgserver
s = pgserver.get_server(os.environ["PGDATA"], cleanup_mode="stop")
print(s.get_uri())
time.sleep(3600)
PY
```

然后使用 `pgserver` 自带工具的绝对路径设置：

```bash
export PG_DUMP_BIN=".../pgserver/pginstall/bin/pg_dump"
export PG_RESTORE_BIN=".../pgserver/pginstall/bin/pg_restore"
```

端到端检查至少覆盖：`init_db`、注册/登录、管理员登录、上传归属、
查询日志、分析筛选/分页/导出、`pg_dump` 备份和 `pg_restore` 恢复。
