from __future__ import annotations

import os
import uuid
from pathlib import Path

import cv2

from camera_guard.domain.types import Detection


def render_photo(image, detections: list[Detection], max_bytes: int = 2_000_000) -> bytes:
    annotated = image.copy()
    for item in detections:
        cv2.rectangle(annotated, (int(item.x1), int(item.y1)), (int(item.x2), int(item.y2)), (39, 139, 51), 3)
    quality = 88
    while True:
        ok, encoded = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, quality])
        if not ok:
            raise OSError("Không mã hóa được ảnh")
        result = encoded.tobytes()
        if len(result) <= max_bytes:
            return result
        if quality > 50:
            quality -= 8
        else:
            height, width = annotated.shape[:2]
            if max(height, width) <= 640:
                raise OSError("Ảnh vượt giới hạn 2 MB")
            annotated = cv2.resize(annotated, (round(width * .8), round(height * .8)))


def save_photo(root: Path, camera_id: str, day: str, event_id: str, content: bytes) -> Path:
    folder = root / camera_id / day
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{event_id}.jpg"
    temporary = folder / f".{uuid.uuid4().hex}.tmp"
    try:
        with temporary.open("wb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return target
