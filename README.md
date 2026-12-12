# 一方报价管理系统（网页版 · PostgreSQL + 账号登录）

一方报价管理系统网页版，是报价查询与数据管理的浏览器版本。本仓库与桌面版
`BJ261211` 独立，不包含 PySide6、PyInstaller、安装包或自动更新代码。

当前版本使用 **PostgreSQL** 保存业务数据，提供普通用户注册/登录、独立管理员
后台（`/admin`）、Excel 上传、报价查询、报价单、查询日志和数据分析。
**不迁移、不读取旧 SQLite 数据**，首次启动只创建新的 PostgreSQL 结构。

## 功能

### 普通用户（登录后）

- 注册后进入“待审核”，须管理员通过后才能登录。
- 多货号精确查询、默认模糊查询（货号/名称）、多结果卡片、历史报价、原始聊天记录。
- 一键复制字段选择、字段排序、每条结果复制预览。
- 报价单：查询结果 +/- 数量、内存报价单、实际销售单价/合计、xlsx 下载。
- Excel 导入；查看所有批次及上传人/上传时间；只能删除自己上传批次的数据。
- 重复文件哈希阻止重复导入；删除数据前自动备份。

### 管理员（独立 `/admin`）

- 账号管理：用户/管理员列表（用户每页 5 条、支持用户名/状态筛选）、通过/拒绝注册申请、查看用户名和密码、修改用户名/密码、禁用/启用、删除；重置密码固定为 `123456`；始终保留至少一个可用管理员。
- 数据库管理：原数据库表格、筛选、新增/修改/删除、批量删除、按批次删除报价、删除全部报价、
  导出、来源批次、备份/恢复/删除、列显示选择（localStorage 保存，可隐藏/显示上传人和上传时间）。
- 数据分析：查询日志汇总、总查询次数/查询人数/无结果次数/无结果率、服务端筛选/
  分组/分页/排序、按当前筛选导出全部汇总行。
- 界面设置：系统标题颜色/字号/字体、标签页图标、菜单栏/页面背景颜色、图片/视频、透明度；普通页面只应用、不提供修改入口。

## 技术架构

- FastAPI + Starlette `SessionMiddleware`（`SESSION_SECRET` 签名）。
- PostgreSQL 访问使用 `psycopg` 3；旧业务 SQL 的 `?` 占位符由 `app/database.py`
  的薄包装转换为 `%s`，所有值仍然参数化绑定。
- 表：`batches`、`app_meta`、`quotes`、`users`、`admins`、`query_logs`。
- 密码使用标准库 `hashlib.scrypt` 加盐哈希用于登录；另用 `CREDENTIAL_KEY` 派生的
  Fernet 密钥加密保存一份密码，仅管理员后台可解密查看。`CREDENTIAL_KEY` 变更后旧密码无法解密。
- 普通用户与管理员使用同一签名 Cookie 内**独立的 session 键**，登录/退出互不影响。
- 备份/恢复使用 `pg_dump` / `pg_restore` 自定义格式（`.dump`）。

## 环境要求

- Python 3.11 或 3.12
- PostgreSQL 12+（生产；已在 12.22 验证，推荐 14+）
- PostgreSQL 客户端工具 `pg_dump`、`pg_restore`（备份/恢复功能需要）
- 依赖见 `requirements.txt`（生产依赖不包含 `pgserver`）

## 环境变量

生产环境至少需要：

```bash
export DATABASE_URL='postgresql://quote_user:your-password@127.0.0.1:5432/bj261211'
export SESSION_SECRET='请替换为足够长的随机字符串'
export CREDENTIAL_KEY='请设置并长期保存的独立随机字符串'
export ADMIN_USERNAME='admin'
export ADMIN_PASSWORD='请设置强密码'
```

