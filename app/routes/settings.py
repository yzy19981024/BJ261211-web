"""界面设置、背景媒体上传与媒体文件访问。

普通页面可以读取全局设置（用于应用背景/颜色），但修改设置和媒体只有管理员
可以操作。媒体文件本身公开读取，便于登录页/普通页直接展示背景。
"""
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from app.auth import require_admin
from app.services import ui_settings

router = APIRouter(prefix="/api/settings", tags=["界面设置"])


@router.get("")
def get_settings():
    return ui_settings.public_settings()


@router.put("", dependencies=[Depends(require_admin)])
def put_settings(payload: dict):
    return ui_settings.update_settings(payload)


@router.post("/media/{area}", dependencies=[Depends(require_admin)])
async def upload_media(area: str, file: UploadFile = File(...)):
    if file.size is not None and file.size > ui_settings.MAX_VIDEO_BYTES:
        raise HTTPException(400, "视频最大 30MB，图片最大 10MB")
    content = await file.read()
    try:
        return ui_settings.add_media(area, file.filename or "", content)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.delete("/media/{area}/{media_id}", dependencies=[Depends(require_admin)])
def remove_media(area: str, media_id: str):
    try:
        return ui_settings.delete_media(area, media_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/media/{filename}")
def get_media(filename: str):
    path = ui_settings.media_file(filename)
    if path is None:
        raise HTTPException(404, "媒体文件不存在")
    return FileResponse(path, media_type=ui_settings.media_mime(filename))


@router.post("/icon", dependencies=[Depends(require_admin)])
async def upload_icon(file: UploadFile = File(...)):
    content = await file.read()
    try:
        return ui_settings.add_icon(file.filename or "", content)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.delete("/icon", dependencies=[Depends(require_admin)])
def remove_icon():
    return ui_settings.delete_icon()


@router.get("/icon/{filename}")
def get_icon(filename: str):
    path = ui_settings.icon_file(filename)
    if path is None:
        raise HTTPException(404, "图标文件不存在")
    return FileResponse(path, media_type=ui_settings.icon_mime(filename))
