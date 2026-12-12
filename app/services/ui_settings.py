"""界面设置与背景媒体的本地存储。

设置保存在用户数据目录的 ui_settings.json，媒体保存在 uploads/ui/，
不修改 PostgreSQL 结构，也不进入 Git。
"""
from __future__ import annotations

import json
import os
import re
import uuid
from copy import deepcopy
from pathlib import Path

from app.config import DATA_DIR

AREAS = ("header", "page")
MAX_MEDIA = 3
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_VIDEO_BYTES = 30 * 1024 * 1024
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
VIDEO_SUFFIXES = {".mp4", ".webm"}
MEDIA_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
}

TITLE_FONTS = {
    "system": '-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif',
    "hei": '"PingFang SC","Microsoft YaHei",sans-serif',
    "song": '"Songti SC","SimSun",serif',
    "kai": '"Kaiti SC","KaiTi",serif',
}
ICON_MAX_BYTES = 512 * 1024
ICON_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
}

DEFAULT_SETTINGS = {
    "header": {"color": "#172b45", "opacity": 100, "active": None, "media": []},
    "page": {"color": "#f3f6fa", "opacity": 100, "active": None, "media": []},
    "title": {"color": "#ffffff", "size": 23, "font": "system"},
    "icon": "",
}


def _settings_path() -> Path:
    return DATA_DIR / "ui_settings.json"


def _media_dir() -> Path:
    return DATA_DIR / "uploads" / "ui"


def _icon_dir() -> Path:
    return _media_dir() / "icons"


def _clean_media(media):
    """只保留可识别的媒体项，避免损坏的 JSON 影响页面。"""
    cleaned = []
    for item in media if isinstance(media, list) else []:
        if not isinstance(item, dict):
            continue
        filename = str(item.get("filename") or "")
        suffix = Path(filename).suffix.lower()
        if suffix not in MEDIA_TYPES or Path(filename).name != filename:
            continue
        cleaned.append({
            "id": str(item.get("id") or uuid.uuid4().hex),
            "filename": filename,
            "original": str(item.get("original") or filename),
            "type": "video" if suffix in VIDEO_SUFFIXES else "image",
            "mime": MEDIA_TYPES[suffix],
            "size": int(item.get("size") or 0),
        })
    return cleaned[:MAX_MEDIA]


def _clean_title(raw, base=None):
    """校验系统标题颜色/字号/字体；损坏字段回落到现有值/默认值。"""
    title = deepcopy(base or DEFAULT_SETTINGS["title"])
    if not isinstance(raw, dict):
        return title
    color = str(raw.get("color", ""))
    if COLOR_RE.fullmatch(color):
        title["color"] = color
    try:
        title["size"] = max(14, min(40, int(raw.get("size", title["size"]))))
    except (TypeError, ValueError):
        pass
    font = str(raw.get("font", ""))
    if font in TITLE_FONTS:
        title["font"] = font
    return title


def _clean_icon(raw):
    """只接受图标目录内存在且后缀受支持的图标文件。"""
    filename = str(raw or "")
    if not filename or Path(filename).name != filename:
        return ""
    if Path(filename).suffix.lower() not in ICON_TYPES:
        return ""
    return filename if (_icon_dir() / filename).is_file() else ""


def load_settings():
    settings = deepcopy(DEFAULT_SETTINGS)
    path = _settings_path()
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("界面设置文件格式错误")
            for area in AREAS:
                cfg = raw.get(area, {}) if isinstance(raw, dict) else {}
                media = _clean_media(cfg.get("media", []))
                ids = {item["id"] for item in media}
                active = cfg.get("active")
                settings[area] = {
                    "color": cfg.get("color") if COLOR_RE.fullmatch(str(cfg.get("color", ""))) else DEFAULT_SETTINGS[area]["color"],
                    "opacity": max(0, min(100, int(cfg.get("opacity", 100)))),
                    "active": active if active in ids else (media[0]["id"] if media else None),
                    "media": media,
                }
            settings["title"] = _clean_title(raw.get("title", {}))
            settings["icon"] = _clean_icon(raw.get("icon", ""))
        except (OSError, ValueError, TypeError):
            # 设置文件损坏时回到默认值，不阻塞应用启动。
            settings = deepcopy(DEFAULT_SETTINGS)
    return settings


def save_settings(settings):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = _settings_path()
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)
    return settings


def public_settings(settings=None):
    data = deepcopy(settings or load_settings())
    for area in AREAS:
        for item in data[area]["media"]:
            item["url"] = f"/api/settings/media/{item['filename']}"
    data["icon_url"] = f"/api/settings/icon/{data['icon']}" if data.get("icon") else ""
    data["title"]["font_css"] = TITLE_FONTS.get(data["title"]["font"], TITLE_FONTS["system"])
    return data


