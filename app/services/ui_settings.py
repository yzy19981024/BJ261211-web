"""界面设置与背景媒体的本地存储。

设置保存在用户数据目录的 ui_settings.json，媒体保存在 uploads/ui/，
不修改 SQLite 结构，也不进入 Git。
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

DEFAULT_SETTINGS = {
    "header": {"color": "#172b45", "opacity": 100, "active": None, "media": []},
    "page": {"color": "#f3f6fa", "opacity": 100, "active": None, "media": []},
}


def _settings_path() -> Path:
    return DATA_DIR / "ui_settings.json"


def _media_dir() -> Path:
    return DATA_DIR / "uploads" / "ui"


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


def load_settings():
    settings = deepcopy(DEFAULT_SETTINGS)
    path = _settings_path()
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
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
    return data


def update_settings(payload):
    settings = load_settings()
    for area in AREAS:
        cfg = payload.get(area, {}) if isinstance(payload, dict) else {}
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
