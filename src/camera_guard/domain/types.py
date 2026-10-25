from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class FramePacket:
    camera_id: str
    sequence: int
    captured_at: datetime
    received_mono: float
    image: Any
    stream_id: int = 0


@dataclass(frozen=True)
class Detection:
    x1: float
    y1: float
    x2: float
    y2: float
    score: float

    @property
    def bottom_center(self) -> tuple[float, float]:
        return ((self.x1 + self.x2) / 2, self.y2)


@dataclass(frozen=True)
class PersonPose:
    bbox: tuple[float, float, float, float]
    detection_score: float
    keypoints: Any
    keypoint_scores: Any
    frame_id: int
    sample_time: float
    captured_at_utc: datetime
