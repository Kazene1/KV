"""媒体文件校验：类型嗅探 + 尺寸探测。

只靠浏览器给的 Content-Type 或扩展名都不安全：上传接口会按魔数判断真实类型，
不在这份白名单里的文件一律拒收。
"""

from __future__ import annotations

import io
from typing import Optional

#: 允许上传的位图类型（顺序无关，按魔数匹配）。
IMAGE_MIMES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "image/avif": ".avif",
}

MAX_IMAGE_BYTES = 15 * 1024 * 1024


def sniff_mime(head: bytes) -> Optional[str]:
    """按文件头判断图片类型；不认识就返回 None。"""
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head[4:8] == b"ftyp" and head[8:12] in (b"avif", b"avis"):
        return "image/avif"
    return None


def probe_size(data: bytes) -> tuple[Optional[int], Optional[int]]:
    """用 Pillow 读取宽高；Pillow 不可用或解码失败时返回 (None, None)。"""
    try:
        from PIL import Image  # 可选依赖
    except Exception:  # pragma: no cover - 取决于安装环境
        return None, None
    try:
        with Image.open(io.BytesIO(data)) as image:
            return int(image.width), int(image.height)
    except Exception:
        return None, None


def extension_for(mime: str) -> str:
    return IMAGE_MIMES.get(mime, ".bin")


def is_display_image(mime: str) -> bool:
    return mime in IMAGE_MIMES
