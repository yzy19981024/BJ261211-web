# 网页版服务器部署说明（PostgreSQL + 账号登录）

> 已在 Ubuntu 20.04.6、PostgreSQL 12.22、1 vCPU / 1GB 内存 / 2GB swap 上实际部署验证。
> 若云厂商 NAT 只映射 SSH 端口，80/443 默认不可从公网访问，需要先在控制台添加端口映射；
> 未加 HTTPS 前建议使用 SSH 隧道，不要直接公开 HTTP 登录。

## 1. 推荐的服务器

适合小团队/内部使用的起步配置：

- Linux：Ubuntu 22.04 或 24.04 LTS（推荐）
- 2 vCPU、2GB 内存、40GB SSD
- 公网 IPv4
- 可选域名
- 可 SSH 登录的账号

更小规模（1-5 人）可用 1 vCPU、1GB 内存、20GB SSD；但 Excel 导入、备份和媒体文件会占磁盘，建议 2GB 内存起步。

不建议用 Windows Server 部署；如必须使用，需要自行配置 Python、反向代理和 Windows 服务。

## 2. 需要准备的资料/资源

- 服务器 IP、SSH 端口、登录账号或 SSH 密钥
- 域名（可选）和 DNS 管理权限
- HTTPS 证书（Let's Encrypt 免费，推荐）
- GitHub 仓库访问权限（公开仓库可直接 clone；私有仓库需要部署密钥/Token）
- PostgreSQL 数据库名、用户名和强密码
- 数据目录备份位置（本机另一块盘或对象存储）
- 若服务器/域名在中国大陆：域名 ICP 备案；香港或海外服务器通常不需要 ICP

## 3. 基础环境

以 Ubuntu 为例：

```bash
sudo apt update
sudo apt install -y python3.11 python3.11-venv nginx git
sudo apt install -y postgresql postgresql-client
```

`pg_dump` / `pg_restore` 由 `postgresql-client` 提供，管理员后台的备份恢复依赖它们。

Ubuntu 20.04 默认没有 Python 3.11，且 deadsnakes 当前可能不再提供 focal 包。
本次实际部署使用 `uv` 下载独立 Python 3.11，避免在 1GB 内存上源码编译：

```bash
export UV_INSTALL_DIR=/opt/uv
export UV_PYTHON_INSTALL_DIR=/opt/uv-python
curl -LsSf https://astral.sh/uv/install.sh | sh
/opt/uv/uv python install 3.11
/opt/uv/uv python find 3.11   # 记下输出路径，下面用它创建 venv
```

若服务器无法访问 GitHub，可先在本地打包源码，再 `scp` 到服务器解压；服务器不需要
保留 `.git` 也能运行。

创建运行用户和数据目录：

```bash
sudo useradd --system --home /opt/bj261211-web --shell /usr/sbin/nologin bj261211
sudo mkdir -p /opt/bj261211-web /var/lib/bj261211
sudo chown -R bj261211:bj261211 /opt/bj261211-web /var/lib/bj261211
```

## 4. 创建 PostgreSQL 数据库

以下示例使用本机 PostgreSQL、数据库 `bj261211`、用户 `quote_user`。
请把密码替换为强密码：

```bash
sudo -u postgres psql <<'SQL'
CREATE USER quote_user WITH PASSWORD 'replace-with-strong-password';
CREATE DATABASE bj261211 OWNER quote_user ENCODING 'UTF8' TEMPLATE template0;
SQL
```

应用首次启动会自动执行幂等建表（`batches`、`app_meta`、`quotes`、`users`、
`admins`、`query_logs`）和索引，**不会读取或迁移旧 SQLite 数据**。

确认可从本机连接：

```bash
psql 'postgresql://quote_user:replace-with-strong-password@127.0.0.1:5432/bj261211' -c 'select 1'
```

## 5. 部署代码

```bash
sudo -u bj261211 git clone <仓库地址> /opt/bj261211-web
cd /opt/bj261211-web
sudo -u bj261211 python3.11 -m venv .venv
sudo -u bj261211 .venv/bin/pip install -r requirements.txt
```

## 6. 环境变量

创建 `/etc/bj261211-web.env`（不要把真实密码提交到 Git）：

```ini
DATABASE_URL=postgresql://quote_user:replace-with-strong-password@127.0.0.1:5432/bj261211
SESSION_SECRET=replace-with-long-random-secret
CREDENTIAL_KEY=replace-with-another-long-random-secret
ADMIN_USERNAME=admin
ADMIN_PASSWORD=replace-with-strong-admin-password
QUOTE_LOOKUP_DATA_DIR=/var/lib/bj261211
SESSION_COOKIE_SECURE=1
APP_TIMEZONE=Asia/Shanghai
PG_DUMP_BIN=/usr/bin/pg_dump
PG_RESTORE_BIN=/usr/bin/pg_restore
```

