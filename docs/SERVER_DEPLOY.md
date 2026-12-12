# 网页版服务器部署说明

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
- 数据目录备份位置（本机另一块盘或对象存储）
- 若服务器/域名在中国大陆：域名 ICP 备案；香港或海外服务器通常不需要 ICP

## 3. 基础环境

以 Ubuntu 为例：

```bash
sudo apt update
sudo apt install -y python3.11 python3.11-venv nginx git
```

创建运行用户和数据目录：

```bash
sudo useradd --system --home /opt/bj261211-web --shell /usr/sbin/nologin bj261211
sudo mkdir -p /opt/bj261211-web /var/lib/bj261211
sudo chown -R bj261211:bj261211 /opt/bj261211-web /var/lib/bj261211
```

## 4. 部署代码

```bash
sudo -u bj261211 git clone <仓库地址> /opt/bj261211-web
cd /opt/bj261211-web
sudo -u bj261211 python3.11 -m venv .venv
sudo -u bj261211 .venv/bin/pip install -r requirements.txt
```

数据目录使用环境变量，避免写入代码目录：

```bash
export QUOTE_LOOKUP_DATA_DIR=/var/lib/bj261211
```

## 5. systemd 服务

`/etc/systemd/system/bj261211-web.service`：

```ini
[Unit]
Description=Yifang Quote Web
After=network.target

[Service]
User=bj261211
Group=bj261211
WorkingDirectory=/opt/bj261211-web
Environment=QUOTE_LOOKUP_DATA_DIR=/var/lib/bj261211
ExecStart=/opt/bj261211-web/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now bj261211-web
```

**必须只使用 1 个 worker**：当前使用 SQLite，多个 worker 会增加写锁和界面设置文件竞争风险。

## 6. Nginx 反向代理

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

防火墙只开放 SSH、80、443；应用端口 8000 仅监听 127.0.0.1。

## 7. 安全（必须先处理）

当前版本**没有登录、账号、权限系统**。不要把 8000 端口直接暴露公网，也不要直接公开域名访问。

上线前至少选择一种：

- VPN / 内网访问；
- Nginx IP 白名单；
- Nginx Basic Auth 临时保护；
- 增加正式登录和权限功能（推荐）。

Nginx Basic Auth 示例：

```bash
sudo apt install -y apache2-utils
sudo htpasswd -c /etc/nginx/.htpasswd youruser
```

在 server 块加入：

```nginx
auth_basic "Restricted";
auth_basic_user_file /etc/nginx/.htpasswd;
```

Basic Auth 只是临时保护，不能替代正式账号权限。

## 8. 备份

需要备份：

- `/var/lib/bj261211/quotes.db`
- `/var/lib/bj261211/backups/`
- `/var/lib/bj261211/uploads/ui/`
- `/var/lib/bj261211/exports/`（临时导出可不必长期保留）

建议每天至少备份一次数据库和上传媒体到另一块盘/对象存储，并定期验证可恢复性。

## 9. 更新源码

本地或服务器部署都按源码更新：

```bash
cd /opt/bj261211-web
sudo -u bj261211 git pull
sudo -u bj261211 .venv/bin/pip install -r requirements.txt
sudo systemctl restart bj261211-web
```

页面刷新即为新源码；网页版不使用桌面自动更新。

## 10. 资源与限制

- SQLite 适合单机/低并发；多人同时大量写入时需要评估迁移 PostgreSQL。
- 视频背景、媒体上传和 Excel/备份会占用磁盘与带宽。
- 建议先用 2 vCPU / 2GB 内存 / 40GB SSD，观察实际使用后扩容。
