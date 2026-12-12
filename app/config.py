"""应用路径配置。

关键参数说明：
- APP_DIR：程序文件所在目录。打包后仍用于定位静态资源和模板。
- DATA_DIR：用户数据目录。正式桌面版应通过启动器设置到系统用户数据目录，避免升级覆盖。
- DB_PATH：SQLite 数据库文件位置。
- BACKUP_DIR：数据库自动备份目录。
"""
from pathlib import Path
import os

APP_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("QUOTE_LOOKUP_DATA_DIR", APP_DIR / "data")).expanduser()
UPLOAD_DIR = DATA_DIR / "uploads"
BACKUP_DIR = DATA_DIR / "backups"
DB_PATH = DATA_DIR / "quotes.db"
MAX_UPLOAD_MB = 30
