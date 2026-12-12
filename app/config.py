"""应用配置。

关键参数说明：
- APP_DIR：程序文件所在目录，用于定位静态资源和模板。
- DATA_DIR：本机数据目录，只保存界面设置、上传媒体、备份和临时导出；
  报价数据库已经迁移到 PostgreSQL，不再读写本机 SQLite 文件。
- DATABASE_URL：PostgreSQL 连接串，生产环境必须设置（由 database.py 读取）。
- SESSION_SECRET：Starlette 会话签名密钥，生产环境必须设置为随机长字符串。
- PG_DUMP_BIN / PG_RESTORE_BIN：可选，显式指定 PostgreSQL 备份工具路径。
"""
from pathlib import Path
import os

APP_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("QUOTE_LOOKUP_DATA_DIR", APP_DIR / "data")).expanduser()
UPLOAD_DIR = DATA_DIR / "uploads"
BACKUP_DIR = DATA_DIR / "backups"
MAX_UPLOAD_MB = 30

# 数据库和会话密钥都从环境变量读取；这里只保留字符串，具体校验在使用处完成，
# 避免单元测试在未配置数据库时导入模块就失败。
SESSION_SECRET = os.environ.get("SESSION_SECRET", "").strip()
# 管理员查看/修改密码需要一个可逆密钥。优先使用独立 CREDENTIAL_KEY；
# 本地或旧部署未设置时回退到 SESSION_SECRET，生产建议显式配置并长期保存。
CREDENTIAL_KEY = os.environ.get("CREDENTIAL_KEY", "").strip()
SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "").lower() in ("1", "true", "yes", "on")
APP_TIMEZONE = os.environ.get("APP_TIMEZONE", "Asia/Shanghai").strip() or "Asia/Shanghai"
