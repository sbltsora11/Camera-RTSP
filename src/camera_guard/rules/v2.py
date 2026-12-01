from __future__ import annotations

import cv2
import numpy as np

from camera_guard.domain.types import Detection, FramePacket
from camera_guard.inference.tracking import PoseTracker
from camera_guard.rules.activity import ActivityRules
from camera_guard.rules.roi import in_roi

V2_FPS = 6  # Leave headroom over the 5 FPS baseline for capture jitter and reconnects.
VIDEO_REPLAY_FPS = 15


class V2Pipeline:
    def __init__(self, camera_id: str, settings: dict, fps: int = V2_FPS):
        self.settings = settings
        self.tracker = PoseTracker(camera_id, fps=fps)
        self.rules = ActivityRules(inactivity_seconds=settings.get("inactivity_seconds", 30.))
        self.stream_id = None
        self.scene = None
        self.last_time = None
        self.reset_reason = "startup"
        self.generation = 0

    def reset(self, reason="reset"):
        self.tracker.reset()
        self.rules.reset()
        self.scene = None
        self.last_time = None
        self.reset_reason = reason
        self.generation += 1

    def update(self, frame: FramePacket, poses, roi) -> list[dict]:
        if self.last_time is not None and frame.received_mono <= self.last_time:
            return []
        if frame.stream_id != self.stream_id:
            self.reset("reconnect")
            self.stream_id = frame.stream_id
        scene = cv2.resize(cv2.cvtColor(frame.image, cv2.COLOR_BGR2GRAY), (64, 36))
        if self.scene is not None and np.mean(np.abs(scene.astype(float) - self.scene.astype(float)) > 35) > .65:
            self.reset("scene_change")
        self.scene, self.last_time = scene, frame.received_mono
        poses = distinct_poses(poses)
        rows = []
        height, width = frame.image.shape[:2]
        for reference, pose in self.tracker.update(poses, frame.received_mono, frame.sequence):
            eligible = in_roi(Detection(*pose.bbox, pose.detection_score), width, height, roi)
            ambiguous = any(other is not pose and other.detection_score >= .5 and overlap(pose.bbox, other.bbox) > .75 for other in poses)
            row = self.rules.update(reference, pose, width, height, eligible=eligible and not ambiguous)
            if ambiguous:
                row["reason"] = "overlapping_people"
            if not self.settings.get("source_freshness_waived", False):
                row.update(state="UNKNOWN", reason="source_freshness_unverified", events=[])
                self.rules.gap(reference, "source_freshness_unverified")
            row["bbox"] = list(pose.bbox)
            rows.append(row)
        self.rules.finish_frame({r["track_ref"] for r in rows}, frame.received_mono)
        return rows


def overlap(a, b):
    intersection = max(0., min(a[2], b[2]) - max(a[0], b[0])) * max(0., min(a[3], b[3]) - max(a[1], b[1]))
    return intersection / max(1e-9, (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - intersection)


def distinct_poses(poses):
    kept = []
    for pose in sorted(poses, key=lambda p: p.detection_score, reverse=True):
        duplicate = False
        for other in kept:
            if overlap(pose.bbox, other.bbox) <= .65:
                continue
            points, other_points = np.asarray(pose.keypoints), np.asarray(other.keypoints)
            scores, other_scores = np.asarray(pose.keypoint_scores), np.asarray(other.keypoint_scores)
            if points.shape != (17, 2) or other_points.shape != (17, 2) or scores.shape != (17,) or other_scores.shape != (17,):
                continue
            shared = ((scores >= .3) & (scores <= 1) & (other_scores >= .3) & (other_scores <= 1)
                      & np.isfinite(points).all(axis=1) & np.isfinite(other_points).all(axis=1))
            if shared.sum() < 6 or not shared[[5, 6, 11, 12]].all():
                continue
            scale = max(other.bbox[2] - other.bbox[0], other.bbox[3] - other.bbox[1])
            distances = np.linalg.norm(points - other_points, axis=1)
            # Coincident joints distinguish duplicate boxes from two overlapping people.
            if np.median(distances[shared]) <= .04 * scale and max(distances[[5, 6, 11, 12]]) <= .06 * scale:
                duplicate = True
                break
        if not duplicate:
            kept.append(pose)
    return kept
