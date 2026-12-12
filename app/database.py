"""SQLite 连接、初始化和安全迁移。

所有结构升级只增加字段或在必要时重建 quotes 表；启动时保留原有记录 ID，
并将旧记录标记为 Excel 来源。迁移前自动生成一致性备份。
"""
import sqlite3
import shutil
import uuid
from datetime import datetime
from app.config import DB_PATH, DATA_DIR, BACKUP_DIR


def connect():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def backup_database(reason="manual"):
    """使用 SQLite backup API 创建一致性备份，而不是直接复制正在写入的数据库。"""
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    target = BACKUP_DIR / f"quotes_{reason}_{stamp}.db"
    src = connect()
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
        check = dst.execute("PRAGMA integrity_check").fetchone()[0]
        if check != "ok":
            raise RuntimeError(f"备份完整性检查失败：{check}")
    finally:
        dst.close()
        src.close()
    return str(target)


def _columns(db, table):
    return {r[1] for r in db.execute(f"PRAGMA table_info({table})")}


def init_db():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with connect() as db:
        db.executescript('''
        CREATE TABLE IF NOT EXISTS batches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filename TEXT NOT NULL,
            file_hash TEXT NOT NULL,
            uploaded_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            row_count INTEGER NOT NULL DEFAULT 0,
            active INTEGER NOT NULL DEFAULT 1,
            deleted_at TEXT,
            upload_visible INTEGER NOT NULL DEFAULT 1,
            data_purged_at TEXT
        );
        CREATE TABLE IF NOT EXISTS app_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS quotes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            batch_id INTEGER REFERENCES batches(id),
            product_code TEXT NOT NULL,
            product_name TEXT DEFAULT '',
            market_price TEXT DEFAULT '',
            discount TEXT DEFAULT '',
            discount_factor REAL,
            purchase_price TEXT DEFAULT '',
            lead_time TEXT DEFAULT '',
            quote_date TEXT DEFAULT '',
            quote_time TEXT DEFAULT '',
            salesperson TEXT DEFAULT '',
            raw_quote TEXT DEFAULT '',
            recommended_discount_factor REAL,
            recommended_discount TEXT DEFAULT '',
            recommended_price TEXT DEFAULT '',
            source_type TEXT NOT NULL DEFAULT 'excel',
            source_key TEXT DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        );
        ''')
        db.execute("INSERT OR IGNORE INTO app_meta(key,value) VALUES('database_uuid',?)", (str(uuid.uuid4()),))
        bcols = _columns(db, "batches")
        for name, decl in [("upload_visible", "INTEGER NOT NULL DEFAULT 1"), ("data_purged_at", "TEXT")]:
            if name not in bcols:
                db.execute(f"ALTER TABLE batches ADD COLUMN {name} {decl}")
        qcols = _columns(db, "quotes")
        # 在任何结构改动前备份旧数据库，保证迁移失败仍可恢复。
        old_info = db.execute("PRAGMA table_info(quotes)").fetchall()
        old_batch_info = next((r for r in old_info if r[1] == "batch_id"), None)
        if old_batch_info and old_batch_info[3] == 1:
            backup_database("pre_migration")
        additions = [
            ("product_name", "TEXT DEFAULT ''"), ("discount_factor", "REAL"),
            ("recommended_discount_factor", "REAL"), ("recommended_discount", "TEXT DEFAULT ''"),
            ("recommended_price", "TEXT DEFAULT ''"), ("source_type", "TEXT NOT NULL DEFAULT 'excel'"),
            ("source_key", "TEXT DEFAULT ''")]
        for name, decl in additions:
            if name not in qcols:
                db.execute(f"ALTER TABLE quotes ADD COLUMN {name} {decl}")
        # 老版本 batch_id 为 NOT NULL，手动新增数据必须允许 NULL；迁移保留原始 ID 和全部报价字段。
        info = db.execute("PRAGMA table_info(quotes)").fetchall()
        batch_info = next((r for r in info if r[1] == "batch_id"), None)
        if batch_info and batch_info[3] == 1:
            db.execute("PRAGMA foreign_keys=OFF")
            db.executescript('''
                CREATE TABLE quotes_new (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    batch_id INTEGER REFERENCES batches(id),
                    product_code TEXT NOT NULL,
                    product_name TEXT DEFAULT '', market_price TEXT DEFAULT '', discount TEXT DEFAULT '',
                    discount_factor REAL, purchase_price TEXT DEFAULT '', lead_time TEXT DEFAULT '',
                    quote_date TEXT DEFAULT '', quote_time TEXT DEFAULT '', salesperson TEXT DEFAULT '', raw_quote TEXT DEFAULT '',
                    recommended_discount_factor REAL, recommended_discount TEXT DEFAULT '', recommended_price TEXT DEFAULT '',
                    source_type TEXT NOT NULL DEFAULT 'excel', source_key TEXT DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
                );
            ''')
            db.execute('''INSERT INTO quotes_new(id,batch_id,product_code,market_price,discount,purchase_price,lead_time,
                quote_date,quote_time,salesperson,raw_quote,created_at,product_name,discount_factor,
                recommended_discount_factor,recommended_discount,recommended_price,source_type,source_key)
                SELECT id,batch_id,product_code,market_price,discount,purchase_price,lead_time,quote_date,quote_time,
                salesperson,raw_quote,created_at,product_name,discount_factor,recommended_discount_factor,
                recommended_discount,recommended_price,'excel','' FROM quotes''')
            db.execute("DROP TABLE quotes")
            db.execute("ALTER TABLE quotes_new RENAME TO quotes")
            db.execute("PRAGMA foreign_keys=ON")
        db.execute("CREATE INDEX IF NOT EXISTS idx_quotes_code ON quotes(product_code)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_quotes_batch ON quotes(batch_id)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_quotes_source ON quotes(source_type)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_batches_visible ON batches(upload_visible)")
        # 老数据初始化折扣系数与推荐字段；仅补缺失字段，不改写原有采购价格/折扣。
        rows = db.execute("SELECT * FROM quotes").fetchall()
        for row in rows:
            factor = row["discount_factor"]
            if factor is None:
                factor = _factor(row["discount"])
            price = _num(row["market_price"])
            purchase = _num(row["purchase_price"])
            # 仅在一方缺失时推算；两方均有值时不做任何操作。
            if factor is None and price and purchase is not None:
                factor = purchase / price
            # 市场价为 0 时视为不可推算，保留采购价原值；与 pricing.py 保持一致。
            if (row["purchase_price"] in (None, "")) and factor is not None and price not in (None, 0):
                purchase = price * factor
                db.execute("UPDATE quotes SET purchase_price=? WHERE id=?", (_fmt(purchase), row["id"]))
            rec = None
            if factor is not None:
                rec = 0.60 if factor <= 0.52 else min(factor + 0.05, 1.0)
            rec_price = _fmt(price * rec) if price not in (None, 0) and rec is not None else ""
            if row["discount_factor"] is None or row["recommended_discount_factor"] is None or row["discount"] in (None, "") or row["recommended_discount"] in (None, ""):
                db.execute("UPDATE quotes SET discount=CASE WHEN discount IS NULL OR discount='' THEN ? ELSE discount END, discount_factor=COALESCE(discount_factor,?), recommended_discount_factor=COALESCE(recommended_discount_factor,?), recommended_discount=?, recommended_price=? WHERE id=?",
                           (_fmt(factor*100) + "折" if factor is not None else "", factor, rec, _fmt(rec*100) + "折" if rec is not None else "", rec_price, row["id"]))


def _num(v):
    try:
        if v is None or str(v).strip() == "": return None
        return float(str(v).replace(",", "").replace("￥", "").replace("¥", "").replace("元", "").strip())
    except Exception: return None


def _factor(v):
    try:
        if v is None or str(v).strip() == "": return None
        s = str(v).strip().replace("折", "")
        n = float(s)
        return n / 100 if n > 1 else n
    except Exception: return None


def _fmt(v):
    return (f"{v:.4f}".rstrip("0").rstrip(".")) if v is not None else ""


def database_uid():
    """当前数据库实例标识，用于导出后重新导入时识别原报价记录。"""
    with connect() as db:
        row=db.execute("SELECT value FROM app_meta WHERE key='database_uuid'").fetchone()
        if row: return row[0]
        value=str(uuid.uuid4())
        db.execute("INSERT OR REPLACE INTO app_meta(key,value) VALUES('database_uuid',?)",(value,))
        return value