生成 `SESSION_SECRET` 示例：

```bash
python3 -c 'import secrets; print(secrets.token_urlsafe(48))'
```

设置权限：

```bash
sudo chown root:bj261211 /etc/bj261211-web.env
sudo chmod 640 /etc/bj261211-web.env
```

### 说明

- `SESSION_SECRET` 必须固定且足够长；更换会使所有登录会话失效。
- `CREDENTIAL_KEY` 用于解密管理员后台显示的用户密码；必须固定并单独备份。
  更换后旧账号密码仍可登录（哈希未变），但后台将无法显示旧密码，只能重置。
- `ADMIN_USERNAME` / `ADMIN_PASSWORD` 只在 `admins` 表为空时创建首个管理员。
  首个管理员创建并确认可登录后，建议从 env 文件移除 `ADMIN_PASSWORD`，改用后台
  “账号管理”维护管理员。
- 两者缺失或密码少于 6 位时，启动只打印警告，不会创建默认弱密码。
- `PG_DUMP_BIN` / `PG_RESTORE_BIN` 可选；未设置时从 PATH 查找。找不到时后台
  备份会返回明确错误，不会静默失败。
- `QUOTE_LOOKUP_DATA_DIR` 只保存界面设置、媒体、备份和临时导出，报价数据在 PostgreSQL。

## 7. systemd 服务

`/etc/systemd/system/bj261211-web.service`：

```ini
[Unit]
Description=Yifang Quote Web
After=network.target postgresql.service
Wants=postgresql.service

[Service]
User=bj261211
Group=bj261211
WorkingDirectory=/opt/bj261211-web
EnvironmentFile=/etc/bj261211-web.env
ExecStart=/opt/bj261211-web/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now bj261211-web
sudo systemctl status bj261211-web
```

**建议仍使用 1 个 worker**：PostgreSQL 可以承受多 worker，但界面设置
`ui_settings.json` 是文件级写操作，多 worker 同时保存可能互相覆盖；如需多
worker，请先把界面设置迁移到数据库或接受最后写入生效。

查看启动日志，确认没有 `DATABASE_URL`/`pg_dump` 警告：

```bash
sudo journalctl -u bj261211-web -n 100 --no-pager
```

## 8. Nginx 反向代理

`/etc/nginx/sites-available/bj261211`：

```nginx
server {
    listen 80;
    server_name example.com;

    client_max_body_size 50m;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 300s;
    }
}
```

启用并申请 HTTPS：

```bash
sudo ln -s /etc/nginx/sites-available/bj261211 /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d example.com
```

防火墙只开放 SSH、80、443；应用端口 8000 仅监听 127.0.0.1，PostgreSQL 5432
只允许本机/内网访问。

## 9. 安全

当前版本已有正式账号与权限系统，但仍需做到：

- 全站 HTTPS；设置 `SESSION_COOKIE_SECURE=1`。
- 使用强 `SESSION_SECRET`、强数据库密码和强管理员密码。
- 不要把 PostgreSQL 5432 暴露到公网。
- 首个管理员创建后移除 env 文件中的 `ADMIN_PASSWORD`。
- 定期检查 `/admin` → 账号管理，禁用离职账号。
- 普通用户注册无需审批；如不希望公开注册，可在 Nginx 层限制 `/register` 或后续增加开关。

## 10. 备份

需要备份：

- PostgreSQL 数据库（报价、账号、查询日志）
- `/var/lib/bj261211/backups/`
- `/var/lib/bj261211/uploads/ui/`
- `/var/lib/bj261211/ui_settings.json`
- `/var/lib/bj261211/exports/`（临时导出可不必长期保留）

后台“数据库备份与恢复”使用 `pg_dump --format=custom` 生成 `.dump`，恢复使用
`pg_restore --clean --if-exists`，恢复前会自动备份当前库。

命令行备份示例：

```bash
sudo -u bj261211 pg_dump --dbname "$DATABASE_URL" --format=custom \
  --no-owner --no-privileges -f /var/lib/bj261211/backups/manual_$(date +%F_%H%M%S).dump
```

建议每天至少备份一次数据库和上传媒体到另一块盘/对象存储，并定期验证可恢复性。

## 11. 更新源码

```bash
cd /opt/bj261211-web
sudo -u bj261211 git pull
sudo -u bj261211 .venv/bin/pip install -r requirements.txt
sudo systemctl restart bj261211-web
```

页面刷新即为新源码；网页版不使用桌面自动更新。

## 12. 资源与限制

- PostgreSQL 适合多人并发；查询日志会持续增长，数据量很大时可按时间归档。
- 视频背景、媒体上传和 Excel/备份会占用磁盘与带宽。
- 分析导出会一次性生成当前筛选的全部汇总行，超大日志量时注意导出耗时。
- 建议先用 2 vCPU / 2GB 内存 / 40GB SSD，观察实际使用后扩容。