可选：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `QUOTE_LOOKUP_DATA_DIR` | 仓库 `data/` | 界面设置、媒体、备份、临时导出的本机目录 |
| `APP_TIMEZONE` | `Asia/Shanghai` | 页面/导出中时间显示时区 |
| `PG_DUMP_BIN` | PATH 中的 `pg_dump` | 显式指定 pg_dump 路径 |
| `PG_RESTORE_BIN` | PATH 中的 `pg_restore` | 显式指定 pg_restore 路径 |
| `SESSION_COOKIE_SECURE` | 关闭 | 生产 HTTPS 环境建议设为 `1`，Cookie 仅 HTTPS 发送 |
| `CREDENTIAL_KEY` | 回退 `SESSION_SECRET` | 管理员查看密码的加密密钥；生产必须固定保存 |

`SESSION_SECRET` 缺失时会打印警告并使用进程内临时密钥：本地可启动，但重启后
会话全部失效，生产环境必须显式设置固定随机密钥。

## 管理员初始化

应用启动时执行幂等 `init_db()`。如果 `admins` 表为空，会读取
`ADMIN_USERNAME` / `ADMIN_PASSWORD` 创建首个管理员。

- 两者缺失或密码少于 6 位时只打印警告，**不会创建默认弱密码**。
- 表格已有管理员时不会重复创建，也不会用环境变量覆盖已有密码。
- 首个管理员创建后，可在 `/admin` → 账号管理中新增其他管理员。

## 本地运行

首次准备环境（会创建仓库内 `.venv` 并安装 `requirements.txt`）：

- macOS：双击 `check_environment.command`
- Windows：双击 `check_environment.bat`

启动前先设置 `DATABASE_URL`、`SESSION_SECRET`、`ADMIN_USERNAME`、`ADMIN_PASSWORD`，
然后：

- macOS：双击 `start_mac.command`
- Windows：双击 `start_windows.bat`

或手动：

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
export DATABASE_URL='postgresql://postgres:postgres@127.0.0.1:5432/bj261211'
export SESSION_SECRET="$(python -c 'import secrets;print(secrets.token_urlsafe(48))')"
export ADMIN_USERNAME=admin
export ADMIN_PASSWORD='change-me-please'
.venv/bin/python tools/run_local.py
```

启动后浏览器会打开本地页面；关闭终端或按 Ctrl+C 停止服务。

## 数据目录

PostgreSQL 保存全部报价、账号和日志；本机数据目录只保存非数据库文件：

- macOS：`~/Library/Application Support/QuoteLookup/`
- Windows：`%LOCALAPPDATA%\QuoteLookup\`
- Linux/服务器：通过 `QUOTE_LOOKUP_DATA_DIR` 指定

其中包含 `backups/`、`uploads/ui/`、`exports/`、`ui_settings.json`。
源码仓库只保留 `data/.gitkeep`，数据库备份、上传文件和导出文件不进入 Git。

## 备份与恢复

管理员后台“数据库管理 → 数据库备份与恢复”：

- 备份调用 `pg_dump --format=custom`，生成 `backups/quotes_*.dump`。
- 恢复前会先自动备份当前数据库，再调用 `pg_restore --clean --if-exists`。
- 无法执行工具或备份失败时返回明确错误，且不会执行删除/恢复操作。
- 备份列表支持删除；删除只移除备份文件，不影响当前数据库。

## 测试

```bash
.venv/bin/python -m unittest discover -s tests -v
```

单元测试覆盖报价规则、Excel 往返、密码哈希、用户名/密码校验、SQL 占位符适配
和数据分析筛选参数。PostgreSQL 端到端测试需要本地 PostgreSQL（可用 `pgserver`
临时实例），见 `docs/DEVELOPMENT.md`。

## 部署到服务器

见 [docs/SERVER_DEPLOY.md](docs/SERVER_DEPLOY.md)。

当前版本有正式账号和权限系统，但仍建议通过 HTTPS 暴露，并设置强
`SESSION_SECRET` 与强管理员密码。

## 更新方式

```bash
git pull
.venv/bin/pip install -r requirements.txt
sudo systemctl restart bj261211-web
```

网页版不使用桌面安装包，也不包含自动更新功能。