def update_settings(payload):
    settings = load_settings()
    for area in AREAS:
        cfg = payload.get(area, {}) if isinstance(payload, dict) else {}
        if not isinstance(cfg, dict):
            cfg = {}
        color = str(cfg.get("color", settings[area]["color"]))
        if COLOR_RE.fullmatch(color):
            settings[area]["color"] = color
        try:
            settings[area]["opacity"] = max(0, min(100, int(cfg.get("opacity", settings[area]["opacity"]))))
        except (TypeError, ValueError):
            pass
        ids = {item["id"] for item in settings[area]["media"]}
        active = cfg.get("active", settings[area]["active"])
        settings[area]["active"] = active if active in ids else (
            settings[area]["media"][0]["id"] if settings[area]["media"] else None
        )
    # 局部更新时未提供的标题字段保留原值；前端保存会发送完整 title。
    settings["title"] = _clean_title(
        payload.get("title", {}) if isinstance(payload, dict) else {},
        settings["title"],
    )
    save_settings(settings)
    return public_settings(settings)


def add_media(area, filename, content: bytes):
    if area not in AREAS:
        raise ValueError("未知设置区域")
    suffix = Path(filename or "").suffix.lower()
    if suffix not in MEDIA_TYPES:
        raise ValueError("仅支持 JPG/PNG/WebP/GIF 图片或 MP4/WebM 视频")
    max_bytes = MAX_VIDEO_BYTES if suffix in VIDEO_SUFFIXES else MAX_IMAGE_BYTES
    if not content:
        raise ValueError("文件为空")
    if len(content) > max_bytes:
        raise ValueError("视频最大 30MB，图片最大 10MB")

    settings = load_settings()
    if len(settings[area]["media"]) >= MAX_MEDIA:
        raise ValueError("每个区域最多 3 个媒体")

    _media_dir().mkdir(parents=True, exist_ok=True)
    stored = f"{uuid.uuid4().hex}{suffix}"
    (_media_dir() / stored).write_bytes(content)
    item = {
        "id": uuid.uuid4().hex,
        "filename": stored,
        "original": Path(filename or stored).name,
        "type": "video" if suffix in VIDEO_SUFFIXES else "image",
        "mime": MEDIA_TYPES[suffix],
        "size": len(content),
    }
    settings[area]["media"].append(item)
    if not settings[area]["active"]:
        settings[area]["active"] = item["id"]
    save_settings(settings)
    return public_settings(settings)


def delete_media(area, media_id):
    if area not in AREAS:
        raise ValueError("未知设置区域")
    settings = load_settings()
    item = next((m for m in settings[area]["media"] if m["id"] == media_id), None)
    if item is None:
        raise ValueError("媒体不存在")
    settings[area]["media"] = [m for m in settings[area]["media"] if m["id"] != media_id]
    if settings[area]["active"] == media_id:
        settings[area]["active"] = settings[area]["media"][0]["id"] if settings[area]["media"] else None
    try:
        (_media_dir() / item["filename"]).unlink(missing_ok=True)
    except OSError:
        pass
    save_settings(settings)
    return public_settings(settings)


def add_icon(filename, content: bytes):
    """保存管理员上传的软件图标，并删除旧图标文件。"""
    suffix = Path(filename or "").suffix.lower()
    if suffix not in ICON_TYPES:
        raise ValueError("图标仅支持 PNG/JPG/WebP/ICO")
    if not content:
        raise ValueError("文件为空")
    if len(content) > ICON_MAX_BYTES:
        raise ValueError("图标最大 512KB")
    settings = load_settings()
    _icon_dir().mkdir(parents=True, exist_ok=True)
    stored = f"icon_{uuid.uuid4().hex}{suffix}"
    old = settings.get("icon")
    (_icon_dir() / stored).write_bytes(content)
    settings["icon"] = stored
    save_settings(settings)
    if old and old != stored:
        try:
            (_icon_dir() / old).unlink(missing_ok=True)
        except OSError:
            pass
    return public_settings(settings)


def delete_icon():
    settings = load_settings()
    old = settings.get("icon")
    settings["icon"] = ""
    save_settings(settings)
    if old:
        try:
            (_icon_dir() / old).unlink(missing_ok=True)
        except OSError:
            pass
    return public_settings(settings)


def icon_file(filename):
    if Path(filename).name != filename or Path(filename).suffix.lower() not in ICON_TYPES:
        return None
    path = _icon_dir() / filename
    return path if path.is_file() else None


def icon_mime(filename):
    return ICON_TYPES.get(Path(filename).suffix.lower(), "application/octet-stream")


def media_file(filename):
    if Path(filename).name != filename:
        return None
    suffix = Path(filename).suffix.lower()
    if suffix not in MEDIA_TYPES:
        return None
    path = _media_dir() / filename
    return path if path.is_file() else None


def media_mime(filename):
    return MEDIA_TYPES.get(Path(filename).suffix.lower(), "application/octet-stream")
