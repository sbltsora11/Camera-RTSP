from __future__ import annotations

import os
import uuid
from collections.abc import Sequence
from pathlib import Path

import cv2
import numpy as np

from camera_guard.domain.types import Detection, PersonPose
from camera_guard.rules.pose_quality import assess_pose


COCO_BONES = (
    (0, 1), (0, 2), (1, 3), (2, 4), (3, 5), (4, 6),
    (5, 6), (5, 7), (7, 9), (6, 8), (8, 10),
    (5, 11), (6, 12), (11, 12), (11, 13), (13, 15), (12, 14), (14, 16),
)


def draw_poses(image, poses: Sequence[PersonPose]):
    annotated = image.copy()
    height, width = image.shape[:2]
    for pose in poses:
        if not np.isfinite(pose.detection_score) or not .3 <= pose.detection_score <= 1:
            continue
        mask = assess_pose(pose, width, height).mask
        if not mask.any():
            continue
        points = np.asarray(pose.keypoints)
        for start, end in COCO_BONES:
            if mask[start] and mask[end]:
                cv2.line(annotated, tuple(points[start].astype(int)), tuple(points[end].astype(int)),
                         (80, 220, 80), 2, cv2.LINE_AA)
        for point in points[mask]:
            cv2.circle(annotated, tuple(point.astype(int)), 3, (0, 210, 255), -1, cv2.LINE_AA)
    return annotated


def render_photo(image, detections: list[Detection], max_bytes: int = 2_000_000, *, poses: Sequence[PersonPose] = ()) -> bytes:
    annotated = draw_poses(image, poses)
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
