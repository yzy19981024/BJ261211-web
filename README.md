# 一方报价管理系统（网页版） v1.0 release

一方报价管理系统网页版，是本地单机报价查询与数据管理软件的浏览器版本。
本仓库与桌面版 `BJ261211` 独立，不包含 PySide6、PyInstaller、安装包或桌面启动代码；后续按本仓库源码独立迭代。

## 功能

- 多货号精确查询、默认模糊查询（货号/名称）、多结果卡片、历史报价、原始聊天记录。
- 一键复制字段选择、字段排序、每条结果复制预览。
- 报价单：查询结果 +/- 数量、内存报价单、实际销售单价/合计、xlsx 下载。
- Excel 导入、批次管理、数据管理、备份/恢复/删除、20 条分页。
- 界面设置：菜单栏/页面背景颜色、图片/视频、透明度、系统名字体/字号/颜色、软件图标、最多 3 个混合媒体。
- 数据保存在本机用户数据目录，不使用云端数据库。

## 本地运行

首次准备环境：

- macOS：双击 `check_environment.command`
- Windows：双击 `check_environment.bat`

日常启动：

- macOS：双击 `start_mac.command`
- Windows：双击 `start_windows.bat`

启动后浏览器会打开本地页面；关闭终端或按 Ctrl+C 停止服务。

手动运行：

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python tools/run_local.py
```

Windows 对应使用 `.venv\Scripts\python.exe`。

## 数据目录

网页版沿用 `QuoteLookup` 用户数据目录，便于读取既有本地数据：

- macOS：`~/Library/Application Support/QuoteLookup/`
- Windows：`%LOCALAPPDATA%\QuoteLookup\`
- Linux/服务器：通过 `QUOTE_LOOKUP_DATA_DIR` 指定

其中包含 `quotes.db`、`backups/`、`uploads/ui/`、`exports/`。源码仓库只保留 `data/.gitkeep`，数据库、上传文件、备份和导出文件不进入 Git。

## 部署到服务器

见 [docs/SERVER_DEPLOY.md](docs/SERVER_DEPLOY.md)。

**重要安全提醒**：当前网页版没有登录、账号和权限系统。直接暴露到公网会让任何访问者查看和修改报价数据。上线前必须使用 VPN/IP 白名单、Nginx Basic Auth 等临时保护，或先增加登录权限功能。

## 测试

```bash
.venv/bin/python -m unittest discover -s tests -v
```

当前测试仅覆盖报价规则和 Excel 往返，不等于完整验收。

## 更新方式

本机或服务器部署时，更新源码后安装依赖变化并重启服务即可，不需要客户端自动更新：

```bash
git pull
.venv/bin/pip install -r requirements.txt
sudo systemctl restart bj261211-web
```

网页版不使用桌面安装包，也不包含自动更新功能。
