from __future__ import annotations

import math
import uuid

import numpy as np

from camera_guard.domain.types import PersonPose


class PoseTracker:
    """One ByteTrack per camera; elapsed sample time also bounds lost tracks."""

    def __init__(self, camera_id: str, fps: int = 5, max_gap: float = 1.):
        from supervision import ByteTrack

        self.camera_id, self.max_gap = camera_id, max_gap
        self.tracker = ByteTrack(track_activation_threshold=.5, lost_track_buffer=30,
                                 frame_rate=fps, minimum_consecutive_frames=2)
        self.reset()

    def reset(self):
        self.tracker.reset()
        self.epoch = uuid.uuid4().hex[:12]
        self.last_time = None
        self.last_frame = -1
        self.seen = {}

    def update(self, poses: list[PersonPose], sample_time: float, frame_id: int) -> list[tuple[str, PersonPose]]:
        from supervision import Detections, box_iou_batch

        if not math.isfinite(sample_time):
            raise ValueError("Nonfinite sample time")
        if self.last_time is not None:
            if sample_time <= self.last_time or frame_id <= self.last_frame:
                return []
            if sample_time - self.last_time > self.max_gap:
                self.reset()
        self.last_time, self.last_frame = sample_time, frame_id
        # Expire individual identities by time as well as ByteTrack's frame buffer.
        self.seen = {key: value for key, value in self.seen.items() if sample_time - value[1] <= self.max_gap}
        boxes = np.asarray([p.bbox for p in poses], dtype=np.float32).reshape(-1, 4)
        # Keep the tracking aspect ratio stable as a person rotates from upright to horizontal.
        centers = (boxes[:, :2] + boxes[:, 2:]) / 2
        half_sides = (boxes[:, 2:] - boxes[:, :2]).max(axis=1, keepdims=True) / 2
        tracking_boxes = np.concatenate((centers - half_sides, centers + half_sides), axis=1)
        detections = Detections(xyxy=tracking_boxes,
                                confidence=np.asarray([p.detection_score for p in poses], dtype=np.float32),
                                class_id=np.zeros(len(poses), dtype=int),
                                data={"pose_index": np.arange(len(poses))})
        tracked = self.tracker.update_with_detections(detections)
        pairs = list(zip(tracked.data.get("pose_index", []), tracked.tracker_id))
        assigned = {int(track_id) for _, track_id in pairs}
        remaining = [i for i in range(len(poses)) if i not in {int(index) for index, _ in pairs}]
        updated = [track for track in self.tracker.tracked_tracks
                   if track.is_activated and track.frame_id == self.tracker.frame_id
                   and track.external_track_id in self.seen and track.external_track_id not in assigned]
        # ByteTrack may match a fall while its smoothed bbox fails the wrapper's 0.5 IoU gate.
        if len(remaining) == len(updated) == 1:
            index, track = remaining[0], updated[0]
            iou = box_iou_batch(tracking_boxes[index:index + 1], np.asarray([track.tlbr]))[0, 0]
            if iou >= .35 and abs(float(track.score) - poses[index].detection_score) < 1e-6:
                pairs.append((index, track.external_track_id))
        output = []
        self.tracker.removed_tracks = self.tracker.removed_tracks[-1000:]
        for index, tracker_id in pairs:
            tracker_id = int(tracker_id)
            reference = self.seen.get(tracker_id, (f"{self.camera_id}:{self.epoch}:{tracker_id}:{uuid.uuid4().hex[:8]}", 0))[0]
            self.seen[tracker_id] = reference, sample_time
            output.append((reference, poses[int(index)]))
        return output
