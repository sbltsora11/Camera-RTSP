from __future__ import annotations

from camera_guard.domain.types import Detection
import cv2
import numpy as np


def crop_roi(image: np.ndarray, polygon: list[list[float]]) -> tuple[np.ndarray, int, int]:
    if not polygon:
        return image, 0, 0
    height, width = image.shape[:2]
    points = np.array(polygon) * [width, height]
    left, top = np.minimum(np.floor(points.min(axis=0)).astype(int), [width - 1, height - 1])
    right, bottom = np.maximum(np.ceil(points.max(axis=0)).astype(int), [left + 1, top + 1])
    cropped = image[top:bottom, left:right]
    mask = np.zeros(cropped.shape[:2], dtype=np.uint8)
    cv2.fillPoly(mask, [np.rint(points - [left, top]).astype(np.int32)], 255)
    return cv2.bitwise_and(cropped, cropped, mask=mask), int(left), int(top)


def contains(point: tuple[float, float], polygon: list[list[float]]) -> bool:
    if not polygon:
        return True
    x, y = point
    inside = False
    for i, a in enumerate(polygon):
        b = polygon[(i + 1) % len(polygon)]
        ax, ay = a
        bx, by = b
        cross = (x - ax) * (by - ay) - (y - ay) * (bx - ax)
        if abs(cross) < 1e-9 and min(ax, bx) - 1e-9 <= x <= max(ax, bx) + 1e-9 and min(ay, by) - 1e-9 <= y <= max(ay, by) + 1e-9:
            return True
        if (ay > y) != (by > y):
            intersect_x = ax + (y - ay) * (bx - ax) / (by - ay)
            if intersect_x >= x:
                inside = not inside
    return inside


def in_roi(detection: Detection, width: int, height: int, polygon: list[list[float]]) -> bool:
    x, y = detection.bottom_center
    return contains((x / width, y / height), polygon)
