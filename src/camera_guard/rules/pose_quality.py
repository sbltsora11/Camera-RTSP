from dataclasses import dataclass

import numpy as np

from camera_guard.domain.types import PersonPose


@dataclass(frozen=True)
class PoseQuality:
    status: str
    mask: np.ndarray
    reason: str


def assess_pose(pose: PersonPose, width: int, height: int, threshold: float = .3) -> PoseQuality:
    points, scores = np.asarray(pose.keypoints), np.asarray(pose.keypoint_scores)
    if points.shape != (17, 2) or scores.shape != (17,):
        return PoseQuality("UNKNOWN", np.zeros(17, dtype=bool), "invalid_schema")
    mask = (np.isfinite(points).all(axis=1) & np.isfinite(scores) & (scores >= threshold) & (scores <= 1)
            & (points[:, 0] >= 0) & (points[:, 0] < width) & (points[:, 1] >= 0) & (points[:, 1] < height))
    box = np.asarray(pose.bbox)
    if box.shape != (4,) or not np.isfinite(box).all() or box[2] <= box[0] or box[3] <= box[1]:
        return PoseQuality("UNKNOWN", mask, "invalid_bbox")
    if not np.isfinite(pose.detection_score) or pose.detection_score < .3 or pose.detection_score > 1:
        return PoseQuality("PARTIAL", mask, "low_detection_score")
    if not mask[[5, 6, 11, 12]].all():
        return PoseQuality("PARTIAL" if mask.any() else "UNKNOWN", mask, "missing_torso")
    if mask.sum() < 6:
        return PoseQuality("PARTIAL", mask, "too_few_keypoints")
    if np.linalg.norm(points[[5, 6]].mean(axis=0) - points[[11, 12]].mean(axis=0)) < .08 * (box[3] - box[1]):
        return PoseQuality("UNKNOWN", mask, "degenerate_torso")
    return PoseQuality("VALID", mask, "ok")
